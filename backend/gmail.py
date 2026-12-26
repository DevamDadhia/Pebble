
from pathlib import Path
from datetime import datetime
from html.parser import HTMLParser
import os
import json
import base64

from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import markdown
import bleach

from dotenv import load_dotenv
from cryptography.fernet import Fernet, InvalidToken

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from database import SessionLocal, GmailConnection


# =========================================================
# ENVIRONMENT
# =========================================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR.parent / ".env")

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]

TOKEN_ENCRYPTION_KEY = os.getenv("GMAIL_TOKEN_ENCRYPTION_KEY")

if not TOKEN_ENCRYPTION_KEY:
    raise RuntimeError(
        "GMAIL_TOKEN_ENCRYPTION_KEY is missing from .env"
    )

cipher = Fernet(TOKEN_ENCRYPTION_KEY.encode())


# =========================================================
# ENCRYPTION HELPERS
# =========================================================

def encrypt_credentials(credentials):

    credentials_json = json.dumps(credentials).encode()

    return cipher.encrypt(credentials_json).decode()


def decrypt_credentials(encrypted_credentials):

    try:
        decrypted = cipher.decrypt(
            encrypted_credentials.encode()
        )

        return json.loads(decrypted.decode())

    except InvalidToken:
        raise RuntimeError(
            "Unable to decrypt Gmail credentials. "
            "Check your encryption key."
        )


# =========================================================
# SAVE USER GMAIL CONNECTION
# =========================================================

def save_gmail_credentials(user_id, token, gmail_email):

    token_data = dict(token)

    token_data["token_uri"] = (
        "https://oauth2.googleapis.com/token"
    )

    token_data["client_id"] = os.getenv(
        "GOOGLE_LOGIN_CLIENT_ID"
    )

    token_data["client_secret"] = os.getenv(
        "GOOGLE_LOGIN_CLIENT_SECRET"
    )

    token_data["scopes"] = SCOPES

    encrypted = encrypt_credentials(token_data)

    db = SessionLocal()

    try:
        connection = db.query(GmailConnection).filter(
            GmailConnection.user_id == user_id
        ).first()

        if connection:
            connection.gmail_email = gmail_email
            connection.encrypted_credentials = encrypted

        else:
            connection = GmailConnection(
                user_id=user_id,
                gmail_email=gmail_email,
                encrypted_credentials=encrypted
            )

            db.add(connection)

        db.commit()

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


# =========================================================
# CHECK GMAIL CONNECTION
# =========================================================

def get_gmail_connection_info(user_id):

    db = SessionLocal()

    try:
        connection = db.query(GmailConnection).filter(
            GmailConnection.user_id == user_id
        ).first()

        if not connection:
            return None

        return {
            "gmail_email": connection.gmail_email,
            "connected_at": connection.connected_at
        }

    finally:
        db.close()


# =========================================================
# DISCONNECT GMAIL
# =========================================================

def disconnect_gmail(user_id):

    db = SessionLocal()

    try:
        connection = db.query(GmailConnection).filter(
            GmailConnection.user_id == user_id
        ).first()

        if connection:
            db.delete(connection)
            db.commit()

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


# =========================================================
# GET USER-SPECIFIC GMAIL SERVICE
# =========================================================

def get_gmail_service(user_id):

    db = SessionLocal()

    try:
        connection = db.query(GmailConnection).filter(
            GmailConnection.user_id == user_id
        ).first()

        if not connection:
            raise RuntimeError(
                "Gmail is not connected for this user."
            )

        token_data = decrypt_credentials(
            connection.encrypted_credentials
        )

        expiry = None

        if token_data.get("expires_at"):
            expiry = datetime.utcfromtimestamp(
                float(token_data["expires_at"])
            )

        credentials = Credentials(
            token=token_data.get("access_token") or token_data.get("token"),
            refresh_token=token_data.get("refresh_token"),
            token_uri="https://oauth2.googleapis.com/token",
            client_id=os.getenv("GOOGLE_LOGIN_CLIENT_ID"),
            client_secret=os.getenv("GOOGLE_LOGIN_CLIENT_SECRET"),
            scopes=SCOPES,
            expiry=expiry
        )

        if credentials.expired or not credentials.valid:

            if not credentials.refresh_token:
                raise RuntimeError(
                    "Gmail refresh token unavailable. Reconnect Gmail."
                )

            credentials.refresh(Request())

            refreshed_data = json.loads(
                credentials.to_json()
            )

            connection.encrypted_credentials = encrypt_credentials(
                refreshed_data
            )

            db.commit()

        return build(
            "gmail",
            "v1",
            credentials=credentials,
            cache_discovery=False
        )

    finally:
        db.close()


