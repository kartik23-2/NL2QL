"""Deterministic synthetic dataset generator for RetailPulse."""

import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from faker import Faker

REGIONS: list[tuple[str, str]] = [
    ("Maharashtra", "India"),
    ("Karnataka", "India"),
    ("Delhi NCR", "India"),
    ("Tamil Nadu", "India"),
    ("Telangana", "India"),
    ("Gujarat", "India"),
    ("California", "United States"),
    ("New York", "United States"),
    ("Texas", "United States"),
    ("Washington", "United States"),
    ("Illinois", "United States"),
    ("Massachusetts", "United States"),
    ("London", "United Kingdom"),
    ("Manchester", "United Kingdom"),
    ("Scotland", "United Kingdom"),
    ("Bavaria", "Germany"),
    ("Berlin", "Germany"),
    ("North Rhine-Westphalia", "Germany"),
    ("Singapore Central", "Singapore"),
    ("Ontario", "Canada"),
    ("British Columbia", "Canada"),
    ("Quebec", "Canada"),
    ("New South Wales", "Australia"),
    ("Victoria", "Australia"),
    ("Tokyo", "Japan"),
]

CATEGORIES: list[str] = [
    "Electronics",
    "Furniture",
    "Home & Kitchen",
    "Apparel",
    "Footwear",
    "Beauty & Personal Care",
    "Sports & Fitness",
    "Books & Media",
    "Office Supplies",
    "Toys & Games",
    "Grocery & Gourmet",
    "Automotive",
    "Garden & Outdoor",
    "Health & Wellness",
    "Pet Supplies",
    "Jewelry & Watches",
    "Luggage & Travel",
    "Musical Instruments",
    "Baby Products",
    "Smart Home",
]

SEGMENTS = ("Consumer", "SMB", "Enterprise", "Premium")
SEGMENT_WEIGHTS = (0.50, 0.22, 0.13, 0.15)
CHANNELS = ("web", "mobile_app", "marketplace", "b2b_direct")
CHANNEL_WEIGHTS = (0.42, 0.34, 0.16, 0.08)
PAYMENT_METHODS = ("card", "upi", "bank_transfer", "wallet")
RETURN_REASONS = (
    "Defective item",
    "Wrong size or fit",
    "Damaged in transit",
    "Not as described",
    "Customer changed mind",
)


@dataclass(frozen=True)
class RetailPulseDataset:
    """Container of all generated RetailPulse table rows."""

    regions: list[tuple[Any, ...]]
    categories: list[tuple[Any, ...]]
    suppliers: list[tuple[Any, ...]]
    customers: list[tuple[Any, ...]]
    products: list[tuple[Any, ...]]
    orders: list[tuple[Any, ...]]
    order_items: list[tuple[Any, ...]]
    payments: list[tuple[Any, ...]]
    returns: list[tuple[Any, ...]]
    inventory_snapshots: list[tuple[Any, ...]]


def _pick_order_date(rng: random.Random, start_dt: datetime, total_days: int) -> datetime:
    """Sample an order timestamp with intentional Q4 (Nov-Dec) seasonality."""
    for _ in range(5):
        day_offset = rng.randint(0, total_days - 1)
        candidate = start_dt + timedelta(
            days=day_offset,
            hours=rng.randint(8, 22),
            minutes=rng.randint(0, 59),
        )
        # Boost Nov-Dec acceptance probability for realistic Q4 spike.
        if candidate.month in (11, 12) or rng.random() < 0.72:
            return candidate
    return start_dt + timedelta(days=rng.randint(0, total_days - 1), hours=14)


