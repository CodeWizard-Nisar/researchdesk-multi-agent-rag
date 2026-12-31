"""MCP server over the internal API: four read-only lookups the Research agent can call.

The tools call the REST API over HTTP, as a real integration would, instead of reading the data directly.

  uv run halvora-mcp                    Streamable HTTP on http://127.0.0.1:8101/mcp
  uv run halvora-mcp --transport stdio  for local clients such as Claude Desktop
"""

import argparse
import inspect
import logging
from collections.abc import Callable
from datetime import date
from typing import Annotated, Any

import httpx
import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field

from halvora_api import __version__
from halvora_api.config import Settings, get_settings
from halvora_api.models import CustomerTier, Order, ProductPrice, Sla

logger = logging.getLogger("halvora_api.mcp")

INSTRUCTIONS = """\
Live records from Halvora's internal systems: orders, customers' support tiers, current product prices
and support SLAs. Use these for facts about a specific order or customer, or for today's price. Policy
wording (refund rules, warranty terms) is in the document store, not here. All data is fake.
"""

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

ClientFactory = Callable[[], httpx.AsyncClient]


def client_factory(settings: Settings) -> ClientFactory:
    headers = {}
    if settings.internal_api_token:
        headers["Authorization"] = f"Bearer {settings.internal_api_token.get_secret_value()}"

    def make() -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=settings.internal_api_url, headers=headers, timeout=settings.internal_api_timeout_s
        )

    return make


async def _get(client: ClientFactory, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """GET from the internal API. Failures become tool errors with a short reason the model can act on."""
    params = {k: v for k, v in (params or {}).items() if v is not None}
    try:
        async with client() as http:
            response = await http.get(path, params=params)
    except httpx.TimeoutException as e:
        raise ToolError("timeout: the internal API did not answer in time; try again shortly") from e
    except httpx.HTTPError as e:
        logger.warning("internal API unreachable: %s", e)
        raise ToolError("unavailable: the internal API could not be reached") from e

    if response.status_code == 200:
        return response.json()
    try:
        body = response.json()
        reason = f"{body['code']}: {body['message']}"
    except (ValueError, KeyError, TypeError):
        reason = f"http_{response.status_code}: unexpected response from the internal API"
    if response.status_code == 422:
        reason = "invalid_argument: check the argument format"
    raise ToolError(reason)


def create_mcp_server(client: ClientFactory) -> MCPServer:
    mcp = MCPServer("halvora-internal", title="Halvora internal API", version=__version__, instructions=INSTRUCTIONS)

    def read_only_tool(title: str):
        def register(fn):
            return mcp.tool(title=title, description=inspect.cleandoc(fn.__doc__ or ""), annotations=READ_ONLY)(fn)

        return register

    @read_only_tool("Get order status")
    async def get_order_status(
        order_id: Annotated[int, Field(ge=1, description="Order number, e.g. 1042.")],
    ) -> Order:
        """Look up one order: status, items and prices paid, carrier, estimated and actual delivery dates,
        and the tracking events.

        Status is one of processing, shipped, delivered, delayed or cancelled. delivered_on is the date the
        refund window starts from.
        """
        return Order.model_validate(await _get(client, f"/orders/{order_id}"))

    @read_only_tool("Get customer tier")
    async def get_customer_tier(
        customer_id: Annotated[str, Field(description="Customer id, e.g. C-1007. Orders show the customer_id.")],
        on_date: Annotated[
            date | None,
            Field(
                description="Give the tier on this date (YYYY-MM-DD), e.g. an order's delivery date. Omit for today."
            ),
        ] = None,
    ) -> CustomerTier:
        """Find a customer's support tier (Basic, Pro or Enterprise), today or on a given date, with their full
        tier history.

        Refund terms depend on the tier on the delivery date, which can differ from today's tier.
        """
        params = {"on": on_date.isoformat() if on_date else None}
        return CustomerTier.model_validate(await _get(client, f"/customers/{customer_id}/tier", params))

    @read_only_tool("Get product price")
    async def get_product_price(
        sku: Annotated[str, Field(description="Product SKU, e.g. HV-620.")],
        on_date: Annotated[date | None, Field(description="Price on this date (YYYY-MM-DD). Omit for today.")] = None,
    ) -> ProductPrice:
        """Get a product's live price: the list price, the price a customer pays after any promotion,
        and when the promotion ends.

        Spec sheets in the document store only show the list price.
        """
        params = {"on": on_date.isoformat() if on_date else None}
        return ProductPrice.model_validate(await _get(client, f"/products/{sku}/price", params))

    @read_only_tool("Get SLA")
    async def get_sla(
        tier: Annotated[str | None, Field(description="Basic, Pro or Enterprise, for the standard targets.")] = None,
        customer_id: Annotated[
            str | None,
            Field(description="Customer id, for the targets that apply to that customer, including contract terms."),
        ] = None,
    ) -> Sla:
        """Get support targets (first response and resolution hours, channels) and refund terms.

        Pass customer_id for a specific customer: some Enterprise contracts beat the standard table, and then
        source is "contract". Pass tier for the standard table. Give exactly one of the two.
        """
        if (tier is None) == (customer_id is None):
            raise ToolError("invalid_argument: give exactly one of tier or customer_id")
        path = f"/customers/{customer_id}/sla" if customer_id else f"/sla/{tier}"
        return Sla.model_validate(await _get(client, path))

    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="Halvora internal API as an MCP server.")
    parser.add_argument("--transport", choices=("http", "stdio"), default="http")
    args = parser.parse_args()

    # One log line per HTTP call to the API is noise next to the MCP server's own logs.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = get_settings()
    server = create_mcp_server(client_factory(settings))
    if args.transport == "stdio":
        server.run("stdio")
        return

    hosts = settings.allowed_hosts()
    security = None
    if hosts:
        security = TransportSecuritySettings(
            allowed_hosts=hosts,
            allowed_origins=[f"{scheme}://{h}" for h in hosts for scheme in ("http", "https")],
        )
    app = server.streamable_http_app(
        streamable_http_path="/mcp", stateless_http=True, transport_security=security, host=settings.mcp_host
    )
    uvicorn.run(app, host=settings.mcp_host, port=settings.mcp_port)


if __name__ == "__main__":
    main()
