"""Fake records for the internal services: customers, orders, prices and contracts.

Products and the tier table come from data/company.json, which the corpus generator writes, so the
API and the documents agree. Customers and orders are generated from a fixed seed, placed relative
to an "as of" date so that "delivered 20 days ago" stays true whenever the demo runs. A handful of
records are pinned because the demo questions and the eval set depend on them.
"""

import json
import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from halvora_api.models import (
    Customer,
    CustomerTier,
    Order,
    OrderItem,
    ProductPrice,
    Sla,
    TierPeriod,
    TrackingEvent,
)

N_CUSTOMERS = 60
FIRST_CUSTOMER = 1001
FIRST_ORDER = 1001
N_ORDERS = 300
CARRIERS = ("ParcelWay", "SwiftPost", "Northline Freight")
REFUND_V2_START = date(2026, 7, 1)

FIRST_NAMES = (
    "Amira", "Daniel", "Sofia", "Hamza", "Grace", "Lucas", "Mei", "Omar", "Hannah", "Ravi",
    "Elena", "Tomás", "Aisha", "Jonas", "Chloe", "Bilal", "Nora", "Kenji", "Fatima", "Ethan",
)  # fmt: skip
LAST_NAMES = (
    "Haddad", "Okafor", "Marquez", "Qureshi", "Lindqvist", "Moreau", "Tanaka", "Farouk", "Brennan",
    "Iyer", "Novak", "Ferreira", "Siddiqui", "Becker", "Dubois", "Awan", "Kowalski", "Mensah",
)  # fmt: skip
COUNTRIES = ("United States", "United Kingdom", "Canada", "United Arab Emirates", "Pakistan", "Germany")
COMPANIES = ("Northwind Property Group", "Cedarline Hotels", "Brightpath Schools", "Harbor Co-Working")
ACCOUNT_MANAGERS = ("Priya Raman", "Marcus Hale", "Leila Nasser")


class NotFound(LookupError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    category: str
    list_price_usd: float
    warranty_months: int


@dataclass(frozen=True)
class Promotion:
    sku: str
    name: str
    price_usd: float
    starts: date
    ends: date

    def active_on(self, day: date) -> bool:
        return self.starts <= day <= self.ends


@dataclass
class HalvoraData:
    as_of: date
    products: dict[str, Product]
    tiers: dict[str, dict]
    customers: dict[str, Customer] = field(default_factory=dict)
    orders: dict[int, Order] = field(default_factory=dict)
    promotions: list[Promotion] = field(default_factory=list)
    # Enterprise contracts that beat the standard tier table, keyed by customer id.
    contracts: dict[str, dict] = field(default_factory=dict)

    # -- lookups -------------------------------------------------------------------------------

    def order(self, order_id: int) -> Order:
        try:
            return self.orders[order_id]
        except KeyError:
            raise NotFound("order_not_found", f"No order with id {order_id}.") from None

    def customer(self, customer_id: str) -> Customer:
        key = customer_id.strip().upper()
        try:
            return self.customers[key]
        except KeyError:
            raise NotFound("customer_not_found", f"No customer with id {customer_id!r}.") from None

    def customer_by_email(self, email: str) -> Customer:
        wanted = email.strip().lower()
        for c in self.customers.values():
            if c.email == wanted:
                return c
        raise NotFound("customer_not_found", "No customer with that email.")

    def product(self, sku: str) -> Product:
        key = sku.strip().upper()
        try:
            return self.products[key]
        except KeyError:
            raise NotFound("product_not_found", f"No product with SKU {sku!r}. SKUs look like HV-620.") from None

    def customer_tier(self, customer_id: str, on_date: date | None = None) -> CustomerTier:
        c = self.customer(customer_id)
        day = on_date or self.as_of
        periods = [p for p in c.tier_history if p.since <= day]
        if not periods:
            raise NotFound("not_a_customer_yet", f"{c.customer_id} became a customer on {c.tier_history[0].since}.")
        return CustomerTier(
            customer_id=c.customer_id,
            name=c.name,
            on_date=day,
            tier=periods[-1].tier,
            current_tier=c.tier,
            tier_history=c.tier_history,
        )

    def price(self, sku: str, on_date: date | None = None) -> ProductPrice:
        p = self.product(sku)
        day = on_date or self.as_of
        promo = next((x for x in self.promotions if x.sku == p.sku and x.active_on(day)), None)
        return ProductPrice(
            sku=p.sku,
            name=p.name,
            on_date=day,
            list_price_usd=p.list_price_usd,
            price_usd=promo.price_usd if promo else p.list_price_usd,
            promotion=promo.name if promo else None,
            promotion_ends=promo.ends if promo else None,
        )

    def sla(self, tier: str) -> Sla:
        key = tier.strip().capitalize()
        if key not in self.tiers:
            raise NotFound("tier_not_found", f"No tier {tier!r}. Tiers are Basic, Pro and Enterprise.")
        t = self.tiers[key]
        return Sla(
            tier=key,
            first_response_hours=t["first_response_hours"],
            resolution_target_hours=t["resolution_target_hours"],
            channels=t["channels"],
            refund_window_days=t["refund_window_days"],
            restocking_fee_pct=t["restocking_fee_pct"],
        )

    def customer_sla(self, customer_id: str) -> Sla:
        c = self.customer(customer_id)
        standard = self.sla(c.tier)
        contract = self.contracts.get(c.customer_id)
        if not contract:
            return standard.model_copy(update={"customer_id": c.customer_id})
        return standard.model_copy(update={**contract, "source": "contract", "customer_id": c.customer_id})


# -- generation --------------------------------------------------------------------------------


def _working_days_after(start: date, n: int) -> date:
    day = start
    while n > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            n -= 1
    return day


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=UTC)


