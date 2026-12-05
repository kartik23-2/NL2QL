-- RetailPulse Analytics Schema for AI2BI (PostgreSQL 18)

CREATE SCHEMA IF NOT EXISTS analytics;

CREATE TABLE IF NOT EXISTS analytics.regions (
    region_id INTEGER PRIMARY KEY,
    region_name VARCHAR(100) NOT NULL,
    country VARCHAR(100) NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.categories (
    category_id INTEGER PRIMARY KEY,
    category_name VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS analytics.suppliers (
    supplier_id INTEGER PRIMARY KEY,
    supplier_name VARCHAR(150) NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.customers (
    customer_id INTEGER PRIMARY KEY,
    first_name VARCHAR(100) NOT NULL,
    last_name VARCHAR(100) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    region_id INTEGER NOT NULL REFERENCES analytics.regions(region_id),
    created_at TIMESTAMP NOT NULL,
    segment VARCHAR(50) NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.products (
    product_id INTEGER PRIMARY KEY,
    product_name VARCHAR(200) NOT NULL,
    category_id INTEGER NOT NULL REFERENCES analytics.categories(category_id),
    supplier_id INTEGER NOT NULL REFERENCES analytics.suppliers(supplier_id),
    unit_cost NUMERIC(12, 2) NOT NULL CHECK (unit_cost >= 0),
    list_price NUMERIC(12, 2) NOT NULL CHECK (list_price >= 0),
    active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS analytics.orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES analytics.customers(customer_id),
    order_date TIMESTAMP NOT NULL,
    status VARCHAR(30) NOT NULL,
    sales_channel VARCHAR(50) NOT NULL,
    shipping_amount NUMERIC(12, 2) NOT NULL DEFAULT 0,
    tax_amount NUMERIC(12, 2) NOT NULL DEFAULT 0,
    discount_amount NUMERIC(12, 2) NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS analytics.order_items (
    order_item_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES analytics.orders(order_id),
    product_id INTEGER NOT NULL REFERENCES analytics.products(product_id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(12, 2) NOT NULL CHECK (unit_price >= 0),
    discount_amount NUMERIC(12, 2) NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS analytics.payments (
    payment_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES analytics.orders(order_id),
    payment_date TIMESTAMP NOT NULL,
    payment_method VARCHAR(50) NOT NULL,
    amount NUMERIC(12, 2) NOT NULL CHECK (amount >= 0),
    payment_status VARCHAR(30) NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.returns (
    return_id INTEGER PRIMARY KEY,
    order_item_id INTEGER NOT NULL REFERENCES analytics.order_items(order_item_id),
    return_date TIMESTAMP NOT NULL,
    return_quantity INTEGER NOT NULL CHECK (return_quantity > 0),
    refund_amount NUMERIC(12, 2) NOT NULL CHECK (refund_amount >= 0),
    return_reason VARCHAR(150) NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.inventory_snapshots (
    snapshot_id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES analytics.products(product_id),
    snapshot_date DATE NOT NULL,
    quantity_on_hand INTEGER NOT NULL CHECK (quantity_on_hand >= 0),
    reorder_level INTEGER NOT NULL CHECK (reorder_level >= 0)
);

-- Privacy-safe customer view omitting PII email for restricted reporting
CREATE OR REPLACE VIEW analytics.customers_safe AS
SELECT
    customer_id,
    first_name,
    last_name,
    region_id,
    created_at,
    segment
FROM analytics.customers;
