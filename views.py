import html

STATUS_RU = {
    "free": ("Свободен", "badge-free"),
    "busy": ("На заказе", "badge-busy"),
    "repair": ("На ТО", "badge-repair"),
    "new": ("Новый", "badge-busy"),
    "in_progress": ("В пути", "badge-free"),
    "completed": ("Завершён", "badge"),
    "cancelled": ("Отменён", "badge-repair"),
}

PAY_RU = {
    "card": "Карта",
    "sbp": "СБП",
    "cash": "Наличные",
}


def e(val) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def rub(val) -> str:
    return f"{int(val):,}".replace(",", " ") + " ₽"


def layout(title: str, body: str, user=None, active: str = "", flash=None) -> str:
    nav_items = [
        ("/", "Главная", "home"),
        ("/cars", "Автопарк", "cars"),
    ]
    if user:
        nav_items.append(("/cabinet", "Мои заказы", "cabinet"))
        if user["role"] == "admin":
            nav_items.append(("/admin", "Диспетчерская", "admin"))

    nav_html = "".join(
        f'<a href="{href}" class="{"active" if active == key else ""}">{label}</a>'
        for href, label, key in nav_items
    )

    if user:
        user_html = (
            f'<div class="user-box">'
            f'<span>{e(user["full_name"])}</span>'
            f'<form method="post" action="/logout" style="margin:0;">'
            f'<button class="btn btn-secondary btn-sm" type="submit">Выйти</button>'
            f"</form></div>"
        )
    else:
        user_html = (
            '<div class="user-box">'
            '<a class="btn btn-secondary btn-sm" href="/login">Войти</a>'
            '<a class="btn btn-primary btn-sm" href="/register">Регистрация</a>'
            "</div>"
        )

    flash_html = ""
    if flash:
        kind, msg = flash
        cls = "flash-ok" if kind == "ok" else "flash-err"
        flash_html = f'<div class="container"><div class="flash {cls}">{e(msg)}</div></div>'

    return f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{e(title)} — Рома Такси</title>
  <link rel="stylesheet" href="/static/style.css">
</head>
<body>
  <header class="header">
    <div class="container header-inner">
      <a class="brand" href="/">
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <rect x="3" y="6" width="18" height="12" rx="3" fill="#E5A317" stroke="#1A1917" stroke-width="1.6"/>
          <rect x="6" y="9" width="4" height="3" fill="#1A1917"/>
          <rect x="10" y="12" width="4" height="3" fill="#1A1917"/>
          <rect x="14" y="9" width="4" height="3" fill="#1A1917"/>
        </svg>
        <span>Рома Такси</span>
      </a>
      <nav class="nav">{nav_html}</nav>
      {user_html}
    </div>
  </header>
  {flash_html}
  <main>{body}</main>
  <footer class="footer">
    <div class="container" style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:12px;">
      <span>Таксопарк «Рома Такси» · Разработал Рома (ИСП-31)</span>
      <span>Работает на стандартном Python + SQLite</span>
    </div>
  </footer>
