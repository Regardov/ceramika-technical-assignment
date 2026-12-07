"""Fictional production data used by the demo startup."""

from datetime import date, timedelta

from app.database import insert, rows

from .audit import audit
from .auth import hash_password
from .laboratory import create_test, lab_action
from .production import create_batch, launch_batch, run_step
from .standards import card_write, publish, recipe_write


def seed(db, password):
    if db.execute("SELECT 1 FROM roles LIMIT 1").fetchone():
        return

    users, products, materials, raw_lots, lines = seed_reference_data(db, password)
    for lot_id in raw_lots[:4]:
        qualify_lot(db, users["lab"], "raw", lot_id)
    qualify_lot(db, users["lab"], "raw", raw_lots[4], "blocked")
    orders = seed_production_standards(
        db, users["technologist"], products, materials, lines
    )
    seed_production_examples(db, users, raw_lots, lines, orders)


def seed_reference_data(db, password):
    departments = [
        insert(db, "departments", {"name": name})
        for name in (
            "Технологический отдел",
            "Производственный цех",
            "Лаборатория",
            "ИТ-служба",
        )
    ]
    users = {}
    for role, label, login, name, department in (
        ("technologist", "Технолог", "tech", "Анна Соколова", 1),
        ("operator", "Оператор линии", "operator", "Илья Орлов", 2),
        ("lab", "Лаборант", "lab", "Мария Белова", 3),
        ("admin", "Администратор", "admin", "Алексей Волков", 4),
        ("manager", "Мастер смены", "master", "Денис Власов", 2),
    ):
        role_id = insert(db, "roles", dict(code=role, name=label))
        users[role] = insert(
            db,
            "users",
            dict(
                login=login,
                password_hash=hash_password(password),
                name=name,
                role_id=role_id,
                department_id=departments[department - 1],
                shift="Смена А" if department == 2 else None,
            ),
        )
    products = (
        ("CL-6060", "Сланец графит", "Керамогранит", "600 × 600", "Сланец", "Матовая"),
        (
            "SA-3060",
            "Песчаник светлый",
            "Глазурованная плитка",
            "300 × 600",
            "Песчаник",
            "Сатиновая",
        ),
    )
    product_ids = [
        insert(
            db,
            "products",
            dict(
                code=code,
                name=name,
                type=kind,
                format=size,
                collection=collection,
                surface=surface,
            ),
        )
        for code, name, kind, size, collection, surface in products
    ]
    materials = (
        ("Глина ПЛ-1", "Глина"),
        ("Каолин КА-2", "Каолин"),
        ("Фритта ФР-12", "Фритта"),
        ("Пигмент ПГ-4", "Пигмент"),
    )
    material_ids = [
        insert(db, "materials", {"name": name, "category": category})
        for name, category in materials
    ]
    raw_lots = []
    for i, material in enumerate((1, 2, 3, 4, 1, 2), 1):
        lot_id = insert(
            db,
            "raw_lots",
            dict(
                code=f"СЫР-{260 + i}",
                supplier_code=f"SUP-{421 + i}",
                material_id=material_ids[material - 1],
                supplier="УралМинерал" if material < 3 else "КерамСырьё",
                received=(date.today() - timedelta(days=7 - i)).isoformat(),
                quantity=1000 + 150 * i,
                location=f"Склад А / {i}",
            ),
        )
        raw_lots.append(lot_id)
    lines = []
    for line in (1, 2):
        equipment = []
        programs = []
        for name in ("Пресс", "Сушилка", "Печь"):
            equipment_id = insert(
                db,
                "equipment",
                dict(name=f"{name} {line:02}", kind=name, line=f"Линия {line:02}"),
            )
            equipment.append(equipment_id)
            program_id = insert(
                db,
                "equipment_programs",
                dict(
                    equipment_id=equipment_id,
                    name=f"{name} · профиль {line:02}",
                    temperature={"Пресс": None, "Сушилка": 175, "Печь": 1120}[name],
                    duration={"Пресс": 4, "Сушилка": 45, "Печь": 38}[name],
                    pressure=320 if name == "Пресс" else None,
                ),
            )
            programs.append(program_id)
        lines.append((f"Линия {line:02}", equipment, programs))
    for kind, name, unit, low, high in (
        ("raw", "Влажность", "%", 3, 8),
        ("raw", "Остаток на сите", "%", 0, 2),
        ("mass", "Влажность массы", "%", 5, 7),
        ("mass", "Плотность", "г/см³", 1.65, 1.95),
        ("glaze", "Вязкость", "с", 23, 33),
        ("glaze", "Плотность", "г/см³", 1.45, 1.7),
        ("finished", "Водопоглощение", "%", 0, 0.5),
        ("finished", "Отклонение размера", "мм", -0.5, 0.5),
        ("finished", "Прочность", "МПа", 32, 65),
    ):
        insert(
            db,
            "lab_specs",
            dict(kind=kind, name=name, unit=unit, minimum=low, maximum=high),
        )

    return users, product_ids, material_ids, raw_lots, lines


