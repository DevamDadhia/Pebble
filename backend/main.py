import json
import os
import traceback
from pathlib import Path
import tempfile
from dotenv import load_dotenv

from typing import List, Optional
from fastapi import (
    FastAPI,
    UploadFile,
    File,
    Form,
    HTTPException,
    Request
)
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware
from authlib.integrations.starlette_client import OAuth

from pydantic import BaseModel, Field
from apscheduler.schedulers.background import BackgroundScheduler

from database import (
    SessionLocal,
    User,
    Application,
    ProcessedReply,
    Notification
)

from gmail import (
    send_email,
    get_thread_replies,
    save_gmail_credentials,
    get_gmail_connection_info,
    disconnect_gmail,
    convert_markdown_to_html
)

from rag import (
    extract_resume_text,
    split_resume_into_chunks,
    store_resume_chunks,
    supabase
)

from email_generator import generate_application_email
from jd_intelligence import (
    analyze_job_description,
    generate_form_assistance
)
from routers import outreach as outreach_router
from reply_classifier import classify_recruiter_reply
from notifications import notify_new_reply


# =========================================================
# ENVIRONMENT
# =========================================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR.parent / ".env")



# =========================================================
# APP
# =========================================================

app = FastAPI(
    title="Pebble AI",
    version="0.3.0"
)
app.include_router(outreach_router.router)


# =========================================================
# SESSION CONFIGURATION
# =========================================================

session_secret = os.getenv("SESSION_SECRET_KEY")
google_client_id = os.getenv("GOOGLE_LOGIN_CLIENT_ID")
google_client_secret = os.getenv("GOOGLE_LOGIN_CLIENT_SECRET")

if not all([
    session_secret,
    google_client_id,
    google_client_secret
]):
    raise RuntimeError(
        "Google login credentials or session secret missing."
    )

app.add_middleware(
    SessionMiddleware,
    secret_key=session_secret,
    session_cookie="pebble_session",
    same_site="none",
    https_only=True,
    max_age=60 * 60 * 24 * 7
)


# =========================================================
# CORS CONFIGURATION
# =========================================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://pebble-git-main-halcyon7.vercel.app",
        "https://pebble-jc75jbgt8-halcyon7.vercel.app"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)


# =========================================================
# GOOGLE OAUTH CONFIGURATION
# =========================================================

oauth = OAuth()

oauth.register(
    name="google",
    client_id=google_client_id,
    client_secret=google_client_secret,
    server_metadata_url=(
        "https://accounts.google.com/.well-known/openid-configuration"
    ),
    client_kwargs={
        "scope": "openid email profile"
    }
)

oauth.register(
    name="gmail",
    client_id=google_client_id,
    client_secret=google_client_secret,
    server_metadata_url=(
        "https://accounts.google.com/.well-known/openid-configuration"
    ),
    client_kwargs={
        "scope": "https://www.googleapis.com/auth/gmail.modify"
    }
)


# =========================================================
# AUTHENTICATION HELPER
# =========================================================

def get_current_user(request: Request):

    user_id = request.session.get("user_id")

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Please log in first."
        )

    db = SessionLocal()

    try:
        user = db.query(User).filter(
            User.id == user_id
        ).first()

        if not user:
            raise HTTPException(
                status_code=401,
                detail="User account not found."
            )

        return {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "picture": user.picture
        }

    finally:
        db.close()


# =========================================================
# REQUEST MODELS
# =========================================================

class EmailRequest(BaseModel):
    job_description: str = Field(min_length=1)
    tone: str = "medium"


class SendEmailRequest(BaseModel):
    to: str = Field(min_length=3)
    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)

    approved: bool = False

    company: str = "Unknown"
    job_title: str = "Unknown"
    job_description: str = ""


# =========================================================
# GOOGLE LOGIN
# =========================================================

@app.get("/auth/google/login")
async def auth_google_login(request: Request):

    redirect_uri = request.url_for(
        "auth_google_callback"
    )

    return await oauth.google.authorize_redirect(
        request,
        redirect_uri
    )