def generate_retail_pulse(
    seed: int = 42,
    scale: float = 1.0,
    reference_end_date: date = date(2026, 12, 1),
) -> RetailPulseDataset:
    """Generate deterministic RetailPulse data with realistic business patterns.

    Scale=1.0 creates ~10k customers, 500 products, 50k orders, ~150k order items,
    50k payments, ~7.5k+ returns, and 20k+ inventory snapshots.
    """
    if scale <= 0:
        raise ValueError("scale must be positive")

    fake = Faker()
    Faker.seed(seed)
    rng = random.Random(seed)

    num_customers = max(50, int(10_000 * scale))
    num_products = max(40, int(500 * scale))
    num_suppliers = max(10, int(50 * scale))
    num_orders = max(200, int(50_000 * scale))
    snapshot_weeks = 40

    regions = [
        (idx + 1, region_name, country)
        for idx, (region_name, country) in enumerate(REGIONS)
    ]
    categories = [
        (idx + 1, category_name)
        for idx, category_name in enumerate(CATEGORIES)
    ]
    suppliers = [(idx + 1, f"{fake.company()} Supply") for idx in range(num_suppliers)]

    # Build customers; dedicate ~15% as high-repeat loyal customers.
    customers: list[tuple[Any, ...]] = []
    customer_region_map: dict[int, int] = {}
    loyal_customer_ids: list[int] = []
    cust_start = datetime(2024, 1, 1)
    for cid in range(1, num_customers + 1):
        region_id = rng.randint(1, len(regions))
        segment = rng.choices(SEGMENTS, weights=SEGMENT_WEIGHTS, k=1)[0]
        created_at = cust_start + timedelta(days=rng.randint(0, 680))
        first = fake.first_name()
        last = fake.last_name()
        email = f"{first.lower()}.{last.lower()}.{cid}@retailpulse.example"
        customers.append((cid, first, last, email, region_id, created_at, segment))
        customer_region_map[cid] = region_id
        if rng.random() < 0.15 or segment == "Premium":
            loyal_customer_ids.append(cid)

    # Build products; Grocery/Office Supplies carry lower margin, Electronics higher price.
    products: list[tuple[Any, ...]] = []
    product_price_map: dict[int, tuple[float, int]] = {}
    for pid in range(1, num_products + 1):
        cat_id = ((pid - 1) % len(categories)) + 1
        cat_name = CATEGORIES[cat_id - 1]
        supplier_id = rng.randint(1, num_suppliers)
        if cat_name == "Electronics":
            list_price = round(rng.uniform(120.0, 1800.0), 2)
            margin_ratio = rng.uniform(0.24, 0.38)
        elif cat_name == "Furniture":
            list_price = round(rng.uniform(180.0, 1400.0), 2)
            margin_ratio = rng.uniform(0.28, 0.42)
        elif cat_name == "Grocery & Gourmet":
            # Intentional high-volume, low-margin category.
            list_price = round(rng.uniform(15.0, 85.0), 2)
            margin_ratio = rng.uniform(0.08, 0.14)
        else:
            list_price = round(rng.uniform(25.0, 450.0), 2)
            margin_ratio = rng.uniform(0.22, 0.45)

        unit_cost = round(list_price * (1.0 - margin_ratio), 2)
        active = rng.random() < 0.94
        product_name = f"{cat_name.split()[0]} {fake.word().title()} Model-{pid:03d}"
        products.append((pid, product_name, cat_id, supplier_id, unit_cost, list_price, active))
        product_price_map[pid] = (list_price, cat_id)

    electronics_pids = [pid for pid, (_, cid) in product_price_map.items() if cid == 1]
    all_pids = list(product_price_map.keys())

    start_dt = datetime(reference_end_date.year - 1, 1, 1)
    total_days = max(30, (reference_end_date - start_dt.date()).days)

    orders: list[tuple[Any, ...]] = []
    order_items: list[tuple[Any, ...]] = []
    payments: list[tuple[Any, ...]] = []
    returns: list[tuple[Any, ...]] = []

    item_id = 1
    return_id = 1

    for oid in range(1, num_orders + 1):
        if loyal_customer_ids and rng.random() < 0.45:
            cid = rng.choice(loyal_customer_ids)
        else:
            cid = rng.randint(1, num_customers)

        order_dt = _pick_order_date(rng, start_dt, total_days)
        status_roll = rng.random()
        if status_roll < 0.84:
            status = "completed"
        elif status_roll < 0.93:
            status = "shipped"
        else:
            status = "cancelled"

        channel = rng.choices(CHANNELS, weights=CHANNEL_WEIGHTS, k=1)[0]
        shipping = round(rng.choice([0.0, 49.0, 99.0, 149.0]), 2)

        num_lines = rng.choices([1, 2, 3, 4, 5], weights=[0.18, 0.25, 0.30, 0.17, 0.10], k=1)[0]
        order_subtotal = 0.0
        order_discount_total = 0.0

        for _ in range(num_lines):
            # Electronics sells heavily in Q4.
            if electronics_pids and order_dt.month in (11, 12) and rng.random() < 0.25:
                pid = rng.choice(electronics_pids)
            else:
                pid = rng.choice(all_pids)

            list_price, cat_id = product_price_map[pid]
            qty = rng.choices([1, 2, 3, 4], weights=[0.65, 0.22, 0.09, 0.04], k=1)[0]
            promo_rate = rng.choice([0.0, 0.0, 0.05, 0.10, 0.15])
            line_gross = list_price * qty
            line_disc = round(line_gross * promo_rate, 2)
            order_subtotal += line_gross - line_disc
            order_discount_total += line_disc

            order_items.append((item_id, oid, pid, qty, list_price, line_disc))

            # Intentional pattern: Region 3 (Delhi NCR) and Apparel (cat 4) have higher returns.
            region_id = customer_region_map[cid]
            return_prob = 0.045
            if region_id == 3:
                return_prob += 0.08
            if cat_id == 4:
                return_prob += 0.05

            if status == "completed" and rng.random() < return_prob:
                ret_qty = rng.randint(1, qty)
                unit_net = (line_gross - line_disc) / qty
                refund = round(unit_net * ret_qty, 2)
                ret_dt = order_dt + timedelta(days=rng.randint(2, 21))
                if ret_dt.date() <= reference_end_date:
                    returns.append(
                        (return_id, item_id, ret_dt, ret_qty, refund, rng.choice(RETURN_REASONS))
                    )
                    return_id += 1

            item_id += 1

        tax = round(order_subtotal * 0.12, 2)
        orders.append(
            (
                oid,
                cid,
                order_dt,
                status,
                channel,
                shipping,
                tax,
                round(order_discount_total, 2),
            )
        )

        pay_status = "failed" if status == "cancelled" and rng.random() < 0.5 else (
            "refunded" if status == "cancelled" else "paid"
        )
        pay_amount = round(max(0.0, order_subtotal + shipping + tax), 2)
        payments.append(
            (
                oid,
                oid,
                order_dt + timedelta(minutes=rng.randint(1, 30)),
                rng.choice(PAYMENT_METHODS),
                pay_amount,
                pay_status,
            )
        )

    # Build weekly inventory snapshots across products.
    inventory_snapshots: list[tuple[Any, ...]] = []
    snap_id = 1
    first_snap = reference_end_date - timedelta(weeks=snapshot_weeks - 1)
    for week_idx in range(snapshot_weeks):
        snap_date = first_snap + timedelta(weeks=week_idx)
        for pid in range(1, num_products + 1):
            reorder_lvl = rng.randint(15, 45)
            # Some SKUs periodically dip below reorder level.
            qty_on_hand = (
                rng.randint(0, reorder_lvl)
                if rng.random() < 0.12
                else rng.randint(reorder_lvl + 5, 320)
            )
            inventory_snapshots.append((snap_id, pid, snap_date, qty_on_hand, reorder_lvl))
            snap_id += 1

    return RetailPulseDataset(
        regions=regions,
        categories=categories,
        suppliers=suppliers,
        customers=customers,
        products=products,
        orders=orders,
        order_items=order_items,
        payments=payments,
        returns=returns,
        inventory_snapshots=inventory_snapshots,
    )
