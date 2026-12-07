"""Production and quality reports."""

REPORTS = {
    "batches": """SELECT b.code,p.name product,b.created,b.status,
         (EXISTS(SELECT 1 FROM incidents i WHERE i.batch_id=b.id) OR EXISTS(SELECT 1 FROM deviations d JOIN executions e ON e.id=d.execution_id WHERE e.batch_id=b.id)) deviation,
         (SELECT d.decision FROM lab_decisions d JOIN lab_tests t ON t.id=d.test_id WHERE t.batch_id=b.id AND t.kind='finished' ORDER BY d.id DESC LIMIT 1) decision
         FROM batches b JOIN orders o ON o.id=b.order_id JOIN products p ON p.id=o.product_id WHERE date(b.created) BETWEEN %s AND %s""",
    "deviations": """SELECT b.code batch,s.name step,p.name parameter,p.target,d.value,
         'warning' severity,d.comment,d.created FROM deviations d
         JOIN executions e ON e.id=d.execution_id JOIN batches b ON b.id=e.batch_id JOIN card_steps s ON s.id=e.step_id
         JOIN step_parameters p ON p.id=d.parameter_id WHERE date(d.created) BETWEEN %s AND %s""",
    "recipes": """SELECT p.name product,r.kind,r.version,COUNT(*) batches,SUM(b.quantity) quantity
         FROM batches b JOIN recipes r ON r.id=b.mass_recipe_id OR r.id=b.glaze_recipe_id
         JOIN products p ON p.id=r.product_id WHERE date(b.created) BETWEEN %s AND %s GROUP BY r.id,p.name""",
    "firing": """WITH period(start_date,end_date) AS (VALUES(%s::date,%s::date))
         SELECT b.code batch,t.zone,'Температура' parameter,t.temperature value,
         p.target,ROUND((t.temperature-p.target)::numeric,1)::double precision deviation,t.recorded created FROM telemetry t JOIN batches b ON b.id=t.batch_id
         LEFT JOIN card_steps s ON s.id=(SELECT ss.id FROM card_steps ss WHERE ss.card_id=b.card_id AND ss.kind='Обжиг' ORDER BY ss.position LIMIT 1)
         LEFT JOIN step_parameters p ON p.id=(SELECT pp.id FROM step_parameters pp WHERE pp.step_id=s.id AND pp.unit='°C' ORDER BY pp.id LIMIT 1)
         CROSS JOIN period WHERE date(t.recorded) BETWEEN start_date AND end_date
         UNION ALL
         SELECT b.code,'Цикл',p.name,v.value,p.target,ROUND((v.value-p.target)::numeric,1)::double precision,e.finished
         FROM step_values v JOIN executions e ON e.id=v.execution_id
         JOIN batches b ON b.id=e.batch_id JOIN card_steps s ON s.id=e.step_id
         JOIN step_parameters p ON p.id=v.parameter_id CROSS JOIN period
         WHERE s.kind='Обжиг' AND e.status='done' AND date(e.finished) BETWEEN start_date AND end_date
         ORDER BY created DESC""",
    "blocks": """SELECT COALESCE(b.code,l.code) batch,COALESCE(p.name,m.name) product,d.created,d.comment,u.name author
         FROM lab_decisions d JOIN lab_tests t ON t.id=d.test_id JOIN users u ON u.id=d.author_id
         LEFT JOIN batches b ON b.id=t.batch_id LEFT JOIN orders o ON o.id=b.order_id
         LEFT JOIN products p ON p.id=o.product_id LEFT JOIN raw_lots l ON l.id=t.raw_lot_id
         LEFT JOIN materials m ON m.id=l.material_id
         WHERE d.decision='blocked' AND date(d.created) BETWEEN %s AND %s""",
}
