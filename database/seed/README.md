# RetailPulse Seed Dataset

Deterministic synthetic retail/e-commerce dataset (`Faker.seed(42)`, `random.seed(42)`)
covering 10 relational tables in schema `analytics`:

- `regions`: 25 regions across India, United States, United Kingdom, Germany, Singapore, and Canada
- `categories`: 20 product categories (including `Electronics`, `Furniture`, `Apparel`, etc.)
- `suppliers`: 50 suppliers
- `products`: 500 SKUs with `unit_cost`, `list_price`, and `active` flag
- `customers`: 10,000 customers across `Consumer`, `SMB`, `Enterprise`, and `Premium` segments
- `orders`: 50,000 orders across 2025-2026 with Nov-Dec seasonality and repeat buyers
- `order_items`: ~150,000 line items
- `payments`: 50,000 payment records
- `returns`: ~7,500+ return records (elevated return rates in selected regions/categories)
- `inventory_snapshots`: 20,000+ weekly/monthly stock snapshots

## Usage

```powershell
python scripts/seed_database.py
```

For quick smoke seeding:

```powershell
python scripts/seed_database.py --scale 0.05
```