def seed_production_standards(db, technologist, products, materials, lines):
    orders = []
    for p, (product_id, (_, equipment_ids, _)) in enumerate(zip(products, lines), 1):
        mass_share = 65 if p == 1 else 60
        for kind, component_ids, share in (
            ("mass", materials[:2], mass_share),
            ("glaze", materials[2:], 90),
        ):
            recipe = recipe_write(
                db,
                None,
                dict(
                    product_id=product_id,
                    kind=kind,
                    notes="Демонстрационная рецептура",
                    components=[
                        dict(material_id=material_id, share=percent, tolerance=1)
                        for material_id, percent in zip(
                            component_ids, (share, 100 - share)
                        )
                    ],
                ),
                technologist,
            )
            publish(db, "recipes", recipe["id"], "approve", technologist)
        steps = [
            (
                "Смешивание",
                "Подготовка массы",
                "Проверьте допуск сырья. Загрузите компоненты по порядку рецептуры. Снимите показание влажности.",
                None,
                [parameter("Влажность", "%", 6, 5, 7)],
            ),
            (
                "Формование",
                "Прессование",
                "Установите матрицу нужного формата и запишите рабочее давление пресса.",
                1,
                [parameter("Давление", "бар", 320, 300, 340)],
            ),
            (
                "Сушка",
                "Сушка плитки",
                "Проверьте температуру сушилки и остаточную влажность заготовки.",
                2,
                [
                    parameter("Температура", "°C", 175, 165, 185),
                    parameter("Влажность", "%", 1, 0, 2),
                ],
            ),
            (
                "Глазурование",
                "Нанесение глазури",
                "Проверьте вязкость глазури и равномерность покрытия.",
                None,
                [parameter("Вязкость", "с", 28, 23, 33)],
            ),
            (
                "Обжиг",
                "Обжиг плитки",
                "Проверьте температуру в зонах печи и длительность цикла. Зафиксируйте фактические значения.",
                3,
                [
                    parameter("Температура", "°C", 1120, 1100, 1140),
                    parameter("Длительность", "мин", 38, 34, 42),
                ],
            ),
            (
                "Контроль",
                "Осмотр перед лабораторией",
                "Осмотрите контрольную выборку. После завершения партия поступит в лабораторию.",
                None,
                [
                    parameter(
                        "Размер образца",
                        "мм",
                        600 if p == 1 else 300,
                        599.5 if p == 1 else 299.5,
                        600.5 if p == 1 else 300.5,
                    )
                ],
            ),
        ]
        card = card_write(
            db,
            None,
            dict(
                product_id=product_id,
                name="Маршрут производства плитки",
                steps=[
                    dict(
                        kind=kind,
                        name=name,
                        instructions=instructions,
                        equipment_id=equipment_ids[equipment - 1]
                        if equipment
                        else None,
                        parameters=parameters,
                    )
                    for kind, name, instructions, equipment, parameters in steps
                ],
            ),
            technologist,
        )
        publish(db, "tech_cards", card["id"], "approve", technologist)
        order_id = insert(
            db,
            "orders",
            dict(
                code=f"ЗК-{2026 + p}",
                product_id=product_id,
                quantity=6000,
                due=(date.today() + timedelta(days=4 + p)).isoformat(),
                author_id=technologist,
            ),
        )
        orders.append(order_id)
    return orders


