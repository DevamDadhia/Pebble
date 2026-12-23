
from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    String,
    Text,
    DateTime,
    ForeignKey,
    Boolean,
    inspect,
    text
)
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime
from pathlib import Path


# =========================================================
# DATABASE CONFIGURATION
# =========================================================

BASE_DIR = Path(__file__).resolve().parent

DATABASE_URL = f"sqlite:///{BASE_DIR / 'pebble.db'}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False}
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

    encrypted_credentials = Column(Text, nullable=False)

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

    gmail_message_id = Column(String, unique=True)
    gmail_thread_id = Column(String)

    status = Column(String, default="Applied")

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

    title = Column(String, nullable=False)

    message = Column(Text, nullable=False)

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
# CREATE TABLES
# =========================================================

Base.metadata.create_all(bind=engine)


# =========================================================
# SAFE OWNERSHIP MIGRATION
# =========================================================

def migrate_user_ownership():

    inspector = inspect(engine)

    with engine.begin() as connection:

        # Check whether a legacy user exists.
        existing_user = connection.execute(
            text("SELECT id FROM users WHERE id = 1")
        ).first()

        # Check existing application columns.
        application_columns = {
            column["name"]
            for column in inspector.get_columns("applications")
        }

        if "user_id" not in application_columns:
            connection.exec_driver_sql(
                """
                ALTER TABLE applications
                ADD COLUMN user_id INTEGER REFERENCES users(id)
                """
            )

        # Check existing reply columns.
        reply_columns = {
            column["name"]
            for column in inspector.get_columns("processed_replies")
        }

        if "user_id" not in reply_columns:
            connection.exec_driver_sql(
                """
                ALTER TABLE processed_replies
                ADD COLUMN user_id INTEGER REFERENCES users(id)
                """
            )

        # Only assign legacy records when User ID 1 exists.
        if existing_user:

            connection.execute(
                text("""
                    UPDATE applications
                    SET user_id = 1
                    WHERE user_id IS NULL
                """)
            )

            connection.execute(
                text("""
                    UPDATE processed_replies
                    SET user_id = 1
                    WHERE user_id IS NULL
                """)
            )

            print("Legacy ownership migration completed successfully!")

        else:
            print(
                "No legacy User ID 1 found. "
                "Ownership backfill skipped. Database is ready."
            )


migrate_user_ownership()

print("Pebble AI database initialized successfully!")
