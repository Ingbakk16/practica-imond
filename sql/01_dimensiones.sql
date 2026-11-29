CREATE TABLE dim_product (
    product_key INTEGER PRIMARY KEY,
    product_id  INTEGER NOT NULL UNIQUE,
    sku         VARCHAR NOT NULL UNIQUE,
    name        VARCHAR NOT NULL,
    category    VARCHAR,
    family      VARCHAR,
    list_price  DECIMAL(12, 2) NOT NULL,
    status      VARCHAR NOT NULL CHECK (status IN ('A', 'I'))
);

INSERT INTO dim_product
SELECT
    ROW_NUMBER() OVER (ORDER BY p.product_id) AS product_key,
    p.product_id,
    p.sku,
    p.name,
    c.name AS category,
    f.name AS family,
    CAST(p.list_price AS DECIMAL(12, 2)),
    p.status
FROM raw.product AS p
LEFT JOIN raw.product_category AS c ON c.category_id = p.category_id
LEFT JOIN raw.product_category AS f ON f.category_id = c.parent_id;


CREATE TABLE dim_date (
    date_key   INTEGER PRIMARY KEY,
    date_value DATE NOT NULL UNIQUE,
    year       INTEGER NOT NULL,
    month      INTEGER NOT NULL,
    month_name VARCHAR NOT NULL,
    day        INTEGER NOT NULL,
    day_name   VARCHAR NOT NULL
);

INSERT INTO dim_date
SELECT
    CAST(strftime(day_value, '%Y%m%d') AS INTEGER),
    CAST(day_value AS DATE),
    year(day_value),
    month(day_value),
    monthname(day_value),
    day(day_value),
    dayname(day_value)
FROM range(DATE '2024-01-01', DATE '2025-10-01', INTERVAL 1 DAY) AS days(day_value);


CREATE TABLE dim_channel (
    channel_key INTEGER PRIMARY KEY,
    channel_id  INTEGER NOT NULL UNIQUE,
    code        VARCHAR NOT NULL UNIQUE,
    name        VARCHAR NOT NULL
);

INSERT INTO dim_channel
SELECT ROW_NUMBER() OVER (ORDER BY channel_id), channel_id, code, name
FROM raw.channel;

CREATE TABLE dim_province (
    province_key INTEGER PRIMARY KEY,
    province_id  INTEGER NOT NULL UNIQUE,
    code         VARCHAR NOT NULL UNIQUE,
    name         VARCHAR NOT NULL
);

INSERT INTO dim_province
SELECT ROW_NUMBER() OVER (ORDER BY province_id), province_id, code, name
FROM raw.province;


CREATE TABLE dim_customer (
    customer_key INTEGER PRIMARY KEY,
    customer_id  INTEGER UNIQUE,
    email        VARCHAR UNIQUE CHECK (email IS NULL OR length(trim(email)) > 0),
    first_name   VARCHAR NOT NULL,
    last_name    VARCHAR,
    status       VARCHAR CHECK (status IN ('A', 'I')),
    created_at   TIMESTAMP,
    CHECK (
        (customer_key = -1 AND customer_id IS NULL AND email IS NULL
         AND last_name IS NULL AND status IS NULL AND created_at IS NULL)
        OR
        (customer_key > 0 AND customer_id IS NOT NULL AND email IS NOT NULL
         AND last_name IS NOT NULL AND status IS NOT NULL AND created_at IS NOT NULL)
    )
);

INSERT INTO dim_customer VALUES (-1, NULL, NULL, 'Desconocido', NULL, NULL, NULL);

INSERT INTO dim_customer
SELECT
    ROW_NUMBER() OVER (ORDER BY customer_id),
    customer_id, email, first_name, last_name, status, created_at
FROM raw.customer;


CREATE TABLE dim_store (
    store_key     INTEGER PRIMARY KEY,
    store_id      INTEGER UNIQUE,
    name          VARCHAR NOT NULL,
    address_id    INTEGER,
    city          VARCHAR,
    province_code VARCHAR,
    CHECK (
        (store_key = -1 AND store_id IS NULL AND address_id IS NULL
         AND city IS NULL AND province_code IS NULL)
        OR
        (store_key > 0 AND store_id IS NOT NULL AND address_id IS NOT NULL
         AND city IS NOT NULL AND province_code IS NOT NULL)
    )
);

INSERT INTO dim_store VALUES (-1, NULL, 'Sin tienda', NULL, NULL, NULL);

INSERT INTO dim_store
SELECT
    ROW_NUMBER() OVER (ORDER BY s.store_id),
    s.store_id, s.name, s.address_id, a.city, p.code
FROM raw.store AS s
JOIN raw.address AS a ON a.address_id = s.address_id
JOIN raw.province AS p ON p.province_id = a.province_id;
