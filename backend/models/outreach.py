from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Index
from database import Base


class OutreachCampaign(Base):
    __tablename__ = "outreach_campaigns"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    campaign_name = Column(String(200), nullable=False)
    objective = Column(Text, nullable=False)
    target_location = Column(String(150), nullable=True)
    target_industries = Column(Text, nullable=True)
    preferred_technologies = Column(Text, nullable=True)
    max_prospects = Column(Integer, default=20, nullable=False)
    status = Column(String(50), default="created", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class OutreachProspect(Base):
    __tablename__ = "outreach_prospects"
    __table_args__ = (
        Index("ix_outreach_prospects_campaign_domain", "campaign_id", "website"),
    )

    id = Column(Integer, primary_key=True, index=True)
    campaign_id = Column(Integer, ForeignKey("outreach_campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    company_name = Column(String(200), nullable=False)
    website = Column(String(500), nullable=False)
    company_description = Column(Text, nullable=True)
    industry = Column(String(150), nullable=True)
    technologies = Column(Text, nullable=True)
    internship_status = Column(String(80), default="speculative_outreach", nullable=False)
    contact_name = Column(String(150), nullable=True)
    contact_role = Column(String(150), nullable=True)
    contact_email = Column(String(255), nullable=True)
    contact_source_url = Column(String(500), nullable=True)
    contact_confidence = Column(String(80), nullable=True)
    careers_url = Column(String(500), nullable=True)
    research_sources = Column(Text, nullable=True)
    match_score = Column(Integer, nullable=True)
    match_reason = Column(Text, nullable=True)
    status = Column(String(50), default="discovered", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class OutreachDraft(Base):
    __tablename__ = "outreach_drafts"

    id = Column(Integer, primary_key=True, index=True)
    prospect_id = Column(Integer, ForeignKey("outreach_prospects.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    subject = Column(String(300), nullable=False)
    body = Column(Text, nullable=False)
    personalization_reason = Column(Text, nullable=True)
    resume_evidence = Column(Text, nullable=True)
    company_evidence = Column(Text, nullable=True)
    approval_status = Column(String(50), default="pending", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class OutreachEvent(Base):
    __tablename__ = "outreach_events"

    id = Column(Integer, primary_key=True, index=True)
    prospect_id = Column(Integer, ForeignKey("outreach_prospects.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type = Column(String(80), nullable=False)
    event_details = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class OutreachFollowup(Base):
    __tablename__ = "outreach_followups"

    id = Column(Integer, primary_key=True, index=True)
    prospect_id = Column(Integer, ForeignKey("outreach_prospects.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    scheduled_at = Column(DateTime, nullable=False)
    status = Column(String(50), default="pending", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
