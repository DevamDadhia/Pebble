
import os
from pathlib import Path
from datetime import datetime

from dotenv import load_dotenv

from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    String,
    Text,
    DateTime,
    ForeignKey,
    Boolean,
)
from sqlalchemy.orm import declarative_base, sessionmaker


# =========================================================
# ENVIRONMENT CONFIGURATION
# =========================================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR.parent / ".env")

DATABASE_URL = os.getenv("DATABASE_URL")

# Local SQLite fallback for development.
if not DATABASE_URL:
    DATABASE_URL = f"sqlite:///{BASE_DIR / 'pebble.db'}"

# Support standard PostgreSQL connection strings.
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgres://",
        "postgresql+psycopg://",
        1
    )
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgresql://",
        "postgresql+psycopg://",
        1
    )


# =========================================================
# DATABASE ENGINE
# =========================================================

is_sqlite = DATABASE_URL.startswith("sqlite")

engine_options = {
    "pool_pre_ping": True,
}

if is_sqlite:
    engine_options["connect_args"] = {
        "check_same_thread": False
    }
else:
    engine_options["pool_recycle"] = 300

engine = create_engine(
    DATABASE_URL,
    **engine_options
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()


# =========================================================
# USER MODEL
# =========================================================

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)

    google_sub = Column(
        String,
        unique=True,
        nullable=False,
        index=True
    )

    email = Column(
        String,
        unique=True,
        nullable=False,
        index=True
    )

    name = Column(String, nullable=True)
    picture = Column(String, nullable=True)

    created_at = Column(
        DateTime,
        default=datetime.utcnow
    )


# =========================================================
# GMAIL CONNECTION MODEL
# =========================================================

class GmailConnection(Base):
    __tablename__ = "gmail_connections"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        unique=True,
        nullable=False,
        index=True
    )

    gmail_email = Column(String, nullable=False)

    encrypted_credentials = Column(
        Text,
        nullable=False
    )

    connected_at = Column(
        DateTime,
        default=datetime.utcnow
    )


# =========================================================
# APPLICATION MODEL
# =========================================================

class Application(Base):
    __tablename__ = "applications"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True,
        index=True
    )

    company = Column(String)
    job_title = Column(String)
    recruiter_email = Column(String)
    subject = Column(String)

    job_description = Column(Text)
    generated_email = Column(Text)

    gmail_message_id = Column(
        String,
        unique=True
    )

    gmail_thread_id = Column(String)

    status = Column(
        String,
        default="Applied"
    )

    applied_at = Column(
        DateTime,
        default=datetime.utcnow
    )


# =========================================================
# PROCESSED REPLY MODEL
# =========================================================

class ProcessedReply(Base):
    __tablename__ = "processed_replies"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True,
        index=True
    )

    gmail_message_id = Column(
        String,
        unique=True,
        nullable=False
    )

    gmail_thread_id = Column(
        String,
        nullable=False
    )

    application_id = Column(
        Integer,
        ForeignKey("applications.id"),
        nullable=False
    )

    sender = Column(String)
    subject = Column(String)
    body = Column(Text)

    received_at = Column(
        DateTime,
        default=datetime.utcnow
    )

    classification = Column(
        String,
        default="Unclassified"
    )

    analysis = Column(Text)


# =========================================================
# NOTIFICATION MODEL
# =========================================================

class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    application_id = Column(
        Integer,
        ForeignKey("applications.id"),
        nullable=True,
        index=True
    )

    title = Column(
        String,
        nullable=False
    )

    message = Column(
        Text,
        nullable=False
    )

    notification_type = Column(
        String,
        default="general"
    )

    is_read = Column(
        Boolean,
        default=False,
        nullable=False
    )

    created_at = Column(
        DateTime,
        default=datetime.utcnow
    )


# =========================================================
# CREATE FRESH DATABASE TABLES
# =========================================================

def initialize_database():
    Base.metadata.create_all(bind=engine)

    print("Pebble AI database initialized successfully!")
    print(
        "Database type:",
        "SQLite (local)" if is_sqlite else "PostgreSQL"
    )


initialize_database()
