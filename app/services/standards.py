"""Recipes and technological cards, including their approval workflow."""

from app.database import entity, insert, one, rows, update

from .audit import audit, list_events
from .validation import integer, number, require, text


def recipe_detail(db, key):
    rec = entity(db, "recipes", key)
    rec["components"] = rows(
        db,
        """SELECT i.*,m.name material,i.basis_points/100.0 share
        FROM recipe_items i JOIN materials m ON m.id=i.material_id WHERE recipe_id=%s ORDER BY position""",
        (key,),
    )
    rec["history"] = list_events(db, table="recipes", key=key)
    return rec


def recipe_write(db, key, data, actor):
    if key:
        recipe = entity(db, "recipes", key)
        require(recipe["status"] == "draft", "Состав можно редактировать в черновике.")
        update(db, "recipes", key, {"notes": str(data.get("notes", ""))})
    else:
        product = integer(data["product_id"])
        kind = data["kind"]
        version = db.execute(
            "SELECT COALESCE(MAX(version),0)+1 AS version FROM recipes WHERE product_id=%s AND kind=%s",
            (product, kind),
        ).fetchone()["version"]
        key = insert(
            db,
            "recipes",
            dict(
                product_id=product,
                kind=kind,
                version=version,
                author_id=actor,
                notes=str(data.get("notes", "")),
            ),
        )
    db.execute("DELETE FROM recipe_items WHERE recipe_id=%s", (key,))
    for position, item in enumerate(data.get("components", []), 1):
        share = round(number(item["share"]) * 100, 8)
        require(share.is_integer(), "Доли задаются с точностью до 0,01%.")
        insert(
            db,
            "recipe_items",
            dict(
                recipe_id=key,
                material_id=integer(item["material_id"]),
                basis_points=int(share),
                position=position,
                tolerance=number(item.get("tolerance", 0)),
            ),
        )
    audit(db, actor, "Сохранена рецептура", "recipes", key)
    return recipe_detail(db, key)


def publish(db, table, key, action, actor):
    target = {
        "approve": "active",
        "review": "review",
        "archive": "archived",
        "rework": "draft",
    }[action]
    record = entity(db, table, key)
    transitions = {
        "recipes": {
            "draft": {"review", "active", "archived"},
            "review": {"active", "draft", "archived"},
            "active": {"archived"},
        },
        "tech_cards": {"draft": {"active", "archived"}, "active": {"archived"}},
    }
    require(
        target in transitions[table].get(record["status"], ()),
        "Этот переход статуса недоступен.",
    )
    if target == "active":
        if table == "recipes":
            others = rows(
                db,
                "SELECT id FROM recipes WHERE product_id=%s AND kind=%s AND status='active'",
                (record["product_id"], record["kind"]),
            )
        else:
            require(
                one(
                    db,
                    "SELECT id FROM card_steps WHERE card_id=%s AND required=1",
                    (key,),
                ),
                "Добавьте хотя бы один обязательный шаг.",
            )
            others = rows(
                db,
                "SELECT id FROM tech_cards WHERE product_id=%s AND status='active'",
                (record["product_id"],),
            )
        for other in others:
            update(db, table, other["id"], {"status": "archived"})
            audit(db, actor, "Архивирована предыдущая версия", table, other["id"])
    update(db, table, key, {"status": target})
    audit(
        db,
        actor,
        {
            "active": "Версия утверждена",
            "review": "Отправлено на согласование",
            "archived": "Версия архивирована",
            "draft": "Возвращено на доработку",
        }[target],
        table,
        key,
    )
    return entity(db, table, key)


def card_detail(db, key):
    card = entity(db, "tech_cards", key)
    card["steps"] = rows(
        db,
        """SELECT s.*,e.name equipment FROM card_steps s LEFT JOIN equipment e ON e.id=s.equipment_id
        WHERE s.card_id=%s ORDER BY s.position""",
        (key,),
    )
    for step in card["steps"]:
        step["parameters"] = rows(
            db,
            "SELECT * FROM step_parameters WHERE step_id=%s ORDER BY id",
            (step["id"],),
        )
    card["history"] = list_events(db, table="tech_cards", key=key)
    return card


def card_write(db, key, data, actor):
    name = text(data, "name")
    if key:
        require(
            entity(db, "tech_cards", key)["status"] == "draft",
            "Редактировать можно только черновик карты.",
        )
        update(db, "tech_cards", key, {"name": name})
        db.execute(
            "DELETE FROM step_parameters WHERE step_id IN (SELECT id FROM card_steps WHERE card_id=%s)",
            (key,),
        )
        db.execute("DELETE FROM card_steps WHERE card_id=%s", (key,))
    else:
        product = integer(data["product_id"])
        version = db.execute(
            "SELECT COALESCE(MAX(version),0)+1 AS version FROM tech_cards WHERE product_id=%s",
            (product,),
        ).fetchone()["version"]
        key = insert(
            db, "tech_cards", dict(product_id=product, version=version, name=name)
        )
    for pos, step in enumerate(data.get("steps", []), 1):
        step_id = insert(
            db,
            "card_steps",
            dict(
                card_id=key,
                position=pos,
                kind=text(step, "kind"),
                name=text(step, "name"),
                instructions=step.get("instructions", ""),
                required=integer(step.get("required", 1)),
                equipment_id=integer(step["equipment_id"])
                if step.get("equipment_id")
                else None,
            ),
        )
        for param in step.get("parameters", []):
            insert(
                db,
                "step_parameters",
                dict(
                    step_id=step_id,
                    name=text(param, "name"),
                    unit=text(param, "unit"),
                    target=number(param["target"]),
                    minimum=number(param["minimum"]),
                    maximum=number(param["maximum"]),
                    required=integer(param.get("required", 1)),
                ),
            )
    audit(db, actor, "Сохранена технологическая карта", "tech_cards", key)
    return card_detail(db, key)