@app.get(
    "/auth/google/callback",
    name="auth_google_callback"
)
async def auth_google_callback(request: Request):

    try:
        token = await oauth.google.authorize_access_token(
            request
        )

        user_info = token.get("userinfo")

        if not user_info:
            user_info = await oauth.google.userinfo(
                token=token
            )

    except Exception as e:
        print("GOOGLE OAUTH ERROR:", repr(e))
        traceback.print_exc()

        raise HTTPException(
            status_code=401,
            detail="Google authentication failed."
        )

    google_sub = user_info.get("sub")
    email = user_info.get("email")
    email_verified = user_info.get("email_verified")

    if not google_sub or not email or not email_verified:
        raise HTTPException(
            status_code=400,
            detail="Verified Google email required."
        )

    db = SessionLocal()

    try:
        user = db.query(User).filter(
            User.google_sub == google_sub
        ).first()

        if not user:

            existing_email = db.query(User).filter(
                User.email == email
            ).first()

            if existing_email:
                raise HTTPException(
                    status_code=409,
                    detail="An account with this email already exists."
                )

            user = User(
                google_sub=google_sub,
                email=email,
                name=user_info.get("name"),
                picture=user_info.get("picture")
            )

            db.add(user)
            db.commit()
            db.refresh(user)

        request.session.clear()
        request.session["user_id"] = user.id

        return {
            "message": "Google login successful!",
            "user": {
                "id": user.id,
                "email": user.email,
                "name": user.name,
                "picture": user.picture
            }
        }

    finally:
        db.close()


# =========================================================
# CURRENT USER
# =========================================================

@app.get("/auth/me")
def auth_me(request: Request):

    return get_current_user(request)


# =========================================================
# LOGOUT
# =========================================================

@app.post("/auth/logout")
def logout(request: Request):

    request.session.clear()

    return {
        "message": "Logged out successfully."
    }


# =========================================================
# CONNECT GMAIL
# =========================================================

@app.get("/auth/gmail/connect")
async def connect_gmail(request: Request):

    get_current_user(request)

    redirect_uri = request.url_for(
        "gmail_oauth_callback"
    )

    return await oauth.gmail.authorize_redirect(
        request,
        redirect_uri,
        access_type="offline",
        prompt="consent"
    )


# =========================================================
# GMAIL OAUTH CALLBACK
# =========================================================

@app.get(
    "/auth/gmail/callback",
    name="gmail_oauth_callback"
)
async def gmail_oauth_callback(request: Request):

    current_user = get_current_user(request)

    try:
        token = await oauth.gmail.authorize_access_token(
            request
        )

        if not token.get("refresh_token"):
            raise HTTPException(
                status_code=400,
                detail=(
                    "Google did not return a refresh token. "
                    "Revoke Pebble AI access in your Google Account "
                    "and reconnect Gmail."
                )
            )

        from googleapiclient.discovery import build
        from google.oauth2.credentials import Credentials

        credentials = Credentials(
            token=token.get("access_token"),
            refresh_token=token.get("refresh_token"),
            token_uri="https://oauth2.googleapis.com/token",
            client_id=google_client_id,
            client_secret=google_client_secret,
            scopes=[
                "https://www.googleapis.com/auth/gmail.modify"
            ]
        )

        service = build(
            "gmail",
            "v1",
            credentials=credentials,
            cache_discovery=False
        )

        profile = service.users().getProfile(
            userId="me"
        ).execute()

        gmail_email = profile.get("emailAddress")

        if not gmail_email:
            raise HTTPException(
                status_code=400,
                detail="Could not identify connected Gmail account."
            )

        save_gmail_credentials(
            user_id=current_user["id"],
            token=token,
            gmail_email=gmail_email
        )

        return {
            "message": "Gmail connected successfully!",
            "gmail_email": gmail_email
        }

    except HTTPException:
        raise

    except Exception as e:
        print("GMAIL OAUTH ERROR:", repr(e))
        traceback.print_exc()

        raise HTTPException(
            status_code=400,
            detail="Gmail connection failed. Check backend logs."
        )


# =========================================================
# GMAIL CONNECTION STATUS
# =========================================================

@app.get("/auth/gmail/status")
def gmail_status(request: Request):

    current_user = get_current_user(request)

    connection = get_gmail_connection_info(
        current_user["id"]
    )

    if not connection:
        return {
            "connected": False,
            "gmail_email": None
        }

    return {
        "connected": True,
        "gmail_email": connection["gmail_email"],
        "connected_at": connection["connected_at"]
    }


# =========================================================
# DISCONNECT GMAIL
# =========================================================

@app.post("/auth/gmail/disconnect")
def gmail_disconnect(request: Request):

    current_user = get_current_user(request)

    disconnect_gmail(
        current_user["id"]
    )

    return {
        "message": "Gmail disconnected successfully."
    }


# =========================================================
# APPLICATION STATUS MAPPING
# =========================================================

def get_application_status(classification):

    status_mapping = {
        "Shortlisted": "Shortlisted",
        "Interview": "Interview",
        "Assessment": "Assessment",
        "Rejected": "Rejected",
        "Information Requested": "Action Required",
        "Uncertain": "Replied"
    }

    return status_mapping.get(
        classification,
        "Replied"
    )