def seed_production_examples(db, users, raw_lots, lines, orders):
    def example(code, line_index, steps, deviations=()):
        line, _, programs = lines[line_index]
        return seed_batch(
            db,
            users,
            code,
            orders[line_index],
            line,
            programs,
            raw_lots,
            steps,
            deviations,
        )

    complete = example("ПР-26041", 1, 6)
    qualify_lot(db, users["lab"], "finished", complete)
    example("ПР-26042", 0, 6, deviations=(1, 2))
    intermediate = example("ПР-26043", 1, 1)
    qualify_lot(db, users["lab"], "mass", intermediate)
    firing = example("ПР-26044", 0, 4)
    qualify_lot(db, users["lab"], "glaze", firing)
    example("ПР-26045", 1, None)
    failed = example("ПР-26046", 0, 6)
    qualify_lot(db, users["lab"], "finished", failed, "blocked")
    first = rows(
        db,
        "SELECT id FROM executions WHERE batch_id=%s AND status='running'",
        (firing,),
    )[0]["id"]
    incident = insert(
        db,
        "incidents",
        dict(
            batch_id=firing,
            execution_id=first,
            author_id=users["operator"],
            severity="warning",
            description="Проверить показание датчика во второй зоне печи.",
        ),
    )
    audit(
        db,
        users["operator"],
        "Предупреждение",
        "incidents",
        incident,
        "Проверить датчик зоны 2",
        firing,
        alert=True,
    )
    for tick in range(12):
        for zone in range(1, 4):
            db.execute(
                """INSERT INTO telemetry(equipment_id,batch_id,zone,temperature,recorded)
                VALUES(%s,%s,%s,%s,CURRENT_TIMESTAMP - %s * INTERVAL '1 second')""",
                (
                    lines[0][1][2],
                    firing,
                    f"Зона {zone}",
                    1110 + zone * 4 + (tick % 5 - 2) * 1.2,
                    (12 - tick) * 5,
                ),
            )


def qualify_lot(db, analyst, kind, key, decision="released"):
    candidate = create_test(
        db, dict(kind=kind, target=key, type="Основное", priority="Обычный"), analyst
    )
    values = {
        str(p["id"]): (p["minimum"] + p["maximum"]) / 2 for p in candidate["parameters"]
    }
    if decision == "blocked":
        p = candidate["parameters"][0]
        values[str(p["id"])] = p["maximum"] + 1
    lab_action(db, candidate["id"], "finish", {"values": values}, analyst)
    lab_action(
        db,
        candidate["id"],
        "decide",
        {
            "decision": decision,
            "comment": "Обнаружено отклонение от лабораторного допуска"
            if decision == "blocked"
            else "",
        },
        analyst,
    )


def parameter(name, unit, target, minimum, maximum):
    return dict(name=name, unit=unit, target=target, minimum=minimum, maximum=maximum)


def seed_batch(db, users, code, order_id, line, programs, raw_lots, steps, deviations):
    materials = [
        {"raw_lot_id": lot_id, "quantity": quantity}
        for lot_id, quantity in zip(raw_lots, (90, 40, 22, 4))
    ]
    row = create_batch(
        db,
        dict(
            code=code,
            order_id=order_id,
            line=line,
            quantity=1200,
            raw=materials,
            programs=programs,
        ),
        users["technologist"],
    )
    batch_id = row["id"]
    if steps is None:
        return batch_id
    launch_batch(db, batch_id, users["technologist"])
    for position, step in enumerate(row["steps"]):
        if position > steps:
            break
        run_step(db, batch_id, step["id"], "start", {}, users["operator"])
        if position < steps:
            values = {str(param["id"]): param["target"] for param in step["parameters"]}
            measurements = {"values": values}
            if position in deviations:
                parameter = step["parameters"][0]
                values[str(parameter["id"])] = parameter["maximum"] + 1
                measurements["comment"] = "Зафиксирован выход за пределы допуска."
            run_step(
                db, batch_id, step["id"], "finish", measurements, users["operator"]
            )
    return batch_id
