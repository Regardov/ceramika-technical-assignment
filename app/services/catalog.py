"""Reference data and catalog changes."""

from app.database import entity, insert, one, rows, update

from .audit import audit, list_events
from .auth import hash_password
from .production import BATCH_QUERY
from .validation import integer, number, require, text

CATALOGS = {
    "products": ("code", "name", "type", "format", "collection", "surface", "status"),
    "materials": ("name", "category"),
    "equipment": ("name", "kind", "line", "status"),
    "roles": ("code", "name"),
    "departments": ("name",),
    "raw_lots": (
        "code",
        "supplier_code",
        "material_id",
        "supplier",
        "received",
        "quantity",
        "unit",
        "location",
    ),
    "orders": ("code", "product_id", "quantity", "due", "status"),
    "equipment_programs": (
        "equipment_id",
        "name",
        "temperature",
        "duration",
        "pressure",
        "notes",
    ),
}


LISTS = {
    "raw_lots": """SELECT l.*, m.name material FROM raw_lots l JOIN materials m ON m.id=l.material_id""",
    "products": """SELECT p.*,(SELECT version FROM recipes WHERE product_id=p.id AND kind='mass' AND status='active') mass,
        (SELECT version FROM recipes WHERE product_id=p.id AND kind='glaze' AND status='active') glaze,
        (SELECT version FROM tech_cards WHERE product_id=p.id AND status='active') card FROM products p""",
    "recipes": "SELECT r.*,p.name product,u.name author FROM recipes r JOIN products p ON p.id=r.product_id JOIN users u ON u.id=r.author_id",
    "tech_cards": "SELECT c.*,p.name product FROM tech_cards c JOIN products p ON p.id=c.product_id",
    "orders": "SELECT o.*,p.name product FROM orders o JOIN products p ON p.id=o.product_id",
    "equipment_programs": "SELECT p.*,e.name equipment,e.line,q.id assigned FROM equipment_programs p JOIN equipment e ON e.id=p.equipment_id LEFT JOIN (SELECT MIN(program_id) id FROM batch_programs GROUP BY program_id) q ON q.id=p.id",
    "incidents": "SELECT i.*,b.code batch,u.name author FROM incidents i JOIN batches b ON b.id=i.batch_id JOIN users u ON u.id=i.author_id",
    "users": """SELECT u.id,u.login,u.name,u.role_id,u.department_id,u.shift,r.name role,d.name department
        FROM users u JOIN roles r ON r.id=u.role_id JOIN departments d ON d.id=u.department_id""",
}


def write_catalog(db, group, key, data, actor):
    result = {}
    for field in CATALOGS[group]:
        if field not in data:
            continue
        if field in ("product_id", "equipment_id", "material_id") or (
            field == "quantity" and group == "orders"
        ):
            result[field] = integer(data[field])
        elif field in ("temperature", "duration", "pressure", "quantity"):
            result[field] = None if data[field] in ("", None) else number(data[field])
        elif field == "notes":
            result[field] = str(data[field])
        else:
            result[field] = text(data, field)
    if key:
        record = entity(db, group, key)
        if group == "roles":
            require(
                record["code"] == result["code"],
                "Код роли после создания менять нельзя.",
            )
        if group == "raw_lots":
            require(
                record["material_id"] == result["material_id"]
                or record["status"] == "pending",
                "Нельзя менять материал сырья после решения лаборатории.",
            )
        if group == "orders":
            require(
                not result
                or not one(db, "SELECT id FROM batches WHERE order_id=%s", (key,)),
                "По заказу уже сформированы партии.",
            )
        if group == "equipment_programs":
            require(
                not one(
                    db,
                    "SELECT batch_id FROM batch_programs WHERE program_id=%s",
                    (key,),
                ),
                "Создайте новую программу. Эта версия назначена партии.",
            )
        update(db, group, key, result)
    else:
        if group == "orders":
            result["author_id"] = actor
            require(
                entity(db, "products", result["product_id"])["status"] == "active",
                "Продукт в архиве.",
            )
        key = insert(db, group, result)
    audit(
        db, actor, "Запись справочника сохранена", group, key, result.get("status", "")
    )
    return entity(db, group, key)


def catalog_list(db, group):
    sql = LISTS.get(group, f"SELECT * FROM {group}")
    return rows(db, f"SELECT * FROM ({sql}) ORDER BY id DESC")


def catalog_detail(db, group, key):
    if group == "users":
        record = one(db, LISTS[group] + " WHERE u.id=%s", (key,))
        require(record, "Запись не найдена.", 404)
        return record

    record = entity(db, group, key)
    record["history"] = list_events(db, table=group, key=key)
    if group == "products":
        record["related"] = {
            "recipes": rows(db, LISTS["recipes"] + " WHERE r.product_id=%s", (key,)),
            "cards": rows(db, LISTS["tech_cards"] + " WHERE c.product_id=%s", (key,)),
            "batches": rows(db, BATCH_QUERY + " WHERE p.id=%s", (key,)),
        }
    return record


def delete_catalog(db, group, key, actor):
    require(key, "Укажите запись.")
    if group == "products":
        return write_catalog(db, group, key, {"status": "archived"}, actor)
    entity(db, group, key)
    db.execute(f"DELETE FROM {group} WHERE id=%s", (key,))
    audit(db, actor, "Запись удалена", group, key)
    return {}


def write_user(db, user_id, data, actor):
    fields = {
        "login": text(data, "login"),
        "name": text(data, "name"),
        "role_id": integer(data["role_id"]),
        "department_id": integer(data["department_id"]),
        "shift": data.get("shift"),
    }
    password = data.get("password")
    if password:
        require(len(password) >= 8, "Пароль должен содержать минимум 8 символов.")
        fields["password_hash"] = hash_password(password)
    if user_id:
        entity(db, "users", user_id)
        update(db, "users", user_id, fields)
        db.execute("DELETE FROM sessions WHERE user_id=%s", (user_id,))
    else:
        require("password_hash" in fields, "Введите пароль.")
        user_id = insert(db, "users", fields)
    audit(db, actor, "Пользователь сохранён", "users", user_id)
    return one(db, LISTS["users"] + " WHERE u.id=%s", (user_id,))


def delete_user(db, user_id, actor):
    require(user_id and user_id != actor, "Текущую учётную запись нельзя удалить.")
    entity(db, "users", user_id)
    db.execute("DELETE FROM users WHERE id=%s", (user_id,))
    audit(db, actor, "Пользователь удалён", "users", user_id)
    return {}
