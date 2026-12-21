PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name     TEXT    NOT NULL CHECK (length(trim(full_name)) >= 2),
    email         TEXT    NOT NULL UNIQUE CHECK (instr(email, '@') > 1),
    phone         TEXT    NOT NULL,
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL DEFAULT 'client' CHECK (role IN ('client', 'admin')),
    created_at    TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS zones (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    name               TEXT    NOT NULL UNIQUE,
    code               TEXT    NOT NULL UNIQUE,
    description        TEXT    NOT NULL,
    distance_to_center INTEGER NOT NULL CHECK (distance_to_center >= 0),
    pickup_minutes     INTEGER NOT NULL CHECK (pickup_minutes >= 1),
    road_type          TEXT    NOT NULL,
    map_x              INTEGER NOT NULL CHECK (map_x BETWEEN 0 AND 100),
    map_y              INTEGER NOT NULL CHECK (map_y BETWEEN 0 AND 100)
);

CREATE TABLE IF NOT EXISTS car_classes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,
    category    TEXT    NOT NULL CHECK (category IN ('passenger', 'transfer')),
    description TEXT    NOT NULL,
    image_path  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS cars (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    code           TEXT    NOT NULL UNIQUE,
    title          TEXT    NOT NULL,
    plate_number   TEXT    NOT NULL UNIQUE,
    zone_id        INTEGER NOT NULL REFERENCES zones(id) ON DELETE RESTRICT,
    car_class_id   INTEGER NOT NULL REFERENCES car_classes(id) ON DELETE RESTRICT,
    capacity       INTEGER NOT NULL CHECK (capacity BETWEEN 1 AND 8),
    trunk_liters   INTEGER NOT NULL CHECK (trunk_liters > 0),
    price_per_hour INTEGER NOT NULL CHECK (price_per_hour > 0),
    status         TEXT    NOT NULL DEFAULT 'available' CHECK (status IN ('available', 'maintenance')),
    description    TEXT    NOT NULL,
    image_path     TEXT
);

CREATE TABLE IF NOT EXISTS features (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name     TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL CHECK (category IN ('comfort', 'safety', 'rules'))
);

CREATE TABLE IF NOT EXISTS car_features (
    car_id     INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
    feature_id INTEGER NOT NULL REFERENCES features(id) ON DELETE CASCADE,
    PRIMARY KEY (car_id, feature_id)
);

