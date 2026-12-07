"""Audit trail and production notifications."""

from app.database import insert, rows


def audit(db, user, action, table, key, detail="", batch_id=None, alert=False):
    event = insert(
        db,
        "events",
        dict(
            user_id=user,
            action=action,
            entity=table,
            entity_id=key,
            detail=detail,
            batch_id=batch_id,
        ),
    )
    if alert:
        db.execute(
            """INSERT INTO notifications(user_id,event_id)
            SELECT u.id,%s FROM users u JOIN roles r ON r.id=u.role_id
            WHERE r.code IN ('technologist','operator','lab','manager')""",
            (event,),
        )
    return event


def list_events(db, batch=None, table=None, key=None):
    sql = """SELECT e.*,COALESCE(u.name,'Система') author FROM events e LEFT JOIN users u ON e.user_id=u.id"""
    if table:
        return rows(
            db,
            sql + " WHERE e.entity=%s AND e.entity_id=%s ORDER BY e.id DESC",
            (table, key),
        )
    if batch:
        return rows(db, sql + " WHERE e.batch_id=%s ORDER BY e.id DESC", (batch,))
    return rows(db, sql + " ORDER BY e.id DESC LIMIT 100")