# =========================================================
# GMAIL REPLY MONITORING
# =========================================================

def monitor_applications():

    db = SessionLocal()

    try:
        applications = db.query(Application).filter(
            Application.user_id.isnot(None)
        ).all()

        for application in applications:

            if not application.gmail_thread_id:
                continue

            try:
                replies = get_thread_replies(
                    application.user_id,
                    application.gmail_thread_id
                )

                for reply in replies:

                    existing_reply = db.query(
                        ProcessedReply
                    ).filter(
                        ProcessedReply.gmail_message_id
                        == reply["message_id"]
                    ).first()

                    if existing_reply:
                        continue

                    try:
                        analysis = classify_recruiter_reply(
                            reply["body"]
                        )

                        classification = analysis.get(
                            "classification",
                            "Uncertain"
                        )

                    except Exception as e:
                        print("Classification error:", e)

                        analysis = {}
                        classification = "Uncertain"

                    new_reply = ProcessedReply(
                        user_id=application.user_id,
                        gmail_message_id=reply["message_id"],
                        gmail_thread_id=reply["thread_id"],
                        application_id=application.id,
                        sender=reply["sender"],
                        subject=reply["subject"],
                        body=reply["body"],
                        classification=classification,
                        analysis=json.dumps(analysis)
                    )

                    db.add(new_reply)

                    application.status = get_application_status(
                        classification
                    )

                    db.commit()

                    try:
                        notify_new_reply(
                            user_id=application.user_id,
                            application_id=application.id,
                            company=application.company,
                            sender=reply["sender"],
                            classification=classification,
                            analysis=analysis
                        )

                    except Exception as e:
                        print("Notification error:", e)

            except Exception as e:
                db.rollback()

                print(
                    f"Monitoring failed for application "
                    f"{application.id}: {e}"
                )

    except Exception as e:
        db.rollback()
        print("Monitoring error:", e)

    finally:
        db.close()


# =========================================================
# HOME / HEALTH CHECK
# =========================================================

@app.get("/")
def home():

    return {
        "message": "Pebble AI backend is running!"
    }


# =========================================================
# RESUME UPLOAD
# =========================================================

@app.post("/upload-resume")
async def upload_resume(
    request: Request,
    file: UploadFile = File(...)
):
    current_user = get_current_user(request)

    extension = Path(
        file.filename or ""
    ).suffix.lower()

    if extension not in [".pdf", ".docx"]:
        raise HTTPException(
            status_code=400,
            detail="Only PDF and DOCX files are supported."
        )

    content = await file.read()

    if not content:
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is empty."
        )

    user_id = int(current_user["id"])

    # Create a user-specific private Storage path.
    storage_path = (
        f"user_{user_id}/resume{extension}"
    )

    content_type = (
        "application/pdf"
        if extension == ".pdf"
        else "application/vnd.openxmlformats-officedocument."
             "wordprocessingml.document"
    )

    temp_path = None

    try:
        # Temporarily save the file for PDF/DOCX extraction.
        with tempfile.NamedTemporaryFile(
            suffix=extension,
            delete=False
        ) as temp_file:

            temp_file.write(content)
            temp_path = Path(temp_file.name)

        # Extract resume text.
        resume_text = extract_resume_text(
            str(temp_path)
        )

        if not resume_text.strip():
            raise HTTPException(
                status_code=400,
                detail="Could not extract resume text."
            )

        # Split resume into chunks.
        chunks = split_resume_into_chunks(
            resume_text
        )

        if not chunks:
            raise HTTPException(
                status_code=400,
                detail="No usable resume chunks found."
            )

        # Upload the original resume to private Supabase Storage.
        supabase.storage.from_("resumes").upload(
            path=storage_path,
            file=content,
            file_options={
                "content-type": content_type,
                "upsert": "true"
            }
        )

        # Store user-specific embeddings in Supabase pgvector.
        store_resume_chunks(
            chunks,
            user_id=user_id
        )

        return {
            "message": "Resume uploaded successfully.",
            "total_chunks": len(chunks),
            "storage": "Supabase Storage",
            "vector_database": "Supabase pgvector"
        }

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Resume processing failed: {str(e)}"
        )

    finally:
        # Remove the temporary local file.
        if temp_path and temp_path.exists():
            temp_path.unlink()

# =========================================================
# EMAIL PREVIEW
# =========================================================

