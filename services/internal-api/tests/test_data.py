import json
from datetime import date, timedelta

import pytest
from conftest import AS_OF

from halvora_api.config import Settings
from halvora_api.data import N_CUSTOMERS, N_ORDERS, REFUND_V2_START, NotFound, build_data


def company() -> dict:
    return json.loads(Settings().company_json.read_text(encoding="utf-8"))


def test_sizes(data):
    assert len(data.customers) == N_CUSTOMERS
    assert len(data.orders) == N_ORDERS
    assert len(data.products) == 10


def test_same_seed_same_records():
    a, b = build_data(company(), AS_OF), build_data(company(), AS_OF)
    assert a.orders == b.orders
    assert a.customers == b.customers


def test_records_move_with_the_as_of_date():
    later = AS_OF + timedelta(days=30)
    moved = build_data(company(), later)
    assert moved.orders[1042].delivered_on == later - timedelta(days=20)


def test_products_and_tiers_match_the_documents(data):
    assert data.product("HV-620").list_price_usd == 399.0
    assert data.sla("Pro").refund_window_days == 30
    assert data.sla("Basic").restocking_fee_pct == 10


def test_every_email_is_fake(data):
    assert all(c.email.endswith("@example.com") for c in data.customers.values())


def test_orders_are_consistent(data):
    for o in data.orders.values():
        assert o.placed_at.date() <= AS_OF
        assert o.total_usd >= sum(i.quantity * i.unit_price_usd for i in o.items)
        times = [e.at for e in o.events]
        assert times == sorted(times), o.order_id
        if o.status == "delivered":
            assert o.delivered_on is not None and o.delivered_on <= AS_OF
        else:
            assert o.delivered_on is None
        first = data.customers[o.customer_id].tier_history[0].since
        assert first <= o.placed_at.date(), "an order can't be older than the customer"


def test_order_1042_is_a_pro_customer_inside_the_window(data):
    order = data.orders[1042]
    assert order.status == "delivered"
    assert order.delivered_on == AS_OF - timedelta(days=20)
    assert data.customer_tier(order.customer_id, order.delivered_on).tier == "Pro"


def test_order_1077_customer_upgraded_after_delivery(data):
    order = data.orders[1077]
    on_delivery = data.customer_tier(order.customer_id, order.delivered_on)
    assert on_delivery.tier == "Basic"
    assert on_delivery.current_tier == "Pro"


def test_order_1013_predates_refund_policy_v2(data):
    assert data.orders[1013].delivered_on < REFUND_V2_START


def test_order_1200_is_inside_the_contract_window_only(data):
    order = data.orders[1200]
    age = (AS_OF - order.delivered_on).days
    assert data.sla("Enterprise").refund_window_days < age <= data.customer_sla("C-1050").refund_window_days


def test_order_1105_is_delayed_past_its_estimate(data):
    order = data.orders[1105]
    assert order.status == "delayed"
    assert order.estimated_delivery < AS_OF
    assert "carrier delay" in order.events[-1].description


def test_promotion_changes_the_price_but_not_the_list_price(data):
    price = data.price("HV-620")
    assert (price.list_price_usd, price.price_usd, price.promotion) == (399.0, 349.0, "Winter sale")
    after = data.price("HV-620", price.promotion_ends + timedelta(days=1))
    assert after.price_usd == 399.0 and after.promotion is None


def test_tier_before_signup_is_not_found(data):
    with pytest.raises(NotFound):
        data.customer_tier("C-1031", date(2020, 1, 1))
