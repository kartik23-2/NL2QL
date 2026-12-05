"""Seed PostgreSQL with the deterministic RetailPulse dataset."""

import argparse
import asyncio
from pathlib import Path

import asyncpg

from app.config import get_settings
from database.seed.generate_data import RetailPulseDataset, generate_retail_pulse

ROOT_DIR = Path(__file__).resolve().parents[1]
SQL_FILES = (
    ROOT_DIR / "database" / "schema.sql",
    ROOT_DIR / "database" / "roles.sql",
    ROOT_DIR / "database" / "indexes.sql",
)


def _to_asyncpg_dsn(sqlalchemy_url: str) -> str:
    """Convert SQLAlchemy asyncpg URL to a plain asyncpg DSN."""
    return sqlalchemy_url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def apply_schema(conn: asyncpg.Connection) -> None:
    """Execute DDL, read-only role setup, and analytical indexes."""
    for sql_file in SQL_FILES:
        sql_text = sql_file.read_text(encoding="utf-8")
        await conn.execute(sql_text)


async def load_dataset(conn: asyncpg.Connection, dataset: RetailPulseDataset) -> None:
    """Truncate and bulk-load all RetailPulse tables using PostgreSQL COPY."""
    await conn.execute(
        """
        TRUNCATE TABLE
            analytics.inventory_snapshots,
            analytics.returns,
            analytics.payments,
            analytics.order_items,
            analytics.orders,
            analytics.products,
            analytics.customers,
            analytics.suppliers,
            analytics.categories,
            analytics.regions
        RESTART IDENTITY CASCADE;
        """
    )

    table_batches: list[tuple[str, list[str], list[tuple[object, ...]]]] = [
        ("regions", ["region_id", "region_name", "country"], dataset.regions),
        ("categories", ["category_id", "category_name"], dataset.categories),
        ("suppliers", ["supplier_id", "supplier_name"], dataset.suppliers),
        (
            "customers",
            [
                "customer_id",
                "first_name",
                "last_name",
                "email",
                "region_id",
                "created_at",
                "segment",
            ],
            dataset.customers,
        ),
        (
            "products",
            [
                "product_id",
                "product_name",
                "category_id",
                "supplier_id",
                "unit_cost",
                "list_price",
                "active",
            ],
            dataset.products,
        ),
        (
            "orders",
            [
                "order_id",
                "customer_id",
                "order_date",
                "status",
                "sales_channel",
                "shipping_amount",
                "tax_amount",
                "discount_amount",
            ],
            dataset.orders,
        ),
        (
            "order_items",
            [
                "order_item_id",
                "order_id",
                "product_id",
                "quantity",
                "unit_price",
                "discount_amount",
            ],
            dataset.order_items,
        ),
        (
            "payments",
            [
                "payment_id",
                "order_id",
                "payment_date",
                "payment_method",
                "amount",
                "payment_status",
            ],
            dataset.payments,
        ),
        (
            "returns",
            [
                "return_id",
                "order_item_id",
                "return_date",
                "return_quantity",
                "refund_amount",
                "return_reason",
            ],
            dataset.returns,
        ),
        (
            "inventory_snapshots",
            ["snapshot_id", "product_id", "snapshot_date", "quantity_on_hand", "reorder_level"],
            dataset.inventory_snapshots,
        ),
    ]

    for table_name, columns, rows in table_batches:
        await conn.copy_records_to_table(
            table_name,
            records=rows,
            columns=columns,
            schema_name="analytics",
        )


async def seed_database(scale: float, init_schema: bool) -> dict[str, int]:
    """Generate RetailPulse records and load them into PostgreSQL."""
    settings = get_settings()
    dataset = generate_retail_pulse(seed=42, scale=scale)
    conn = await asyncpg.connect(_to_asyncpg_dsn(settings.database_url))
    try:
        if init_schema:
            await apply_schema(conn)
        await load_dataset(conn, dataset)
    finally:
        await conn.close()

    return {
        "regions": len(dataset.regions),
        "categories": len(dataset.categories),
        "suppliers": len(dataset.suppliers),
        "customers": len(dataset.customers),
        "products": len(dataset.products),
        "orders": len(dataset.orders),
        "order_items": len(dataset.order_items),
        "payments": len(dataset.payments),
        "returns": len(dataset.returns),
        "inventory_snapshots": len(dataset.inventory_snapshots),
    }


def main() -> None:
    """CLI entrypoint for seeding PostgreSQL."""
    parser = argparse.ArgumentParser(description="Seed RetailPulse into PostgreSQL.")
    parser.add_argument("--scale", type=float, default=1.0, help="Dataset scale (1.0 = ~285k rows)")
    parser.add_argument(
        "--skip-schema",
        action="store_true",
        help="Skip executing schema.sql, roles.sql, and indexes.sql",
    )
    args = parser.parse_args()
    counts = asyncio.run(seed_database(scale=args.scale, init_schema=not args.skip_schema))
    for name, count in counts.items():
        print(f"{name}: {count:,}")


if __name__ == "__main__":
    main()
