"""Response shapes shared by the REST API and the MCP tools."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Tier = Literal["Basic", "Pro", "Enterprise"]
OrderStatus = Literal["processing", "shipped", "delivered", "delayed", "cancelled"]


class OrderItem(BaseModel):
    sku: str
    name: str
    quantity: int
    unit_price_usd: float


class TrackingEvent(BaseModel):
    at: datetime
    description: str


class Order(BaseModel):
    order_id: int
    customer_id: str
    status: OrderStatus
    placed_at: datetime
    items: list[OrderItem]
    total_usd: float
    shipping: Literal["standard", "express"]
    carrier: str | None = None
    tracking_number: str | None = None
    estimated_delivery: date | None = None
    delivered_on: date | None = None
    events: list[TrackingEvent] = Field(default_factory=list)


class TierPeriod(BaseModel):
    tier: Tier
    since: date


class Customer(BaseModel):
    customer_id: str
    name: str
    email: str
    country: str
    company: str | None = None
    tier: Tier = Field(description="Tier today.")
    tier_history: list[TierPeriod] = Field(description="Every tier the customer has had, oldest first.")
    account_manager: str | None = None


class CustomerTier(BaseModel):
    customer_id: str
    name: str
    on_date: date
    tier: Tier = Field(description="Tier on on_date.")
    current_tier: Tier
    tier_history: list[TierPeriod]


class ProductPrice(BaseModel):
    sku: str
    name: str
    on_date: date
    list_price_usd: float
    price_usd: float = Field(description="Price a customer pays on on_date, after any promotion.")
    promotion: str | None = None
    promotion_ends: date | None = None


class Sla(BaseModel):
    tier: Tier
    first_response_hours: float
    resolution_target_hours: float
    channels: list[str]
    refund_window_days: int
    restocking_fee_pct: int
    source: Literal["standard", "contract"] = "standard"
    customer_id: str | None = None
    contract_reference: str | None = None


class ErrorBody(BaseModel):
    code: str
    message: str
