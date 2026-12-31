"""The mock internal REST API: what a support agent's console would call.

Run it with `uv run halvora-api` (port 8100 by default).
"""

import hmac
from datetime import date
from typing import Annotated

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse

from halvora_api import __version__
from halvora_api.config import Settings, get_settings
from halvora_api.data import HalvoraData, NotFound, load_data
from halvora_api.models import Customer, CustomerTier, ErrorBody, Order, ProductPrice, Sla

ERRORS = {401: {"model": ErrorBody}, 404: {"model": ErrorBody}}
OnDate = Annotated[date | None, Query(description="Date to answer for (YYYY-MM-DD). Defaults to today.")]


def create_app(data: HalvoraData, token: str | None = None) -> FastAPI:
    app = FastAPI(
        title="Halvora internal API (mock)",
        version=__version__,
        description="Orders, customers, prices and SLAs. Fake data only.",
    )

    def require_token(authorization: Annotated[str | None, Header()] = None) -> None:
        if token and not hmac.compare_digest(authorization or "", f"Bearer {token}"):
            raise HTTPException(401, {"code": "unauthorized", "message": "Send Authorization: Bearer <token>."})

    @app.exception_handler(NotFound)
    async def not_found(_: Request, exc: NotFound) -> JSONResponse:
        return JSONResponse({"code": exc.code, "message": exc.message}, status_code=404)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        body = exc.detail if isinstance(exc.detail, dict) else {"code": "error", "message": str(exc.detail)}
        return JSONResponse(body, status_code=exc.status_code, headers=exc.headers)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "as_of": data.as_of.isoformat(), "orders": len(data.orders)}

    guarded = [Depends(require_token)]

    @app.get("/orders/{order_id}", responses=ERRORS, dependencies=guarded)
    def get_order(order_id: Annotated[int, Path(ge=1)]) -> Order:
        return data.order(order_id)

    @app.get("/customers", responses=ERRORS, dependencies=guarded)
    def find_customer(email: Annotated[str, Query(min_length=3)]) -> Customer:
        return data.customer_by_email(email)

    @app.get("/customers/{customer_id}", responses=ERRORS, dependencies=guarded)
    def get_customer(customer_id: str) -> Customer:
        return data.customer(customer_id)

    @app.get("/customers/{customer_id}/tier", responses=ERRORS, dependencies=guarded)
    def get_customer_tier(customer_id: str, on: OnDate = None) -> CustomerTier:
        return data.customer_tier(customer_id, on)

    @app.get("/customers/{customer_id}/sla", responses=ERRORS, dependencies=guarded)
    def get_customer_sla(customer_id: str) -> Sla:
        return data.customer_sla(customer_id)

    @app.get("/products/{sku}/price", responses=ERRORS, dependencies=guarded)
    def get_price(sku: str, on: OnDate = None) -> ProductPrice:
        return data.price(sku, on)

    @app.get("/sla/{tier}", responses=ERRORS, dependencies=guarded)
    def get_sla(tier: str) -> Sla:
        return data.sla(tier)

    return app


def app_from_settings(settings: Settings | None = None) -> FastAPI:
    s = settings or get_settings()
    data = load_data(s.company_json, s.as_of(), s.halvora_seed)
    token = s.internal_api_token.get_secret_value() if s.internal_api_token else None
    return create_app(data, token)


def main() -> None:
    s = get_settings()
    uvicorn.run(app_from_settings(s), host=s.api_host, port=s.api_port)


if __name__ == "__main__":
    main()