CREATE TABLE IF NOT EXISTS options (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT    NOT NULL UNIQUE,
    category       TEXT    NOT NULL CHECK (category IN ('child', 'luggage', 'comfort', 'winter')),
    price_per_hour INTEGER NOT NULL CHECK (price_per_hour > 0),
    total_stock    INTEGER NOT NULL CHECK (total_stock >= 0),
    description    TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS services (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,
    unit        TEXT    NOT NULL,
    price       INTEGER NOT NULL CHECK (price > 0),
    description TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id          INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    car_id           INTEGER NOT NULL REFERENCES cars(id) ON DELETE RESTRICT,
    pickup_at        TEXT    NOT NULL,
    dropoff_at       TEXT    NOT NULL,
    pickup_address   TEXT    NOT NULL CHECK (length(trim(pickup_address)) >= 3),
    dropoff_address  TEXT    NOT NULL CHECK (length(trim(dropoff_address)) >= 3),
    passengers_count INTEGER NOT NULL CHECK (passengers_count >= 1),
    status           TEXT    NOT NULL DEFAULT 'pending'
                     CHECK (status IN ('pending', 'confirmed', 'in_progress', 'completed', 'cancelled')),
    total_price      INTEGER NOT NULL DEFAULT 0 CHECK (total_price >= 0),
    notes            TEXT    NOT NULL DEFAULT '',
    created_at       TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    CHECK (datetime(dropoff_at) > datetime(pickup_at))
);

CREATE TABLE IF NOT EXISTS order_options (
    order_id       INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    option_id      INTEGER NOT NULL REFERENCES options(id) ON DELETE RESTRICT,
    quantity       INTEGER NOT NULL CHECK (quantity >= 1),
    hours          INTEGER NOT NULL CHECK (hours >= 1),
    price_snapshot INTEGER NOT NULL CHECK (price_snapshot > 0),
    PRIMARY KEY (order_id, option_id)
);

CREATE TABLE IF NOT EXISTS order_services (
    order_id       INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    service_id     INTEGER NOT NULL REFERENCES services(id) ON DELETE RESTRICT,
    quantity       INTEGER NOT NULL CHECK (quantity >= 1),
    price_snapshot INTEGER NOT NULL CHECK (price_snapshot > 0),
    PRIMARY KEY (order_id, service_id)
);

CREATE TABLE IF NOT EXISTS payments (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    amount   INTEGER NOT NULL CHECK (amount > 0),
    method   TEXT    NOT NULL CHECK (method IN ('card', 'sbp', 'cash')),
    status   TEXT    NOT NULL DEFAULT 'paid' CHECK (status IN ('paid', 'refunded')),
    paid_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS reviews (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id   INTEGER NOT NULL UNIQUE REFERENCES orders(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    car_id     INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
    rating     INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment    TEXT    NOT NULL CHECK (length(trim(comment)) >= 5),
    created_at TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_cars_zone       ON cars(zone_id);
CREATE INDEX IF NOT EXISTS idx_cars_class      ON cars(car_class_id);
CREATE INDEX IF NOT EXISTS idx_orders_car      ON orders(car_id, pickup_at, dropoff_at);
CREATE INDEX IF NOT EXISTS idx_orders_user     ON orders(user_id);
CREATE INDEX IF NOT EXISTS idx_orders_status   ON orders(status);
CREATE INDEX IF NOT EXISTS idx_payments_order  ON payments(order_id);
CREATE INDEX IF NOT EXISTS idx_reviews_car     ON reviews(car_id);

CREATE TRIGGER IF NOT EXISTS trg_orders_no_overlap_insert
BEFORE INSERT ON orders
WHEN NEW.status != 'cancelled'
BEGIN
    SELECT CASE
        WHEN (SELECT status FROM cars WHERE id = NEW.car_id) = 'maintenance'
        THEN RAISE(ABORT, 'Автомобиль находится на техническом обслуживании')
    END;
    SELECT CASE
        WHEN NEW.passengers_count > (SELECT capacity FROM cars WHERE id = NEW.car_id)
        THEN RAISE(ABORT, 'Количество пассажиров превышает вместимость автомобиля')
    END;
    SELECT CASE
        WHEN EXISTS (
            SELECT 1 FROM orders
            WHERE car_id = NEW.car_id
              AND status != 'cancelled'
              AND datetime(NEW.pickup_at) < datetime(dropoff_at)
              AND datetime(NEW.dropoff_at) > datetime(pickup_at)
        )
        THEN RAISE(ABORT, 'Выбранный автомобиль уже занят на указанное время')
    END;
END;

CREATE TRIGGER IF NOT EXISTS trg_orders_no_overlap_update
BEFORE UPDATE OF car_id, pickup_at, dropoff_at, passengers_count, status ON orders
WHEN NEW.status != 'cancelled'
BEGIN
    SELECT CASE
        WHEN NEW.passengers_count > (SELECT capacity FROM cars WHERE id = NEW.car_id)
        THEN RAISE(ABORT, 'Количество пассажиров превышает вместимость автомобиля')
    END;
    SELECT CASE
        WHEN EXISTS (
            SELECT 1 FROM orders
            WHERE car_id = NEW.car_id
              AND id != NEW.id
              AND status != 'cancelled'
              AND datetime(NEW.pickup_at) < datetime(dropoff_at)
              AND datetime(NEW.dropoff_at) > datetime(pickup_at)
        )
        THEN RAISE(ABORT, 'Выбранный автомобиль уже занят на указанное время')
    END;
END;

CREATE TRIGGER IF NOT EXISTS trg_orders_recalc_insert
AFTER INSERT ON orders
BEGIN
    UPDATE orders
    SET total_price = (
        MAX(1, CAST(ROUND((julianday(NEW.dropoff_at) - julianday(NEW.pickup_at)) * 24.0) AS INTEGER))
        * (SELECT price_per_hour FROM cars WHERE id = NEW.car_id)
        + COALESCE((SELECT SUM(quantity * hours * price_snapshot) FROM order_options WHERE order_id = NEW.id), 0)
        + COALESCE((SELECT SUM(quantity * price_snapshot) FROM order_services WHERE order_id = NEW.id), 0)
    )
    WHERE id = NEW.id;
END;

CREATE TRIGGER IF NOT EXISTS trg_orders_recalc_update
AFTER UPDATE OF car_id, pickup_at, dropoff_at ON orders
BEGIN
    UPDATE orders
    SET total_price = (
        MAX(1, CAST(ROUND((julianday(NEW.dropoff_at) - julianday(NEW.pickup_at)) * 24.0) AS INTEGER))
        * (SELECT price_per_hour FROM cars WHERE id = NEW.car_id)
        + COALESCE((SELECT SUM(quantity * hours * price_snapshot) FROM order_options WHERE order_id = NEW.id), 0)
        + COALESCE((SELECT SUM(quantity * price_snapshot) FROM order_services WHERE order_id = NEW.id), 0)
    )
    WHERE id = NEW.id;
END;

CREATE TRIGGER IF NOT EXISTS trg_oo_recalc_insert
AFTER INSERT ON order_options
BEGIN
    UPDATE orders
    SET total_price = (
        MAX(1, CAST(ROUND((julianday(dropoff_at) - julianday(pickup_at)) * 24.0) AS INTEGER))
        * (SELECT price_per_hour FROM cars WHERE id = orders.car_id)
        + COALESCE((SELECT SUM(quantity * hours * price_snapshot) FROM order_options WHERE order_id = NEW.order_id), 0)
        + COALESCE((SELECT SUM(quantity * price_snapshot) FROM order_services WHERE order_id = NEW.order_id), 0)
    )
    WHERE id = NEW.order_id;
END;

CREATE TRIGGER IF NOT EXISTS trg_oo_recalc_delete
AFTER DELETE ON order_options
BEGIN
    UPDATE orders
    SET total_price = (
        MAX(1, CAST(ROUND((julianday(dropoff_at) - julianday(pickup_at)) * 24.0) AS INTEGER))
        * (SELECT price_per_hour FROM cars WHERE id = orders.car_id)
        + COALESCE((SELECT SUM(quantity * hours * price_snapshot) FROM order_options WHERE order_id = OLD.order_id), 0)
        + COALESCE((SELECT SUM(quantity * price_snapshot) FROM order_services WHERE order_id = OLD.order_id), 0)
    )
    WHERE id = OLD.order_id;
END;

CREATE TRIGGER IF NOT EXISTS trg_os_recalc_insert
AFTER INSERT ON order_services
BEGIN
    UPDATE orders
    SET total_price = (
        MAX(1, CAST(ROUND((julianday(dropoff_at) - julianday(pickup_at)) * 24.0) AS INTEGER))
        * (SELECT price_per_hour FROM cars WHERE id = orders.car_id)
        + COALESCE((SELECT SUM(quantity * hours * price_snapshot) FROM order_options WHERE order_id = NEW.order_id), 0)
        + COALESCE((SELECT SUM(quantity * price_snapshot) FROM order_services WHERE order_id = NEW.order_id), 0)
    )
    WHERE id = NEW.order_id;
END;

CREATE TRIGGER IF NOT EXISTS trg_os_recalc_delete
AFTER DELETE ON order_services
BEGIN
    UPDATE orders
    SET total_price = (
        MAX(1, CAST(ROUND((julianday(dropoff_at) - julianday(pickup_at)) * 24.0) AS INTEGER))
        * (SELECT price_per_hour FROM cars WHERE id = orders.car_id)
        + COALESCE((SELECT SUM(quantity * hours * price_snapshot) FROM order_options WHERE order_id = OLD.order_id), 0)
        + COALESCE((SELECT SUM(quantity * price_snapshot) FROM order_services WHERE order_id = OLD.order_id), 0)
    )
    WHERE id = OLD.order_id;
END;

CREATE VIEW IF NOT EXISTS v_cars_catalog AS
SELECT
    c.id,
    c.code,
    c.title,
    c.plate_number,
    c.capacity,
    c.trunk_liters,
    c.price_per_hour,
    c.status,
    c.description,
    z.id                 AS zone_id,
    z.name               AS zone_name,
    z.code               AS zone_code,
    z.distance_to_center,
    z.pickup_minutes,
    z.road_type,
    cc.id                AS car_class_id,
    cc.name              AS class_name,
    cc.category          AS class_category,
    COALESCE(NULLIF(c.image_path, ''), cc.image_path) AS image_path,
    COALESCE((
        SELECT GROUP_CONCAT(f.name, ', ')
        FROM car_features cf
        JOIN features f ON f.id = cf.feature_id
        WHERE cf.car_id = c.id
    ), '') AS features_list,
    COALESCE((SELECT ROUND(AVG(r.rating), 1) FROM reviews r WHERE r.car_id = c.id), 0) AS avg_rating,
    (SELECT COUNT(*) FROM reviews r WHERE r.car_id = c.id) AS reviews_count
FROM cars c
JOIN zones z       ON z.id = c.zone_id
JOIN car_classes cc ON cc.id = c.car_class_id;

CREATE VIEW IF NOT EXISTS v_order_details AS
SELECT
    o.id,
    o.user_id,
    u.full_name          AS client_name,
    u.email              AS client_email,
    u.phone              AS client_phone,
    o.car_id,
    c.code               AS car_code,
    c.title              AS car_title,
    c.plate_number,
    z.name               AS zone_name,
    cc.name              AS class_name,
    cc.category          AS class_category,
    o.pickup_at,
    o.dropoff_at,
    o.pickup_address,
    o.dropoff_address,
    MAX(1, CAST(ROUND((julianday(o.dropoff_at) - julianday(o.pickup_at)) * 24.0) AS INTEGER)) AS hours,
    o.passengers_count,
    o.status,
    MAX(1, CAST(ROUND((julianday(o.dropoff_at) - julianday(o.pickup_at)) * 24.0) AS INTEGER)) * c.price_per_hour AS ride_price,
    COALESCE((SELECT SUM(quantity * hours * price_snapshot) FROM order_options WHERE order_id = o.id), 0) AS options_price,
    COALESCE((SELECT SUM(quantity * price_snapshot) FROM order_services WHERE order_id = o.id), 0) AS services_price,
    o.total_price,
    COALESCE((SELECT SUM(amount) FROM payments WHERE order_id = o.id AND status = 'paid'), 0) AS paid_amount,
    o.total_price - COALESCE((SELECT SUM(amount) FROM payments WHERE order_id = o.id AND status = 'paid'), 0) AS balance_due,
    o.notes,
    o.created_at,
    EXISTS (SELECT 1 FROM reviews r WHERE r.order_id = o.id) AS has_review
FROM orders o
JOIN users u        ON u.id = o.user_id
JOIN cars c         ON c.id = o.car_id
JOIN zones z        ON z.id = c.zone_id
JOIN car_classes cc ON cc.id = c.car_class_id;

CREATE VIEW IF NOT EXISTS v_zone_analytics AS
SELECT
    z.id,
    z.code,
    z.name,
    z.distance_to_center,
    z.pickup_minutes,
    z.road_type,
    z.map_x,
    z.map_y,
    (SELECT COUNT(*) FROM cars c WHERE c.zone_id = z.id) AS total_cars,
    (SELECT COUNT(*) FROM cars c WHERE c.zone_id = z.id AND c.status = 'available') AS active_cars,
    (SELECT COUNT(*)
     FROM orders o
     JOIN cars c ON c.id = o.car_id
     WHERE c.zone_id = z.id AND o.status != 'cancelled') AS orders_count,
    COALESCE((SELECT SUM(o.total_price)
     FROM orders o
     JOIN cars c ON c.id = o.car_id
     WHERE c.zone_id = z.id AND o.status != 'cancelled'), 0) AS total_revenue,
    COALESCE((SELECT ROUND(AVG(r.rating), 1)
     FROM reviews r
     JOIN cars c ON c.id = r.car_id
     WHERE c.zone_id = z.id), 0) AS avg_rating
FROM zones z;

CREATE VIEW IF NOT EXISTS v_option_usage AS
SELECT
    opt.id,
    opt.name,
    opt.category,
    opt.price_per_hour,
    opt.total_stock,
    COALESCE(SUM(CASE WHEN o.status != 'cancelled' THEN oo.quantity ELSE 0 END), 0) AS times_used,
    COALESCE(SUM(CASE WHEN o.status != 'cancelled' THEN oo.quantity * oo.hours * oo.price_snapshot ELSE 0 END), 0) AS total_revenue
FROM options opt
LEFT JOIN order_options oo ON oo.option_id = opt.id
LEFT JOIN orders o         ON o.id = oo.order_id
GROUP BY opt.id;
