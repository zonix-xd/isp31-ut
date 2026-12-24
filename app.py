import base64
import hashlib
import hmac
import json
import mimetypes
import os
import sqlite3
import urllib.parse
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import db
import views

SECRET_KEY = b"roma-taxi-simple-key-2026"
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


def sign_session(data: dict) -> str:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(SECRET_KEY, b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"taxi_sess={b64}.{sig}; Path=/; HttpOnly; SameSite=Lax"


def read_session(cookie_header: str) -> dict:
    if not cookie_header:
        return {}
    jar = cookies.SimpleCookie()
    try:
        jar.load(cookie_header)
    except cookies.CookieError:
        return {}
    morsel = jar.get("taxi_sess")
    if not morsel or "." not in morsel.value:
        return {}
    b64, sig = morsel.value.rsplit(".", 1)
    expected = hmac.new(SECRET_KEY, b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return {}
    try:
        pad = "=" * (-len(b64) % 4)
        return json.loads(base64.urlsafe_b64decode(b64 + pad).decode("utf-8"))
    except Exception:
        return {}


class TaxiHandler(BaseHTTPRequestHandler):
    def _send_html(self, html_text: str, status: int = 200, sess_data=None) -> None:
        body = html_text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if sess_data is not None:
            self.send_header("Set-Cookie", sign_session(sess_data))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _redirect(self, location: str, sess_data=None) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        if sess_data is not None:
            self.send_header("Set-Cookie", sign_session(sess_data))
        self.end_headers()

    def _serve_static(self, rel_path: str) -> None:
        safe = os.path.normpath(urllib.parse.unquote(rel_path)).lstrip("\\/")
        if safe.startswith(".."):
            self._send_html("Forbidden", status=403)
            return
        full = os.path.join(STATIC_DIR, safe)
        if not os.path.isfile(full):
            self._send_html("Not Found", status=404)
            return
        ctype, _ = mimetypes.guess_type(full)
        if full.endswith(".svg"):
            ctype = "image/svg+xml"
        elif full.endswith(".css"):
            ctype = "text/css; charset=utf-8"
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _read_form(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", errors="replace") if length > 0 else ""
        return {k: v[0] for k, v in urllib.parse.parse_qs(raw, keep_blank_values=True).items()}

    def _get_context(self):
        sess = read_session(self.headers.get("Cookie", ""))
        flash = sess.pop("flash", None)
        conn = db.get_connection()
        user = None
        if sess.get("uid"):
            user = conn.execute(
                "SELECT id, full_name, email, phone, role FROM users WHERE id = ?",
                (sess["uid"],),
            ).fetchone()
        return conn, sess, user, flash

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path.startswith("/static/"):
            self._serve_static(path[len("/static/") :])
            return

        conn, sess, user, flash = self._get_context()
        new_sess = sess if flash is not None else None
        try:
            if path == "/":
                car_id = int(qs["car_id"][0]) if "car_id" in qs and qs["car_id"][0].isdigit() else None
                html_page = views.home_page(
                    tariffs=db.get_tariffs(conn),
                    free_cars=db.get_cars(conn, only_free=True),
                    reviews=db.get_recent_reviews(conn),
                    stats=db.get_admin_stats(conn),
                    user=user,
                    selected_car_id=car_id,
                    flash=flash,
                )
                self._send_html(html_page, sess_data=new_sess)
            elif path == "/cars":
                tid = int(qs["tariff"][0]) if "tariff" in qs and qs["tariff"][0].isdigit() else None
                html_page = views.cars_page(
                    cars=db.get_cars(conn, tariff_id=tid),
                    tariffs=db.get_tariffs(conn),
                    selected_tariff=tid,
                    user=user,
                    flash=flash,
                )
                self._send_html(html_page, sess_data=new_sess)
            elif path == "/login":
                if user:
                    self._redirect("/admin" if user["role"] == "admin" else "/cabinet")
                    return
                self._send_html(views.auth_page("login", flash=flash), sess_data=new_sess)
            elif path == "/register":
                if user:
                    self._redirect("/cabinet")
                    return
                self._send_html(views.auth_page("register", flash=flash), sess_data=new_sess)
            elif path == "/cabinet":
                if not user:
                    sess["flash"] = ("err", "Войдите в аккаунт, чтобы увидеть заказы.")
                    self._redirect("/login", sess_data=sess)
                    return
                orders = db.get_user_orders(conn, user["id"])
                self._send_html(views.cabinet_page(orders, user, flash=flash), sess_data=new_sess)
            elif path == "/admin":
                if not user:
                    sess["flash"] = ("err", "Войдите под аккаунтом диспетчера (Ромы).")
                    self._redirect("/login", sess_data=sess)
                    return
                if user["role"] != "admin":
                    sess["flash"] = ("err", "Доступ только для диспетчера (Ромы).")
                    self._redirect("/cabinet", sess_data=sess)
                    return
                html_page = views.admin_page(
                    stats=db.get_admin_stats(conn),
                    orders=db.get_all_orders(conn),
                    cars=db.get_cars(conn),
                    tariffs=db.get_tariffs(conn),
                    user=user,
                    flash=flash,
                )
                self._send_html(html_page, sess_data=new_sess)
            elif path == "/api/cars":
                cars = [dict(c) for c in db.get_cars(conn)]
                self._send_json({"count": len(cars), "cars": cars})
            elif path == "/api/tariffs":
                tariffs = [dict(t) for t in db.get_tariffs(conn)]
                self._send_json({"count": len(tariffs), "tariffs": tariffs})
            else:
                self._send_html("Страница не найдена", status=404)
        finally:
            conn.close()

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        form = self._read_form()
        conn, sess, user, _ = self._get_context()
        try:
            if path == "/login":
                email = form.get("email", "").strip().lower()
                pw = form.get("password", "")
                row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
                if row and db.verify_password(row["password_hash"], pw):
                    sess["uid"] = row["id"]
                    self._redirect("/admin" if row["role"] == "admin" else "/cabinet", sess_data=sess)
                else:
                    sess["flash"] = ("err", "Неверный email или пароль.")
                    self._redirect("/login", sess_data=sess)

            elif path == "/register":
                name = form.get("full_name", "").strip()
                email = form.get("email", "").strip().lower()
                phone = form.get("phone", "").strip() or "+7 (900) 000-00-00"
                pw = form.get("password", "")
                if len(name) < 2 or "@" not in email or len(pw) < 4:
                    sess["flash"] = ("err", "Заполните имя, email и пароль (от 4 символов).")
                    self._redirect("/register", sess_data=sess)
                else:
                    try:
                        cur = conn.execute(
                            "INSERT INTO users (full_name, email, phone, password_hash, role) VALUES (?, ?, ?, ?, 'client')",
                            (name, email, phone, db.hash_password(pw)),
                        )
                        conn.commit()
                        sess["uid"] = cur.lastrowid
                        sess["flash"] = ("ok", "Регистрация прошла успешно.")
                        self._redirect("/cabinet", sess_data=sess)
                    except sqlite3.IntegrityError:
                        sess["flash"] = ("err", "Этот email уже зарегистрирован.")
                        self._redirect("/register", sess_data=sess)

            elif path == "/logout":
                self._redirect("/", sess_data={})

            elif path == "/order":
                if not user:
                    sess["flash"] = ("err", "Войдите в аккаунт для оформления заказа.")
                    self._redirect("/login", sess_data=sess)
                    return
                try:
                    oid = db.create_order(
                        conn=conn,
                        user_id=user["id"],
                        car_id=int(form.get("car_id", "0")),
                        from_address=form.get("from_address", ""),
                        to_address=form.get("to_address", ""),
                        distance_km=int(form.get("distance_km", "1")),
                        passengers=int(form.get("passengers", "1")),
                        payment_method=form.get("payment_method", "card"),
                        comment=form.get("comment", ""),
                    )
                    sess["flash"] = ("ok", f"Заказ №{oid} успешно создан!")
                    self._redirect("/cabinet", sess_data=sess)
                except (sqlite3.IntegrityError, ValueError) as exc:
                    sess["flash"] = ("err", str(exc))
                    self._redirect("/", sess_data=sess)

            elif path == "/cabinet/cancel":
                if user:
                    oid = int(form.get("order_id", "0"))
                    conn.execute("UPDATE orders SET status = 'cancelled' WHERE id = ? AND user_id = ? AND status = 'new'", (oid, user["id"]))
                    conn.commit()
                    sess["flash"] = ("ok", f"Заказ №{oid} отменён.")
                self._redirect("/cabinet", sess_data=sess)

            elif path == "/cabinet/review":
                if user:
                    oid = int(form.get("order_id", "0"))
                    rating = int(form.get("rating", "5"))
                    comment = form.get("comment", "").strip()
                    order = conn.execute("SELECT id FROM orders WHERE id = ? AND user_id = ? AND status = 'completed'", (oid, user["id"])).fetchone()
                    if order and len(comment) >= 4:
                        try:
                            conn.execute("INSERT INTO reviews (order_id, user_id, rating, comment) VALUES (?, ?, ?, ?)", (oid, user["id"], rating, comment))
                            conn.commit()
                            sess["flash"] = ("ok", "Спасибо за отзыв!")
                        except sqlite3.IntegrityError:
                            sess["flash"] = ("err", "Отзыв уже добавлен.")
                self._redirect("/cabinet", sess_data=sess)

            elif path == "/admin/order_status" and user and user["role"] == "admin":
                oid = int(form.get("order_id", "0"))
                st = form.get("status", "new")
                if st in ("new", "in_progress", "completed", "cancelled"):
                    conn.execute("UPDATE orders SET status = ? WHERE id = ?", (st, oid))
                    conn.commit()
                    sess["flash"] = ("ok", f"Статус заказа №{oid} обновлён.")
                self._redirect("/admin", sess_data=sess)

            elif path == "/admin/car_status" and user and user["role"] == "admin":
                cid = int(form.get("car_id", "0"))
                st = form.get("status", "free")
                if st in ("free", "busy", "repair"):
                    conn.execute("UPDATE cars SET status = ? WHERE id = ?", (st, cid))
                    conn.commit()
                    sess["flash"] = ("ok", "Статус автомобиля обновлён.")
                self._redirect("/admin", sess_data=sess)

            elif path == "/admin/car_add" and user and user["role"] == "admin":
                try:
                    tid = int(form.get("tariff_id") or 1)
                    brand = form.get("brand_model", "").strip()
                    plate = form.get("plate_number", "").strip().upper()
                    driver = form.get("driver_name", "").strip()
                    seats = int(form.get("seats") or 4)
                    if len(brand) < 2 or len(plate) < 4 or len(driver) < 2:
                        raise ValueError("Заполните марку, госномер и имя водителя.")
                    img_map = {1: "static/car-economy.svg", 2: "static/car-comfort.svg", 3: "static/car-business.svg", 4: "static/car-minivan.svg"}
                    conn.execute(
                        "INSERT INTO cars (tariff_id, brand_model, plate_number, driver_name, seats, status, image_path) VALUES (?, ?, ?, ?, ?, 'free', ?)",
                        (tid, brand, plate, driver, seats, img_map.get(tid, "static/car-economy.svg")),
                    )
                    conn.commit()
                    sess["flash"] = ("ok", "Автомобиль добавлен в базу.")
                except (sqlite3.IntegrityError, ValueError) as exc:
                    sess["flash"] = ("err", f"Ошибка: {exc}")
                self._redirect("/admin", sess_data=sess)

            else:
                self._send_html("Not Found", status=404)
        finally:
            conn.close()

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} - [{self.log_date_time_string()}] {fmt % args}")


def run_server(host: str = "127.0.0.1", port: int = 5000) -> None:
    db.init_db(reset=False)
    server = ThreadingHTTPServer((host, port), TaxiHandler)
    print(f"Сервер «Рома Такси» запущен: http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()
