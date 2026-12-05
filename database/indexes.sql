-- Analytical indexes for RetailPulse

CREATE INDEX IF NOT EXISTS idx_customers_region_id ON analytics.customers(region_id);
CREATE INDEX IF NOT EXISTS idx_customers_segment ON analytics.customers(segment);

CREATE INDEX IF NOT EXISTS idx_products_category_id ON analytics.products(category_id);
CREATE INDEX IF NOT EXISTS idx_products_supplier_id ON analytics.products(supplier_id);

CREATE INDEX IF NOT EXISTS idx_orders_customer_id ON analytics.orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_order_date ON analytics.orders(order_date);
CREATE INDEX IF NOT EXISTS idx_orders_status ON analytics.orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_channel ON analytics.orders(sales_channel);

CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON analytics.order_items(order_id);
CREATE INDEX IF NOT EXISTS idx_order_items_product_id ON analytics.order_items(product_id);

CREATE INDEX IF NOT EXISTS idx_payments_order_id ON analytics.payments(order_id);
CREATE INDEX IF NOT EXISTS idx_payments_date ON analytics.payments(payment_date);

CREATE INDEX IF NOT EXISTS idx_returns_order_item_id ON analytics.returns(order_item_id);
CREATE INDEX IF NOT EXISTS idx_returns_return_date ON analytics.returns(return_date);

CREATE INDEX IF NOT EXISTS idx_inventory_product_date
    ON analytics.inventory_snapshots(product_id, snapshot_date);