@app.post("/preview-email")
def preview_email(
    request: EmailRequest,
    http_request: Request
):

    current_user = get_current_user(http_request)

    if request.tone not in ["short", "medium", "long"]:
        raise HTTPException(
            status_code=400,
            detail="Invalid email tone."
        )

    try:
        email = generate_application_email(
            job_description=request.job_description,
            tone=request.tone,
            user_id=current_user["id"]
        )

        formatted_html = convert_markdown_to_html(email)

        return {
            "generated_email": email,
            "formatted_html": formatted_html
        }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Email generation failed: {str(e)}"
        )


# =========================================================
# SEND APPLICATION EMAIL
# =========================================================

@app.post("/send-email")
def send_application_email(
    request: SendEmailRequest,
    http_request: Request
):

    current_user = get_current_user(http_request)

    if not request.approved:
        raise HTTPException(
            status_code=403,
            detail="Email sending requires user approval."
        )

    if not get_gmail_connection_info(current_user["id"]):
        raise HTTPException(
            status_code=400,
            detail="Connect your Gmail account before sending."
        )

    db = SessionLocal()

    try:
        result = send_email(
            user_id=current_user["id"],
            to=request.to,
            subject=request.subject,
            body=request.body
        )

        application = Application(
            user_id=current_user["id"],
            company=request.company,
            job_title=request.job_title,
            recruiter_email=request.to,
            subject=request.subject,
            job_description=request.job_description,
            generated_email=request.body,
            gmail_message_id=result["message_id"],
            gmail_thread_id=result["thread_id"],
            status="Applied"
        )

        db.add(application)
        db.commit()
        db.refresh(application)

        return {
            "message": "Email sent and application saved!",
            "application_id": application.id,
            "gmail_message_id": result["message_id"],
            "gmail_thread_id": result["thread_id"]
        }

    except Exception as e:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail=f"Email sending failed: {str(e)}"
        )

    finally:
        db.close()


# =========================================================
# APPLICATION TRACKER
# =========================================================

@app.get("/applications")
def get_applications(request: Request):

    current_user = get_current_user(request)

    db = SessionLocal()

    try:
        applications = db.query(Application).filter(
            Application.user_id == current_user["id"]
        ).order_by(
            Application.applied_at.desc()
        ).all()

        return [
            {
                "id": application.id,
                "company": application.company,
                "job_title": application.job_title,
                "recruiter_email": application.recruiter_email,
                "status": application.status,
                "applied_at": application.applied_at
            }
            for application in applications
        ]

    finally:
        db.close()


# =========================================================
# INDIVIDUAL APPLICATION REPLIES
# =========================================================

@app.get("/applications/{application_id}/replies")
def get_application_replies(
    application_id: int,
    request: Request
):

    current_user = get_current_user(request)

    db = SessionLocal()

    try:
        application = db.query(Application).filter(
            Application.id == application_id,
            Application.user_id == current_user["id"]
        ).first()

        if not application:
            raise HTTPException(
                status_code=404,
                detail="Application not found."
            )

        replies = db.query(ProcessedReply).filter(
            ProcessedReply.application_id == application_id,
            ProcessedReply.user_id == current_user["id"]
        ).order_by(
            ProcessedReply.received_at.desc()
        ).all()

        return {
            "application_id": application.id,
            "company": application.company,
            "replies": [
                {
                    "id": reply.id,
                    "sender": reply.sender,
                    "subject": reply.subject,
                    "body": reply.body,
                    "classification": reply.classification,
                    "received_at": reply.received_at,
                    "analysis": json.loads(reply.analysis)
                    if reply.analysis else {}
                }
                for reply in replies
            ]
        }

    finally:
        db.close()


# =========================================================
# ALL REPLIES
# =========================================================

@app.get("/replies")
def get_all_replies(request: Request):

    current_user = get_current_user(request)

    db = SessionLocal()

    try:
        replies = db.query(ProcessedReply).filter(
            ProcessedReply.user_id == current_user["id"]
        ).order_by(
            ProcessedReply.received_at.desc()
        ).all()

        return [
            {
                "id": reply.id,
                "application_id": reply.application_id,
                "sender": reply.sender,
                "subject": reply.subject,
                "body": reply.body,
                "classification": reply.classification,
                "received_at": reply.received_at,
                "analysis": json.loads(reply.analysis)
                if reply.analysis else {}
            }
            for reply in replies
        ]

    finally:
        db.close()


# =========================================================
# GET NOTIFICATIONS
# =========================================================