# =========================================================
# MARKDOWN TO SAFE HTML EMAIL
# =========================================================

def convert_markdown_to_html(body):

    html_body = markdown.markdown(
        body,
        extensions=[
            "extra",
            "sane_lists",
            "nl2br"
        ]
    )

    allowed_tags = [
        "p", "br", "strong", "b", "em", "i",
        "u", "h1", "h2", "h3", "h4",
        "ul", "ol", "li", "blockquote",
        "a", "hr", "code", "pre"
    ]

    allowed_attributes = {
        "a": ["href", "title"]
    }

    clean_html = bleach.clean(
        html_body,
        tags=allowed_tags,
        attributes=allowed_attributes,
        protocols=["http", "https", "mailto"],
        strip=True
    )

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
    </head>
    <body style="
        font-family: Arial, Helvetica, sans-serif;
        font-size: 14px;
        line-height: 1.7;
        color: #252525;
        max-width: 700px;
        margin: auto;
        padding: 20px;
    ">
        {clean_html}
    </body>
    </html>
    """


# =========================================================
# HTML TO PLAIN TEXT CONVERTER
# =========================================================

class EmailPlainTextParser(HTMLParser):

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):

        if tag == "br":
            self.parts.append("\n")

        elif tag == "li":
            self.parts.append("\n• ")

        elif tag in (
            "p", "div", "h1", "h2", "h3",
            "h4", "blockquote", "pre"
        ):
            self.parts.append("\n\n")

    def handle_endtag(self, tag):

        if tag in (
            "p", "div", "h1", "h2", "h3",
            "h4", "blockquote", "pre", "li"
        ):
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)

    def get_plain_text(self):

        text = "".join(self.parts)

        lines = [
            line.strip()
            for line in text.splitlines()
        ]

        cleaned_lines = []
        previous_blank = False

        for line in lines:

            if not line:
                if not previous_blank:
                    cleaned_lines.append("")

                previous_blank = True

            else:
                cleaned_lines.append(line)
                previous_blank = False

        return "\n".join(cleaned_lines).strip()


# =========================================================
# MARKDOWN TO PLAIN TEXT EMAIL
# =========================================================

def convert_markdown_to_plain_text(body):

    html_body = convert_markdown_to_html(body)

    parser = EmailPlainTextParser()
    parser.feed(html_body)
    parser.close()

    return parser.get_plain_text()


# =========================================================
# SEND FORMATTED EMAIL
# =========================================================

def send_email(user_id, to, subject, body):

    service = get_gmail_service(user_id)

    # Generate HTML email
    html_body = convert_markdown_to_html(body)

    # Generate clean plain-text alternative
    plain_body = convert_markdown_to_plain_text(body)

    # Create multipart email
    message = MIMEMultipart("alternative")

    message["to"] = to
    message["subject"] = subject

    # Plain-text version
    plain_part = MIMEText(
        plain_body,
        "plain",
        "utf-8"
    )

    # HTML formatted version
    html_part = MIMEText(
        html_body,
        "html",
        "utf-8"
    )

    message.attach(plain_part)
    message.attach(html_part)

    encoded_message = base64.urlsafe_b64encode(
        message.as_bytes()
    ).decode()

    result = service.users().messages().send(
        userId="me",
        body={"raw": encoded_message}
    ).execute()

    return {
        "message": "Email sent successfully!",
        "message_id": result["id"],
        "thread_id": result["threadId"]
    }


# =========================================================
# GET THREAD REPLIES
# =========================================================

def get_thread_replies(user_id, thread_id):

    service = get_gmail_service(user_id)

    thread = service.users().threads().get(
        userId="me",
        id=thread_id,
        format="full"
    ).execute()

    replies = []

    def extract_body(payload):

        body_data = payload.get(
            "body", {}
        ).get("data")

        if body_data and payload.get("mimeType") == "text/plain":

            return base64.urlsafe_b64decode(
                body_data
            ).decode("utf-8", errors="replace")

        for part in payload.get("parts", []):

            extracted = extract_body(part)

            if extracted:
                return extracted

        return ""

    for message in thread.get("messages", []):

        if "SENT" in message.get("labelIds", []):
            continue

        headers = message.get(
            "payload", {}
        ).get("headers", [])

        sender = next(
            (
                h["value"]
                for h in headers
                if h["name"].lower() == "from"
            ),
            ""
        )

        subject = next(
            (
                h["value"]
                for h in headers
                if h["name"].lower() == "subject"
            ),
            ""
        )

        body = extract_body(
            message.get("payload", {})
        )

        replies.append({
            "sender": sender,
            "subject": subject,
            "body": body,
            "message_id": message["id"],
            "thread_id": thread_id
        })

    return replies
