PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name     TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    phone         TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'client' CHECK (role IN ('client', 'admin')),
    created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS tariffs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL UNIQUE,
    base_price   INTEGER NOT NULL CHECK (base_price > 0),
    price_per_km INTEGER NOT NULL CHECK (price_per_km > 0),
    description  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cars (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    tariff_id    INTEGER NOT NULL REFERENCES tariffs(id) ON DELETE RESTRICT,
    brand_model  TEXT NOT NULL,
    plate_number TEXT NOT NULL UNIQUE,
    driver_name  TEXT NOT NULL,
    seats        INTEGER NOT NULL CHECK (seats BETWEEN 1 AND 8),
    status       TEXT NOT NULL DEFAULT 'free' CHECK (status IN ('free', 'busy', 'repair')),
    image_path   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    car_id         INTEGER NOT NULL REFERENCES cars(id) ON DELETE RESTRICT,
    from_address   TEXT NOT NULL,
    to_address     TEXT NOT NULL,
    distance_km    INTEGER NOT NULL CHECK (distance_km >= 1),
    passengers     INTEGER NOT NULL CHECK (passengers >= 1),
    payment_method TEXT NOT NULL DEFAULT 'card' CHECK (payment_method IN ('card', 'sbp', 'cash')),
    total_price    INTEGER NOT NULL CHECK (total_price > 0),
    status         TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'in_progress', 'completed', 'cancelled')),
    comment        TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS reviews (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id   INTEGER NOT NULL UNIQUE REFERENCES orders(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    rating     INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment    TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TRIGGER IF NOT EXISTS trg_orders_check_car
BEFORE INSERT ON orders
BEGIN
    SELECT CASE
        WHEN (SELECT status FROM cars WHERE id = NEW.car_id) = 'repair'
        THEN RAISE(ABORT, 'Автомобиль находится на ремонте')
    END;
    SELECT CASE
        WHEN NEW.passengers > (SELECT seats FROM cars WHERE id = NEW.car_id)
        THEN RAISE(ABORT, 'Слишком много пассажиров для этого автомобиля')
    END;
END;
