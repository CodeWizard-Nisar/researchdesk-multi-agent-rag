"""Write the Halvora corpus to markdown files with YAML front matter, and the company facts
(products, prices, support tiers) to data/company.json for the mock internal API.

    uv run researchdesk-corpus            # writes corpus/*.md and data/company.json
    uv run researchdesk-corpus --check    # fails if the files on disk are out of date

The output is deterministic, so the generated files are committed and reviewed like code.
"""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

import yaml

from .company import (
    COMPANY,
    PRODUCTS,
    REFUND_V1_EFFECTIVE,
    REFUND_V1_RESTOCKING_FEE_PCT,
    REFUND_V1_WINDOW_DAYS,
    REFUND_V2_EFFECTIVE,
    SUPPORT_EMAIL,
    TIERS,
)
from .documents import Doc
from .playbooks import playbooks
from .policies import all_policies
from .products import release_notes, spec_sheets

EXPECTED_DOCS = 40


def build_corpus() -> list[Doc]:
    docs = [*all_policies(), *spec_sheets(), *release_notes(), *playbooks()]
    ids = [d.id for d in docs]
    if len(set(ids)) != len(ids):
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        raise ValueError(f"duplicate document ids: {dupes}")
    if len(docs) != EXPECTED_DOCS:
        raise ValueError(f"expected {EXPECTED_DOCS} documents, built {len(docs)}")
    return docs


def render(doc: Doc) -> str:
    meta = yaml.safe_dump(doc.front_matter(), sort_keys=False, allow_unicode=True)
    return f"---\n{meta}---\n\n# {doc.title}\n\n{doc.body.rstrip()}\n"


def company_json() -> str:
    """The facts the internal API serves. Generated from the same data as the documents."""
    data = {
        "company": COMPANY,
        "support_email": SUPPORT_EMAIL,
        "products": [
            {
                "sku": p.sku,
                "name": p.name,
                "category": p.category,
                "list_price_usd": p.price_usd,
                "warranty_months": p.warranty_months,
                "firmware": p.firmware,
            }
            for p in PRODUCTS
        ],
        "tiers": [{**asdict(t), "channels": list(t.channels)} for t in TIERS],
        "refund_policy": {
            "v1": {
                "effective_date": REFUND_V1_EFFECTIVE.isoformat(),
                "window_days": REFUND_V1_WINDOW_DAYS,
                "restocking_fee_pct": REFUND_V1_RESTOCKING_FEE_PCT,
            },
            "v2": {"effective_date": REFUND_V2_EFFECTIVE.isoformat(), "window_days_by_tier": "see tiers"},
        },
    }
    return json.dumps(data, indent=2) + "\n"


def write_company_json(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(company_json(), encoding="utf-8", newline="\n")
    return path


def write_corpus(out_dir: Path) -> list[Path]:
    """Write every document and remove stale .md files, so the folder matches the corpus exactly."""
    out_dir.mkdir(parents=True, exist_ok=True)
    docs = build_corpus()
    written = []
    for doc in docs:
        path = out_dir / f"{doc.id}.md"
        path.write_text(render(doc), encoding="utf-8", newline="\n")
        written.append(path)
    keep = {p.name for p in written}
    for stale in out_dir.glob("*.md"):
        if stale.name not in keep:
            stale.unlink()
    return written


def out_of_date(out_dir: Path) -> list[str]:
    """Names of files that are missing, changed or extra compared with the generator."""
    expected = {f"{d.id}.md": render(d) for d in build_corpus()}
    on_disk = {p.name: p.read_text(encoding="utf-8") for p in out_dir.glob("*.md")} if out_dir.exists() else {}
    names = set(expected) | set(on_disk)
    return sorted(n for n in names if expected.get(n) != on_disk.get(n))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate the Halvora document corpus.")
    parser.add_argument("--out", type=Path, default=Path("corpus"), help="output folder (default: corpus)")
    parser.add_argument(
        "--data", type=Path, default=Path("data/company.json"), help="company facts for the internal API"
    )
    parser.add_argument("--check", action="store_true", help="exit 1 if the files on disk are out of date")
    args = parser.parse_args(argv)

    if args.check:
        stale = out_of_date(args.out)
        if not args.data.exists() or args.data.read_text(encoding="utf-8") != company_json():
            stale.append(str(args.data))
        if stale:
            print(f"{len(stale)} corpus file(s) out of date: {', '.join(stale)}")
            print("Run `uv run researchdesk-corpus` to regenerate them.")
            sys.exit(1)
        print(f"corpus is up to date ({EXPECTED_DOCS} documents)")
        return

    written = write_corpus(args.out)
    write_company_json(args.data)
    print(f"wrote {len(written)} documents to {args.out}/ and company facts to {args.data}")


if __name__ == "__main__":
    main()
