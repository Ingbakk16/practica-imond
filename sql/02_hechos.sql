CREATE TABLE fact_sales_order (
    order_id      BIGINT PRIMARY KEY,
    date_key      INTEGER NOT NULL REFERENCES dim_date (date_key),
    channel_key   INTEGER NOT NULL REFERENCES dim_channel (channel_key),
    customer_key  INTEGER NOT NULL REFERENCES dim_customer (customer_key),
    store_key     INTEGER NOT NULL REFERENCES dim_store (store_key),
    province_key  INTEGER NOT NULL REFERENCES dim_province (province_key),
    order_date    TIMESTAMP NOT NULL,
    status        VARCHAR NOT NULL CHECK (status IN ('CREATED', 'PAID', 'FULFILLED', 'CANCELLED', 'REFUNDED')),
    es_venta      BOOLEAN NOT NULL,
    subtotal      DECIMAL(12, 2) NOT NULL,
    tax_amount    DECIMAL(12, 2) NOT NULL,
    shipping_fee  DECIMAL(12, 2) NOT NULL,
    total_amount  DECIMAL(12, 2) NOT NULL,
    venta_neta    DECIMAL(12, 2) NOT NULL
);

INSERT INTO fact_sales_order
SELECT
    o.order_id,
    d.date_key,
    ch.channel_key,
    c.customer_key,
    COALESCE(s.store_key, -1),
    p.province_key,
    o.order_date,
    o.status,
    o.status IN ('PAID', 'FULFILLED'),
    CAST(o.subtotal AS DECIMAL(12, 2)),
    CAST(o.tax_amount AS DECIMAL(12, 2)),
    CAST(o.shipping_fee AS DECIMAL(12, 2)),
    CAST(o.total_amount AS DECIMAL(12, 2)),
    CASE WHEN o.status IN ('PAID', 'FULFILLED')
         THEN CAST(o.total_amount AS DECIMAL(12, 2))
         ELSE CAST(0 AS DECIMAL(12, 2)) END
FROM raw.sales_order AS o
JOIN dim_date AS d ON d.date_value = CAST(o.order_date AS DATE)
JOIN dim_channel AS ch ON ch.channel_id = o.channel_id
JOIN dim_customer AS c ON c.customer_id = o.customer_id
LEFT JOIN dim_store AS s ON s.store_id = o.store_id
JOIN raw.address AS a ON a.address_id = o.shipping_address_id
JOIN dim_province AS p ON p.province_id = a.province_id;


CREATE TABLE fact_sales_order_item (
    order_item_id    BIGINT PRIMARY KEY,
    order_id         BIGINT NOT NULL REFERENCES fact_sales_order (order_id),
    date_key         INTEGER NOT NULL REFERENCES dim_date (date_key),
    channel_key      INTEGER NOT NULL REFERENCES dim_channel (channel_key),
    customer_key     INTEGER NOT NULL REFERENCES dim_customer (customer_key),
    store_key        INTEGER NOT NULL REFERENCES dim_store (store_key),
    province_key     INTEGER NOT NULL REFERENCES dim_province (province_key),
    product_key      INTEGER NOT NULL REFERENCES dim_product (product_key),
    es_venta         BOOLEAN NOT NULL,
    quantity         BIGINT NOT NULL CHECK (quantity > 0),
    unit_price       DECIMAL(12, 2) NOT NULL,
    discount_amount  DECIMAL(12, 2) NOT NULL,
    line_total       DECIMAL(12, 2) NOT NULL,
    venta_neta       DECIMAL(12, 2) NOT NULL
);

INSERT INTO fact_sales_order_item
SELECT
    i.order_item_id,
    i.order_id,
    o.date_key,
    o.channel_key,
    o.customer_key,
    o.store_key,
    o.province_key,
    p.product_key,
    o.es_venta,
    i.quantity,
    CAST(i.unit_price AS DECIMAL(12, 2)),
    CAST(i.discount_amount AS DECIMAL(12, 2)),
    CAST(i.line_total AS DECIMAL(12, 2)),
    CASE WHEN o.es_venta
         THEN CAST(i.line_total AS DECIMAL(12, 2))
         ELSE CAST(0 AS DECIMAL(12, 2)) END
FROM raw.sales_order_item AS i
JOIN fact_sales_order AS o ON o.order_id = i.order_id
JOIN dim_product AS p ON p.product_id = i.product_id;


CREATE TABLE fact_web_session (
    session_id       BIGINT PRIMARY KEY,
    date_key         INTEGER NOT NULL REFERENCES dim_date (date_key),
    customer_key     INTEGER NOT NULL REFERENCES dim_customer (customer_key),
    started_at       TIMESTAMP NOT NULL,
    ended_at         TIMESTAMP,
    source           VARCHAR NOT NULL,
    device           VARCHAR NOT NULL,
    duration_seconds BIGINT CHECK (duration_seconds IS NULL OR duration_seconds >= 0)
);