def _email(name: str, n: int) -> str:
    first, last = name.lower().split(" ", 1)
    return f"{first}.{last.replace(' ', '')}{n}@example.com"


def _make_customers(rng: random.Random, as_of: date) -> dict[str, Customer]:
    customers: dict[str, Customer] = {}
    for i in range(N_CUSTOMERS):
        cid = f"C-{FIRST_CUSTOMER + i}"
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        signup = as_of - timedelta(days=rng.randint(200, 900))
        roll = rng.random()
        company = manager = None
        if roll < 0.1:
            history = [TierPeriod(tier="Enterprise", since=signup)]
            company = rng.choice(COMPANIES)
            manager = rng.choice(ACCOUNT_MANAGERS)
        elif roll < 0.25:
            history = [TierPeriod(tier="Pro", since=signup)]
        elif roll < 0.4:
            upgraded = signup + timedelta(days=rng.randint(30, (as_of - signup).days - 1))
            history = [TierPeriod(tier="Basic", since=signup), TierPeriod(tier="Pro", since=upgraded)]
        else:
            history = [TierPeriod(tier="Basic", since=signup)]
        customers[cid] = Customer(
            customer_id=cid,
            name=name,
            email=_email(name, FIRST_CUSTOMER + i),
            country=rng.choice(COUNTRIES),
            company=company,
            tier=history[-1].tier,
            tier_history=history,
            account_manager=manager,
        )
    return customers


def _pin_customers(customers: dict[str, Customer], as_of: date) -> None:
    def pin(cid: str, name: str, country: str, history: list[TierPeriod], company=None, manager=None) -> None:
        customers[cid] = Customer(
            customer_id=cid,
            name=name,
            email=_email(name, int(cid[2:])),
            country=country,
            company=company,
            tier=history[-1].tier,
            tier_history=history,
            account_manager=manager,
        )

    # Pro for over a year: the straightforward refund question on order 1042.
    pin("C-1007", "Amira Haddad", "United Arab Emirates", [TierPeriod(tier="Pro", since=as_of - timedelta(days=420))])
    # Upgraded to Pro three days ago, after order 1077 was delivered, so Basic terms apply to that order.
    pin(
        "C-1023",
        "Daniel Okafor",
        "United Kingdom",
        [
            TierPeriod(tier="Basic", since=as_of - timedelta(days=510)),
            TierPeriod(tier="Pro", since=as_of - timedelta(days=3)),
        ],
    )
    # Basic customer with an order delivered before refund policy v2 took effect.
    pin("C-1031", "Sofia Marquez", "Canada", [TierPeriod(tier="Basic", since=date(2025, 11, 2))])
    # Enterprise with a contract that beats the standard Enterprise SLA and refund window.
    pin(
        "C-1050",
        "Hannah Brennan",
        "United States",
        [TierPeriod(tier="Enterprise", since=as_of - timedelta(days=640))],
        company="Northwind Property Group",
        manager="Priya Raman",
    )
    # Enterprise on standard terms, for contrast with C-1050.
    pin(
        "C-1051",
        "Kenji Tanaka",
        "Germany",
        [TierPeriod(tier="Enterprise", since=as_of - timedelta(days=300))],
        company="Cedarline Hotels",
        manager="Marcus Hale",
    )


