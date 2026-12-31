from datetime import timedelta

from conftest import AS_OF

from halvora_api.api import create_app


def test_health(client):
    body = client.get("/health").json()
    assert body == {"status": "ok", "as_of": "2026-12-31", "orders": 300}


def test_get_order(client):
    body = client.get("/orders/1042").json()
    assert body["customer_id"] == "C-1007"
    assert body["status"] == "delivered"
    assert body["items"][0]["sku"] == "HV-620"
    assert body["delivered_on"] == (AS_OF - timedelta(days=20)).isoformat()


def test_unknown_order_is_a_404_with_code_and_message(client):
    response = client.get("/orders/99999")
    assert response.status_code == 404
    assert response.json() == {"code": "order_not_found", "message": "No order with id 99999."}


def test_bad_order_id_is_rejected(client):
    assert client.get("/orders/abc").status_code == 422
    assert client.get("/orders/0").status_code == 422


def test_customer_lookup_by_id_and_email(client):
    by_id = client.get("/customers/c-1007").json()
    assert by_id["name"] == "Amira Haddad"
    by_email = client.get("/customers", params={"email": by_id["email"].upper()}).json()
    assert by_email["customer_id"] == "C-1007"


def test_customer_tier_on_a_date(client):
    delivered = client.get("/orders/1077").json()["delivered_on"]
    body = client.get("/customers/C-1023/tier", params={"on": delivered}).json()
    assert (body["tier"], body["current_tier"]) == ("Basic", "Pro")
    assert [p["tier"] for p in body["tier_history"]] == ["Basic", "Pro"]


def test_price_is_case_insensitive_and_shows_the_promotion(client):
    body = client.get("/products/hv-620/price").json()
    assert body["sku"] == "HV-620"
    assert (body["list_price_usd"], body["price_usd"]) == (399.0, 349.0)


def test_unknown_sku(client):
    response = client.get("/products/HV-999/price")
    assert response.status_code == 404
    assert response.json()["code"] == "product_not_found"


def test_standard_and_contract_sla(client):
    standard = client.get("/sla/enterprise").json()
    contract = client.get("/customers/C-1050/sla").json()
    assert standard["source"] == "standard" and standard["first_response_hours"] == 1
    assert contract["source"] == "contract" and contract["first_response_hours"] == 0.5
    assert contract["contract_reference"] == "ENT-2025-014"
    assert client.get("/customers/C-1051/sla").json()["source"] == "standard"


def test_unknown_tier(client):
    assert client.get("/sla/gold").json()["code"] == "tier_not_found"


def test_token_is_required_when_set(data):
    from fastapi.testclient import TestClient

    guarded = TestClient(create_app(data, token="s3cret"))
    assert guarded.get("/health").status_code == 200
    denied = guarded.get("/orders/1042")
    assert denied.status_code == 401 and denied.json()["code"] == "unauthorized"
    allowed = guarded.get("/orders/1042", headers={"Authorization": "Bearer s3cret"})
    assert allowed.status_code == 200
