from app import db
from app.models.activity_log import ActivityLog, ActivitySource


def log_activity(user_id, action, details, source=ActivitySource.manual):
    """Best-effort audit-trail write.

    Never raises: the caller's actual mutating operation has already been
    committed by the time this runs, and a logging failure must not be
    surfaced as a failure of that operation.
    """
    try:
        db.session.add(
            ActivityLog(user_id=user_id, action=action, details=details, source=source)
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