</body>
</html>"""


def home_page(tariffs, free_cars, reviews, stats, user, selected_car_id=None, flash=None) -> str:
    car_options = []
    for c in free_cars:
        sel = "selected" if selected_car_id == c["id"] else ""
        car_options.append(
            f'<option value="{c["id"]}" data-base="{c["base_price"]}" data-km="{c["price_per_km"]}" {sel}>'
            f'{e(c["tariff_name"])} — {e(c["brand_model"])} (до {c["seats"]} мест, {c["base_price"]} ₽ + {c["price_per_km"]} ₽/км)'
            f"</option>"
        )

    tariff_cards = []
    img_map = {"Эконом": "static/car-economy.svg", "Комфорт": "static/car-comfort.svg", "Бизнес": "static/car-business.svg", "Минивэн": "static/car-minivan.svg"}
    for t in tariffs:
        img = img_map.get(t["name"], "static/car-economy.svg")
        tariff_cards.append(
            f'<div class="car-card">'
            f'<img src="/{img}" alt="{e(t["name"])}">'
            f'<div class="car-body">'
            f'<div style="font-weight:700;font-size:18px;">{e(t["name"])}</div>'
            f'<div style="color:var(--muted);font-size:14px;">{e(t["description"])}</div>'
            f'<div class="car-foot">'
            f'<span class="price">от {t["base_price"]} ₽ <span style="font-size:12px;font-weight:400;color:var(--muted);">+ {t["price_per_km"]} ₽/км</span></span>'
            f'<a class="btn btn-secondary btn-sm" href="/cars?tariff={t["id"]}">Выбрать</a>'
            f"</div></div></div>"
        )

    review_cards = []
    for r in reviews:
        review_cards.append(
            f'<div class="card">'
            f'<div style="display:flex;justify-content:space-between;margin-bottom:8px;">'
            f'<strong>{e(r["full_name"])}</strong>'
            f'<span style="font-weight:700;color:var(--accent-ink);">{r["rating"]} / 5</span>'
            f'</div>'
            f'<p style="margin:0 0 10px;color:var(--muted);font-size:14px;">{e(r["comment"])}</p>'
            f'<div style="font-size:12.5px;color:var(--muted);">{e(r["brand_model"])} · {e(r["tariff_name"])}</div>'
            f"</div>"
        )

    submit_btn = (
        '<button class="btn btn-primary" type="submit" style="width:100%;">Заказать такси</button>'
        if user
        else '<a class="btn btn-primary" href="/login" style="width:100%;">Войти и заказать</a>'
    )

    body = f"""
    <div class="container">
      <section class="hero">
        <div>
          <div class="kicker">Таксопарк Ромы · Подача по городу и в аэропорт</div>
          <h1>Быстрый заказ такси и трансферов онлайн</h1>
          <p>Простая система заказа автомобилей эконом, комфорт, бизнес и минивэн с прозрачным расчётом стоимости в базе данных SQLite.</p>
          <div style="display:flex;gap:10px;flex-wrap:wrap;">
            <a class="btn btn-secondary" href="/cars">Смотреть автопарк</a>
            <a class="btn btn-secondary" href="/cabinet">Мои поездки</a>
          </div>
          <div class="stats-row">
            <div class="stat-box"><strong>{stats["free_cars"]} / {stats["total_cars"]}</strong><span>свободных машин</span></div>
            <div class="stat-box"><strong>4 тарифа</strong><span>под любые задачи</span></div>
            <div class="stat-box"><strong>{stats["avg_rating"]} / 5</strong><span>средняя оценка</span></div>
          </div>
        </div>

        <div class="card">
          <h2 style="margin:0 0 14px;font-size:20px;">Оформить поездку</h2>
          <form method="post" action="/order" id="order-form" style="display:flex;flex-direction:column;gap:12px;">
            <div class="field">
              <label for="car_id">Автомобиль и тариф</label>
              <select class="select" id="car_id" name="car_id" required>{"".join(car_options)}</select>
            </div>
            <div class="form-row">
              <div class="field">
                <label for="from_addr">Откуда</label>
                <input class="input" id="from_addr" name="from_address" required placeholder="ул. Ленина, 14">
              </div>
              <div class="field">
                <label for="to_addr">Куда</label>
                <input class="input" id="to_addr" name="to_address" required placeholder="Ж/д вокзал">
              </div>
            </div>
            <div class="form-row">
              <div class="field">
                <label for="km">Расстояние (км)</label>
                <input class="input" id="km" type="number" name="distance_km" min="1" max="300" value="8" required>
              </div>
              <div class="field">
                <label for="pax">Пассажиры</label>
                <input class="input" id="pax" type="number" name="passengers" min="1" max="7" value="2" required>
              </div>
            </div>
            <div class="form-row">
              <div class="field">
                <label for="pay">Способ оплаты</label>
                <select class="select" id="pay" name="payment_method">
                  <option value="card">Банковская карта</option>
                  <option value="sbp">СБП</option>
                  <option value="cash">Наличные</option>
                </select>
              </div>
              <div class="field">
                <label for="comm">Комментарий</label>
                <input class="input" id="comm" name="comment" placeholder="Подъезд или ориентир">
              </div>
            </div>
            <div class="price-preview">
              <span>Примерная стоимость</span>
              <span id="total-out" style="font-size:18px;">0 ₽</span>
            </div>
            {submit_btn}
          </form>
        </div>
      </section>

      <section class="section">
        <h2>Тарифы таксопарка</h2>
        <p class="section-sub">Подача автомобиля плюс оплата за каждый километр пути</p>
        <div class="grid-4">{"".join(tariff_cards)}</div>
      </section>

      <section class="section">
        <h2>Отзывы пассажиров</h2>
        <p class="section-sub">Оценки клиентов после завершённых поездок</p>
        <div class="grid-3">{"".join(review_cards)}</div>
      </section>
    </div>

    <script>
    (function () {{
      var carSel = document.getElementById("car_id");
      var kmIn = document.getElementById("km");
      var out = document.getElementById("total-out");
      function calc() {{
        var opt = carSel.options[carSel.selectedIndex];
        if (!opt) return;
        var base = parseInt(opt.dataset.base || "0", 10);
        var kmRate = parseInt(opt.dataset.km || "0", 10);
        var km = Math.max(1, parseInt(kmIn.value || "1", 10));
        out.textContent = (base + km * kmRate) + " ₽";
      }}
      carSel.addEventListener("change", calc);
      kmIn.addEventListener("input", calc);
      calc();
    }})();
    </script>
    """
    return layout("Главная", body, user=user, active="home", flash=flash)


def cars_page(cars, tariffs, selected_tariff, user, flash=None) -> str:
    tabs = [f'<a class="btn btn-sm {"btn-primary" if not selected_tariff else "btn-secondary"}" href="/cars">Все</a>']
    for t in tariffs:
        cls = "btn-primary" if selected_tariff == t["id"] else "btn-secondary"
        tabs.append(f'<a class="btn btn-sm {cls}" href="/cars?tariff={t["id"]}">{e(t["name"])}</a>')

    cards = []
    for c in cars:
        st_label, st_cls = STATUS_RU[c["status"]]
        action = (
            f'<a class="btn btn-primary btn-sm" href="/?car_id={c["id"]}">Заказать</a>'
            if c["status"] == "free"
            else '<span style="font-size:13px;color:var(--muted);">Недоступен</span>'
        )
        cards.append(
            f'<div class="car-card">'
            f'<img src="/{e(c["image_path"])}" alt="{e(c["brand_model"])}">'
            f'<div class="car-body">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;">'
            f'<span class="badge">{e(c["tariff_name"])}</span>'
            f'<span class="badge {st_cls}">{st_label}</span>'
            f"</div>"
            f'<div style="font-weight:700;font-size:18px;">{e(c["brand_model"])}</div>'
            f'<div style="font-size:13.5px;color:var(--muted);">Госномер: {e(c["plate_number"])} · до {c["seats"]} мест</div>'
            f'<div style="font-size:13.5px;color:var(--muted);">Водитель: {e(c["driver_name"])}</div>'
            f'<div class="car-foot">'
            f'<span class="price">{c["base_price"]} ₽ <span style="font-size:12px;font-weight:400;color:var(--muted);">+ {c["price_per_km"]} ₽/км</span></span>'
            f'{action}'
            f"</div></div></div>"
        )

    body = f"""
    <div class="container" style="padding-top:28px;">
      <h1 style="margin:0 0 8px;">Автопарк «Рома Такси»</h1>
      <p class="section-sub">Выберите подходящий автомобиль и перейдите к оформлению заказа</p>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:22px;">{"".join(tabs)}</div>
      <div class="grid-3">{"".join(cards)}</div>
    </div>
    """
    return layout("Автопарк", body, user=user, active="cars", flash=flash)


def auth_page(mode: str, flash=None) -> str:
    is_reg = mode == "register"
    title = "Регистрация" if is_reg else "Вход в систему"
    extra = (
        '<div class="field"><label for="fn">Имя и фамилия</label><input class="input" id="fn" name="full_name" required placeholder="Иван Иванов"></div>'
        '<div class="field"><label for="ph">Телефон</label><input class="input" id="ph" name="phone" placeholder="+7 (900) 000-00-00"></div>'
        if is_reg
        else ""
    )
    hint = (
        ""
        if is_reg
        else '<div class="demo-box"><strong>Тестовые аккаунты:</strong><br>Диспетчер (Рома): <code>admin@romataxi.ru</code> / <code>admin123</code><br>Пассажир: <code>client@romataxi.ru</code> / <code>1234</code></div>'
    )
    switch = (
        'Уже есть аккаунт? <a href="/login" style="color:var(--accent-ink);font-weight:600;">Войти</a>'
        if is_reg
        else 'Нет аккаунта? <a href="/register" style="color:var(--accent-ink);font-weight:600;">Зарегистрироваться</a>'
    )

    body = f"""
    <div class="container">
      <div class="card auth-card">
        <h1 style="margin:0 0 6px;font-size:26px;">{title}</h1>
        <p style="margin:0 0 18px;color:var(--muted);font-size:14px;">Сервис заказа такси «Рома Такси»</p>
        <form method="post" style="display:flex;flex-direction:column;gap:12px;">
          {extra}
          <div class="field"><label for="em">Email</label><input class="input" id="em" type="email" name="email" required placeholder="name@example.ru"></div>
          <div class="field"><label for="pw">Пароль</label><input class="input" id="pw" type="password" name="password" required minlength="4"></div>
          <button class="btn btn-primary" type="submit" style="margin-top:4px;">{title}</button>
        </form>
        {hint}
        <div style="margin-top:14px;font-size:14px;color:var(--muted);">{switch}</div>
      </div>
    </div>
    """
    return layout(title, body, flash=flash)


def cabinet_page(orders, user, flash=None) -> str:
    items = []
    for o in orders:
        st_label, st_cls = STATUS_RU[o["status"]]
        cancel_btn = (
            f'<form method="post" action="/cabinet/cancel" style="margin:0;">'
            f'<input type="hidden" name="order_id" value="{o["id"]}">'
            f'<button class="btn btn-danger btn-sm" type="submit">Отменить</button></form>'
            if o["status"] == "new"
            else ""
        )
        review_box = ""
        if o["status"] == "completed" and not o["has_review"]:
            review_box = (
                f'<form method="post" action="/cabinet/review" style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;padding-top:12px;border-top:1px solid var(--line);">'
                f'<input type="hidden" name="order_id" value="{o["id"]}">'
                f'<select class="select" name="rating" style="width:120px;"><option value="5">5 / 5</option><option value="4">4 / 5</option><option value="3">3 / 5</option></select>'
                f'<input class="input" name="comment" required minlength="4" placeholder="Отзыв о поездке" style="flex:1;min-width:180px;">'
                f'<button class="btn btn-secondary btn-sm" type="submit">Отправить</button></form>'
            )
        elif o["has_review"]:
            review_box = '<div style="margin-top:8px;font-size:13px;color:var(--ok);">Отзыв опубликован</div>'

        items.append(
            f'<div class="card">'
            f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;">'
            f'<div><span style="color:var(--muted);font-size:13px;">Заказ №{o["id"]}</span> '
            f'<span class="badge {st_cls}">{st_label}</span>'
            f'<h3 style="margin:6px 0 4px;">{e(o["from_address"])} → {e(o["to_address"])}</h3>'
            f'<div style="font-size:14px;color:var(--muted);">{e(o["brand_model"])} ({e(o["plate_number"])}) · {e(o["tariff_name"])} · {o["distance_km"]} км · {PAY_RU.get(o["payment_method"], o["payment_method"])}</div></div>'
            f'<div style="text-align:right;"><div class="price">{rub(o["total_price"])}</div>{cancel_btn}</div>'
            f"</div>{review_box}</div>"
        )

    content = "".join(items) if items else '<div class="card">У вас пока нет заказов. <a href="/" style="color:var(--accent-ink);font-weight:600;">Оформить первую поездку →</a></div>'
    body = f"""
    <div class="container" style="padding-top:28px;">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;margin-bottom:20px;">
        <div><h1 style="margin:0;">Мои заказы</h1><div style="color:var(--muted);font-size:14px;">{e(user["full_name"])} · {e(user["email"])}</div></div>
        <a class="btn btn-primary" href="/">Новый заказ</a>
      </div>
      <div style="display:flex;flex-direction:column;gap:14px;">{content}</div>
    </div>
    """
    return layout("Мои заказы", body, user=user, active="cabinet", flash=flash)


def admin_page(stats, orders, cars, tariffs, user, flash=None) -> str:
    order_rows = []
    for o in orders:
        st_label, st_cls = STATUS_RU[o["status"]]
        opts = "".join(
            f'<option value="{k}" {"selected" if o["status"] == k else ""}>{STATUS_RU[k][0]}</option>'
            for k in ("new", "in_progress", "completed", "cancelled")
        )
        order_rows.append(
            f"<tr>"
            f"<td>#{o['id']}</td>"
            f"<td><strong>{e(o['client_name'])}</strong><br><span style='font-size:12px;color:var(--muted);'>{e(o['client_phone'])}</span></td>"
            f"<td>{e(o['from_address'])} → {e(o['to_address'])}<br><span style='font-size:12px;color:var(--muted);'>{e(o['brand_model'])} ({o['distance_km']} км)</span></td>"
            f"<td><strong>{rub(o['total_price'])}</strong></td>"
            f"<td><span class='badge {st_cls}'>{st_label}</span></td>"
            f"<td><form method='post' action='/admin/order_status' style='display:flex;gap:6px;'>"
            f"<input type='hidden' name='order_id' value='{o['id']}'>"
            f"<select class='select' name='status' style='width:126px;padding:5px 8px;'>{opts}</select>"
            f"<button class='btn btn-secondary btn-sm' type='submit'>ОК</button></form></td>"
            f"</tr>"
        )

    car_rows = []
    for c in cars:
        st_label, st_cls = STATUS_RU[c["status"]]
        c_opts = "".join(
            f'<option value="{k}" {"selected" if c["status"] == k else ""}>{STATUS_RU[k][0]}</option>'
            for k in ("free", "busy", "repair")
        )
        car_rows.append(
            f"<tr>"
            f"<td><strong>{e(c['brand_model'])}</strong><br><span style='font-size:12px;color:var(--muted);'>{e(c['plate_number'])}</span></td>"
            f"<td>{e(c['tariff_name'])}</td>"
            f"<td>{e(c['driver_name'])}</td>"
            f"<td><span class='badge {st_cls}'>{st_label}</span></td>"
            f"<td><form method='post' action='/admin/car_status' style='display:flex;gap:6px;'>"
            f"<input type='hidden' name='car_id' value='{c['id']}'>"
            f"<select class='select' name='status' style='width:126px;padding:5px 8px;'>{c_opts}</select>"
            f"<button class='btn btn-secondary btn-sm' type='submit'>ОК</button></form></td>"
            f"</tr>"
        )

    t_opts = "".join(f'<option value="{t["id"]}">{e(t["name"])}</option>' for t in tariffs)

    body = f"""
    <div class="container" style="padding-top:28px;">
      <h1 style="margin:0 0 6px;">Диспетчерская панель (Рома)</h1>
      <p class="section-sub">Управление заказами, автомобилями и просмотр основных показателей</p>

      <div class="grid-4" style="margin-bottom:24px;">
        <div class="card"><div style="color:var(--muted);font-size:13px;">Заказов</div><div style="font-size:26px;font-weight:700;">{stats["total_orders"]}</div></div>
        <div class="card"><div style="color:var(--muted);font-size:13px;">Выручка</div><div style="font-size:26px;font-weight:700;">{rub(stats["revenue"])}</div></div>
        <div class="card"><div style="color:var(--muted);font-size:13px;">Свободно авто</div><div style="font-size:26px;font-weight:700;">{stats["free_cars"]} / {stats["total_cars"]}</div></div>
        <div class="card"><div style="color:var(--muted);font-size:13px;">Рейтинг</div><div style="font-size:26px;font-weight:700;">{stats["avg_rating"]} / 5</div></div>
      </div>

      <div class="card" style="margin-bottom:24px;">
        <h2 style="margin:0 0 12px;font-size:20px;">Журнал заказов</h2>
        <div class="table-wrap">
          <table>
            <thead><tr><th>№</th><th>Клиент</th><th>Маршрут и авто</th><th>Сумма</th><th>Статус</th><th>Сменить</th></tr></thead>
            <tbody>{"".join(order_rows)}</tbody>
          </table>
        </div>
      </div>

      <div class="card" style="margin-bottom:24px;">
        <h2 style="margin:0 0 12px;font-size:20px;">Добавить автомобиль</h2>
        <form method="post" action="/admin/car_add" class="grid-4" style="align-items:end;">
          <div class="field"><label>Тариф</label><select class="select" name="tariff_id">{t_opts}</select></div>
          <div class="field"><label>Модель</label><input class="input" name="brand_model" required placeholder="Kia Rio"></div>
          <div class="field"><label>Госномер</label><input class="input" name="plate_number" required placeholder="Т123АА 777"></div>
          <div class="field"><label>Водитель</label><input class="input" name="driver_name" required placeholder="Иван Орлов"></div>
          <div class="field"><label>Мест</label><input class="input" type="number" name="seats" min="1" max="8" value="4" required></div>
          <button class="btn btn-primary" type="submit">Добавить в базу</button>
        </form>
      </div>

      <div class="card">
        <h2 style="margin:0 0 12px;font-size:20px;">Автопарк</h2>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Автомобиль</th><th>Тариф</th><th>Водитель</th><th>Статус</th><th>Изменить</th></tr></thead>
            <tbody>{"".join(car_rows)}</tbody>
          </table>
        </div>
      </div>
    </div>
    """
    return layout("Диспетчерская", body, user=user, active="admin", flash=flash)
