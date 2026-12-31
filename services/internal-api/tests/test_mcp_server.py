import httpx
from mcp import Client

from halvora_api.mcp_server import create_mcp_server

TOOLS = {"get_order_status", "get_customer_tier", "get_product_price", "get_sla"}


async def test_lists_four_read_only_tools_with_output_schemas(mcp):
    async with Client(mcp) as client:
        tools = (await client.list_tools()).tools
    assert {t.name for t in tools} == TOOLS
    for tool in tools:
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False
        assert tool.output_schema is not None
        assert not tool.description.startswith(" "), "docstrings should be dedented"


async def test_get_order_status(mcp):
    async with Client(mcp) as client:
        result = await client.call_tool("get_order_status", {"order_id": 1042})
    assert not result.is_error
    assert result.structured_content["status"] == "delivered"
    assert result.structured_content["customer_id"] == "C-1007"


async def test_get_customer_tier_on_delivery_date(mcp, data):
    delivered = data.orders[1077].delivered_on.isoformat()
    async with Client(mcp) as client:
        result = await client.call_tool("get_customer_tier", {"customer_id": "C-1023", "on_date": delivered})
    assert result.structured_content["tier"] == "Basic"
    assert result.structured_content["current_tier"] == "Pro"


async def test_get_product_price(mcp):
    async with Client(mcp) as client:
        result = await client.call_tool("get_product_price", {"sku": "HV-620"})
    assert result.structured_content["price_usd"] == 349.0
    assert result.structured_content["promotion"] == "Winter sale"


async def test_get_sla_for_a_tier_and_for_a_contract_customer(mcp):
    async with Client(mcp) as client:
        pro = await client.call_tool("get_sla", {"tier": "Pro"})
        contract = await client.call_tool("get_sla", {"customer_id": "C-1050"})
    assert pro.structured_content["first_response_hours"] == 8
    assert contract.structured_content["source"] == "contract"
    assert contract.structured_content["refund_window_days"] == 60


async def test_get_sla_needs_exactly_one_argument(mcp):
    async with Client(mcp) as client:
        neither = await client.call_tool("get_sla", {})
        both = await client.call_tool("get_sla", {"tier": "Pro", "customer_id": "C-1007"})
    assert neither.is_error and both.is_error
    assert "exactly one" in neither.content[0].text


async def test_not_found_comes_back_as_a_tool_error(mcp):
    async with Client(mcp) as client:
        result = await client.call_tool("get_order_status", {"order_id": 99999})
    assert result.is_error
    assert result.content[0].text.endswith("order_not_found: No order with id 99999.")


async def test_invalid_argument_is_rejected_before_calling_the_api(mcp):
    async with Client(mcp) as client:
        result = await client.call_tool("get_order_status", {"order_id": 0})
    assert result.is_error


async def test_unreachable_api_is_a_clear_error():
    def broken() -> httpx.AsyncClient:
        def refuse(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused", request=request)

        return httpx.AsyncClient(transport=httpx.MockTransport(refuse), base_url="http://internal-api")

    async with Client(create_mcp_server(broken)) as client:
        result = await client.call_tool("get_order_status", {"order_id": 1042})
    assert result.is_error
    assert "unavailable: the internal API could not be reached" in result.content[0].text


async def test_token_is_forwarded(data):
    from halvora_api.api import create_app

    api = create_app(data, token="s3cret")

    def make(headers: dict[str, str]):
        def factory() -> httpx.AsyncClient:
            return httpx.AsyncClient(
                transport=httpx.ASGITransport(app=api), base_url="http://internal-api", headers=headers
            )

        return factory

    async with Client(create_mcp_server(make({}))) as client:
        denied = await client.call_tool("get_order_status", {"order_id": 1042})
    async with Client(create_mcp_server(make({"Authorization": "Bearer s3cret"}))) as client:
        allowed = await client.call_tool("get_order_status", {"order_id": 1042})
    assert denied.is_error and "unauthorized:" in denied.content[0].text
    assert not allowed.is_error
