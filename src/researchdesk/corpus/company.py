"""The fake company behind the corpus: Halvora, a small maker of smart home devices.

The documents and the mock internal API both read from here, so a price or a support tier
in a document always matches what the live API returns.
"""

from dataclasses import dataclass
from datetime import date

COMPANY = "Halvora"
SUPPORT_EMAIL = "support@halvora.example"


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    category: str
    price_usd: float
    warranty_months: int
    launched: date
    firmware: str
    summary: str
    specs: dict[str, str]
    in_the_box: tuple[str, ...]
    care: str


PRODUCTS: tuple[Product, ...] = (
    Product(
        sku="HV-100",
        name="Aura Smart Speaker",
        category="Audio",
        price_usd=89.00,
        warranty_months=12,
        launched=date(2024, 9, 12),
        firmware="4.2.1",
        summary="A compact speaker with a 360-degree driver and a built-in voice assistant for the Halvora app.",
        specs={
            "Drivers": "1 x 48 mm full-range, 360-degree",
            "Microphones": "4 far-field, hardware mute switch",
            "Connectivity": "Wi-Fi 6 (2.4/5 GHz), Bluetooth 5.3",
            "Power": "15 W USB-C adapter (included)",
            "Size": "98 x 98 x 112 mm, 540 g",
            "Colours": "Chalk, Graphite",
        },
        in_the_box=("Aura speaker", "USB-C cable (1.5 m)", "15 W power adapter", "Quick start card"),
        care="Wipe with a dry, soft cloth. Do not use cleaning sprays on the fabric grille.",
    ),
    Product(
        sku="HV-210",
        name="Lumen Smart Bulb (4-pack)",
        category="Lighting",
        price_usd=49.00,
        warranty_months=24,
        launched=date(2024, 3, 4),
        firmware="2.8.0",
        summary="Four E27 colour bulbs that dim, change colour and follow schedules without a separate bridge.",
        specs={
            "Brightness": "1,100 lumens (75 W equivalent)",
            "Colour": "16 million colours, 2,200-6,500 K white",
            "Connectivity": "Wi-Fi 2.4 GHz, Matter over Wi-Fi",
            "Rated life": "25,000 hours",
            "Base": "E27 (E26 version sold in North America)",
            "Power draw": "9.5 W at full brightness",
        },
        in_the_box=("4 x Lumen bulbs", "Quick start card"),
        care="Switch off and let the bulb cool for five minutes before removing it.",
    ),
    Product(
        sku="HV-320",
        name="Sentry Video Doorbell",
        category="Security",
        price_usd=149.00,
        warranty_months=24,
        launched=date(2025, 2, 18),
        firmware="5.0.3",
        summary="A battery or wired doorbell with 2K video, package detection and two-way talk.",
        specs={
            "Video": "2K (2560 x 1920), 160-degree diagonal view, HDR",
            "Night vision": "Infrared up to 6 m",
            "Power": "Rechargeable 6,000 mAh battery or 16-24 V AC doorbell wiring",
            "Battery life": "Up to 4 months at 10 events a day",
            "Weather rating": "IP65, -20 to 50 °C",
            "Storage": "Cloud (Pro plan) or local on the Hub Pro",
        },
        in_the_box=("Sentry doorbell", "Mounting plate and screws", "Wedge kit", "USB-C charging cable"),
        care="Clean the lens with a microfibre cloth. Charge the battery indoors.",
    ),
    Product(
        sku="HV-330",
        name="Sentry Indoor Camera",
        category="Security",
        price_usd=79.00,
        warranty_months=12,
        launched=date(2025, 2, 18),
        firmware="5.0.3",
        summary="A plug-in indoor camera with 2K video, a privacy shutter and pet and person detection.",
        specs={
            "Video": "2K (2560 x 1440), 130-degree view",
            "Privacy": "Motorised privacy shutter, closes when you arrive home",
            "Audio": "Two-way talk, noise cancelling",
            "Connectivity": "Wi-Fi 2.4/5 GHz",
            "Power": "5 V USB-C, 2 m cable",
            "Storage": "microSD up to 256 GB, cloud with the Pro plan",
        },
        in_the_box=("Indoor camera", "USB-C cable and adapter", "Wall mount"),
        care="For indoor use only. Keep away from direct sunlight to avoid overheating.",
    ),
    Product(
        sku="HV-450",
        name="Climate Thermostat",
        category="Climate",
        price_usd=199.00,
        warranty_months=24,
        launched=date(2024, 10, 1),
        firmware="3.4.0",
        summary="A learning thermostat that builds a schedule from your habits and reports energy use.",
        specs={
            "Display": "2.4-inch colour touch display",
            "Sensors": "Temperature, humidity, occupancy, ambient light",
            "Compatibility": "24 V heating and cooling systems, most heat pumps",
            "Connectivity": "Wi-Fi 2.4 GHz, Thread",
            "Power": "C-wire, or the included power adapter",
            "Remote sensor": "Supports up to 6 room sensors",
        },
        in_the_box=("Thermostat", "Base plate", "Trim plate", "Power adapter", "Wire labels", "Screws"),
        care="Turn off power at the breaker before installing. Professional installation is recommended.",
    ),
    Product(
        sku="HV-510",
        name="Pulse Air Purifier",
        category="Climate",
        price_usd=249.00,
        warranty_months=24,
        launched=date(2025, 5, 20),
        firmware="1.9.2",
        summary="An air purifier for rooms up to 45 m², with a HEPA H13 filter and a live air quality ring.",
        specs={
            "Room size": "Up to 45 m² (CADR 310 m³/h)",
            "Filter": "3-stage: pre-filter, HEPA H13, activated carbon",
            "Sensors": "PM2.5 laser sensor, VOC sensor",
            "Noise": "22 dB in sleep mode, 52 dB at maximum",
            "Power": "35 W",
            "Filter life": "About 12 months; the app warns at 10%",
        },
        in_the_box=("Purifier", "HEPA filter (pre-installed)", "Power cable", "Quick start card"),
        care="Vacuum the pre-filter every two weeks. Replace the main filter when the app asks.",
    ),
    Product(
        sku="HV-620",
        name="Glide Robot Vacuum",
        category="Cleaning",
        price_usd=399.00,
        warranty_months=12,
        launched=date(2025, 8, 26),
        firmware="2.1.5",
        summary="A robot vacuum with LiDAR mapping, 5,000 Pa suction and a self-empty dock.",
        specs={
            "Navigation": "LiDAR with multi-floor maps",
            "Suction": "Up to 5,000 Pa",
            "Battery": "5,200 mAh, about 150 minutes on quiet mode",
            "Dust bin": "400 ml; dock bag holds about 60 days",
            "Obstacles": "Climbs thresholds up to 20 mm",
            "Noise": "58 dB on standard mode",
        },
        in_the_box=("Robot", "Self-empty dock", "2 dust bags", "Side brush", "Power cable"),
        care="Empty the bin after each run if you do not use the dock. Clean the sensors weekly. The battery is covered for 6 months.",
    ),
    Product(
        sku="HV-700",
        name="Hub Pro",
        category="Hubs",
        price_usd=129.00,
        warranty_months=24,
        launched=date(2024, 6, 10),
        firmware="6.1.0",
        summary="The home hub that runs automations locally and stores Sentry video without a subscription.",
        specs={
            "Radios": "Wi-Fi 6, Thread border router, Zigbee 3.0, Bluetooth LE",
            "Standards": "Matter controller",
            "Storage": "64 GB built in for Sentry video (about 30 days for 2 cameras)",
            "Ethernet": "1 x Gigabit",
            "Backup": "Battery keeps automations running for 4 hours in a power cut",
            "Size": "120 x 120 x 32 mm",
        },
        in_the_box=("Hub Pro", "Ethernet cable", "Power adapter"),
        care="Keep the hub in an open space, away from metal objects, for the best range.",
    ),
    Product(
        sku="HV-810",
        name="Keyless Smart Lock",
        category="Security",
        price_usd=229.00,
        warranty_months=24,
        launched=date(2025, 11, 3),
        firmware="1.3.0",
        summary="A retrofit smart lock with a fingerprint reader, a keypad and auto-lock.",
        specs={
            "Unlock methods": "Fingerprint (up to 100), keypad codes, app, physical key",
            "Auto-lock": "Locks after 30 seconds to 10 minutes, set in the app",
            "Battery": "4 x AA, about 9 months; USB-C emergency power",
            "Connectivity": "Thread, Bluetooth LE",
            "Weather rating": "IP54 for the outdoor keypad",
            "Fits": "Doors 35-80 mm thick",
        },
        in_the_box=("Outdoor keypad", "Indoor unit", "Mounting kit", "4 x AA batteries", "2 keys"),
        care="Wipe the fingerprint reader with a dry cloth. Replace all four batteries at once.",
    ),
    Product(
        sku="HV-900",
        name="Mesh Wi-Fi Router (3-pack)",
        category="Networking",
        price_usd=299.00,
        warranty_months=24,
        launched=date(2025, 4, 8),
        firmware="7.0.4",
        summary="A tri-band Wi-Fi 6E mesh system that covers homes up to 600 m².",
        specs={
            "Wi-Fi": "Wi-Fi 6E tri-band (2.4, 5 and 6 GHz), up to 5.4 Gbps",
            "Coverage": "Up to 600 m² with three units",
            "Ports": "2 x Gigabit Ethernet per unit, 1 x 2.5 GbE WAN",
            "Security": "WPA3, automatic firmware updates, guest network",
            "Devices": "Up to 200 connected devices",
            "Parental controls": "Profiles, schedules and content filters",
        },
        in_the_box=("3 x mesh units", "3 x power adapters", "Ethernet cable"),
        care="Place units no more than two rooms apart. Avoid cupboards and the floor.",
    ),
)

