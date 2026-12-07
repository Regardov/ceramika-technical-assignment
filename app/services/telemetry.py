"""Read the latest persisted telemetry grouped by equipment."""

from app.database import entity, rows


def latest_readings(db, batch_id):
    if batch_id is None:
        equipment = rows(db, "SELECT * FROM equipment WHERE kind='Печь' ORDER BY id")
    else:
        batch = entity(db, "batches", batch_id)
        equipment = rows(
            db, "SELECT * FROM equipment WHERE line=%s ORDER BY id", (batch["line"],)
        )
    readings = []
    for machine in equipment:
        samples = rows(
            db,
            """SELECT * FROM telemetry
               WHERE equipment_id=%s AND (%s::integer IS NULL OR batch_id=%s)
               ORDER BY id DESC LIMIT 48""",
            (machine["id"], batch_id, batch_id),
        )
        readings.append({"equipment": machine, "samples": samples})
    return readings
