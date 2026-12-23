import os
import sqlite3
from datetime import date, datetime, timedelta
from functools import wraps

try:
    from flask import Flask, flash, g, jsonify, redirect, render_template, request, session, url_for
    from werkzeug.security import check_password_hash, generate_password_hash
except ImportError:
    from mini_flask import (
        Flask,
        check_password_hash,
        flash,
        g,
        generate_password_hash,
        jsonify,
        redirect,
        render_template,
        request,
        session,
        url_for,
    )

from db.init_db import DB_PATH, get_connection, init_database
from db import queries
from project_api import load_extra, road_weather

app = Flask(__name__)
app.secret_key = os.environ.get("TAXI_SECRET_KEY", "roma-taxi-local-key-2026")

init_database(reset=False)


def get_db():
    if "db" not in g:
        g.db = get_connection(DB_PATH)
    return g.db


@app.teardown_appcontext
def close_db(exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@app.before_request
def load_current_user():
    user_id = session.get("user_id")
    if user_id:
        g.user = get_db().execute(
            "SELECT id, full_name, email, phone, role FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    else:
        g.user = None


@app.context_processor
def inject_helpers():
    today = date.today()
    return {
        "current_user": g.user,
        "default_trip_date": (today + timedelta(days=1)).isoformat(),
        "default_start_time": "10:00",
        "default_hours": 2,
        "time_slots": [f"{h:02d}:00" for h in range(6, 24)],
        "duration_choices": [1, 2, 3, 4, 6, 8, 12, 24],
        "status_labels": {
            "pending": "Ожидает оплаты",
            "confirmed": "Подтверждён",
            "in_progress": "В пути",
            "completed": "Завершён",
            "cancelled": "Отменён",
            "available": "На линии",
            "maintenance": "На ТО",
        },
        "method_labels": {
            "card": "Банковская карта",
            "sbp": "СБП",
            "cash": "Наличные водителю",
        },
        "opt_category_labels": {
            "child": "Детская безопасность",
            "luggage": "Багаж и крыша",
            "comfort": "Комфорт в салоне",
            "winter": "Спорт и зима",
        },
    }


@app.template_filter("rub")
def format_rub(value):
    try:
        n = int(round(float(value or 0)))
    except (ValueError, TypeError):
        n = 0
    return f"{n:,}".replace(",", " ") + " ₽"


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Войдите в аккаунт, чтобы продолжить.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Требуется вход диспетчера / администратора.", "warning")
            return redirect(url_for("login", next=request.path))
        if g.user["role"] != "admin":
            flash("Доступ к этому разделу открыт только диспетчеру таксопарка.", "error")
            return redirect(url_for("index"))
        return view(*args, **kwargs)
    return wrapped


def _build_interval(trip_date, start_time, hours):
    if not trip_date:
        return None, None, None
    try:
        d = date.fromisoformat(str(trip_date).strip())
        hh_str, mm_str = (start_time or "10:00").strip().split(":")
        t_start = datetime.combine(d, datetime.min.time()).replace(
            hour=int(hh_str), minute=int(mm_str)
        )
    except (ValueError, AttributeError):
        return None, None, "Некорректная дата или время подачи."

    h_val = hours if hours is not None else 2
    if h_val < 1 or h_val > 72:
        return None, None, "Длительность поездки должна быть от 1 до 72 часов."

    t_end = t_start + timedelta(hours=h_val)
    return t_start.strftime("%Y-%m-%d %H:%M"), t_end.strftime("%Y-%m-%d %H:%M"), None


@app.route("/")
def index():
    conn = get_db()
    zones = queries.get_zones_with_stats(conn)
    cars = queries.get_cars(conn)
    economy_cars = [c for c in cars if c["car_class_id"] == 1][:1]
    comfort_cars = [c for c in cars if c["car_class_id"] == 2][:2]
    passenger_cars = economy_cars + comfort_cars
    if len(passenger_cars) < 3:
        passenger_cars = [c for c in cars if c["class_category"] == "passenger"][:3]

    minivan_cars = [c for c in cars if c["car_class_id"] == 3][:2]
    universal_cars = [c for c in cars if c["car_class_id"] == 4][:1]
    transfer_cars = minivan_cars + universal_cars

    options = queries.get_options_with_availability(conn)[:4]
    services = queries.get_services(conn)[:4]
    reviews = queries.get_recent_reviews(conn, limit=3)

    summary = conn.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM cars WHERE status = 'available') AS available_cars,
            (SELECT COUNT(*) FROM zones) AS zones_count,
            (SELECT COUNT(*) FROM options) AS option_types,
            COALESCE((SELECT ROUND(AVG(rating), 1) FROM reviews), 0) AS avg_rating
        """
    ).fetchone()

    weather_extra = None
    if request.args.get("weather") == "1":
        weather_extra = load_extra(road_weather)

    return render_template(
        "index.html",
        zones=zones,
        passenger_cars=passenger_cars,
        transfer_cars=transfer_cars,
        options=options,
        services=services,
        reviews=reviews,
        summary=summary,
        weather_extra=weather_extra,
    )


@app.route("/catalog")
def catalog():
    conn = get_db()
    category = request.args.get("category", "").strip()
    zone_id = request.args.get("zone_id", type=int)
    car_class_id = request.args.get("car_class_id", type=int)
    passengers = request.args.get("passengers", type=int)
    trip_date = request.args.get("trip_date", "").strip()
    start_time = request.args.get("start_time", "").strip() or "10:00"
    hours = request.args.get("hours", type=int) or 2
    feature_ids = [int(f) for f in request.args.getlist("feature") if f.isdigit()]

    pickup_at, dropoff_at, date_error = _build_interval(trip_date, start_time, hours)
    if date_error:
        trip_date = ""

    cars = queries.get_cars(
        conn,
        category=category or None,
        zone_id=zone_id,
        car_class_id=car_class_id,
        passengers=passengers,
        feature_ids=feature_ids or None,
        pickup_at=pickup_at,
        dropoff_at=dropoff_at,
    )

    return render_template(
        "catalog.html",
        cars=cars,
        zones=queries.get_zones_with_stats(conn),
        car_classes=queries.get_car_classes(conn),
        features=queries.get_features(conn),
        selected={
            "category": category,
            "zone_id": zone_id,
            "car_class_id": car_class_id,
            "passengers": passengers,
            "trip_date": trip_date,
            "start_time": start_time,
            "hours": hours,
            "feature_ids": feature_ids,
        },
        date_error=date_error,
    )


@app.route("/car/<int:car_id>", methods=["GET", "POST"])
def car_detail(car_id):
    conn = get_db()
    detail = queries.get_car_detail(conn, car_id)
    if not detail:
        flash("Автомобиль не найден.", "error")
        return redirect(url_for("catalog"))

    today = date.today()
    trip_date = request.values.get("trip_date", "").strip() or (today + timedelta(days=1)).isoformat()
    start_time = request.values.get("start_time", "").strip() or "10:00"
    hours = request.values.get("hours", type=int) or 2

    pickup_at, dropoff_at, interval_error = _build_interval(trip_date, start_time, hours)
    if interval_error:
        trip_date = (today + timedelta(days=1)).isoformat()
        start_time = "10:00"
        hours = 2
        pickup_at, dropoff_at, _ = _build_interval(trip_date, start_time, hours)

    options_list = queries.get_options_with_availability(conn, pickup_at, dropoff_at)
    services_list = queries.get_services(conn)

    if request.method == "POST":
        if g.user is None:
            flash("Войдите или зарегистрируйтесь, чтобы оформить заказ такси.", "warning")
            return redirect(url_for("login", next=url_for("car_detail", car_id=car_id)))

        passengers_count = request.form.get("passengers_count", type=int) or 1
        pickup_address = request.form.get("pickup_address", "")
        dropoff_address = request.form.get("dropoff_address", "")
        notes = request.form.get("notes", "")

        option_items = []
        for opt in options_list:
            qty = request.form.get(f"opt_{opt['id']}", type=int) or 0
            if qty > 0:
                option_items.append((opt["id"], qty))

        service_items = []
        for srv in services_list:
            qty = request.form.get(f"srv_{srv['id']}", type=int) or 0
            if qty > 0:
                service_items.append((srv["id"], qty))

        try:
            order_id = queries.create_order(
                conn=conn,
                user_id=g.user["id"],
                car_id=car_id,
                pickup_at=pickup_at,
                dropoff_at=dropoff_at,
                pickup_address=pickup_address,
                dropoff_address=dropoff_address,
                passengers_count=passengers_count,
                notes=notes,
                option_items=option_items,
                service_items=service_items,
            )
            flash(f"Заказ №{order_id} оформлен. Итоговая стоимость рассчитана базой данных.", "success")
            return redirect(url_for("cabinet"))
        except (sqlite3.IntegrityError, ValueError) as exc:
            flash(str(exc), "error")

    weather_extra = None
    if request.args.get("weather") == "1":
        weather_extra = load_extra(road_weather, trip_date)

    return render_template(
        "car_detail.html",
        car=detail["car"],
        features=detail["features"],
        booked_slots=detail["booked_slots"],
        reviews=detail["reviews"],
        options_list=options_list,
        services_list=services_list,
        trip_date=trip_date,
        start_time=start_time,
        hours=hours,
        weather_extra=weather_extra,
    )


@app.route("/options")
def options_page():
    conn = get_db()
    options_list = queries.get_options_with_availability(conn)
    services_list = queries.get_services(conn)
    return render_template(
        "options.html",
        options_list=options_list,
        services_list=services_list,
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("cabinet"))
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")

        if len(full_name) < 2 or "@" not in email or len(password) < 4:
            flash("Заполните имя, корректный email и пароль не короче 4 символов.", "error")
        else:
            conn = get_db()
            try:
                cur = conn.execute(
                    "INSERT INTO users (full_name, email, phone, password_hash, role) VALUES (?, ?, ?, ?, 'client')",
                    (full_name, email, phone or "+7 (900) 000-00-00", generate_password_hash(password)),
                )
                conn.commit()
                session["user_id"] = cur.lastrowid
                flash("Профиль создан. Теперь можно заказывать автомобили и трансферы.", "success")
                return redirect(url_for("cabinet"))
            except sqlite3.IntegrityError:
                flash("Пользователь с таким email уже зарегистрирован.", "error")
    return render_template("auth.html", mode="register")


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("admin_dashboard") if g.user["role"] == "admin" else url_for("cabinet"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            next_url = request.args.get("next")
            if next_url and next_url.startswith("/"):
                return redirect(next_url)
            return redirect(url_for("admin_dashboard") if user["role"] == "admin" else url_for("cabinet"))
        flash("Неверный email или пароль.", "error")
    return render_template("auth.html", mode="login")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Вы вышли из аккаунта.", "info")
    return redirect(url_for("index"))


@app.route("/cabinet")
@login_required
def cabinet():
    conn = get_db()
    orders = queries.get_user_orders(conn, g.user["id"])
    return render_template("cabinet.html", orders=orders)


@app.route("/order/<int:order_id>/pay", methods=["POST"])
@login_required
def pay_order(order_id):
    conn = get_db()
    order = conn.execute("SELECT * FROM v_order_details WHERE id = ?", (order_id,)).fetchone()
    if not order or (order["user_id"] != g.user["id"] and g.user["role"] != "admin"):
        flash("Заказ не найден.", "error")
        return redirect(url_for("cabinet"))

    method = request.form.get("method", "sbp")
    amount = request.form.get("amount", type=int) or order["balance_due"]
    try:
        queries.add_payment(conn, order_id, amount, method)
        flash(f"Платёж на {format_rub(amount)} проведён.", "success")
    except ValueError as exc:
        flash(str(exc), "error")
    return redirect(request.referrer or url_for("cabinet"))


@app.route("/order/<int:order_id>/cancel", methods=["POST"])
@login_required
def cancel_order(order_id):
    conn = get_db()
    order = conn.execute("SELECT id, user_id, status FROM orders WHERE id = ?", (order_id,)).fetchone()
    if not order or (order["user_id"] != g.user["id"] and g.user["role"] != "admin"):
        flash("Заказ не найден.", "error")
        return redirect(url_for("cabinet"))
    if order["status"] in ("completed", "cancelled"):
        flash("Этот заказ уже нельзя отменить.", "warning")
    else:
        conn.execute("UPDATE orders SET status = 'cancelled' WHERE id = ?", (order_id,))
        conn.commit()
        flash(f"Заказ №{order_id} отменён.", "info")
    return redirect(request.referrer or url_for("cabinet"))


@app.route("/order/<int:order_id>/review", methods=["POST"])
@login_required
def submit_review(order_id):
    conn = get_db()
    rating = request.form.get("rating", type=int) or 5
    comment = request.form.get("comment", "")
    try:
        queries.add_review(conn, order_id, g.user["id"], rating, comment)
        flash("Отзыв о поездке опубликован.", "success")
    except (sqlite3.IntegrityError, ValueError) as exc:
        flash(str(exc), "error")
    return redirect(url_for("cabinet"))


@app.route("/admin")
@admin_required
def admin_dashboard():
    conn = get_db()
    analytics = queries.get_admin_analytics(conn)
    status_filter = request.args.get("status", "").strip()
    orders = queries.get_all_orders(conn, status_filter or None)
    return render_template(
        "admin/dashboard.html",
        active_tab="overview",
        analytics=analytics,
        orders=orders,
        status_filter=status_filter,
    )


@app.route("/admin/orders/<int:order_id>/status", methods=["POST"])
@admin_required
def admin_order_status(order_id):
    new_status = request.form.get("status", "")
    if new_status not in ("pending", "confirmed", "in_progress", "completed", "cancelled"):
        flash("Недопустимый статус.", "error")
        return redirect(url_for("admin_dashboard"))
    conn = get_db()
    try:
        conn.execute("UPDATE orders SET status = ? WHERE id = ?", (new_status, order_id))
        conn.commit()
        flash(f"Статус заказа №{order_id} обновлён.", "success")
    except sqlite3.IntegrityError as exc:
        flash(str(exc), "error")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/cars", methods=["GET", "POST"])
@admin_required
def admin_cars():
    conn = get_db()
    if request.method == "POST":
        action = request.form.get("action", "create")
        if action == "toggle_status":
            car_id = request.form.get("car_id", type=int)
            car = conn.execute("SELECT status FROM cars WHERE id = ?", (car_id,)).fetchone()
            if car:
                next_status = "maintenance" if car["status"] == "available" else "available"
                conn.execute("UPDATE cars SET status = ? WHERE id = ?", (next_status, car_id))
                conn.commit()
                flash("Статус автомобиля обновлён.", "success")
        elif action == "create":
            code = request.form.get("code", "").strip().upper()
            title = request.form.get("title", "").strip()
            plate_number = request.form.get("plate_number", "").strip().upper()
            zone_id = request.form.get("zone_id", type=int)
            car_class_id = request.form.get("car_class_id", type=int)
            capacity = request.form.get("capacity", type=int) or 4
            trunk_liters = request.form.get("trunk_liters", type=int) or 480
            price_per_hour = request.form.get("price_per_hour", type=int) or 750
            description = request.form.get("description", "").strip()
            feature_ids = [int(f) for f in request.form.getlist("features") if f.isdigit()]
            try:
                cur = conn.execute(
                    """
                    INSERT INTO cars (code, title, plate_number, zone_id, car_class_id, capacity, trunk_liters, price_per_hour, status, description)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'available', ?)
                    """,
                    (code, title, plate_number, zone_id, car_class_id, capacity, trunk_liters, price_per_hour, description),
                )
                car_id = cur.lastrowid
                for feat_id in feature_ids:
                    conn.execute(
                        "INSERT INTO car_features (car_id, feature_id) VALUES (?, ?)",
                        (car_id, feat_id),
                    )
                conn.commit()
                flash(f"Автомобиль {code} ({plate_number}) добавлен в парк.", "success")
            except sqlite3.IntegrityError as exc:
                conn.rollback()
                flash(f"Ошибка при добавлении автомобиля: {exc}", "error")
        return redirect(url_for("admin_cars"))

    cars = queries.get_cars(conn, include_maintenance=True)
    return render_template(
        "admin/cars.html",
        active_tab="cars",
        cars=cars,
        zones=queries.get_zones_with_stats(conn),
        car_classes=queries.get_car_classes(conn),
        features=queries.get_features(conn),
    )


@app.route("/admin/inventory", methods=["GET", "POST"])
@admin_required
def admin_inventory():
    conn = get_db()
    if request.method == "POST":
        kind = request.form.get("kind")
        if kind == "option_update":
            opt_id = request.form.get("id", type=int)
            price = request.form.get("price_per_hour", type=int)
            stock = request.form.get("total_stock", type=int)
            if opt_id and price and price > 0 and stock is not None and stock >= 0:
                conn.execute(
                    "UPDATE options SET price_per_hour = ?, total_stock = ? WHERE id = ?",
                    (price, stock, opt_id),
                )
                conn.commit()
                flash("Параметры доп. оснащения обновлены.", "success")
        elif kind == "service_update":
            srv_id = request.form.get("id", type=int)
            price = request.form.get("price", type=int)
            if srv_id and price and price > 0:
                conn.execute("UPDATE services SET price = ? WHERE id = ?", (price, srv_id))
                conn.commit()
                flash("Тариф услуги обновлён.", "success")
        return redirect(url_for("admin_inventory"))

    option_stats = conn.execute("SELECT * FROM v_option_usage ORDER BY category, name").fetchall()
    services = queries.get_services(conn)
    return render_template(
        "admin/inventory.html",
        active_tab="inventory",
        option_stats=option_stats,
        services=services,
    )


@app.route("/admin/database")
@admin_required
def admin_database():
    conn = get_db()
    schema_info = queries.get_schema_overview(conn)
    return render_template(
        "admin/database.html",
        active_tab="database",
        schema_info=schema_info,
    )


@app.route("/api/zones")
def api_zones():
    conn = get_db()
    zones = [dict(z) for z in queries.get_zones_with_stats(conn)]
    return jsonify({"count": len(zones), "zones": zones})


@app.route("/api/cars")
def api_cars():
    conn = get_db()
    category = request.args.get("category", "").strip()
    zone_id = request.args.get("zone_id", type=int)
    car_class_id = request.args.get("car_class_id", type=int)
    passengers = request.args.get("passengers", type=int)
    trip_date = request.args.get("trip_date", "").strip()
    start_time = request.args.get("start_time", "").strip() or "10:00"
    hours = request.args.get("hours", type=int) or 2

    pickup_at, dropoff_at, err = _build_interval(trip_date, start_time, hours)
    if err:
        return jsonify({"error": err}), 400

    rows = queries.get_cars(
        conn,
        category=category or None,
        zone_id=zone_id,
        car_class_id=car_class_id,
        passengers=passengers,
        pickup_at=pickup_at,
        dropoff_at=dropoff_at,
    )
    cars = [dict(c) for c in rows]
    return jsonify({"count": len(cars), "cars": cars})


@app.route("/api/cars/<int:car_id>")
def api_car_detail(car_id):
    conn = get_db()
    detail = queries.get_car_detail(conn, car_id)
    if not detail:
        return jsonify({"error": "Автомобиль не найден."}), 404
    return jsonify(
        {
            "car": dict(detail["car"]),
            "features": [dict(f) for f in detail["features"]],
            "booked_slots": [dict(b) for b in detail["booked_slots"]],
            "reviews": [dict(r) for r in detail["reviews"]],
        }
    )


@app.route("/api/weather")
def api_weather():
    trip_date = request.args.get("trip_date", "").strip() or None
    result = load_extra(road_weather, trip_date)
    status_code = 503 if result.get("error") else 200
    return jsonify(result), status_code


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
