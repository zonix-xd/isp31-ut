import hashlib
import hmac
import os
import secrets
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "taxi.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")


def hash_password(password: str) -> str:
    salt = secrets.token_hex(8)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return f"{salt}${digest}"


def verify_password(stored: str, password: str) -> bool:
    if "$" not in stored:
        return False
    salt, expected = stored.split("$", 1)
    calc = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return hmac.compare_digest(calc, expected)


def get_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(reset: bool = False, db_path: str = DB_PATH) -> None:
    if reset and os.path.exists(db_path):
        os.remove(db_path)

    conn = get_connection(db_path)
    try:
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            conn.executescript(f.read())

        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            seed_data(conn)
            conn.commit()
    finally:
        conn.close()


def seed_data(conn: sqlite3.Connection) -> None:
    users = [
        ("Рома (Диспетчер)", "admin@romataxi.ru", "+7 (900) 111-00-01", hash_password("admin123"), "admin"),
        ("Марина Соколова", "client@romataxi.ru", "+7 (900) 222-33-44", hash_password("1234"), "client"),
        ("Дмитрий Волков", "volkov@example.ru", "+7 (904) 555-12-30", hash_password("1234"), "client"),
        ("Ольга Кузнецова", "olga@example.ru", "+7 (950) 312-09-42", hash_password("1234"), "client"),
    ]
    conn.executemany(
        "INSERT INTO users (full_name, email, phone, password_hash, role) VALUES (?, ?, ?, ?, ?)",
        users,
    )

    tariffs = [
        ("Эконом", 150, 28, "Практичные городские седаны для ежедневных поездок."),
        ("Комфорт", 240, 38, "Просторные автомобили с кондиционером и плавным ходом."),
        ("Бизнес", 420, 58, "Представительские седаны для деловых поездок и встреч."),
        ("Минивэн", 350, 48, "Вместительные машины до 7 мест для семьи и багажа."),
    ]
    conn.executemany(
        "INSERT INTO tariffs (name, base_price, price_per_km, description) VALUES (?, ?, ?, ?)",
        tariffs,
    )

    cars = [
        (1, "Hyundai Solaris", "А101МР 777", "Игорь Смирнов", 4, "free", "static/car-economy.svg"),
        (1, "Skoda Rapid", "В214КС 777", "Алексей Петров", 4, "free", "static/car-economy.svg"),
        (2, "Kia K5", "К450АВ 777", "Максим Орлов", 4, "free", "static/car-comfort.svg"),
        (2, "Skoda Octavia", "М330ТН 777", "Павел Морозов", 4, "busy", "static/car-comfort.svg"),
        (3, "Toyota Camry", "Е777ОР 777", "Сергей Титов", 4, "free", "static/car-business.svg"),
        (3, "Genesis G80", "Х800ХХ 777", "Виктор Белов", 3, "repair", "static/car-business.svg"),
        (4, "Hyundai Staria", "О512УЕ 777", "Андрей Громов", 7, "free", "static/car-minivan.svg"),
        (4, "Kia Carnival", "Р620НС 777", "Денис Козлов", 6, "free", "static/car-minivan.svg"),
    ]
    conn.executemany(
        "INSERT INTO cars (tariff_id, brand_model, plate_number, driver_name, seats, status, image_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
        cars,
    )

    orders = [
        (2, 1, "ул. Ленина, 14", "Ж/д вокзал", 6, 2, "card", 150 + 6 * 28, "completed", "Подача к главному входу."),
        (3, 5, "Бизнес-центр «Атриум»", "Аэропорт, терминал A", 22, 1, "sbp", 420 + 22 * 58, "completed", "Нужна тихая поездка."),
        (4, 7, "ул. Пушкина, 19", "Аэропорт, терминал B", 25, 5, "card", 350 + 25 * 48, "completed", "Едем с 4 чемоданами."),
        (2, 4, "пр. Мира, 42", "ТЦ «Галерея»", 9, 2, "sbp", 240 + 9 * 38, "in_progress", "Жду у второго входа."),
        (3, 3, "ул. Советская, 88", "Отель «Центральный»", 5, 2, "cash", 240 + 5 * 38, "new", "Позвоните за 5 минут."),
    ]
    conn.executemany(
        """INSERT INTO orders (user_id, car_id, from_address, to_address, distance_km, passengers, payment_method, total_price, status, comment)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        orders,
    )

    reviews = [
        (1, 2, 5, "Машина приехала быстро, водитель вежливый, в салоне чисто."),
        (2, 3, 5, "Отличный бизнес-класс, доехали в аэропорт спокойно и точно ко времени."),
        (3, 4, 5, "Вместительный минивэн выручил всю семью с багажом."),
    ]
    conn.executemany(
        "INSERT INTO reviews (order_id, user_id, rating, comment) VALUES (?, ?, ?, ?)",
        reviews,
    )


def get_tariffs(conn):
    return conn.execute("SELECT * FROM tariffs ORDER BY base_price ASC").fetchall()


def get_cars(conn, tariff_id=None, only_free=False):
    sql = """
        SELECT c.*, t.name AS tariff_name, t.base_price, t.price_per_km
        FROM cars c
        JOIN tariffs t ON t.id = c.tariff_id
        WHERE 1=1
    """
    params = []
    if tariff_id:
        sql += " AND c.tariff_id = ?"
        params.append(tariff_id)
    if only_free:
        sql += " AND c.status = 'free'"
    sql += " ORDER BY c.tariff_id ASC, c.id ASC"
    return conn.execute(sql, params).fetchall()


def get_user_orders(conn, user_id):
    return conn.execute(
        """
        SELECT o.*, c.brand_model, c.plate_number, c.driver_name, t.name AS tariff_name,
               EXISTS(SELECT 1 FROM reviews r WHERE r.order_id = o.id) AS has_review
        FROM orders o
        JOIN cars c ON c.id = o.car_id
        JOIN tariffs t ON t.id = c.tariff_id
        WHERE o.user_id = ?
        ORDER BY o.id DESC
        """,
        (user_id,),
    ).fetchall()


def get_all_orders(conn):
    return conn.execute(
        """
        SELECT o.*, u.full_name AS client_name, u.phone AS client_phone,
               c.brand_model, c.plate_number, t.name AS tariff_name
        FROM orders o
        JOIN users u ON u.id = o.user_id
        JOIN cars c ON c.id = o.car_id
        JOIN tariffs t ON t.id = c.tariff_id
        ORDER BY o.id DESC
        """
    ).fetchall()


def get_recent_reviews(conn, limit=3):
    return conn.execute(
        """
        SELECT r.*, u.full_name, c.brand_model, t.name AS tariff_name
        FROM reviews r
        JOIN users u ON u.id = r.user_id
        JOIN orders o ON o.id = r.order_id
        JOIN cars c ON c.id = o.car_id
        JOIN tariffs t ON t.id = c.tariff_id
        ORDER BY r.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()


def create_order(conn, user_id, car_id, from_address, to_address, distance_km, passengers, payment_method, comment):
    car = conn.execute(
        """
        SELECT c.id, t.base_price, t.price_per_km
        FROM cars c
        JOIN tariffs t ON t.id = c.tariff_id
        WHERE c.id = ?
        """,
        (car_id,),
    ).fetchone()
    if not car:
        raise ValueError("Автомобиль не найден.")
    if len(from_address.strip()) < 3 or len(to_address.strip()) < 3:
        raise ValueError("Укажите адреса отправления и назначения.")
    if distance_km < 1:
        raise ValueError("Расстояние должно быть не менее 1 км.")

    total_price = car["base_price"] + distance_km * car["price_per_km"]
    cur = conn.execute(
        """
        INSERT INTO orders (user_id, car_id, from_address, to_address, distance_km, passengers, payment_method, total_price, status, comment)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'new', ?)
        """,
        (user_id, car_id, from_address.strip(), to_address.strip(), distance_km, passengers, payment_method, total_price, comment.strip()),
    )
    conn.commit()
    return cur.lastrowid


def get_admin_stats(conn):
    return conn.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM orders WHERE status != 'cancelled') AS total_orders,
            COALESCE((SELECT SUM(total_price) FROM orders WHERE status != 'cancelled'), 0) AS revenue,
            (SELECT COUNT(*) FROM cars WHERE status = 'free') AS free_cars,
            (SELECT COUNT(*) FROM cars) AS total_cars,
            COALESCE((SELECT ROUND(AVG(rating), 1) FROM reviews), 0) AS avg_rating
        """
    ).fetchone()
