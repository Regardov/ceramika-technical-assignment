"""Production batches, raw materials and step execution."""

from app.database import entity, insert, one, rows, update

from .audit import audit, list_events
from .validation import integer, number, require, text


def create_incident(db, batch_id, data, actor):
    entity(db, "batches", batch_id)
    execution_id = None
    if data.get("execution_id"):
        execution = entity(db, "executions", integer(data["execution_id"]))
        require(execution["batch_id"] == batch_id, "Шаг относится к другой партии.")
        execution_id = execution["id"]

    severity = data["severity"]
    incident_id = insert(
        db,
        "incidents",
        {
            "batch_id": batch_id,
            "execution_id": execution_id,
            "author_id": actor,
            "severity": severity,
            "description": text(data, "description"),
        },
    )
    event = "Критический инцидент" if severity == "critical" else "Предупреждение"
    audit(
        db,
        actor,
        event,
        "incidents",
        incident_id,
        data["description"],
        batch_id,
        alert=True,
    )
    return entity(db, "incidents", incident_id)


def resolve_incident(db, incident_id, data, actor):
    incident = entity(db, "incidents", incident_id)
    require(incident["state"] == "open", "Инцидент уже закрыт.")
    resolution = text(data, "resolution")
    update(
        db,
        "incidents",
        incident_id,
        {"state": "resolved", "resolution": resolution, "resolved_by": actor},
    )
    audit(
        db,
        actor,
        "Инцидент закрыт",
        "incidents",
        incident_id,
        resolution,
        incident["batch_id"],
        alert=True,
    )
    return entity(db, "incidents", incident_id)


BATCH_QUERY = """SELECT b.*,o.code order_code,p.id product_id,p.name product,p.code product_code,
 m.version mass_version,g.version glaze_version,t.version card_version,
 COALESCE(cs.name,'') current_step,COALESCE(e.status,'') step_status,
 (SELECT COUNT(*) FROM incidents i WHERE i.batch_id=b.id AND i.state='open' AND i.severity='warning')
 + (SELECT COUNT(*) FROM deviations d JOIN executions ex ON ex.id=d.execution_id WHERE ex.batch_id=b.id) warning,
 (SELECT COUNT(*) FROM incidents i WHERE i.batch_id=b.id AND i.state='open' AND i.severity='critical') critical,
 (SELECT COUNT(*) FROM executions ex WHERE ex.batch_id=b.id AND ex.status='done') done,
 (SELECT COUNT(*) FROM executions ex WHERE ex.batch_id=b.id) total
 FROM batches b JOIN orders o ON o.id=b.order_id JOIN products p ON p.id=o.product_id
 JOIN recipes m ON m.id=b.mass_recipe_id JOIN recipes g ON g.id=b.glaze_recipe_id
 JOIN tech_cards t ON t.id=b.card_id LEFT JOIN executions e ON e.batch_id=b.id AND e.status IN ('ready','running')
 LEFT JOIN card_steps cs ON cs.id=e.step_id"""


def list_batches(db, active=False):
    where = (
        " WHERE b.status IN ('planned','in_progress','quality','blocked')"
        if active
        else ""
    )
    return rows(db, BATCH_QUERY + where + " ORDER BY b.id DESC")


def batch_detail(db, key):
    result = one(db, BATCH_QUERY + " WHERE b.id=%s", (key,))
    require(result, "Партия не найдена.", 404)
    result["steps"] = rows(
        db,
        """SELECT e.*,s.position,s.kind,s.name,s.instructions,s.required,
        s.equipment_id,q.name equipment,q.status equipment_status
        FROM executions e JOIN card_steps s ON s.id=e.step_id LEFT JOIN equipment q ON q.id=s.equipment_id
        WHERE e.batch_id=%s ORDER BY s.position""",
        (key,),
    )
    for step in result["steps"]:
        step["parameters"] = rows(
            db,
            """SELECT p.*,v.value FROM step_parameters p LEFT JOIN step_values v
            ON v.parameter_id=p.id AND v.execution_id=%s WHERE p.step_id=%s ORDER BY p.id""",
            (step["id"], step["step_id"]),
        )
    result["raw"] = rows(
        db,
        """SELECT l.id,l.code,m.name material,b.quantity,l.unit,l.status FROM batch_raw b
        JOIN raw_lots l ON l.id=b.raw_lot_id JOIN materials m ON m.id=l.material_id WHERE b.batch_id=%s""",
        (key,),
    )
    result["programs"] = rows(
        db,
        """SELECT p.*,e.name equipment FROM batch_programs b
        JOIN equipment_programs p ON p.id=b.program_id JOIN equipment e ON e.id=p.equipment_id WHERE b.batch_id=%s""",
        (key,),
    )
    result["incidents"] = rows(
        db, "SELECT * FROM incidents WHERE batch_id=%s ORDER BY id DESC", (key,)
    )
    result["deviations"] = rows(
        db,
        """SELECT d.*,s.name step,p.name parameter,p.target,p.unit
        FROM deviations d JOIN executions e ON e.id=d.execution_id JOIN card_steps s ON s.id=e.step_id
        JOIN step_parameters p ON p.id=d.parameter_id WHERE e.batch_id=%s ORDER BY d.id DESC""",
        (key,),
    )
    result["events"] = list_events(db, key)
    return result