PRODUCTS_BY_SKU = {p.sku: p for p in PRODUCTS}


@dataclass(frozen=True)
class Tier:
    name: str
    description: str
    first_response_hours: int
    resolution_target_hours: int
    channels: tuple[str, ...]
    refund_window_days: int  # under refund policy 2.0
    restocking_fee_pct: int  # under refund policy 2.0, for opened items


TIERS: tuple[Tier, ...] = (
    Tier(
        name="Basic",
        description="Every customer who buys a Halvora product.",
        first_response_hours=48,
        resolution_target_hours=120,
        channels=("email", "help centre"),
        refund_window_days=14,
        restocking_fee_pct=10,
    ),
    Tier(
        name="Pro",
        description="Customers with a Halvora Pro subscription ($6.99 a month).",
        first_response_hours=8,
        resolution_target_hours=48,
        channels=("email", "chat", "phone"),
        refund_window_days=30,
        restocking_fee_pct=0,
    ),
    Tier(
        name="Enterprise",
        description="Business accounts with 25 or more devices under contract.",
        first_response_hours=1,
        resolution_target_hours=8,
        channels=("email", "chat", "phone", "named account manager"),
        refund_window_days=45,
        restocking_fee_pct=0,
    ),
)

TIERS_BY_NAME = {t.name: t for t in TIERS}

# Refund policy 1.0 gave everyone the same window. 2.0 replaced it on this date.
REFUND_V1_EFFECTIVE = date(2025, 3, 1)
REFUND_V1_WINDOW_DAYS = 14
REFUND_V1_RESTOCKING_FEE_PCT = 15
REFUND_V2_EFFECTIVE = date(2026, 7, 1)
