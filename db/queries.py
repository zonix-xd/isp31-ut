from datetime import datetime


def get_zones_with_stats(conn):
    return conn.execute(
        """
        SELECT z.*, va.total_cars, va.active_cars, va.orders_count, va.total_revenue, va.avg_rating
        FROM zones z
        JOIN v_zone_analytics va ON va.id = z.id
        ORDER BY z.distance_to_center ASC
        """
    ).fetchall()


def get_features(conn):
    return conn.execute("SELECT * FROM features ORDER BY category, name").fetchall()


def get_car_classes(conn):
    return conn.execute("SELECT * FROM car_classes ORDER BY category, id").fetchall()


def get_cars(
    conn,
    category=None,
    zone_id=None,
    car_class_id=None,
    passengers=None,
    feature_ids=None,
    pickup_at=None,
    dropoff_at=None,
    include_maintenance=False,
):
    sql = ["SELECT * FROM v_cars_catalog WHERE 1=1"]
    params = []

    if not include_maintenance:
        sql.append("AND status = 'available'")

    if category in ("passenger", "transfer"):
        sql.append("AND class_category = ?")
        params.append(category)

    if zone_id:
        sql.append("AND zone_id = ?")
        params.append(zone_id)

    if car_class_id:
        sql.append("AND car_class_id = ?")
        params.append(car_class_id)

    if passengers and passengers > 0:
        sql.append("AND capacity >= ?")
        params.append(passengers)

    if feature_ids:
        placeholders = ",".join("?" for _ in feature_ids)
        sql.append(
            f"""
            AND id IN (
                SELECT car_id
                FROM car_features
                WHERE feature_id IN ({placeholders})
                GROUP BY car_id
                HAVING COUNT(DISTINCT feature_id) = ?
            )
            """
        )
        params.extend(feature_ids)
        params.append(len(feature_ids))

    if pickup_at and dropoff_at and dropoff_at > pickup_at:
        sql.append(
            """
            AND NOT EXISTS (
                SELECT 1
                FROM orders o
                WHERE o.car_id = v_cars_catalog.id
                  AND o.status != 'cancelled'
                  AND datetime(?) < datetime(o.dropoff_at)
                  AND datetime(?) > datetime(o.pickup_at)
            )
            """
        )
        params.extend([pickup_at, dropoff_at])

    sql.append("ORDER BY class_category ASC, price_per_hour ASC")
    return conn.execute("\n".join(sql), params).fetchall()


def get_car_detail(conn, car_id):
    car = conn.execute("SELECT * FROM v_cars_catalog WHERE id = ?", (car_id,)).fetchone()
    if not car:
        return None

    features = conn.execute(
        """
        SELECT f.id, f.name, f.category
        FROM features f
        JOIN car_features cf ON cf.feature_id = f.id
        WHERE cf.car_id = ?
        ORDER BY f.category, f.name
        """,
        (car_id,),
    ).fetchall()

    booked_slots = conn.execute(
        """
        SELECT pickup_at, dropoff_at, status
        FROM orders
        WHERE car_id = ?
          AND status != 'cancelled'
          AND datetime(dropoff_at) >= datetime('now', 'localtime')
        ORDER BY pickup_at ASC
        """,
        (car_id,),
    ).fetchall()

    reviews = conn.execute(
        """
        SELECT r.id, r.rating, r.comment, r.created_at, u.full_name
        FROM reviews r
        JOIN users u ON u.id = r.user_id
        WHERE r.car_id = ?
        ORDER BY r.created_at DESC
        """,
        (car_id,),
    ).fetchall()

    return {
        "car": car,
        "features": features,
        "booked_slots": booked_slots,
        "reviews": reviews,
    }


def get_options_with_availability(conn, pickup_at=None, dropoff_at=None):
    if pickup_at and dropoff_at and dropoff_at > pickup_at:
        return conn.execute(
            """
            SELECT
                opt.*,
                opt.total_stock - COALESCE((
                    SELECT SUM(oo.quantity)
                    FROM order_options oo
                    JOIN orders o ON o.id = oo.order_id
                    WHERE oo.option_id = opt.id
                      AND o.status != 'cancelled'
                      AND datetime(?) < datetime(o.dropoff_at)
                      AND datetime(?) > datetime(o.pickup_at)
                ), 0) AS available_stock
            FROM options opt
            ORDER BY opt.category, opt.name
            """,
            (pickup_at, dropoff_at),
        ).fetchall()

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    return conn.execute(
        """
        SELECT
            opt.*,
            opt.total_stock - COALESCE((
                SELECT SUM(oo.quantity)
                FROM order_options oo
                JOIN orders o ON o.id = oo.order_id
                WHERE oo.option_id = opt.id
                  AND o.status IN ('confirmed', 'in_progress')
                  AND datetime(?) >= datetime(o.pickup_at)
                  AND datetime(?) < datetime(o.dropoff_at)
            ), 0) AS available_stock
        FROM options opt
        ORDER BY opt.category, opt.name
        """,
        (now_str, now_str),
    ).fetchall()


