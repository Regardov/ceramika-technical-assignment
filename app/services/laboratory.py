"""Laboratory queues, tests and batch decisions."""

from app.database import entity, insert, one, rows, update

from .audit import audit
from .auth import USER_QUERY
from .validation import integer, number, require, text


def specifications(db, kind):
    return rows(db, "SELECT * FROM lab_specs WHERE kind=%s ORDER BY id", (kind,))


def target_detail(db, kind, target_id):
    target = next(
        (entry for entry in lab_queue(db, kind) if entry["id"] == target_id), None
    )
    require(target, "Объект контроля не найден.", 404)
    field = "raw_lot_id" if kind == "raw" else "batch_id"
    decisions = rows(
        db,
        f"""SELECT d.*, u.name author
            FROM lab_decisions d
            JOIN lab_tests t ON t.id=d.test_id
            JOIN users u ON u.id=d.author_id
            WHERE t.{field}=%s AND t.kind=%s
            ORDER BY d.id DESC""",
        (target_id, kind),
    )
    return {
        "target": target,
        "tests": tests_for(db, kind, target_id),
        "decisions": decisions,
    }


def protocols(db):
    return rows(
        db,
        """SELECT t.*, u.name analyst, COALESCE(r.code,b.code) target
           FROM lab_tests t
           JOIN users u ON u.id=t.analyst_id
           LEFT JOIN raw_lots r ON r.id=t.raw_lot_id
           LEFT JOIN batches b ON b.id=t.batch_id
           WHERE t.status='done'
           ORDER BY t.id DESC""",
    )


def test_detail(db, key):
    lab = one(
        db,
        """SELECT t.*,u.name analyst FROM lab_tests t JOIN users u ON u.id=t.analyst_id WHERE t.id=%s""",
        (key,),
    )
    require(lab, "Испытание не найдено.", 404)
    lab["parameters"] = rows(
        db,
        """SELECT s.*,r.value FROM lab_results r JOIN lab_specs s ON s.id=r.spec_id
        WHERE r.test_id=%s ORDER BY s.id""",
        (key,),
    )
    lab["decisions"] = rows(
        db,
        """SELECT d.*,u.name author FROM lab_decisions d JOIN users u ON u.id=d.author_id
        WHERE d.test_id=%s ORDER BY d.id DESC""",
        (key,),
    )
    return lab


def lab_queue(db, kind):
    if kind == "raw":
        return rows(
            db,
            """SELECT r.*,m.name material,m.category,
            (SELECT MAX(created) FROM lab_tests WHERE raw_lot_id=r.id) last_test
            FROM raw_lots r JOIN materials m ON m.id=r.material_id ORDER BY r.id DESC""",
        )
    require(kind in ("mass", "glaze", "finished"), "Неизвестная очередь контроля.")
    return rows(
        db,
        """SELECT b.id,b.code,p.name product,b.line,b.status,
        (SELECT d.decision FROM lab_decisions d JOIN lab_tests t ON t.id=d.test_id
          WHERE t.batch_id=b.id AND t.kind=%s ORDER BY d.id DESC LIMIT 1) decision,
        (SELECT MAX(created) FROM lab_tests WHERE batch_id=b.id AND kind=%s) last_test
        FROM batches b JOIN orders o ON o.id=b.order_id JOIN products p ON p.id=o.product_id
        WHERE b.status IN ('in_progress','quality','completed','blocked')
        AND (%s<>'finished' OR b.status IN ('quality','completed','blocked')) ORDER BY b.id DESC""",
        (kind, kind, kind),
    )


def tests_for(db, kind, key):
    id_field = "raw_lot_id" if kind == "raw" else "batch_id"
    return rows(
        db,
        f"""SELECT t.*,u.name analyst FROM lab_tests t JOIN users u ON u.id=t.analyst_id
        WHERE t.{id_field}=%s AND t.kind=%s ORDER BY t.id DESC""",
        (key, kind),
    )