def create_batch(db, data, actor):
    order = entity(db, "orders", integer(data["order_id"]))
    require(order["status"] in ("planned", "in_progress"), "Заказ закрыт.")
    recipes = {
        row["kind"]: row["id"]
        for row in rows(
            db,
            "SELECT id,kind FROM recipes WHERE product_id=%s AND status='active'",
            (order["product_id"],),
        )
    }
    card = one(
        db,
        "SELECT id FROM tech_cards WHERE product_id=%s AND status='active'",
        (order["product_id"],),
    )
    require(
        card and set(recipes) == {"mass", "glaze"},
        "Утвердите обе рецептуры и технологическую карту.",
    )
    line = text(data, "line")
    require(
        not one(
            db,
            """SELECT e.id FROM card_steps s JOIN equipment e ON e.id=s.equipment_id
        WHERE s.card_id=%s AND e.line<>%s LIMIT 1""",
            (card["id"], line),
        ),
        "Оборудование технологической карты относится к другой линии.",
    )
    key = insert(
        db,
        "batches",
        dict(
            code=text(data, "code"),
            order_id=order["id"],
            mass_recipe_id=recipes["mass"],
            glaze_recipe_id=recipes["glaze"],
            card_id=card["id"],
            line=line,
            quantity=integer(data["quantity"]),
        ),
    )
    for raw in data.get("raw", []):
        add_raw(db, key, raw)
    for program_id in data.get("programs", []):
        add_program(db, key, program_id)
    db.execute(
        "INSERT INTO executions(batch_id,step_id) SELECT %s,id FROM card_steps WHERE card_id=%s",
        (key, card["id"]),
    )
    audit(db, actor, "Сформирована партия", "batches", key, batch_id=key)
    return batch_detail(db, key)


def add_raw(db, key, data):
    raw = entity(db, "raw_lots", integer(data["raw_lot_id"]))
    require(raw["status"] == "released", "Сырьё должно иметь допуск лаборатории.")
    insert(
        db,
        "batch_raw",
        dict(batch_id=key, raw_lot_id=raw["id"], quantity=number(data["quantity"])),
    )


def add_program(db, key, program_id):
    program = entity(db, "equipment_programs", integer(program_id))
    batch = entity(db, "batches", key)
    equipment = entity(db, "equipment", program["equipment_id"])
    require(
        equipment["line"] == batch["line"],
        "Программа должна относиться к оборудованию линии партии.",
    )
    db.execute(
        """DELETE FROM batch_programs WHERE batch_id=%s AND program_id IN
        (SELECT id FROM equipment_programs WHERE equipment_id=%s)""",
        (key, equipment["id"]),
    )
    insert(db, "batch_programs", dict(batch_id=key, program_id=program["id"]))


def launch_batch(db, key, actor):
    batch = entity(db, "batches", key)
    require(batch["status"] == "planned", "Партия уже запускалась.")
    require(
        not one(
            db,
            """SELECT l.id FROM batch_raw r JOIN raw_lots l ON l.id=r.raw_lot_id
        WHERE r.batch_id=%s AND l.status<>'released'""",
            (key,),
        ),
        "В составе есть сырьё без допуска.",
    )
    missing = rows(
        db,
        """SELECT DISTINCT m.name FROM recipe_items i JOIN materials m ON m.id=i.material_id
        WHERE i.recipe_id IN (%s,%s) AND NOT EXISTS(SELECT 1 FROM batch_raw r JOIN raw_lots l ON l.id=r.raw_lot_id
        WHERE r.batch_id=%s AND l.material_id=i.material_id AND l.status='released') ORDER BY m.name""",
        (batch["mass_recipe_id"], batch["glaze_recipe_id"], key),
    )
    require(
        not missing,
        "Добавьте допущенное сырьё: " + ", ".join(m["name"] for m in missing),
    )
    first = one(
        db,
        """SELECT e.id FROM executions e JOIN card_steps s ON s.id=e.step_id
        WHERE e.batch_id=%s ORDER BY s.position LIMIT 1""",
        (key,),
    )
    require(first, "В технологической карте отсутствуют шаги.")
    db.execute(
        "UPDATE batches SET status='in_progress',started=CURRENT_TIMESTAMP WHERE id=%s",
        (key,),
    )
    db.execute(
        "UPDATE orders SET status='in_progress' WHERE id=%s AND status='planned'",
        (batch["order_id"],),
    )
    update(db, "executions", first["id"], {"status": "ready"})
    audit(db, actor, "Партия запущена", "batches", key, batch_id=key)
    return batch_detail(db, key)


