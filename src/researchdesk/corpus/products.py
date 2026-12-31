"""Product spec sheets (10) and firmware release notes (6), built from the product data."""

from datetime import date
from textwrap import dedent

from .company import PRODUCTS, PRODUCTS_BY_SKU, Product
from .documents import Doc


def _spec_body(p: Product) -> str:
    spec_rows = "\n".join(f"| {k} | {v} |" for k, v in p.specs.items())
    box = "\n".join(f"- {item}" for item in p.in_the_box)
    lines = [
        p.summary,
        "",
        "## Overview",
        "",
        f"- **Model:** {p.sku}",
        f"- **Category:** {p.category}",
        f"- **List price:** ${p.price_usd:,.2f} (prices can change; the price service has today's price)",
        f"- **Warranty:** {p.warranty_months} months from delivery",
        f"- **Launched:** {p.launched:%B %Y}",
        f"- **Current firmware:** {p.firmware}",
        "",
        "## Technical specifications",
        "",
        "| Item | Detail |",
        "|---|---|",
        spec_rows,
        "",
        "## In the box",
        "",
        box,
        "",
        "## Setup",
        "",
        f"Install the Halvora app, tap **Add device** and scan the code on the back of the {p.name}. "
        "Setup takes about five minutes. The device updates its firmware automatically during setup, "
        "so keep it powered on until the app says it is ready.",
        "",
        "## Care and safety",
        "",
        p.care,
        "",
    ]
    return "\n".join(lines)


def spec_sheets() -> list[Doc]:
    return [
        Doc(
            id=f"spec-{p.sku.lower()}",
            title=f"{p.name} ({p.sku}) Specifications",
            department="product",
            doc_type="spec",
            product=p.sku,
            effective_date=p.launched,
            version=p.firmware,
            confidentiality="public",
            body=_spec_body(p),
        )
        for p in PRODUCTS
    ]


# (sku, release date, version, notes markdown)
_RELEASES: tuple[tuple[str, date, str, str], ...] = (
    (
        "HV-100",
        date(2026, 10, 14),
        "4.2.1",
        """
        ## New

        - Multi-room audio now groups up to 8 Aura speakers.
        - A night mode lowers the volume of answers between 22:00 and 07:00.

        ## Fixed

        - The speaker no longer drops off Wi-Fi after a router restart.
        - Timers set by voice now survive a power cut.

        ## Known issues

        - Grouping with Aura speakers on firmware older than 4.0 is not supported. Update every speaker first.
        """,
    ),
    (
        "HV-320",
        date(2026, 9, 2),
        "5.0.3",
        """
        ## New

        - Package detection now alerts when a parcel is picked up, not only when it is delivered.
        - Quick replies: choose a recorded message to play to visitors from the notification.

        ## Fixed

        - Battery drain on doorbells with more than 30 events a day is reduced by about 20%.
        - Night video no longer flickers under some porch lights.

        ## Known issues

        - Local storage on the Hub Pro needs Hub Pro firmware 6.1 or later.
        """,
    ),
    (
        "HV-620",
        date(2026, 11, 18),
        "2.1.5",
        """
        ## New

        - No-go zones can now be drawn as any shape, not only rectangles.
        - Carpet boost raises suction to 5,000 Pa automatically on rugs.

        ## Fixed

        - The robot no longer gets stuck on dark rugs that it mistook for stairs.
        - Maps of the second floor are kept after a factory reset of the dock.

        ## Known issues

        - Scheduled runs may start up to 5 minutes late when the dock is emptying.
        """,
    ),
    (
        "HV-700",
        date(2026, 8, 20),
        "6.1.0",
        """
        ## New

        - Local recording for Sentry doorbells and cameras, with no subscription.
        - Automations keep running during an internet outage and sync when it returns.

        ## Fixed

        - Thread devices reconnect faster after the hub restarts.

        ## Known issues

        - The first backup after the update can take up to an hour on hubs with full storage.
        """,
    ),
    (
        "HV-810",
        date(2026, 12, 9),
        "1.3.0",
        """
        ## New

        - Guest codes can be limited to set days and times.
        - Auto-lock now waits until the door is closed, using the door sensor.

        ## Fixed

        - Fingerprint reads are faster in cold weather.
        - Battery level in the app now matches the lock after batteries are changed.

        ## Security

        - Fixes a Bluetooth pairing issue reported through our bug bounty. Update all locks.
        """,
    ),
    (
        "HV-900",
        date(2026, 7, 29),
        "7.0.4",
        """
        ## New

        - The 6 GHz band can be used for the mesh backhaul, freeing 5 GHz for devices.
        - Parental controls add a "homework" profile that blocks games and video.

        ## Fixed

        - Devices no longer lose connection when moving between units.
        - The guest network password can contain special characters again.

        ## Known issues

        - Some older printers do not connect when WPA3-only mode is on. Use WPA2/WPA3 mixed mode.
        """,
    ),
)


def release_notes() -> list[Doc]:
    docs = []
    for sku, released, version, notes in _RELEASES:
        p = PRODUCTS_BY_SKU[sku]
        intro = (
            f"Firmware {version} for the {p.name} ({sku}) started rolling out on {released:%d %B %Y}. "
            "Devices update automatically overnight; the update reaches all devices within 7 days.\n\n"
        )
        docs.append(
            Doc(
                id=f"release-notes-{sku.lower()}-{version.replace('.', '-')}",
                title=f"{p.name} Firmware {version} Release Notes",
                department="product",
                doc_type="release_notes",
                product=sku,
                effective_date=released,
                version=version,
                confidentiality="public",
                body=intro + dedent(notes).strip() + "\n",
            )
        )
    return docs
