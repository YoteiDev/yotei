from enum import Enum

from pydantic import BaseModel, Field


class SplitMode(str, Enum):
    WHOLE = "whole"
    ITEMS = "items"


class ExpenseStatus(str, Enum):
    DRAFT = "draft"
    BOOKED = "booked"
    VOIDED = "voided"


class Split(BaseModel):
    user_id: str
    share: float = Field(default=1.0, gt=0)


DEFAULT_CATEGORIES = [
    "restaurant",
    "hotel",
    "car_rental",
    "transit",
    "activity",
    "souvenir",
    "groceries",
    "other",
]


class ExpenseCreate(BaseModel):
    title: str
    location: str | None = None
    occurred_at: str | None = None
    currency: str = "EUR"
    payer_id: str
    split_mode: SplitMode = SplitMode.ITEMS
    consumers: list[Split] | None = None
    exchange_rate: float | None = None
    status: ExpenseStatus = ExpenseStatus.DRAFT
    category: str | None = None
    labels: list[str] = []


class Expense(BaseModel):
    id: str
    type: str = "expense"
    instance_id: str
    trip_id: str
    title: str
    location: str | None = None
    occurred_at: str | None = None
    currency: str
    payer_id: str
    split_mode: SplitMode = SplitMode.ITEMS
    consumers: list[Split] | None = None
    exchange_rate: float | None = None
    status: ExpenseStatus = ExpenseStatus.DRAFT
    reverses: str | None = None
    category: str | None = None
    labels: list[str] = []
    created_by: str
    created_at: str


class ExpenseItemCreate(BaseModel):
    label: str
    amount: int = Field(gt=0)
    consumers: list[Split]


class ExpenseItem(BaseModel):
    id: str
    type: str = "expense_item"
    instance_id: str
    expense_id: str
    label: str
    amount: int
    consumers: list[Split]


class SettlementCreate(BaseModel):
    from_user: str
    to_user: str
    amount: int = Field(gt=0)
    currency: str = "EUR"
    note: str | None = None


class Settlement(BaseModel):
    id: str
    type: str = "settlement"
    instance_id: str
    trip_id: str
    from_user: str
    to_user: str
    amount: int
    currency: str
    note: str | None = None
    created_by: str
    created_at: str


class Balance(BaseModel):
    user_id: str
    paid: int
    owed: int
    balance: int


class Summary(BaseModel):
    trip_id: str
    default_currency: str
    totals: dict[str, int]
    totals_default: dict[str, int]
    totals_by_category: dict[str, dict[str, int]]
    balances: dict[str, list[Balance]]
    suggested_settlements: dict[str, list[dict]]