def create_test(db, data, actor):
    kind, target = data["kind"], integer(data["target"])
    target_row = entity(db, "raw_lots" if kind == "raw" else "batches", target)
    if kind == "finished":
        require(
            target_row["status"] in ("quality", "blocked"),
            "Готовая продукция ещё не передана лаборатории.",
        )
    elif kind != "raw":
        require(
            target_row["status"] == "in_progress",
            "Промежуточный контроль доступен в производстве.",
        )
    require(
        not any(t["status"] == "open" for t in tests_for(db, kind, target)),
        "Откройте уже назначенное испытание.",
    )
    specs = rows(db, "SELECT id,required FROM lab_specs WHERE kind=%s", (kind,))
    chosen = {integer(x) for x in data.get("spec_ids", [spec["id"] for spec in specs])}
    require(
        chosen
        and chosen <= {x["id"] for x in specs}
        and {x["id"] for x in specs if x["required"]} <= chosen,
        "Выберите все обязательные параметры из спецификации.",
    )
    analyst = integer(data.get("analyst_id") or actor)
    person = one(db, USER_QUERY + " WHERE u.id=%s", (analyst,))
    require(person and person["role"] == "lab", "Исполнителем должен быть лаборант.")
    info = dict(
        kind=kind,
        raw_lot_id=target if kind == "raw" else None,
        batch_id=target if kind != "raw" else None,
        type=text(data, "type"),
        analyst_id=analyst,
        priority=text(data, "priority"),
        comment=data.get("comment", ""),
    )
    if data.get("appointed"):
        info["appointed"] = data["appointed"]
    key = insert(db, "lab_tests", info)
    for spec in chosen:
        insert(db, "lab_results", dict(test_id=key, spec_id=spec))
    audit(
        db,
        actor,
        "Назначено лабораторное испытание",
        "lab_tests",
        key,
        batch_id=info["batch_id"],
    )
    return test_detail(db, key)


def lab_action(db, test_id, action, data, actor):
    test = test_detail(db, test_id)
    if action == "decide":
        record_decision(db, test, data, actor)
    else:
        record_measurements(db, test, data, actor, final=action == "finish")
    return test_detail(db, test_id)


def record_decision(db, test, data, actor):
    decision = data["decision"]
    comment = str(data.get("comment", "")).strip()
    require(decision in ("released", "blocked"), "Выберите решение.")
    require(decision != "blocked" or comment, "Укажите причину блокировки.")

    required_results_present = all(
        not spec["required"] or spec["value"] is not None for spec in test["parameters"]
    )
    require(
        test["status"] == "done" and required_results_present,
        "Завершите испытание и заполните обязательные параметры.",
    )
    target_id = test["raw_lot_id"] or test["batch_id"]
    other_tests = tests_for(db, test["kind"], target_id)
    require(
        not any(other["status"] == "open" for other in other_tests),
        "Есть незавершённое испытание этой партии.",
    )
    require(
        other_tests[0]["id"] == test["id"], "Примите решение по последнему испытанию."
    )
    require(
        not test["decisions"],
        "Решение уже принято. Для повторной оценки создайте испытание.",
    )
    require(
        decision != "released" or test["result"] == "pass",
        "Обнаружено несоответствие нормативам.",
    )

    if test["kind"] == "raw":
        update(db, "raw_lots", target_id, {"status": decision})
    elif test["kind"] == "finished":
        update_batch_decision(db, target_id, decision)

    insert(
        db,
        "lab_decisions",
        dict(test_id=test["id"], author_id=actor, decision=decision, comment=comment),
    )
    event = (
        "Лабораторная блокировка" if decision == "blocked" else "Лабораторный допуск"
    )
    audit(
        db, actor, event, "lab_tests", test["id"], comment, test["batch_id"], alert=True
    )


def update_batch_decision(db, batch_id, decision):
    batch = entity(db, "batches", batch_id)
    require(
        batch["status"] in ("quality", "blocked"),
        "Партия недоступна для итогового решения.",
    )
    status = "completed" if decision == "released" else "blocked"
    db.execute(
        "UPDATE batches SET status=%s, finished=CURRENT_TIMESTAMP WHERE id=%s",
        (status, batch_id),
    )
    if status == "completed":
        db.execute(
            """UPDATE orders SET status='completed'
               WHERE id=%s AND (
                   SELECT COALESCE(SUM(quantity), 0)
                   FROM batches
                   WHERE order_id=orders.id AND status='completed'
               ) >= orders.quantity""",
            (batch["order_id"],),
        )


def record_measurements(db, test, data, actor, *, final):
    require(test["status"] == "open", "Протокол завершён и доступен для просмотра.")
    values = data.get("values", {})
    require(isinstance(values, dict), "Укажите измерения испытания.")
    passed = True
    for spec in test["parameters"]:
        value = values.get(str(spec["id"]), spec["value"])
        actual = None if value in (None, "") else number(value)
        require(
            not final or not spec["required"] or actual is not None,
            f"Заполните параметр «{spec['name']}».",
        )
        if actual is not None and not spec["minimum"] <= actual <= spec["maximum"]:
            passed = False
        db.execute(
            "UPDATE lab_results SET value=%s WHERE spec_id=%s AND test_id=%s",
            (actual, spec["id"], test["id"]),
        )
    if final:
        db.execute(
            "UPDATE lab_tests SET status='done', result=%s, finished=CURRENT_TIMESTAMP WHERE id=%s",
            ("pass" if passed else "fail", test["id"]),
        )
    event = "Испытание завершено" if final else "Промежуточные результаты сохранены"
    audit(db, actor, event, "lab_tests", test["id"], batch_id=test["batch_id"])
