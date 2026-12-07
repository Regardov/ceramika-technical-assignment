"""Validated input payloads shared by the API endpoints."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, PositiveInt

LabKind = Literal["raw", "mass", "glaze", "finished"]
RecipeKind = Literal["mass", "glaze"]
RequiredFlag = Literal[0, 1]
Name = Annotated[str, Field(min_length=1, max_length=255)]
Quantity = Annotated[FiniteFloat, Field(gt=0)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    def as_data(self) -> dict:
        return self.model_dump(mode="json", exclude_unset=True)


class Login(Payload):
    login: Name
    password: Name


class PasswordChange(Payload):
    current: Name
    password: Annotated[str, Field(min_length=8, max_length=255)]


class ProductInput(Payload):
    code: Name
    name: Name
    type: Name
    format: Name
    collection: Name
    surface: Name
    status: Literal["active", "archived"] = "active"


class MaterialInput(Payload):
    name: Name
    category: Name


class EquipmentInput(Payload):
    name: Name
    kind: Name
    line: Name
    status: Name = "ready"


class ProgramInput(Payload):
    equipment_id: PositiveInt
    name: Name
    temperature: FiniteFloat | None = None
    duration: Quantity | None = None
    pressure: Annotated[FiniteFloat, Field(ge=0)] | None = None
    notes: str = ""


class OrderInput(Payload):
    code: Name
    product_id: PositiveInt
    quantity: PositiveInt
    due: date
    status: Literal["planned", "in_progress", "completed", "cancelled"] = "planned"


class RawLotInput(Payload):
    code: Name
    supplier_code: Name
    material_id: PositiveInt
    supplier: Name
    received: date
    quantity: Quantity
    unit: Name = "кг"
    location: Name


class RoleInput(Payload):
    code: Name
    name: Name


class UserInput(Payload):
    login: Name
    name: Name
    role_id: PositiveInt
    department_id: PositiveInt
    shift: Name | None = None
    password: Annotated[str, Field(min_length=8, max_length=255)] | None = None


class DepartmentInput(Payload):
    name: Name


class RecipeItem(Payload):
    material_id: PositiveInt
    share: Annotated[FiniteFloat, Field(gt=0, le=100)]
    tolerance: Annotated[FiniteFloat, Field(ge=0)] = 0


class RecipeContent(Payload):
    notes: str = ""
    components: list[RecipeItem]


class RecipeInput(RecipeContent):
    product_id: PositiveInt
    kind: RecipeKind


class StepParameter(Payload):
    name: Name
    unit: Name
    target: FiniteFloat
    minimum: FiniteFloat
    maximum: FiniteFloat
    required: RequiredFlag = 1


class CardStep(Payload):
    kind: Name
    name: Name
    instructions: str = ""
    required: RequiredFlag = 1
    equipment_id: PositiveInt | None = None
    parameters: list[StepParameter] = Field(default_factory=list)


class CardContent(Payload):
    name: Name
    steps: list[CardStep]


class CardInput(CardContent):
    product_id: PositiveInt


class BatchRawInput(Payload):
    raw_lot_id: PositiveInt
    quantity: Quantity


class BatchInput(Payload):
    order_id: PositiveInt
    code: Name
    line: Name
    quantity: PositiveInt
    raw: list[BatchRawInput] = Field(default_factory=list)
    programs: list[PositiveInt] = Field(default_factory=list)


class BatchProgramInput(Payload):
    program_id: PositiveInt


class Measurements(Payload):
    values: dict[str, FiniteFloat | None] = Field(default_factory=dict)
    comment: str = ""


class IncidentInput(Payload):
    execution_id: PositiveInt | None = None
    severity: Literal["warning", "critical"]
    description: Name


class IncidentResolution(Payload):
    resolution: Name


class LabTestInput(Payload):
    kind: LabKind
    target: PositiveInt
    type: Name
    analyst_id: PositiveInt | None = None
    appointed: datetime | None = None
    priority: Name
    comment: str = ""
    spec_ids: list[PositiveInt] | None = None

    def as_data(self) -> dict:
        return self.model_dump(mode="json", exclude_none=True)


class LabDecision(Payload):
    decision: Literal["released", "blocked"]
    comment: str = ""


class TelemetryInput(Payload):
    equipment_id: PositiveInt
    batch_id: PositiveInt | None = None
    zone: Name
    temperature: FiniteFloat
