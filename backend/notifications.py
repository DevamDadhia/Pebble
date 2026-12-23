
from datetime import datetime

from database import SessionLocal, Notification


def notify_new_reply(
    user_id,
    application_id,
    company,
    sender,
    classification,
    analysis
):
    """
    Creates and saves a user-specific notification
    whenever a new recruiter reply is detected.
    """

    analysis = analysis or {}

    # -----------------------------------------------------
    # BUILD NOTIFICATION
    # -----------------------------------------------------

    notification_type = classification.lower().replace(" ", "_")

    title = f"New recruiter response: {classification}"

    message = (
        f"You received a response from {sender} "
        f"regarding your application to {company}."
    )

    # Interview notification
    if classification.lower() == "interview":

        interview_datetime = analysis.get("interview_datetime")

        title = f"Interview scheduled - {company}"

        if interview_datetime:
            message += (
                f" Interview scheduled for {interview_datetime}."
            )

    # Assessment notification
    elif classification.lower() == "assessment":

        deadline = analysis.get("assessment_deadline")

        title = f"Assessment received - {company}"

        if deadline:
            message += f" Assessment deadline: {deadline}."

    # -----------------------------------------------------
    # SAVE NOTIFICATION
    # -----------------------------------------------------

    db = SessionLocal()

    try:

        notification = Notification(
            user_id=user_id,
            application_id=application_id,
            title=title,
            message=message,
            notification_type=notification_type,
            is_read=False,
            created_at=datetime.utcnow()
        )

        db.add(notification)
        db.commit()
        db.refresh(notification)

        print("\n" + "=" * 50)
        print("       PEBBLE AI - NEW NOTIFICATION")
        print("=" * 50)

        print(f"Notification ID: {notification.id}")
        print(f"Company: {company}")
        print(f"Sender: {sender}")
        print(f"Classification: {classification}")

        print("\nNext Actions:")

        actions = analysis.get("next_actions", [])

        if actions:
            for action in actions:
                print(f"- {action}")
        else:
            print("- No specific action identified.")

        print("\nImportant Instructions:")

        instructions = analysis.get(
            "important_instructions", []
        )

        if instructions:
            for instruction in instructions:
                print(f"- {instruction}")
        else:
            print("- None")

        print(f"\nCreated at: {notification.created_at}")
        print("=" * 50 + "\n")

        return notification.id

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()
