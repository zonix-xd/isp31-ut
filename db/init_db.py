import os
import sqlite3
import sys
from datetime import date, datetime, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

try:
    from werkzeug.security import generate_password_hash
except ImportError:
    from mini_flask import generate_password_hash

DB_PATH = os.path.join(BASE_DIR, "taxi.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")


def get_connection(db_path=DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_database(reset=False, db_path=DB_PATH):
    if reset and os.path.exists(db_path):
        os.remove(db_path)

    is_new = not os.path.exists(db_path)
    conn = get_connection(db_path)
    try:
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            conn.executescript(f.read())

        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if is_new or user_count == 0:
            seed_data(conn)
            conn.commit()
    finally:
        conn.close()


def seed_data(conn):
    users = [
        ("Рома (Диспетчер)", "admin@romataxi.ru", "+7 (912) 440-10-01", generate_password_hash("admin123"), "admin"),
        ("Марина Соколова", "marina@example.ru", "+7 (922) 510-28-14", generate_password_hash("guest123"), "client"),
        ("Дмитрий Волков", "volkov@example.ru", "+7 (904) 815-77-30", generate_password_hash("guest123"), "client"),
        ("Ольга Кузнецова", "olga.k@example.ru", "+7 (950) 312-09-42", generate_password_hash("guest123"), "client"),
        ("Сергей Лебедев", "lebedev@example.ru", "+7 (919) 604-55-18", generate_password_hash("guest123"), "client"),
        ("Екатерина Морозова", "morozova@example.ru", "+7 (963) 220-11-89", generate_password_hash("guest123"), "client"),
    ]
    conn.executemany(
        "INSERT INTO users (full_name, email, phone, password_hash, role) VALUES (?, ?, ?, ?, ?)",
        users,
    )

    zones = [
        ("Центр города", "ЦНТ", "Центральные кварталы, главная площадь и культурные объекты с быстрой подачей.", 1, 4, "Выделенные полосы и проспекты", 46, 45),
        ("Вокзальный узел", "ВКЗ", "Ж/д вокзал, автостанция и прилегающие улицы для встреч с поездов.", 3, 5, "Привокзальная развязка", 76, 28),
        ("Деловой квартал", "ДЕЛ", "Бизнес-центры, технопарк и гостиницы повышенного класса комфорта.", 5, 7, "Магистральные улицы", 25, 32),
        ("Аэропорт и трасса", "АЭР", "Въездная эстакада, терминал вылета и загородные шоссейные маршруты.", 18, 12, "Скоростное шоссе", 74, 72),
    ]
    conn.executemany(
        """INSERT INTO zones (name, code, description, distance_to_center, pickup_minutes, road_type, map_x, map_y)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        zones,
    )

    car_classes = [
        ("Эконом-седан", "passenger", "Практичные городские седаны с кондиционером для ежедневных поездок без переплат.", "images/car-economy.svg"),
        ("Комфорт и Бизнес", "passenger", "Просторные седаны с мягкой подвеской, USB-зарядками и тихим салоном.", "images/car-comfort.svg"),
        ("Минивэн 6–7 мест", "transfer", "Комфортабельные минивэны для семьи, делегаций и поездок с большим багажом.", "images/car-minivan.svg"),
        ("Трансфер-универсал", "transfer", "Вместительные автомобили для аэропорта, дачи и перевозки спортивного инвентаря.", "images/car-transfer.svg"),
    ]
    conn.executemany(
        "INSERT INTO car_classes (name, category, description, image_path) VALUES (?, ?, ?, ?)",
        car_classes,
    )

    cars = [
        ("Э-01", "Hyundai Solaris · Борт 01", "А101МР 777", 1, 1, 4, 480, 650, "available",
         "Чистый городской седан с климат-контролем, держателем телефона и плавным ходом по центру.", "images/car-e01.svg"),
        ("Э-02", "Skoda Rapid · Борт 02", "В214КС 777", 2, 1, 4, 530, 700, "available",
         "Лифтбек с глубоким багажником — удобно помещаются два крупных чемодана с поезда.", "images/car-e02.svg"),
        ("Э-03", "Kia Rio X · Борт 03", "Е309ТН 777", 3, 1, 4, 450, 680, "available",
         "Уверенный городской хэтчбек с высоким клиренсом, подогревом сидений и быстрой подачей.", "images/car-e03.svg"),
        ("К-01", "Kia K5 Комфорт · Борт 04", "К450АВ 777", 1, 2, 4, 510, 980, "available",
         "Просторный седан бизнес-силуэта с раздельной вентиляцией заднего ряда и USB-C разъёмами.", "images/car-k01.svg"),
        ("К-02", "Toyota Camry · Борт 05", "М777ОР 777", 3, 2, 4, 524, 1250, "available",
         "Тихий представительский седан для деловых встреч, переговоров и трансферов партнёров.", "images/car-k02.svg"),
        ("Б-01", "Genesis G80 Бизнес · Борт 06", "Х800ХХ 777", 3, 2, 3, 460, 1650, "maintenance",
         "Флагманский бизнес-класс с кожаным салоном и шторками. Плановое сезонное ТО.", "images/car-b01.svg"),
        ("М-01", "Hyundai Staria · Борт 07", "О512УЕ 777", 4, 3, 7, 1180, 1550, "available",
         "Панорамный 7-местный минивэн с раздельными капитанскими креслами и местом под 6 чемоданов.", "images/car-m01.svg"),
        ("М-02", "Volkswagen Caravelle · Борт 08", "Р620НС 777", 2, 3, 7, 1300, 1600, "available",
         "Надёжный микроавтобус для групповых встреч на вокзале, корпоративных выездов и экскурсий.", "images/car-m02.svg"),
        ("М-03", "Kia Carnival · Борт 09", "С904ТА 777", 1, 3, 6, 1050, 1490, "available",
         "Семейный минивэн с мягкой подвеской, шторками на окнах и двумя креплениями Isofix.", "images/car-m03.svg"),
        ("Т-01", "Skoda Octavia Combi · Борт 10", "Т340ВК 777", 4, 4, 4, 640, 920, "available",
         "Вместительный универсал для дальних поездок в аэропорт, перевозки колясок и чемоданов.", "images/car-t01.svg"),
        ("Т-02", "Lada Largus Cross · Борт 11", "У118МХ 777", 4, 4, 5, 780, 840, "available",
         "Практичный универсал с рейлингами для багажного бокса, дачных поездок и загородных маршрутов.", "images/car-t02.svg"),
    ]
    conn.executemany(
        """INSERT INTO cars (code, title, plate_number, zone_id, car_class_id, capacity, trunk_liters, price_per_hour, status, description, image_path)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        cars,
    )

    features = [
        ("Климат-контроль", "comfort"),
        ("Зарядка USB-C и Type-A", "comfort"),
        ("Крепление Isofix", "safety"),
        ("Wi-Fi в салоне", "comfort"),
        ("Перевозка питомцев", "rules"),
        ("Большой багажник", "comfort"),
        ("Оплата картой в салоне", "comfort"),
        ("Тихая поездка", "rules"),
        ("Шторки на окнах", "safety"),
    ]
    conn.executemany("INSERT INTO features (name, category) VALUES (?, ?)", features)

    car_features = [
        (1, 1), (1, 2), (1, 3), (1, 7),
        (2, 1), (2, 2), (2, 5), (2, 6), (2, 7),
        (3, 1), (3, 2), (3, 3), (3, 5), (3, 7),
        (4, 1), (4, 2), (4, 3), (4, 4), (4, 7), (4, 8),
        (5, 1), (5, 2), (5, 4), (5, 7), (5, 8), (5, 9),
        (6, 1), (6, 2), (6, 4), (6, 8), (6, 9),
        (7, 1), (7, 2), (7, 3), (7, 4), (7, 6), (7, 7), (7, 9),
        (8, 1), (8, 2), (8, 3), (8, 6), (8, 7),
        (9, 1), (9, 2), (9, 3), (9, 4), (9, 6), (9, 9),
        (10, 1), (10, 2), (10, 3), (10, 5), (10, 6), (10, 7),
        (11, 1), (11, 5), (11, 6), (11, 7),
    ]
    conn.executemany("INSERT INTO car_features (car_id, feature_id) VALUES (?, ?)", car_features)

    options = [
        ("Детское кресло (9–36 кг)", "child", 120, 10, "Сертифицированное кресло с креплением Isofix и пятиточечными ремнями."),
        ("Автолюлька для младенцев", "child", 150, 5, "Анатомическая люлька группы 0+ для безопасной выписки и поездок с грудничком."),
        ("Детский бустер", "child", 80, 12, "Компактное сиденье-бустер с подлокотниками для детей от 6 лет."),
        ("Багажный бокс на крышу (450 л)", "luggage", 220, 4, "Аэродинамический закрытый бокс для дополнительного багажа и сумок."),
        ("Крепление для лыж и сноубордов", "winter", 180, 6, "Магнитно-реечный фиксатор на 4 пары лыж или 2 сноуборда."),
        ("Защитный гамак для питомцев", "comfort", 110, 7, "Непромокаемый чехол на задний диван и поводок-фиксатор к ремню."),
        ("Портативный Wi-Fi роутер + инвертор 220В", "comfort", 140, 6, "Стабильный 4G-интернет и розетка 220В для работы с ноутбуком в дороге."),
    ]
    conn.executemany(
        "INSERT INTO options (name, category, price_per_hour, total_stock, description) VALUES (?, ?, ?, ?, ?)",
        options,
    )

    services = [
        ("Встреча с табличкой в терминале", "встреча", 500, "Водитель встречает пассажиров в зоне прилёта или на перроне и провожает до авто."),
        ("Помощь с крупногабаритным багажом", "услуга", 350, "Погрузка чемоданов, колясок и коробок в багажник и выгрузка у подъезда."),
        ("Подача точно к минуте (приоритет)", "подача", 250, "Резерв автомобиля за 25 минут до времени подачи без задержек в час пик."),
        ("Курьерская передача документов", "доставка", 600, "Передача пакета, ключей или посылки лично в руки получателю по фотоотчёту."),
        ("Сверхнормативное ожидание (30 мин)", "пакет", 400, "Дополнительное время ожидания водителя при задержке рейса или встречи."),
    ]
    conn.executemany(
        "INSERT INTO services (name, unit, price, description) VALUES (?, ?, ?, ?)",
        services,
    )

    today = date.today()

    def dt(offset_days, hour, duration_hours):
        start = datetime.combine(today + timedelta(days=offset_days), datetime.min.time()).replace(hour=hour)
        end = start + timedelta(hours=duration_hours)
        return start.strftime("%Y-%m-%d %H:%M"), end.strftime("%Y-%m-%d %H:%M")

    orders = [
        (2, 1, *dt(-12, 10, 2), "ул. Ленина, 14", "Бизнес-центр «Атриум»", 2, "completed", "Подача к главному входу."),
        (3, 7, *dt(-10, 8, 4), "Аэропорт, терминал A", "гостиница «Центральная»", 5, "completed", "Встреча семьи с багажом после рейса."),
        (4, 4, *dt(-8, 14, 3), "пр. Мира, 42", "Технопарк «Горизонт»", 2, "completed", "Нужна тихая поездка для звонка."),
        (5, 8, *dt(-6, 9, 5), "Ж/д вокзал, перрон 2", "Загородный клуб «Лесной»", 6, "completed", "Делегация, 5 чемоданов."),
        (6, 2, *dt(-4, 18, 2), "ул. Советская, 88", "Ж/д вокзал", 2, "completed", "Поезд отправляется в 20:40."),
        (2, 10, *dt(-2, 11, 3), "ТЦ «Галерея»", "Коттеджный пос. Светлый", 3, "completed", "Едем с собакой в переноске."),
        (3, 4, *dt(0, 13, 3), "Деловой квартал, д. 5", "Аэропорт, терминал B", 2, "in_progress", "Водитель уже в пути по маршруту."),
        (4, 9, *dt(0, 16, 4), "ул. Пушкина, 19", "Парк-отель «Озёрный»", 4, "in_progress", "Нужны два детских кресла."),
        (5, 5, *dt(1, 10, 3), "Отель «Метрополь»", "Выставочный центр", 2, "confirmed", "Деловой трансфер к открытию форума."),
        (6, 7, *dt(2, 9, 4), "Аэропорт, терминал A", "ул. Набережная, 3", 6, "pending", "Прилёт утреннего рейса, встреча с табличкой."),
        (2, 11, *dt(4, 12, 3), "ул. Гагарина, 7", "Станция дачная «Сосны»", 3, "confirmed", "Перевозка вещей с боксом на крыше."),
        (4, 1, *dt(5, 15, 2), "ул. Карла Маркса, 21", "Вокзал", 1, "cancelled", "Поездку перенесли на следующую неделю."),
    ]
    conn.executemany(
        """INSERT INTO orders (
               user_id, car_id, pickup_at, dropoff_at, pickup_address, dropoff_address,
               passengers_count, status, notes
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        orders,
    )

    order_options = [
        (1, 7, 1, 2, 140),
        (2, 1, 1, 4, 120),
        (2, 4, 1, 4, 220),
        (3, 7, 1, 3, 140),
        (6, 6, 1, 3, 110),
        (7, 7, 1, 3, 140),
        (8, 1, 1, 4, 120),
        (8, 3, 1, 4, 80),
        (10, 1, 1, 4, 120),
        (10, 4, 1, 4, 220),
        (11, 4, 1, 3, 220),
    ]
    conn.executemany(
        """INSERT INTO order_options (order_id, option_id, quantity, hours, price_snapshot)
           VALUES (?, ?, ?, ?, ?)""",
        order_options,
    )

    order_services = [
        (1, 3, 1, 250),
        (2, 1, 1, 500),
        (2, 2, 1, 350),
        (3, 3, 1, 250),
        (4, 1, 1, 500),
        (4, 2, 1, 350),
        (5, 2, 1, 350),
        (7, 3, 1, 250),
        (9, 3, 1, 250),
        (10, 1, 1, 500),
        (11, 2, 1, 350),
    ]
    conn.executemany(
        """INSERT INTO order_services (order_id, service_id, quantity, price_snapshot)
           VALUES (?, ?, ?, ?)""",
        order_services,
    )

    totals = {
        row["id"]: row["total_price"]
        for row in conn.execute("SELECT id, total_price FROM orders").fetchall()
    }
    payments = [
        (1, totals[1], "card", "paid", (today - timedelta(days=12)).isoformat() + " 12:15:00"),
        (2, totals[2], "sbp",  "paid", (today - timedelta(days=10)).isoformat() + " 12:10:00"),
        (3, totals[3], "card", "paid", (today - timedelta(days=8)).isoformat() + " 17:05:00"),
        (4, totals[4], "cash", "paid", (today - timedelta(days=6)).isoformat() + " 14:20:00"),
        (5, totals[5], "sbp",  "paid", (today - timedelta(days=4)).isoformat() + " 20:00:00"),
        (6, totals[6], "card", "paid", (today - timedelta(days=2)).isoformat() + " 14:05:00"),
        (7, totals[7], "card", "paid", today.isoformat() + " 12:45:00"),
        (8, totals[8] // 2, "sbp", "paid", today.isoformat() + " 15:10:00"),
        (9, totals[9], "sbp",  "paid", today.isoformat() + " 09:30:00"),
        (11, totals[11] // 2, "card", "paid", today.isoformat() + " 11:00:00"),
    ]
    conn.executemany(
        "INSERT INTO payments (order_id, amount, method, status, paid_at) VALUES (?, ?, ?, ?, ?)",
        payments,
    )

    reviews = [
        (1, 2, 1, 5, "Машина приехала в центр за 3 минуты, салон чистый, водитель очень аккуратный."),
        (2, 3, 7, 5, "Отличный минивэн после перелёта: встретили с табличкой, весь багаж влез без проблем."),
        (3, 4, 4, 4, "Тихий и просторный Kia K5, успела спокойно провести рабочий созвон по дороге."),
        (4, 5, 8, 5, "Комфортная поездка всей командой от вокзала, всё точно по расписанию."),
        (5, 6, 2, 5, "Большой багажник у Rapid выручил — два чемодана поместились идеально."),
        (6, 2, 10, 5, "Поехали с собакой за город без лишних вопросов, в машине есть гамак на сиденье."),
    ]
    conn.executemany(
        "INSERT INTO reviews (order_id, user_id, car_id, rating, comment) VALUES (?, ?, ?, ?, ?)",
        reviews,
    )


if __name__ == "__main__":
    init_database(reset=True)
    print(f"База данных инициализирована: {DB_PATH}")
