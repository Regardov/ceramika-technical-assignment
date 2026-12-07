"""Register the production tables for the API and Alembic."""

from .accounts import AuthSession, Department, Role, User
from .catalog import Equipment, EquipmentProgram, Material, Product, RawLot
from .events import AuditEvent, Deviation, Incident, Notification
from .production import (
    Batch,
    BatchProgram,
    BatchRawLot,
    ProductionOrder,
    StepExecution,
    StepValue,
    TelemetryReading,
)
from .quality import LabDecision, LabResult, LabSpecification, LabTest
from .standards import CardStep, Recipe, RecipeItem, StepParameter, TechCard

TABLE_MODELS = {
    model.__tablename__: model
    for model in (
        Department,
        Role,
        User,
        AuthSession,
        Product,
        Material,
        RawLot,
        Equipment,
        EquipmentProgram,
        Recipe,
        RecipeItem,
        TechCard,
        CardStep,
        StepParameter,
        ProductionOrder,
        Batch,
        BatchProgram,
        BatchRawLot,
        StepExecution,
        StepValue,
        TelemetryReading,
        LabSpecification,
        LabTest,
        LabResult,
        LabDecision,
        Incident,
        Deviation,
        AuditEvent,
        Notification,
    )
}
