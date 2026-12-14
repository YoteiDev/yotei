from pydantic import BaseModel, Field

DEFAULT_PACKING_CATEGORIES = [
    "kleidung",
    "hygiene",
    "elektronik",
    "dokumente",
    "medikamente",
    "sonstiges",
]


class PackingListCreate(BaseModel):
    name: str = "Packliste"


class PackingList(BaseModel):
    id: str
    type: str = "packing_list"
    instance_id: str
    trip_id: str
    name: str
    created_at: str


class LuggageCreate(BaseModel):
    name: str


class Luggage(BaseModel):
    id: str
    type: str = "luggage"
    instance_id: str
    packing_list_id: str
    name: str
    position: int = 0


class PackingItemCreate(BaseModel):
    label: str
    category: str = "sonstiges"
    luggage_id: str | None = None
    quantity: int = Field(default=1, ge=1)
    notes: str | None = None
    tasks: list[str] = []


class PackingPassCreate(BaseModel):
    name: str


class PackingPass(BaseModel):
    id: str
    type: str = "packing_pass"
    instance_id: str
    packing_list_id: str
    name: str
    position: int = 0
    created_at: str


class PackingItemUpdate(BaseModel):
    label: str | None = None
    category: str | None = None
    luggage_id: str | None = None
    quantity: int | None = Field(default=None, ge=1)
    checked: bool | None = None
    pass_id: str | None = None
    notes: str | None = None
    tasks: list[str] | None = None


class PackingItem(BaseModel):
    id: str
    type: str = "packing_item"
    instance_id: str
    packing_list_id: str
    luggage_id: str | None = None
    label: str
    category: str
    quantity: int = 1
    checked: bool = False
    checks: dict[str, bool] = {}
    notes: str | None = None
    tasks: list[str] = []