INSERT INTO fact_web_session
SELECT
    s.session_id,
    d.date_key,
    CASE WHEN s.customer_id IS NULL THEN -1 ELSE c.customer_key END,
    s.started_at,
    s.ended_at,
    s.source,
    s.device,
    date_diff('second', s.started_at, s.ended_at)
FROM raw.web_session AS s
JOIN dim_date AS d ON d.date_value = CAST(s.started_at AS DATE)
LEFT JOIN dim_customer AS c ON c.customer_id = s.customer_id;


CREATE TABLE fact_nps_response (
    nps_id       BIGINT PRIMARY KEY,
    date_key     INTEGER NOT NULL REFERENCES dim_date (date_key),
    channel_key  INTEGER NOT NULL REFERENCES dim_channel (channel_key),
    customer_key INTEGER NOT NULL REFERENCES dim_customer (customer_key),
    responded_at TIMESTAMP NOT NULL,
    score        INTEGER NOT NULL CHECK (score BETWEEN 0 AND 10),
    comment      VARCHAR
);

INSERT INTO fact_nps_response
SELECT
    n.nps_id,
    d.date_key,
    ch.channel_key,
    CASE WHEN n.customer_id IS NULL THEN -1 ELSE c.customer_key END,
    n.responded_at,
    n.score,
    n.comment
FROM raw.nps_response AS n
JOIN dim_date AS d ON d.date_value = CAST(n.responded_at AS DATE)
JOIN dim_channel AS ch ON ch.channel_id = n.channel_id
LEFT JOIN dim_customer AS c ON c.customer_id = n.customer_id;


CREATE TABLE fact_payment (
    payment_id       BIGINT PRIMARY KEY,
    order_id         BIGINT NOT NULL REFERENCES fact_sales_order (order_id),
    order_date_key   INTEGER NOT NULL REFERENCES dim_date (date_key),
    paid_date_key    INTEGER REFERENCES dim_date (date_key),
    channel_key      INTEGER NOT NULL REFERENCES dim_channel (channel_key),
    customer_key     INTEGER NOT NULL REFERENCES dim_customer (customer_key),
    store_key        INTEGER NOT NULL REFERENCES dim_store (store_key),
    province_key     INTEGER NOT NULL REFERENCES dim_province (province_key),
    method           VARCHAR NOT NULL CHECK (method IN ('CASH', 'CARD', 'TRANSFER', 'GATEWAY')),
    status           VARCHAR NOT NULL CHECK (status IN ('PENDING', 'PAID', 'FAILED', 'REFUNDED')),
    amount           DECIMAL(12, 2) NOT NULL,
    paid_at          TIMESTAMP,
    transaction_ref  VARCHAR,
    payment_delay_seconds BIGINT
);

INSERT INTO fact_payment
SELECT
    p.payment_id, p.order_id, o.date_key, d.date_key,
    o.channel_key, o.customer_key, o.store_key, o.province_key,
    p.method, p.status, CAST(p.amount AS DECIMAL(12, 2)),
    p.paid_at, p.transaction_ref,
    date_diff('second', o.order_date, p.paid_at)
FROM raw.payment AS p
JOIN fact_sales_order AS o ON o.order_id = p.order_id
LEFT JOIN dim_date AS d ON d.date_value = CAST(p.paid_at AS DATE);


CREATE TABLE fact_shipment (
    shipment_id       BIGINT PRIMARY KEY,
    order_id          BIGINT NOT NULL REFERENCES fact_sales_order (order_id),
    order_date_key    INTEGER NOT NULL REFERENCES dim_date (date_key),
    shipped_date_key  INTEGER REFERENCES dim_date (date_key),
    delivered_date_key INTEGER REFERENCES dim_date (date_key),
    channel_key       INTEGER NOT NULL REFERENCES dim_channel (channel_key),
    customer_key      INTEGER NOT NULL REFERENCES dim_customer (customer_key),
    store_key         INTEGER NOT NULL REFERENCES dim_store (store_key),
    province_key      INTEGER NOT NULL REFERENCES dim_province (province_key),
    carrier           VARCHAR NOT NULL,
    tracking_number   VARCHAR,
    status            VARCHAR NOT NULL CHECK (status IN ('READY', 'SHIPPED', 'DELIVERED', 'CANCELLED')),
    shipped_at        TIMESTAMP,
    delivered_at      TIMESTAMP,
    delivery_seconds  BIGINT
);

INSERT INTO fact_shipment
SELECT
    s.shipment_id, s.order_id, o.date_key, shipped.date_key, delivered.date_key,
    o.channel_key, o.customer_key, o.store_key, o.province_key,
    s.carrier, s.tracking_number, s.status, s.shipped_at, s.delivered_at,
    date_diff('second', s.shipped_at, s.delivered_at)
FROM raw.shipment AS s
JOIN fact_sales_order AS o ON o.order_id = s.order_id
LEFT JOIN dim_date AS shipped ON shipped.date_value = CAST(s.shipped_at AS DATE)
LEFT JOIN dim_date AS delivered ON delivered.date_value = CAST(s.delivered_at AS DATE);