def _make_order(
    data: HalvoraData,
    order_id: int,
    customer_id: str,
    lines: list[tuple[str, int]],
    placed: datetime,
    shipping: str,
    carrier: str,
    *,
    cancelled: bool = False,
    delayed: bool = False,
) -> Order:
    items = []
    for sku, qty in lines:
        price = data.price(sku, placed.date())
        items.append(OrderItem(sku=sku, name=price.name, quantity=qty, unit_price_usd=price.price_usd))
    total = round(sum(i.quantity * i.unit_price_usd for i in items) + (12.0 if shipping == "express" else 0.0), 2)

    events = [TrackingEvent(at=placed, description="Order placed")]
    common = dict(order_id=order_id, customer_id=customer_id, placed_at=placed, items=items, total_usd=total)
    if cancelled:
        events.append(TrackingEvent(at=placed + timedelta(hours=3), description="Cancelled at the customer's request"))
        return Order(status="cancelled", shipping=shipping, events=events, **common)

    # Orders placed before 14:00 on a working day leave the same day.
    ship_day = placed.date()
    if placed.hour >= 14 or ship_day.weekday() >= 5:
        ship_day = _working_days_after(ship_day, 1)
    transit = (1, 2) if shipping == "express" else (3, 5)
    estimated = _working_days_after(ship_day, transit[1])
    actual = _working_days_after(ship_day, transit[0] + (order_id % (transit[1] - transit[0] + 1)))
    tracking = f"{carrier[:2].upper()}{order_id:06d}{(order_id * 7919) % 1000:03d}"
    shipped_common = dict(
        shipping=shipping, carrier=carrier, tracking_number=tracking, estimated_delivery=estimated, **common
    )

    if ship_day > data.as_of:
        return Order(status="processing", shipping=shipping, events=events, **common)
    events.append(TrackingEvent(at=_at(ship_day, 17), description=f"Left the warehouse with {carrier}"))

    if delayed:
        held = _working_days_after(ship_day, 1)
        if held <= data.as_of:
            events.append(TrackingEvent(at=_at(held, 9, 40), description="Held at regional depot: carrier delay"))
        return Order(status="delayed", events=events, **shipped_common)

    if actual > data.as_of:
        if _working_days_after(ship_day, 1) <= data.as_of:
            events.append(TrackingEvent(at=_at(_working_days_after(ship_day, 1), 6), description="In transit"))
        return Order(status="shipped", events=events, **shipped_common)

    events.append(TrackingEvent(at=_at(actual, 8, 15), description="Out for delivery"))
    events.append(TrackingEvent(at=_at(actual, 13, 30), description="Delivered"))
    return Order(status="delivered", delivered_on=actual, events=events, **shipped_common)


def _delivered_order(
    data: HalvoraData, order_id: int, customer_id: str, lines: list[tuple[str, int]], delivered: date, carrier: str
) -> Order:
    """A delivered order with an exact delivery date, for the pinned demo records."""
    ship_day = delivered - timedelta(days=3)
    while ship_day.weekday() >= 5:
        ship_day -= timedelta(days=1)
    placed = _at(ship_day, 10, 5)
    order = _make_order(data, order_id, customer_id, lines, placed, "standard", carrier)
    events = [
        TrackingEvent(at=placed, description="Order placed"),
        TrackingEvent(at=_at(ship_day, 17), description=f"Left the warehouse with {carrier}"),
        TrackingEvent(at=_at(delivered, 8, 15), description="Out for delivery"),
        TrackingEvent(at=_at(delivered, 13, 30), description="Delivered"),
    ]
    return order.model_copy(
        update={
            "status": "delivered",
            "delivered_on": delivered,
            "estimated_delivery": delivered,
            "events": events,
            "carrier": carrier,
        }
    )


