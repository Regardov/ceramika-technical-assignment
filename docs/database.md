# Модуль А · модель данных

Справочники описывают людей, материалы, продукцию и оборудование. Нормативы выделены в версии рецептур и карт. Операционные таблицы связывают заказ и партию с утверждёнными версиями и сохраняют фактические данные.

## ERD · производство и качество

```mermaid
erDiagram
    DEPARTMENTS ||--o{ USERS : includes
    ROLES ||--o{ USERS : defines
    USERS ||--o{ SESSIONS : opens
    USERS ||--o{ RECIPES : authors
    USERS ||--o{ ORDERS : authors
    PRODUCTS ||--o{ RECIPES : has
    PRODUCTS ||--o{ TECH_CARDS : has
    PRODUCTS ||--o{ ORDERS : ordered_for
    RECIPES ||--o{ RECIPE_ITEMS : contains
    MATERIALS ||--o{ RECIPE_ITEMS : included_in
    MATERIALS ||--o{ RAW_LOTS : delivered_as
    TECH_CARDS ||--o{ CARD_STEPS : defines
    EQUIPMENT |o--o{ CARD_STEPS : used_at
    CARD_STEPS ||--o{ STEP_PARAMETERS : defines
    EQUIPMENT ||--o{ EQUIPMENT_PROGRAMS : has
    ORDERS ||--o{ BATCHES : groups
    RECIPES ||--o{ BATCHES : mass_version
    RECIPES ||--o{ BATCHES : glaze_version
    TECH_CARDS ||--o{ BATCHES : follows
    RAW_LOTS ||--o{ BATCH_RAW : supplies
    BATCHES ||--o{ BATCH_RAW : consumes
    BATCHES ||--o{ BATCH_PROGRAMS : uses
    EQUIPMENT_PROGRAMS ||--o{ BATCH_PROGRAMS : assigned_to
    BATCHES ||--o{ EXECUTIONS : records
    CARD_STEPS ||--o{ EXECUTIONS : executed_as
    EXECUTIONS ||--o{ STEP_VALUES : measures
    STEP_PARAMETERS ||--o{ STEP_VALUES : measured_as
    EQUIPMENT ||--o{ TELEMETRY : sends
    BATCHES |o--o{ TELEMETRY : associated_with
    RAW_LOTS |o--o{ LAB_TESTS : checked_on
    BATCHES |o--o{ LAB_TESTS : checked_on
    USERS ||--o{ LAB_TESTS : performs
    LAB_TESTS ||--o{ LAB_RESULTS : records
    LAB_SPECS ||--o{ LAB_RESULTS : bounds
    LAB_TESTS ||--o| LAB_DECISIONS : yields
    USERS ||--o{ LAB_DECISIONS : decides
    BATCHES ||--o{ INCIDENTS : reports
    EXECUTIONS |o--o{ INCIDENTS : occurred_at
    EXECUTIONS ||--o{ DEVIATIONS : has
    STEP_PARAMETERS ||--o{ DEVIATIONS : breached
    BATCHES |o--o{ EVENTS : concerns
    USERS |o--o{ EVENTS : triggers
    EVENTS ||--o{ NOTIFICATIONS : generates
    USERS ||--o{ NOTIFICATIONS : receives
```

## Правила PostgreSQL

| Правило | Механизм |
| --- | --- |
| Одна действующая рецептура массы на продукт | Уникальный частичный индекс `active_recipe` по продукту и типу рецептуры. |
| Одна действующая рецептура глазури на продукт | Тот же индекс применяет ограничение для типа `glaze`. |
| Одна действующая карта на продукт | Уникальный частичный индекс `active_card` по продукту. |
| Доли утверждённой рецептуры обязаны дать ровно 100% | Доли хранятся в сотых долях процента. Триггер требует сумму `10000` при утверждении. |
| Заблокированное сырьё нельзя указать в составе партии | Триггеры при вставке и обновлении `batch_raw` проверяют статус сырья. |
| Для завершения партии каждый обязательный шаг должен иметь статус `done` | Триггеры защищают переход в статус `completed` и выполненные шаги закрытой партии. |

Утверждение новой версии архивирует действующую версию в той же транзакции. Уже созданная партия хранит ссылки на прежние версии. Состав и порядок операций можно обновлять в черновиках. Протокол с результатами и лабораторное решение хранятся отдельно, чтобы сохранялась история повторных проверок.