def get_services(conn):
    return conn.execute("SELECT * FROM services ORDER BY price DESC").fetchall()


def get_recent_reviews(conn, limit=4):
    return conn.execute(
        """
        SELECT r.rating, r.comment, r.created_at, u.full_name, c.code AS car_code, c.title AS car_title, z.name AS zone_name
        FROM reviews r
        JOIN users u ON u.id = r.user_id
        JOIN cars c  ON c.id = r.car_id
        JOIN zones z ON z.id = c.zone_id
        ORDER BY r.created_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()


def create_order(
    conn,
    user_id,
    car_id,
    pickup_at,
    dropoff_at,
    pickup_address,
    dropoff_address,
    passengers_count,
    notes,
    option_items,
    service_items,
):
    hours_row = conn.execute(
        "SELECT CAST(ROUND((julianday(?) - julianday(?)) * 24.0) AS INTEGER) AS hours",
        (dropoff_at, pickup_at),
    ).fetchone()
    hours = hours_row["hours"] if hours_row and hours_row["hours"] else 0
    if hours <= 0:
        raise ValueError("Время окончания поездки должно быть позже времени подачи минимум на 1 час.")

    if len(pickup_address.strip()) < 3 or len(dropoff_address.strip()) < 3:
        raise ValueError("Укажите корректные адреса подачи и назначения (от 3 символов).")

    try:
        cur = conn.execute(
            """
            INSERT INTO orders (
                user_id, car_id, pickup_at, dropoff_at,
                pickup_address, dropoff_address, passengers_count, status, notes
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
            """,
            (
                user_id,
                car_id,
                pickup_at,
                dropoff_at,
                pickup_address.strip(),
                dropoff_address.strip(),
                passengers_count,
                notes.strip(),
            ),
        )
        order_id = cur.lastrowid

        for opt_id, qty in option_items:
            if qty <= 0:
                continue
            opt = conn.execute(
                """
                SELECT
                    opt.name,
                    opt.price_per_hour,
                    opt.total_stock - COALESCE((
                        SELECT SUM(oo.quantity)
                        FROM order_options oo
                        JOIN orders o ON o.id = oo.order_id
                        WHERE oo.option_id = opt.id
                          AND o.id != ?
                          AND o.status != 'cancelled'
                          AND datetime(?) < datetime(o.dropoff_at)
                          AND datetime(?) > datetime(o.pickup_at)
                    ), 0) AS available_stock
                FROM options opt
                WHERE opt.id = ?
                """,
                (order_id, pickup_at, dropoff_at, opt_id),
            ).fetchone()
            if not opt:
                raise ValueError("Выбранная опция не найдена.")
            if qty > opt["available_stock"]:
                raise ValueError(
                    f"Недостаточно оснащения «{opt['name']}» на выбранное время (доступно: {max(opt['available_stock'], 0)})."
                )
            conn.execute(
                """
                INSERT INTO order_options (order_id, option_id, quantity, hours, price_snapshot)
                VALUES (?, ?, ?, ?, ?)
                """,
                (order_id, opt_id, qty, hours, opt["price_per_hour"]),
            )

        for srv_id, qty in service_items:
            if qty <= 0:
                continue
            srv = conn.execute("SELECT price FROM services WHERE id = ?", (srv_id,)).fetchone()
            if not srv:
                raise ValueError("Выбранная услуга не найдена.")
            conn.execute(
                """
                INSERT INTO order_services (order_id, service_id, quantity, price_snapshot)
                VALUES (?, ?, ?, ?)
                """,
                (order_id, srv_id, qty, srv["price"]),
            )

        conn.commit()
        return order_id
    except Exception:
        conn.rollback()
        raise


def attach_order_items(conn, orders):
    result = []
    for o in orders:
        opts = conn.execute(
            """
            SELECT opt.name, oo.quantity, oo.hours, oo.price_snapshot
            FROM order_options oo
            JOIN options opt ON opt.id = oo.option_id
            WHERE oo.order_id = ?
            """,
            (o["id"],),
        ).fetchall()
        srv = conn.execute(
            """
            SELECT s.name, s.unit, os.quantity, os.price_snapshot
            FROM order_services os
            JOIN services s ON s.id = os.service_id
            WHERE os.order_id = ?
            """,
            (o["id"],),
        ).fetchall()
        item = dict(o)
        item["option_items"] = [dict(r) for r in opts]
        item["service_items"] = [dict(r) for r in srv]
        result.append(item)
    return result


def get_user_orders(conn, user_id):
    rows = conn.execute(
        "SELECT * FROM v_order_details WHERE user_id = ? ORDER BY created_at DESC, id DESC",
        (user_id,),
    ).fetchall()
    return attach_order_items(conn, rows)


def get_all_orders(conn, status_filter=None):
    if status_filter and status_filter in ("pending", "confirmed", "in_progress", "completed", "cancelled"):
        rows = conn.execute(
            "SELECT * FROM v_order_details WHERE status = ? ORDER BY pickup_at DESC, id DESC",
            (status_filter,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM v_order_details ORDER BY pickup_at DESC, id DESC"
        ).fetchall()
    return attach_order_items(conn, rows)


def add_payment(conn, order_id, amount, method):
    if amount <= 0:
        raise ValueError("Сумма оплаты должна быть больше нуля.")
    if method not in ("card", "sbp", "cash"):
        raise ValueError("Некорректный способ оплаты.")

    order = conn.execute("SELECT * FROM v_order_details WHERE id = ?", (order_id,)).fetchone()
    if not order:
        raise ValueError("Заказ не найден.")
    if order["status"] == "cancelled":
        raise ValueError("Нельзя оплатить отменённый заказ.")

    conn.execute(
        "INSERT INTO payments (order_id, amount, method, status) VALUES (?, ?, ?, 'paid')",
        (order_id, amount, method),
    )
    if order["status"] == "pending":
        conn.execute("UPDATE orders SET status = 'confirmed' WHERE id = ?", (order_id,))
    conn.commit()


def add_review(conn, order_id, user_id, rating, comment):
    order = conn.execute(
        "SELECT id, user_id, car_id, status FROM orders WHERE id = ?",
        (order_id,),
    ).fetchone()
    if not order or order["user_id"] != user_id:
        raise ValueError("Заказ не найден.")
    if order["status"] not in ("completed", "in_progress"):
        raise ValueError("Отзыв можно оставить после начала или завершения поездки.")
    if rating < 1 or rating > 5:
        raise ValueError("Оценка должна быть от 1 до 5.")
    if len(comment.strip()) < 5:
        raise ValueError("Напишите хотя бы пару слов в отзыве.")

    conn.execute(
        "INSERT INTO reviews (order_id, user_id, car_id, rating, comment) VALUES (?, ?, ?, ?, ?)",
        (order_id, user_id, order["car_id"], rating, comment.strip()),
    )
    conn.commit()


def get_admin_analytics(conn):
    kpis = conn.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM cars) AS total_cars,
            (SELECT COUNT(*) FROM cars WHERE status = 'available') AS active_cars,
            (SELECT COUNT(*) FROM orders WHERE status IN ('confirmed', 'in_progress', 'pending')) AS active_orders,
            (SELECT COUNT(*) FROM orders WHERE status != 'cancelled') AS total_orders,
            COALESCE((SELECT SUM(amount) FROM payments WHERE status = 'paid'), 0) AS paid_revenue,
            COALESCE((SELECT SUM(total_price) FROM orders WHERE status != 'cancelled'), 0) AS booked_revenue,
            (SELECT COUNT(*) FROM users WHERE role = 'client') AS total_clients,
            COALESCE((SELECT ROUND(AVG(rating), 1) FROM reviews), 0) AS avg_rating
        """
    ).fetchone()

    zone_stats = conn.execute("SELECT * FROM v_zone_analytics ORDER BY total_revenue DESC").fetchall()
    option_stats = conn.execute("SELECT * FROM v_option_usage ORDER BY total_revenue DESC").fetchall()

    class_revenue = conn.execute(
        """
        SELECT
            cc.name,
            cc.category,
            COUNT(DISTINCT o.id) AS orders_count,
            COALESCE(SUM(o.total_price), 0) AS revenue
        FROM car_classes cc
        LEFT JOIN cars c ON c.car_class_id = cc.id
        LEFT JOIN orders o ON o.car_id = c.id AND o.status != 'cancelled'
        GROUP BY cc.id
        ORDER BY revenue DESC
        """
    ).fetchall()

    return {
        "kpis": dict(kpis),
        "zone_stats": [dict(r) for r in zone_stats],
        "option_stats": [dict(r) for r in option_stats],
        "class_revenue": [dict(r) for r in class_revenue],
    }


def get_schema_overview(conn):
    table_rows = conn.execute(
        """
        SELECT name FROM sqlite_master
        WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
        ORDER BY name
        """
    ).fetchall()

    tables = []
    for tr in table_rows:
        tname = tr["name"]
        cols = conn.execute(f"PRAGMA table_info({tname})").fetchall()
        fks = conn.execute(f"PRAGMA foreign_key_list({tname})").fetchall()
        count = conn.execute(f"SELECT COUNT(*) FROM {tname}").fetchone()[0]
        tables.append(
            {
                "name": tname,
                "row_count": count,
                "columns": [dict(c) for c in cols],
                "foreign_keys": [dict(fk) for fk in fks],
            }
        )

    views = [
        dict(r)
        for r in conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'view' ORDER BY name"
        ).fetchall()
    ]
    triggers = [
        dict(r)
        for r in conn.execute(
            "SELECT name, tbl_name, sql FROM sqlite_master WHERE type = 'trigger' ORDER BY tbl_name, name"
        ).fetchall()
    ]
    return {"tables": tables, "views": views, "triggers": triggers}