def run_step(db, batch_id, execution_id, action, data, actor):
    execution = entity(db, "executions", execution_id)
    batch = entity(db, "batches", batch_id)
    require(
        execution["batch_id"] == batch_id and batch["status"] == "in_progress",
        "Шаг недоступен.",
    )
    step = entity(db, "card_steps", execution["step_id"])
    if action in ("finish", "skip"):
        blocking_incident = one(
            db,
            "SELECT id FROM incidents WHERE batch_id=%s AND severity='critical' AND state='open'",
            (batch_id,),
        )
        require(
            not blocking_incident,
            "Технолог должен закрыть критический инцидент перед завершением шага.",
        )
    if action == "start":
        require(
            execution["status"] == "ready",
            "Начать можно текущий шаг со статусом «Готов к запуску».",
        )
        db.execute(
            "UPDATE executions SET status='running', started=CURRENT_TIMESTAMP, started_by=%s WHERE id=%s",
            (actor, execution_id),
        )
        audit(
            db, actor, "Шаг начат", "executions", execution_id, step["name"], batch_id
        )
        return batch_detail(db, batch_id)
    if action == "skip":
        require(
            not step["required"] and execution["status"] == "ready",
            "Пропустить можно только необязательный шаг.",
        )
        status, event = "skipped", "Шаг пропущен"
    else:
        require(execution["status"] == "running", "Сначала начните шаг.")
        write_step_values(db, execution, data, actor, final=action == "finish")
        if action == "save":
            audit(
                db,
                actor,
                "Сохранены фактические параметры",
                "executions",
                execution_id,
                step["name"],
                batch_id,
            )
            return batch_detail(db, batch_id)
        status, event = "done", "Шаг завершён"

    db.execute(
        "UPDATE executions SET status=%s, finished=CURRENT_TIMESTAMP, finished_by=%s WHERE id=%s",
        (status, actor, execution_id),
    )
    audit(db, actor, event, "executions", execution_id, step["name"], batch_id)
    advance_step(db, batch_id, actor)
    return batch_detail(db, batch_id)


def write_step_values(db, execution, data, actor, *, final):
    execution_id = execution["id"]
    supplied = data.get("values", {})
    require(isinstance(supplied, dict), "Укажите фактические значения шага.")
    comment = str(data.get("comment", "")).strip()
    parameters = rows(
        db, "SELECT * FROM step_parameters WHERE step_id=%s", (execution["step_id"],)
    )
    for parameter in parameters:
        parameter_id = parameter["id"]
        raw = supplied.get(str(parameter_id))
        if raw in (None, ""):
            require(
                not final or not parameter["required"],
                f"Заполните параметр «{parameter['name']}».",
            )
            db.execute(
                "DELETE FROM step_values WHERE execution_id=%s AND parameter_id=%s",
                (execution_id, parameter_id),
            )
            continue

        actual = number(raw)
        outside = not parameter["minimum"] <= actual <= parameter["maximum"]
        require(
            not outside or comment, f"Укажите причину отклонения «{parameter['name']}»."
        )
        db.execute(
            """INSERT INTO step_values(execution_id, parameter_id, value) VALUES(%s, %s, %s)
               ON CONFLICT(execution_id, parameter_id) DO UPDATE SET value=excluded.value""",
            (execution_id, parameter_id, actual),
        )
        if outside and final:
            insert(
                db,
                "deviations",
                dict(
                    execution_id=execution_id,
                    parameter_id=parameter_id,
                    value=actual,
                    comment=comment,
                ),
            )
            audit(
                db,
                actor,
                "Зафиксировано отклонение",
                "executions",
                execution_id,
                parameter["name"],
                execution["batch_id"],
                alert=True,
            )
    update(db, "executions", execution_id, {"comment": comment})


def advance_step(db, batch_id, actor):
    next_step = one(
        db,
        """SELECT e.id FROM executions e
           JOIN card_steps s ON s.id=e.step_id
           WHERE e.batch_id=%s AND e.status='pending'
           ORDER BY s.position LIMIT 1""",
        (batch_id,),
    )
    if next_step:
        update(db, "executions", next_step["id"], {"status": "ready"})
    else:
        update(db, "batches", batch_id, {"status": "quality"})
        audit(
            db,
            actor,
            "Партия передана на контроль качества",
            "batches",
            batch_id,
            batch_id=batch_id,
            alert=True,
        )
