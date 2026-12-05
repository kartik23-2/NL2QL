"""Unit tests for RetailPulse schema, deterministic seed data, and KPI glossary."""

from pathlib import Path

import yaml

from database.seed.generate_data import generate_retail_pulse

ROOT_DIR = Path(__file__).resolve().parents[2]


def test_kpi_glossary_has_expected_coverage_and_ambiguity_groups() -> None:
    """data/kpis.yaml defines 20+ KPIs with required fields and ambiguity groups."""
    kpis_path = ROOT_DIR / "data" / "kpis.yaml"
    kpis = yaml.safe_load(kpis_path.read_text(encoding="utf-8"))

    assert isinstance(kpis, list)
    assert len(kpis) >= 20

    names = {kpi["name"] for kpi in kpis}
    assert {"gross_revenue", "net_revenue", "average_order_value", "return_rate"} <= names

    for kpi in kpis:
        assert kpi.get("name")
        assert kpi.get("description")
        assert kpi.get("formula")
        assert isinstance(kpi.get("required_tables"), list)
        assert len(kpi["required_tables"]) >= 1

    revenue_group = [kpi["name"] for kpi in kpis if kpi.get("ambiguous_group") == "revenue"]
    churn_group = [kpi["name"] for kpi in kpis if kpi.get("ambiguous_group") == "churn"]
    assert set(revenue_group) == {"gross_revenue", "net_revenue"}
    assert set(churn_group) == {"customer_churn_30d", "customer_churn_90d"}


def test_retail_pulse_seed_is_deterministic() -> None:
    """Same seed and scale produce identical RetailPulse records."""
    ds_a = generate_retail_pulse(seed=42, scale=0.01)
    ds_b = generate_retail_pulse(seed=42, scale=0.01)

    assert ds_a.regions == ds_b.regions
    assert ds_a.customers == ds_b.customers
    assert ds_a.orders == ds_b.orders
    assert ds_a.order_items == ds_b.order_items
    assert len(ds_a.regions) == 25
    assert len(ds_a.categories) == 20
    assert len(ds_a.orders) == 500
    assert len(ds_a.order_items) >= 1000
    assert len(ds_a.returns) > 0
    assert len(ds_a.inventory_snapshots) > 0


def test_schema_and_roles_enforce_least_privilege() -> None:
    """SQL DDL defines analytics tables and read-only ai2bi_reader role."""
    schema_sql = (ROOT_DIR / "database" / "schema.sql").read_text(encoding="utf-8")
    roles_sql = (ROOT_DIR / "database" / "roles.sql").read_text(encoding="utf-8")

    for table in (
        "analytics.regions",
        "analytics.categories",
        "analytics.suppliers",
        "analytics.customers",
        "analytics.products",
        "analytics.orders",
        "analytics.order_items",
        "analytics.payments",
        "analytics.returns",
        "analytics.inventory_snapshots",
        "analytics.customers_safe",
    ):
        assert table in schema_sql

    assert "CREATE ROLE ai2bi_reader" in roles_sql
    assert "GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO ai2bi_reader" in roles_sql
    assert "default_transaction_read_only = on" in roles_sql
    assert "statement_timeout = '5s'" in roles_sql
