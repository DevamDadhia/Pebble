from typing import List, Optional
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, Field

from database import Application, SessionLocal
from gmail import send_email
from models.outreach import (
    OutreachCampaign,
    OutreachDraft,
    OutreachEvent,
    OutreachFollowup,
    OutreachProspect,
)
from agents.discovery_agent import discover_companies_for_campaign
from agents.contact_agent import discover_public_contact
from agents.research_agent import research_prospect
from agents.matching_agent import match_prospect_to_resume
from agents.email_agent import generate_outreach_draft

router = APIRouter(prefix="/outreach", tags=["Cold Outreach"])


class CampaignCreateRequest(BaseModel):
    campaign_name: str = Field(..., min_length=2, max_length=200)
    objective: str = Field(..., min_length=3)
    target_location: Optional[str] = None
    target_industries: Optional[str] = None
    preferred_technologies: Optional[str] = None
    max_prospects: int = Field(default=20, ge=1, le=50)


def _get_user(request: Request) -> dict:
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user


def _run_discovery_task(campaign_id: int, user_id: int):
    db = SessionLocal()
    try:
        campaign = (
            db.query(OutreachCampaign)
            .filter(
                OutreachCampaign.id == campaign_id,
                OutreachCampaign.user_id == user_id,
            )
            .first()
        )
        if not campaign:
            return
        campaign.status = "discovering"
        db.commit()

        prospects = discover_companies_for_campaign(db, campaign)
        for prospect in prospects:
            discover_public_contact(db, prospect)

        campaign.status = "discovery_complete"
        db.commit()
    except Exception:
        db.rollback()
        campaign = db.query(OutreachCampaign).filter(OutreachCampaign.id == campaign_id).first()
        if campaign:
            campaign.status = "discovery_failed"
            db.commit()
    finally:
        db.close()


class DraftUpdateRequest(BaseModel):
    subject: Optional[str] = None
    body: Optional[str] = None