def _make_orders(data: HalvoraData, rng: random.Random) -> None:
    skus = sorted(data.products)
    customer_ids = sorted(data.customers)
    for order_id in range(FIRST_ORDER, FIRST_ORDER + N_ORDERS):
        cid = rng.choice(customer_ids)
        since = data.customers[cid].tier_history[0].since
        earliest = max(since, data.as_of - timedelta(days=180))
        day = earliest + timedelta(days=rng.randint(0, max((data.as_of - earliest).days, 0)))
        placed = _at(day, rng.randint(7, 22), rng.choice((0, 10, 25, 40, 55)))
        lines = [(rng.choice(skus), 1)]
        if rng.random() < 0.25:
            extra = rng.choice(skus)
            if extra != lines[0][0]:
                lines.append((extra, 2 if extra == "HV-210" else 1))
        roll = rng.random()
        data.orders[order_id] = _make_order(
            data,
            order_id,
            cid,
            lines,
            placed,
            "express" if rng.random() < 0.2 else "standard",
            rng.choice(CARRIERS),
            cancelled=roll < 0.03,
            # Only recent orders can still be stuck; older ones have long since arrived.
            delayed=0.03 <= roll < 0.06 and (data.as_of - day).days <= 20,
        )


def _pin_orders(data: HalvoraData) -> None:
    as_of = data.as_of
    # Pro customer, robot vacuum delivered 20 days ago: inside the 30-day Pro window.
    data.orders[1042] = _delivered_order(data, 1042, "C-1007", [("HV-620", 1)], as_of - timedelta(days=20), "ParcelWay")
    # Delivered 10 days ago while the customer was still Basic: Basic terms (14 days, 10% fee) apply.
    data.orders[1077] = _delivered_order(data, 1077, "C-1023", [("HV-320", 1)], as_of - timedelta(days=10), "SwiftPost")
    # Delivered before 1 July 2026, so refund policy v1 applies (14 days, 15% fee).
    data.orders[1013] = _delivered_order(data, 1013, "C-1031", [("HV-450", 1)], date(2026, 6, 19), "ParcelWay")
    # Ten smart locks for an Enterprise contract customer, delivered 50 days ago: past the standard
    # 45-day Enterprise window, inside the contract's 60 days.
    data.orders[1200] = _delivered_order(
        data, 1200, "C-1050", [("HV-810", 10)], as_of - timedelta(days=50), "Northline Freight"
    )
    # Delayed: the estimated date passed 6 working days ago, so a carrier investigation is due.
    ship_day = as_of - timedelta(days=16)
    while ship_day.weekday() >= 5:
        ship_day -= timedelta(days=1)
    order = _make_order(
        data, 1105, "C-1051", [("HV-900", 1)], _at(ship_day, 9, 30), "standard", "SwiftPost", delayed=True
    )
    estimated = as_of
    for _ in range(6):
        estimated -= timedelta(days=1)
        while estimated.weekday() >= 5:
            estimated -= timedelta(days=1)
    data.orders[1105] = order.model_copy(update={"estimated_delivery": estimated})
    # Placed this morning, still processing.
    data.orders[1150] = _make_order(
        data, 1150, "C-1007", [("HV-210", 2), ("HV-700", 1)], _at(as_of, 6, 45), "express", "ParcelWay"
    ).model_copy(
        update={
            "status": "processing",
            "carrier": None,
            "tracking_number": None,
            "estimated_delivery": None,
            "events": [TrackingEvent(at=_at(as_of, 6, 45), description="Order placed")],
        }
    )


def build_data(company: dict, as_of: date, seed: int = 7) -> HalvoraData:
    products = {
        p["sku"]: Product(p["sku"], p["name"], p["category"], float(p["list_price_usd"]), p["warranty_months"])
        for p in company["products"]
    }
    tiers = {t["name"]: t for t in company["tiers"]}
    data = HalvoraData(as_of=as_of, products=products, tiers=tiers)
    data.promotions = [
        Promotion("HV-620", "Winter sale", 349.0, as_of - timedelta(days=5), as_of + timedelta(days=10)),
        Promotion("HV-210", "Autumn lighting offer", 39.0, as_of - timedelta(days=60), as_of - timedelta(days=40)),
    ]
    data.contracts = {
        "C-1050": {
            "first_response_hours": 0.5,
            "resolution_target_hours": 4,
            "refund_window_days": 60,
            "contract_reference": "ENT-2025-014",
        }
    }
    rng = random.Random(seed)
    data.customers = _make_customers(rng, as_of)
    _pin_customers(data.customers, as_of)
    _make_orders(data, rng)
    _pin_orders(data)
    return data


def load_data(company_json: Path, as_of: date, seed: int = 7) -> HalvoraData:
    if not company_json.exists():
        raise FileNotFoundError(f"{company_json} not found. Run `uv run researchdesk-corpus` in the repo root first.")
    return build_data(json.loads(company_json.read_text(encoding="utf-8")), as_of, seed)