@app.get("/notifications")
def get_notifications(
    request: Request,
    unread_only: bool = False
):

    current_user = get_current_user(request)

    db = SessionLocal()

    try:
        query = db.query(Notification).filter(
            Notification.user_id == current_user["id"]
        )

        if unread_only:
            query = query.filter(
                Notification.is_read == False
            )

        notifications = query.order_by(
            Notification.created_at.desc()
        ).all()

        return {
            "total": len(notifications),
            "notifications": [
                {
                    "id": notification.id,
                    "application_id": notification.application_id,
                    "title": notification.title,
                    "message": notification.message,
                    "notification_type": notification.notification_type,
                    "is_read": notification.is_read,
                    "created_at": notification.created_at
                }
                for notification in notifications
            ]
        }

    finally:
        db.close()


# =========================================================
# UNREAD NOTIFICATION COUNT
# =========================================================

@app.get("/notifications/unread-count")
def get_unread_notification_count(request: Request):

    current_user = get_current_user(request)

    db = SessionLocal()

    try:
        unread_count = db.query(Notification).filter(
            Notification.user_id == current_user["id"],
            Notification.is_read == False
        ).count()

        return {
            "unread_count": unread_count
        }

    finally:
        db.close()


# =========================================================
# MARK ONE NOTIFICATION AS READ
# =========================================================

@app.patch("/notifications/{notification_id}/read")
def mark_notification_as_read(
    notification_id: int,
    request: Request
):

    current_user = get_current_user(request)

    db = SessionLocal()

    try:
        notification = db.query(Notification).filter(
            Notification.id == notification_id,
            Notification.user_id == current_user["id"]
        ).first()

        if not notification:
            raise HTTPException(
                status_code=404,
                detail="Notification not found."
            )

        notification.is_read = True

        db.commit()
        db.refresh(notification)

        return {
            "message": "Notification marked as read.",
            "notification_id": notification.id,
            "is_read": notification.is_read
        }

    except HTTPException:
        raise

    except Exception:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail="Could not update notification."
        )

    finally:
        db.close()


# =========================================================
# MARK ALL NOTIFICATIONS AS READ
# =========================================================

@app.post("/notifications/read-all")
def mark_all_notifications_as_read(request: Request):

    current_user = get_current_user(request)

    db = SessionLocal()

    try:
        updated_count = db.query(Notification).filter(
            Notification.user_id == current_user["id"],
            Notification.is_read == False
        ).update(
            {
                Notification.is_read: True
            },
            synchronize_session=False
        )

        db.commit()

        return {
            "message": "All notifications marked as read.",
            "updated_count": updated_count
        }

    except Exception:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail="Could not update notifications."
        )

    finally:
        db.close()


# =========================================================
# JD INTELLIGENCE & APPLICATION FORM ASSISTANCE
# =========================================================

class FormAssistRequest(BaseModel):
    job_description: str = Field(..., min_length=1)
    form_url: str = Field(..., min_length=1)
    form_name: Optional[str] = "Application Form"
    questions: Optional[List[str]] = None


@app.post("/jd/analyze")
async def analyze_jd_endpoint(
    request: Request,
    job_description: Optional[str] = Form(None),
    image: Optional[UploadFile] = File(None)
):
    get_current_user(request)

    image_bytes = None
    if image is not None:
        image_bytes = await image.read()
        if not image_bytes:
            raise HTTPException(
                status_code=400,
                detail="Uploaded image file is empty."
            )

    try:
        result = analyze_job_description(
            text=job_description,
            image_bytes=image_bytes
        )
        return result.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception:
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail="Failed to analyze job description."
        )


@app.post("/jd/form-assist")
def form_assist_endpoint(
    payload: FormAssistRequest,
    request: Request
):
    current_user = get_current_user(request)

    try:
        result = generate_form_assistance(
            user_id=current_user["id"],
            user_name=current_user.get("name"),
            user_email=current_user.get("email"),
            job_description=payload.job_description,
            form_url=payload.form_url,
            form_name=payload.form_name or "Application Form",
            questions=payload.questions
        )
        return result.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception:
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail="Failed to generate form assistance."
        )


# =========================================================
# SCHEDULER
# =========================================================

scheduler = BackgroundScheduler()


@app.on_event("startup")
def start_scheduler():

    if not scheduler.running:

        scheduler.add_job(
            monitor_applications,
            "interval",
            minutes=1,
            id="gmail_monitor",
            replace_existing=True,
            max_instances=1
        )

        scheduler.start()

        print("Pebble AI Gmail monitoring started!")


@app.on_event("shutdown")
def stop_scheduler():

    if scheduler.running:
        scheduler.shutdown()

        print("Gmail monitoring stopped.")