@router.post("/prospects/{prospect_id}/generate-email")
def generate_prospect_email(prospect_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        p = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.id == prospect_id, OutreachProspect.user_id == user["id"])
            .first()
        )
        if not p:
            raise HTTPException(status_code=404, detail="Prospect not found.")
        c = db.query(OutreachCampaign).filter(OutreachCampaign.id == p.campaign_id).first()
        draft = generate_outreach_draft(db, p, c, user.get("name") or "Applicant")
        return {
            "id": draft.id,
            "prospect_id": draft.prospect_id,
            "subject": draft.subject,
            "body": draft.body,
            "personalization_reason": draft.personalization_reason,
            "resume_evidence": draft.resume_evidence,
            "company_evidence": draft.company_evidence,
            "approval_status": draft.approval_status,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        db.close()


@router.patch("/drafts/{draft_id}")
def update_draft(draft_id: int, payload: DraftUpdateRequest, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if payload.subject is not None:
            d.subject = payload.subject.strip()[:300]
        if payload.body is not None:
            d.body = payload.body.strip()
        db.commit()
        db.refresh(d)
        return {"id": d.id, "subject": d.subject, "body": d.body, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/approve")
def approve_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        d.approval_status = "approved"
        db.commit()
        return {"id": d.id, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/send")
def send_approved_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if d.approval_status != "approved":
            raise HTTPException(status_code=400, detail="Draft must be explicitly approved before sending.")

        p = db.query(OutreachProspect).filter(OutreachProspect.id == d.prospect_id).first()
        if not p or not p.contact_email:
            raise HTTPException(status_code=400, detail="Prospect has no public contact email address.")

        sent_info = send_email(
            user_id=user["id"],
            to_email=p.contact_email,
            subject=d.subject,
            body=d.body,
        )

        app_record = Application(
            user_id=user["id"],
            company_name=p.company_name,
            recipient_email=p.contact_email,
            subject=d.subject,
            body=d.body,
            thread_id=sent_info.get("threadId"),
            message_id=sent_info.get("id"),
            status="Sent",
        )
        db.add(app_record)
        d.approval_status = "sent"
        p.status = "sent"
        db.add(
            OutreachEvent(
                prospect_id=p.id,
                user_id=user["id"],
                event_type="email_sent",
                event_details=f"Sent via Gmail (threadId={sent_info.get('threadId')})",
            )
        )
        db.commit()
        return {"message": "Outreach email sent via Gmail.", "thread_id": sent_info.get("threadId")}
    finally:
        db.close()


@router.get("/campaigns/{campaign_id}/analytics")
def get_campaign_analytics(campaign_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        prospects = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.campaign_id == campaign_id, OutreachProspect.user_id == user["id"])
            .all()
        )
        prospect_ids = [p.id for p in prospects]
        drafts = (
            db.query(OutreachDraft).filter(OutreachDraft.prospect_id.in_(prospect_ids)).all()
            if prospect_ids
            else []
        )
        followups = (
            db.query(OutreachFollowup)
            .filter(OutreachFollowup.prospect_id.in_(prospect_ids), OutreachFollowup.status == "pending")
            .all()
            if prospect_ids
            else []
        )
        return {
            "prospects_discovered": len(prospects),
            "companies_researched": sum(1 for p in prospects if p.status in ("researched", "matched", "draft_generated", "sent")),
            "public_contacts_found": sum(1 for p in prospects if p.contact_email),
            "emails_generated": len(drafts),
            "emails_awaiting_approval": sum(1 for d in drafts if d.approval_status == "pending"),
            "emails_sent": sum(1 for d in drafts if d.approval_status == "sent"),
            "followups_pending": len(followups),
        }
    finally:
        db.close()


@router.post("/campaigns")
def create_campaign(payload: CampaignCreateRequest, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        campaign = OutreachCampaign(
            user_id=user["id"],
            campaign_name=payload.campaign_name.strip(),
            objective=payload.objective.strip(),
            target_location=(payload.target_location or "").strip() or None,
            target_industries=(payload.target_industries or "").strip() or None,
            preferred_technologies=(payload.preferred_technologies or "").strip() or None,
            max_prospects=payload.max_prospects,
            status="created",
        )
        db.add(campaign)
        db.commit()
        db.refresh(campaign)
        return {
            "id": campaign.id,
            "campaign_name": campaign.campaign_name,
            "objective": campaign.objective,
            "target_location": campaign.target_location,
            "target_industries": campaign.target_industries,
            "preferred_technologies": campaign.preferred_technologies,
            "max_prospects": campaign.max_prospects,
            "status": campaign.status,
            "created_at": campaign.created_at.isoformat(),
        }
    finally:
        db.close()


class DraftUpdateRequest(BaseModel):
    subject: Optional[str] = None
    body: Optional[str] = None


@router.post("/prospects/{prospect_id}/generate-email")
def generate_prospect_email(prospect_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        p = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.id == prospect_id, OutreachProspect.user_id == user["id"])
            .first()
        )
        if not p:
            raise HTTPException(status_code=404, detail="Prospect not found.")
        c = db.query(OutreachCampaign).filter(OutreachCampaign.id == p.campaign_id).first()
        draft = generate_outreach_draft(db, p, c, user.get("name") or "Applicant")
        return {
            "id": draft.id,
            "prospect_id": draft.prospect_id,
            "subject": draft.subject,
            "body": draft.body,
            "personalization_reason": draft.personalization_reason,
            "resume_evidence": draft.resume_evidence,
            "company_evidence": draft.company_evidence,
            "approval_status": draft.approval_status,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        db.close()


@router.patch("/drafts/{draft_id}")
def update_draft(draft_id: int, payload: DraftUpdateRequest, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if payload.subject is not None:
            d.subject = payload.subject.strip()[:300]
        if payload.body is not None:
            d.body = payload.body.strip()
        db.commit()
        db.refresh(d)
        return {"id": d.id, "subject": d.subject, "body": d.body, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/approve")
def approve_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        d.approval_status = "approved"
        db.commit()
        return {"id": d.id, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/send")
def send_approved_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if d.approval_status != "approved":
            raise HTTPException(status_code=400, detail="Draft must be explicitly approved before sending.")

        p = db.query(OutreachProspect).filter(OutreachProspect.id == d.prospect_id).first()
        if not p or not p.contact_email:
            raise HTTPException(status_code=400, detail="Prospect has no public contact email address.")

        sent_info = send_email(
            user_id=user["id"],
            to_email=p.contact_email,
            subject=d.subject,
            body=d.body,
        )

        app_record = Application(
            user_id=user["id"],
            company_name=p.company_name,
            recipient_email=p.contact_email,
            subject=d.subject,
            body=d.body,
            thread_id=sent_info.get("threadId"),
            message_id=sent_info.get("id"),
            status="Sent",
        )
        db.add(app_record)
        d.approval_status = "sent"
        p.status = "sent"
        db.add(
            OutreachEvent(
                prospect_id=p.id,
                user_id=user["id"],
                event_type="email_sent",
                event_details=f"Sent via Gmail (threadId={sent_info.get('threadId')})",
            )
        )
        db.commit()
        return {"message": "Outreach email sent via Gmail.", "thread_id": sent_info.get("threadId")}
    finally:
        db.close()


@router.get("/campaigns/{campaign_id}/analytics")
def get_campaign_analytics(campaign_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        prospects = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.campaign_id == campaign_id, OutreachProspect.user_id == user["id"])
            .all()
        )
        prospect_ids = [p.id for p in prospects]
        drafts = (
            db.query(OutreachDraft).filter(OutreachDraft.prospect_id.in_(prospect_ids)).all()
            if prospect_ids
            else []
        )
        followups = (
            db.query(OutreachFollowup)
            .filter(OutreachFollowup.prospect_id.in_(prospect_ids), OutreachFollowup.status == "pending")
            .all()
            if prospect_ids
            else []
        )
        return {
            "prospects_discovered": len(prospects),
            "companies_researched": sum(1 for p in prospects if p.status in ("researched", "matched", "draft_generated", "sent")),
            "public_contacts_found": sum(1 for p in prospects if p.contact_email),
            "emails_generated": len(drafts),
            "emails_awaiting_approval": sum(1 for d in drafts if d.approval_status == "pending"),
            "emails_sent": sum(1 for d in drafts if d.approval_status == "sent"),
            "followups_pending": len(followups),
        }
    finally:
        db.close()


@router.get("/campaigns")
def list_campaigns(request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        rows = (
            db.query(OutreachCampaign)
            .filter(OutreachCampaign.user_id == user["id"])
            .order_by(OutreachCampaign.created_at.desc())
            .all()
        )
        return [
            {
                "id": c.id,
                "campaign_name": c.campaign_name,
                "objective": c.objective,
                "target_location": c.target_location,
                "preferred_technologies": c.preferred_technologies,
                "max_prospects": c.max_prospects,
                "status": c.status,
                "created_at": c.created_at.isoformat(),
            }
            for c in rows
        ]
    finally:
        db.close()


class DraftUpdateRequest(BaseModel):
    subject: Optional[str] = None
    body: Optional[str] = None


@router.post("/prospects/{prospect_id}/generate-email")
def generate_prospect_email(prospect_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        p = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.id == prospect_id, OutreachProspect.user_id == user["id"])
            .first()
        )
        if not p:
            raise HTTPException(status_code=404, detail="Prospect not found.")
        c = db.query(OutreachCampaign).filter(OutreachCampaign.id == p.campaign_id).first()
        draft = generate_outreach_draft(db, p, c, user.get("name") or "Applicant")
        return {
            "id": draft.id,
            "prospect_id": draft.prospect_id,
            "subject": draft.subject,
            "body": draft.body,
            "personalization_reason": draft.personalization_reason,
            "resume_evidence": draft.resume_evidence,
            "company_evidence": draft.company_evidence,
            "approval_status": draft.approval_status,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        db.close()


@router.patch("/drafts/{draft_id}")
def update_draft(draft_id: int, payload: DraftUpdateRequest, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if payload.subject is not None:
            d.subject = payload.subject.strip()[:300]
        if payload.body is not None:
            d.body = payload.body.strip()
        db.commit()
        db.refresh(d)
        return {"id": d.id, "subject": d.subject, "body": d.body, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/approve")
def approve_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        d.approval_status = "approved"
        db.commit()
        return {"id": d.id, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/send")
def send_approved_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if d.approval_status != "approved":
            raise HTTPException(status_code=400, detail="Draft must be explicitly approved before sending.")

        p = db.query(OutreachProspect).filter(OutreachProspect.id == d.prospect_id).first()
        if not p or not p.contact_email:
            raise HTTPException(status_code=400, detail="Prospect has no public contact email address.")

        sent_info = send_email(
            user_id=user["id"],
            to_email=p.contact_email,
            subject=d.subject,
            body=d.body,
        )

        app_record = Application(
            user_id=user["id"],
            company_name=p.company_name,
            recipient_email=p.contact_email,
            subject=d.subject,
            body=d.body,
            thread_id=sent_info.get("threadId"),
            message_id=sent_info.get("id"),
            status="Sent",
        )
        db.add(app_record)
        d.approval_status = "sent"
        p.status = "sent"
        db.add(
            OutreachEvent(
                prospect_id=p.id,
                user_id=user["id"],
                event_type="email_sent",
                event_details=f"Sent via Gmail (threadId={sent_info.get('threadId')})",
            )
        )
        db.commit()
        return {"message": "Outreach email sent via Gmail.", "thread_id": sent_info.get("threadId")}
    finally:
        db.close()


@router.get("/campaigns/{campaign_id}/analytics")
def get_campaign_analytics(campaign_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        prospects = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.campaign_id == campaign_id, OutreachProspect.user_id == user["id"])
            .all()
        )
        prospect_ids = [p.id for p in prospects]
        drafts = (
            db.query(OutreachDraft).filter(OutreachDraft.prospect_id.in_(prospect_ids)).all()
            if prospect_ids
            else []
        )
        followups = (
            db.query(OutreachFollowup)
            .filter(OutreachFollowup.prospect_id.in_(prospect_ids), OutreachFollowup.status == "pending")
            .all()
            if prospect_ids
            else []
        )
        return {
            "prospects_discovered": len(prospects),
            "companies_researched": sum(1 for p in prospects if p.status in ("researched", "matched", "draft_generated", "sent")),
            "public_contacts_found": sum(1 for p in prospects if p.contact_email),
            "emails_generated": len(drafts),
            "emails_awaiting_approval": sum(1 for d in drafts if d.approval_status == "pending"),
            "emails_sent": sum(1 for d in drafts if d.approval_status == "sent"),
            "followups_pending": len(followups),
        }
    finally:
        db.close()


@router.get("/campaigns/{campaign_id}")
def get_campaign(campaign_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        c = (
            db.query(OutreachCampaign)
            .filter(OutreachCampaign.id == campaign_id, OutreachCampaign.user_id == user["id"])
            .first()
        )
        if not c:
            raise HTTPException(status_code=404, detail="Campaign not found.")
        return {
            "id": c.id,
            "campaign_name": c.campaign_name,
            "objective": c.objective,
            "target_location": c.target_location,
            "target_industries": c.target_industries,
            "preferred_technologies": c.preferred_technologies,
            "max_prospects": c.max_prospects,
            "status": c.status,
            "created_at": c.created_at.isoformat(),
        }
    finally:
        db.close()


class DraftUpdateRequest(BaseModel):
    subject: Optional[str] = None
    body: Optional[str] = None


@router.post("/prospects/{prospect_id}/generate-email")
def generate_prospect_email(prospect_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        p = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.id == prospect_id, OutreachProspect.user_id == user["id"])
            .first()
        )
        if not p:
            raise HTTPException(status_code=404, detail="Prospect not found.")
        c = db.query(OutreachCampaign).filter(OutreachCampaign.id == p.campaign_id).first()
        draft = generate_outreach_draft(db, p, c, user.get("name") or "Applicant")
        return {
            "id": draft.id,
            "prospect_id": draft.prospect_id,
            "subject": draft.subject,
            "body": draft.body,
            "personalization_reason": draft.personalization_reason,
            "resume_evidence": draft.resume_evidence,
            "company_evidence": draft.company_evidence,
            "approval_status": draft.approval_status,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        db.close()


@router.patch("/drafts/{draft_id}")
def update_draft(draft_id: int, payload: DraftUpdateRequest, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if payload.subject is not None:
            d.subject = payload.subject.strip()[:300]
        if payload.body is not None:
            d.body = payload.body.strip()
        db.commit()
        db.refresh(d)
        return {"id": d.id, "subject": d.subject, "body": d.body, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/approve")
def approve_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        d.approval_status = "approved"
        db.commit()
        return {"id": d.id, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/send")
def send_approved_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if d.approval_status != "approved":
            raise HTTPException(status_code=400, detail="Draft must be explicitly approved before sending.")

        p = db.query(OutreachProspect).filter(OutreachProspect.id == d.prospect_id).first()
        if not p or not p.contact_email:
            raise HTTPException(status_code=400, detail="Prospect has no public contact email address.")

        sent_info = send_email(
            user_id=user["id"],
            to_email=p.contact_email,
            subject=d.subject,
            body=d.body,
        )

        app_record = Application(
            user_id=user["id"],
            company_name=p.company_name,
            recipient_email=p.contact_email,
            subject=d.subject,
            body=d.body,
            thread_id=sent_info.get("threadId"),
            message_id=sent_info.get("id"),
            status="Sent",
        )
        db.add(app_record)
        d.approval_status = "sent"
        p.status = "sent"
        db.add(
            OutreachEvent(
                prospect_id=p.id,
                user_id=user["id"],
                event_type="email_sent",
                event_details=f"Sent via Gmail (threadId={sent_info.get('threadId')})",
            )
        )
        db.commit()
        return {"message": "Outreach email sent via Gmail.", "thread_id": sent_info.get("threadId")}
    finally:
        db.close()


@router.get("/campaigns/{campaign_id}/analytics")
def get_campaign_analytics(campaign_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        prospects = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.campaign_id == campaign_id, OutreachProspect.user_id == user["id"])
            .all()
        )
        prospect_ids = [p.id for p in prospects]
        drafts = (
            db.query(OutreachDraft).filter(OutreachDraft.prospect_id.in_(prospect_ids)).all()
            if prospect_ids
            else []
        )
        followups = (
            db.query(OutreachFollowup)
            .filter(OutreachFollowup.prospect_id.in_(prospect_ids), OutreachFollowup.status == "pending")
            .all()
            if prospect_ids
            else []
        )
        return {
            "prospects_discovered": len(prospects),
            "companies_researched": sum(1 for p in prospects if p.status in ("researched", "matched", "draft_generated", "sent")),
            "public_contacts_found": sum(1 for p in prospects if p.contact_email),
            "emails_generated": len(drafts),
            "emails_awaiting_approval": sum(1 for d in drafts if d.approval_status == "pending"),
            "emails_sent": sum(1 for d in drafts if d.approval_status == "sent"),
            "followups_pending": len(followups),
        }
    finally:
        db.close()


@router.post("/campaigns/{campaign_id}/discover")
def trigger_discovery(campaign_id: int, background_tasks: BackgroundTasks, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        c = (
            db.query(OutreachCampaign)
            .filter(OutreachCampaign.id == campaign_id, OutreachCampaign.user_id == user["id"])
            .first()
        )
        if not c:
            raise HTTPException(status_code=404, detail="Campaign not found.")
        c.status = "queued"
        db.commit()
    finally:
        db.close()


class DraftUpdateRequest(BaseModel):
    subject: Optional[str] = None
    body: Optional[str] = None


@router.post("/prospects/{prospect_id}/generate-email")
def generate_prospect_email(prospect_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        p = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.id == prospect_id, OutreachProspect.user_id == user["id"])
            .first()
        )
        if not p:
            raise HTTPException(status_code=404, detail="Prospect not found.")
        c = db.query(OutreachCampaign).filter(OutreachCampaign.id == p.campaign_id).first()
        draft = generate_outreach_draft(db, p, c, user.get("name") or "Applicant")
        return {
            "id": draft.id,
            "prospect_id": draft.prospect_id,
            "subject": draft.subject,
            "body": draft.body,
            "personalization_reason": draft.personalization_reason,
            "resume_evidence": draft.resume_evidence,
            "company_evidence": draft.company_evidence,
            "approval_status": draft.approval_status,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        db.close()


@router.patch("/drafts/{draft_id}")
def update_draft(draft_id: int, payload: DraftUpdateRequest, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if payload.subject is not None:
            d.subject = payload.subject.strip()[:300]
        if payload.body is not None:
            d.body = payload.body.strip()
        db.commit()
        db.refresh(d)
        return {"id": d.id, "subject": d.subject, "body": d.body, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/approve")
def approve_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        d.approval_status = "approved"
        db.commit()
        return {"id": d.id, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/send")
def send_approved_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if d.approval_status != "approved":
            raise HTTPException(status_code=400, detail="Draft must be explicitly approved before sending.")

        p = db.query(OutreachProspect).filter(OutreachProspect.id == d.prospect_id).first()
        if not p or not p.contact_email:
            raise HTTPException(status_code=400, detail="Prospect has no public contact email address.")

        sent_info = send_email(
            user_id=user["id"],
            to_email=p.contact_email,
            subject=d.subject,
            body=d.body,
        )

        app_record = Application(
            user_id=user["id"],
            company_name=p.company_name,
            recipient_email=p.contact_email,
            subject=d.subject,
            body=d.body,
            thread_id=sent_info.get("threadId"),
            message_id=sent_info.get("id"),
            status="Sent",
        )
        db.add(app_record)
        d.approval_status = "sent"
        p.status = "sent"
        db.add(
            OutreachEvent(
                prospect_id=p.id,
                user_id=user["id"],
                event_type="email_sent",
                event_details=f"Sent via Gmail (threadId={sent_info.get('threadId')})",
            )
        )
        db.commit()
        return {"message": "Outreach email sent via Gmail.", "thread_id": sent_info.get("threadId")}
    finally:
        db.close()


@router.get("/campaigns/{campaign_id}/analytics")
def get_campaign_analytics(campaign_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        prospects = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.campaign_id == campaign_id, OutreachProspect.user_id == user["id"])
            .all()
        )
        prospect_ids = [p.id for p in prospects]
        drafts = (
            db.query(OutreachDraft).filter(OutreachDraft.prospect_id.in_(prospect_ids)).all()
            if prospect_ids
            else []
        )
        followups = (
            db.query(OutreachFollowup)
            .filter(OutreachFollowup.prospect_id.in_(prospect_ids), OutreachFollowup.status == "pending")
            .all()
            if prospect_ids
            else []
        )
        return {
            "prospects_discovered": len(prospects),
            "companies_researched": sum(1 for p in prospects if p.status in ("researched", "matched", "draft_generated", "sent")),
            "public_contacts_found": sum(1 for p in prospects if p.contact_email),
            "emails_generated": len(drafts),
            "emails_awaiting_approval": sum(1 for d in drafts if d.approval_status == "pending"),
            "emails_sent": sum(1 for d in drafts if d.approval_status == "sent"),
            "followups_pending": len(followups),
        }
    finally:
        db.close()

    background_tasks.add_task(_run_discovery_task, campaign_id, user["id"])
    return {"message": "Company and contact discovery started.", "campaign_id": campaign_id, "status": "queued"}


@router.get("/campaigns/{campaign_id}/prospects")
def list_campaign_prospects(campaign_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        rows = (
            db.query(OutreachProspect)
            .filter(
                OutreachProspect.campaign_id == campaign_id,
                OutreachProspect.user_id == user["id"],
            )
            .order_by(OutreachProspect.created_at.desc())
            .all()
        )
        return [
            {
                "id": p.id,
                "company_name": p.company_name,
                "website": p.website,
                "company_description": p.company_description,
                "internship_status": p.internship_status,
                "contact_email": p.contact_email,
                "contact_role": p.contact_role,
                "contact_source_url": p.contact_source_url,
                "contact_confidence": p.contact_confidence,
                "careers_url": p.careers_url,
                "match_score": p.match_score,
                "status": p.status,
            }
            for p in rows
        ]
    finally:
        db.close()


class DraftUpdateRequest(BaseModel):
    subject: Optional[str] = None
    body: Optional[str] = None


@router.post("/prospects/{prospect_id}/generate-email")
def generate_prospect_email(prospect_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        p = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.id == prospect_id, OutreachProspect.user_id == user["id"])
            .first()
        )
        if not p:
            raise HTTPException(status_code=404, detail="Prospect not found.")
        c = db.query(OutreachCampaign).filter(OutreachCampaign.id == p.campaign_id).first()
        draft = generate_outreach_draft(db, p, c, user.get("name") or "Applicant")
        return {
            "id": draft.id,
            "prospect_id": draft.prospect_id,
            "subject": draft.subject,
            "body": draft.body,
            "personalization_reason": draft.personalization_reason,
            "resume_evidence": draft.resume_evidence,
            "company_evidence": draft.company_evidence,
            "approval_status": draft.approval_status,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        db.close()


@router.patch("/drafts/{draft_id}")
def update_draft(draft_id: int, payload: DraftUpdateRequest, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if payload.subject is not None:
            d.subject = payload.subject.strip()[:300]
        if payload.body is not None:
            d.body = payload.body.strip()
        db.commit()
        db.refresh(d)
        return {"id": d.id, "subject": d.subject, "body": d.body, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/approve")
def approve_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        d.approval_status = "approved"
        db.commit()
        return {"id": d.id, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/send")
def send_approved_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if d.approval_status != "approved":
            raise HTTPException(status_code=400, detail="Draft must be explicitly approved before sending.")

        p = db.query(OutreachProspect).filter(OutreachProspect.id == d.prospect_id).first()
        if not p or not p.contact_email:
            raise HTTPException(status_code=400, detail="Prospect has no public contact email address.")

        sent_info = send_email(
            user_id=user["id"],
            to_email=p.contact_email,
            subject=d.subject,
            body=d.body,
        )

        app_record = Application(
            user_id=user["id"],
            company_name=p.company_name,
            recipient_email=p.contact_email,
            subject=d.subject,
            body=d.body,
            thread_id=sent_info.get("threadId"),
            message_id=sent_info.get("id"),
            status="Sent",
        )
        db.add(app_record)
        d.approval_status = "sent"
        p.status = "sent"
        db.add(
            OutreachEvent(
                prospect_id=p.id,
                user_id=user["id"],
                event_type="email_sent",
                event_details=f"Sent via Gmail (threadId={sent_info.get('threadId')})",
            )
        )
        db.commit()
        return {"message": "Outreach email sent via Gmail.", "thread_id": sent_info.get("threadId")}
    finally:
        db.close()


@router.get("/campaigns/{campaign_id}/analytics")
def get_campaign_analytics(campaign_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        prospects = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.campaign_id == campaign_id, OutreachProspect.user_id == user["id"])
            .all()
        )
        prospect_ids = [p.id for p in prospects]
        drafts = (
            db.query(OutreachDraft).filter(OutreachDraft.prospect_id.in_(prospect_ids)).all()
            if prospect_ids
            else []
        )
        followups = (
            db.query(OutreachFollowup)
            .filter(OutreachFollowup.prospect_id.in_(prospect_ids), OutreachFollowup.status == "pending")
            .all()
            if prospect_ids
            else []
        )
        return {
            "prospects_discovered": len(prospects),
            "companies_researched": sum(1 for p in prospects if p.status in ("researched", "matched", "draft_generated", "sent")),
            "public_contacts_found": sum(1 for p in prospects if p.contact_email),
            "emails_generated": len(drafts),
            "emails_awaiting_approval": sum(1 for d in drafts if d.approval_status == "pending"),
            "emails_sent": sum(1 for d in drafts if d.approval_status == "sent"),
            "followups_pending": len(followups),
        }
    finally:
        db.close()


@router.get("/prospects/{prospect_id}")
def get_prospect(prospect_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        p = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.id == prospect_id, OutreachProspect.user_id == user["id"])
            .first()
        )
        if not p:
            raise HTTPException(status_code=404, detail="Prospect not found.")
        return {
            "id": p.id,
            "campaign_id": p.campaign_id,
            "company_name": p.company_name,
            "website": p.website,
            "company_description": p.company_description,
            "industry": p.industry,
            "technologies": p.technologies,
            "internship_status": p.internship_status,
            "contact_name": p.contact_name,
            "contact_role": p.contact_role,
            "contact_email": p.contact_email,
            "contact_source_url": p.contact_source_url,
            "contact_confidence": p.contact_confidence,
            "careers_url": p.careers_url,
            "match_score": p.match_score,
            "match_reason": p.match_reason,
            "status": p.status,
            "created_at": p.created_at.isoformat(),
        }
    finally:
        db.close()


class DraftUpdateRequest(BaseModel):
    subject: Optional[str] = None
    body: Optional[str] = None


@router.post("/prospects/{prospect_id}/generate-email")
def generate_prospect_email(prospect_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        p = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.id == prospect_id, OutreachProspect.user_id == user["id"])
            .first()
        )
        if not p:
            raise HTTPException(status_code=404, detail="Prospect not found.")
        c = db.query(OutreachCampaign).filter(OutreachCampaign.id == p.campaign_id).first()
        draft = generate_outreach_draft(db, p, c, user.get("name") or "Applicant")
        return {
            "id": draft.id,
            "prospect_id": draft.prospect_id,
            "subject": draft.subject,
            "body": draft.body,
            "personalization_reason": draft.personalization_reason,
            "resume_evidence": draft.resume_evidence,
            "company_evidence": draft.company_evidence,
            "approval_status": draft.approval_status,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        db.close()


@router.patch("/drafts/{draft_id}")
def update_draft(draft_id: int, payload: DraftUpdateRequest, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if payload.subject is not None:
            d.subject = payload.subject.strip()[:300]
        if payload.body is not None:
            d.body = payload.body.strip()
        db.commit()
        db.refresh(d)
        return {"id": d.id, "subject": d.subject, "body": d.body, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/approve")
def approve_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        d.approval_status = "approved"
        db.commit()
        return {"id": d.id, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/send")
def send_approved_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if d.approval_status != "approved":
            raise HTTPException(status_code=400, detail="Draft must be explicitly approved before sending.")

        p = db.query(OutreachProspect).filter(OutreachProspect.id == d.prospect_id).first()
        if not p or not p.contact_email:
            raise HTTPException(status_code=400, detail="Prospect has no public contact email address.")

        sent_info = send_email(
            user_id=user["id"],
            to_email=p.contact_email,
            subject=d.subject,
            body=d.body,
        )

        app_record = Application(
            user_id=user["id"],
            company_name=p.company_name,
            recipient_email=p.contact_email,
            subject=d.subject,
            body=d.body,
            thread_id=sent_info.get("threadId"),
            message_id=sent_info.get("id"),
            status="Sent",
        )
        db.add(app_record)
        d.approval_status = "sent"
        p.status = "sent"
        db.add(
            OutreachEvent(
                prospect_id=p.id,
                user_id=user["id"],
                event_type="email_sent",
                event_details=f"Sent via Gmail (threadId={sent_info.get('threadId')})",
            )
        )
        db.commit()
        return {"message": "Outreach email sent via Gmail.", "thread_id": sent_info.get("threadId")}
    finally:
        db.close()


@router.get("/campaigns/{campaign_id}/analytics")
def get_campaign_analytics(campaign_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        prospects = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.campaign_id == campaign_id, OutreachProspect.user_id == user["id"])
            .all()
        )
        prospect_ids = [p.id for p in prospects]
        drafts = (
            db.query(OutreachDraft).filter(OutreachDraft.prospect_id.in_(prospect_ids)).all()
            if prospect_ids
            else []
        )
        followups = (
            db.query(OutreachFollowup)
            .filter(OutreachFollowup.prospect_id.in_(prospect_ids), OutreachFollowup.status == "pending")
            .all()
            if prospect_ids
            else []
        )
        return {
            "prospects_discovered": len(prospects),
            "companies_researched": sum(1 for p in prospects if p.status in ("researched", "matched", "draft_generated", "sent")),
            "public_contacts_found": sum(1 for p in prospects if p.contact_email),
            "emails_generated": len(drafts),
            "emails_awaiting_approval": sum(1 for d in drafts if d.approval_status == "pending"),
            "emails_sent": sum(1 for d in drafts if d.approval_status == "sent"),
            "followups_pending": len(followups),
        }
    finally:
        db.close()


@router.post("/prospects/{prospect_id}/research")
def research_and_match_prospect(prospect_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        p = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.id == prospect_id, OutreachProspect.user_id == user["id"])
            .first()
        )
        if not p:
            raise HTTPException(status_code=404, detail="Prospect not found.")
        p = research_prospect(db, p)
        p = match_prospect_to_resume(db, p)
        return {
            "id": p.id,
            "company_name": p.company_name,
            "company_description": p.company_description,
            "industry": p.industry,
            "technologies": p.technologies,
            "match_score": p.match_score,
            "match_reason": p.match_reason,
            "status": p.status,
        }
    finally:
        db.close()


class DraftUpdateRequest(BaseModel):
    subject: Optional[str] = None
    body: Optional[str] = None


@router.post("/prospects/{prospect_id}/generate-email")
def generate_prospect_email(prospect_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        p = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.id == prospect_id, OutreachProspect.user_id == user["id"])
            .first()
        )
        if not p:
            raise HTTPException(status_code=404, detail="Prospect not found.")
        c = db.query(OutreachCampaign).filter(OutreachCampaign.id == p.campaign_id).first()
        draft = generate_outreach_draft(db, p, c, user.get("name") or "Applicant")
        return {
            "id": draft.id,
            "prospect_id": draft.prospect_id,
            "subject": draft.subject,
            "body": draft.body,
            "personalization_reason": draft.personalization_reason,
            "resume_evidence": draft.resume_evidence,
            "company_evidence": draft.company_evidence,
            "approval_status": draft.approval_status,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        db.close()


@router.patch("/drafts/{draft_id}")
def update_draft(draft_id: int, payload: DraftUpdateRequest, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if payload.subject is not None:
            d.subject = payload.subject.strip()[:300]
        if payload.body is not None:
            d.body = payload.body.strip()
        db.commit()
        db.refresh(d)
        return {"id": d.id, "subject": d.subject, "body": d.body, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/approve")
def approve_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        d.approval_status = "approved"
        db.commit()
        return {"id": d.id, "approval_status": d.approval_status}
    finally:
        db.close()


@router.post("/drafts/{draft_id}/send")
def send_approved_draft(draft_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        d = db.query(OutreachDraft).filter(OutreachDraft.id == draft_id, OutreachDraft.user_id == user["id"]).first()
        if not d:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if d.approval_status != "approved":
            raise HTTPException(status_code=400, detail="Draft must be explicitly approved before sending.")

        p = db.query(OutreachProspect).filter(OutreachProspect.id == d.prospect_id).first()
        if not p or not p.contact_email:
            raise HTTPException(status_code=400, detail="Prospect has no public contact email address.")

        sent_info = send_email(
            user_id=user["id"],
            to_email=p.contact_email,
            subject=d.subject,
            body=d.body,
        )

        app_record = Application(
            user_id=user["id"],
            company_name=p.company_name,
            recipient_email=p.contact_email,
            subject=d.subject,
            body=d.body,
            thread_id=sent_info.get("threadId"),
            message_id=sent_info.get("id"),
            status="Sent",
        )
        db.add(app_record)
        d.approval_status = "sent"
        p.status = "sent"
        db.add(
            OutreachEvent(
                prospect_id=p.id,
                user_id=user["id"],
                event_type="email_sent",
                event_details=f"Sent via Gmail (threadId={sent_info.get('threadId')})",
            )
        )
        db.commit()
        return {"message": "Outreach email sent via Gmail.", "thread_id": sent_info.get("threadId")}
    finally:
        db.close()


@router.get("/campaigns/{campaign_id}/analytics")
def get_campaign_analytics(campaign_id: int, request: Request):
    user = _get_user(request)
    db = SessionLocal()
    try:
        prospects = (
            db.query(OutreachProspect)
            .filter(OutreachProspect.campaign_id == campaign_id, OutreachProspect.user_id == user["id"])
            .all()
        )
        prospect_ids = [p.id for p in prospects]
        drafts = (
            db.query(OutreachDraft).filter(OutreachDraft.prospect_id.in_(prospect_ids)).all()
            if prospect_ids
            else []
        )
        followups = (
            db.query(OutreachFollowup)
            .filter(OutreachFollowup.prospect_id.in_(prospect_ids), OutreachFollowup.status == "pending")
            .all()
            if prospect_ids
            else []
        )
        return {
            "prospects_discovered": len(prospects),
            "companies_researched": sum(1 for p in prospects if p.status in ("researched", "matched", "draft_generated", "sent")),
            "public_contacts_found": sum(1 for p in prospects if p.contact_email),
            "emails_generated": len(drafts),
            "emails_awaiting_approval": sum(1 for d in drafts if d.approval_status == "pending"),
            "emails_sent": sum(1 for d in drafts if d.approval_status == "sent"),
            "followups_pending": len(followups),
        }
    finally:
        db.close()
