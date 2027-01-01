"""Write the web API's OpenAPI schema to web/openapi.json. The React app's types are generated
from that file, so a change to the API's models shows up as a type error in the app.

    uv run researchdesk-openapi            # writes web/openapi.json
    uv run researchdesk-openapi --check    # fails if web/openapi.json is out of date

Then, in web/: `npm run types` regenerates src/api/schema.d.ts from it.
"""

import argparse
import json
import sys
from pathlib import Path

from ..agents.pipeline import AnswerResult, OnEvent
from ..config import Settings
from .app import create_app
from .runs import RunStore


class _NoBackend:
    """The schema does not depend on the agents, so none are loaded."""

    async def ask(self, question: str, on_event: OnEvent | None = None) -> AnswerResult:
        raise NotImplementedError

    def console_url(self, session_id: str) -> str:
        raise NotImplementedError

    def agents_ready(self) -> bool:
        return False

    async def mcp_reachable(self) -> bool:
        return False


def openapi_json() -> str:
    app = create_app(Settings(), _NoBackend(), store=RunStore(None))
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Write the web API's OpenAPI schema for the React app.")
    parser.add_argument("--out", type=Path, default=Path("web/openapi.json"), help="default: web/openapi.json")
    parser.add_argument("--check", action="store_true", help="exit 1 if the file on disk is out of date")
    args = parser.parse_args(argv)

    expected = openapi_json()
    if args.check:
        if not args.out.exists() or args.out.read_text(encoding="utf-8") != expected:
            print(f"{args.out} is out of date. Run `uv run researchdesk-openapi`, then `npm run types` in web/.")
            sys.exit(1)
        print(f"{args.out} is up to date")
        return

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(expected, encoding="utf-8", newline="\n")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
