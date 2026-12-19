import os
import re
import hmac
import secrets
import sqlite3
import smtplib
from functools import wraps
from pathlib import Path
from email.message import EmailMessage
from flask import Flask, request, redirect, url_for, session, render_template_string, abort
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
DB_PATH = os.environ.get("DB_PATH", "users.db")
EMAIL_TO = "mdrifatsheikh470@gmail.com"
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")))


def get_db():
    path = Path(DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path), timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db():
    with get_db() as db:
        db.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL COLLATE NOCASE UNIQUE, password_hash TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        db.execute("CREATE TABLE IF NOT EXISTS notifications (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, message TEXT NOT NULL, created_by TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        db.execute("CREATE TABLE IF NOT EXISTS notification_reads (notification_id INTEGER NOT NULL, user_id INTEGER NOT NULL, read_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(notification_id,user_id), FOREIGN KEY(notification_id) REFERENCES notifications(id) ON DELETE CASCADE, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE)")
        db.execute("CREATE TABLE IF NOT EXISTS currency_settings (id INTEGER PRIMARY KEY CHECK(id=1), usd_bdt_rate REAL NOT NULL CHECK(usd_bdt_rate>0), updated_by TEXT NOT NULL, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        if not db.execute("SELECT id FROM currency_settings WHERE id=1").fetchone():
            db.execute("INSERT INTO currency_settings(id,usd_bdt_rate,updated_by) VALUES(1, 122.0, 'default')")

init_db()


def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


def verify_csrf():
    supplied = request.form.get("csrf_token", "")
    expected = session.get("csrf_token", "")
    if not supplied or not expected or not hmac.compare_digest(supplied, expected):
        abort(400, description="Invalid or expired form token. Refresh the page and try again.")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login", next=request.endpoint or "home"))
        return view(*args, **kwargs)
    return wrapped


def is_admin_user():
    configured = os.environ.get("ADMIN_USERNAME", "").strip()
    current = session.get("username", "")
    return bool(configured and current and hmac.compare_digest(current.casefold(), configured.casefold()))


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not is_admin_user():
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def unread_notification_count(user_id):
    with get_db() as db:
        row = db.execute("SELECT COUNT(*) AS total FROM notifications n LEFT JOIN notification_reads r ON r.notification_id=n.id AND r.user_id=? WHERE r.notification_id IS NULL", (user_id,)).fetchone()
    return row["total"] if row else 0

BASE_TEMPLATE = r'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#080d20"><title>{{ title }} | MD Rifat Sheikh</title><style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;padding:18px;color:#f4f7ff;font-family:Arial,sans-serif;background:radial-gradient(ellipse at top left,#192b59,transparent 50%),radial-gradient(ellipse at bottom right,#30174c,transparent 50%),#080d20}a{color:#55eaff}.nav{display:flex;justify-content:center;align-items:center;flex-wrap:wrap;gap:10px;margin:8px auto 24px}.nav a{color:white;text-decoration:none;padding:10px 13px;border-radius:12px;background:#ffffff14}.nav a:hover{background:#55eaff30}.topbar{width:min(1100px,100%);margin:0 auto 8px;display:flex;justify-content:flex-end;min-height:44px}.notification-bell{position:relative;display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;border-radius:50%;color:white;text-decoration:none;background:#ffffff19;border:1px solid #ffffff29;font-size:22px}.notification-count{position:absolute;top:-4px;right:-4px;min-width:19px;height:19px;padding:0 5px;border-radius:20px;display:flex;align-items:center;justify-content:center;background:#ff4057;color:white;font-size:11px;font-weight:bold}.wrap{width:min(760px,100%);margin:0 auto}.panel{padding:27px;border:1px solid #ffffff24;border-radius:22px;background:#ffffff0f;box-shadow:0 20px 65px #0004;backdrop-filter:blur(12px);overflow-wrap:anywhere}h1,h2{text-align:center;color:#55eaff}h1{font-size:clamp(26px,5vw,38px)}p{line-height:1.65}form{display:grid;gap:12px}label{font-size:14px;color:#d4def4}input,textarea{width:100%;padding:13px;border:1px solid #ffffff30;border-radius:12px;background:#0004;color:white;font:inherit}button,.button{display:inline-block;padding:13px 17px;border:0;border-radius:12px;color:#071323;background:linear-gradient(90deg,#55eaff,#a78bfa);font-weight:bold;font-size:15px;text-align:center;text-decoration:none;cursor:pointer}.notice{padding:12px;border-radius:10px;line-height:1.6;margin:12px 0}.error{color:#ffc1c1;background:#ff46461f}.success{color:#b7ffcf;background:#28c8641f}.muted{color:#c2cce5}.center{text-align:center}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:13px;margin-top:18px}.tile,.notification-item{padding:17px;border-radius:14px;background:#ffffff0f;border:1px solid #ffffff1a;margin:12px 0}.hero{text-align:center}.logo{width:125px;height:125px;object-fit:cover;border-radius:50%;border:3px solid #55eaff;box-shadow:0 0 25px #55eaff4d}.notification-item h3{color:#55eaff;margin-top:0}.notification-meta,footer{color:#c2cce5;font-size:12px}footer{margin:26px 0 10px;text-align:center}.telegram-support{position:fixed;right:16px;bottom:16px;z-index:9999;padding:12px 16px;border-radius:50px;background:#229ed9;color:white;text-decoration:none;font-weight:bold;box-shadow:0 5px 20px #0005}@media(max-width:480px){body{padding:11px}.panel{padding:20px 15px}.nav{gap:7px}.nav a{padding:9px;font-size:13px}.telegram-support{right:10px;bottom:10px}}
</style></head><body>
{% if username %}<div class="topbar"><a class="notification-bell" href="{{ url_for('notifications') }}" aria-label="Notifications">🔔{% if unread_count>0 %}<span class="notification-count">{{ unread_count if unread_count<100 else '99+' }}</span>{% endif %}</a></div>{% endif %}
<nav class="nav">{% if username %}<a href="{{ url_for('home') }}">Home</a><a href="{{ url_for('dashboard') }}">Dashboard</a><a href="{{ url_for('currency_converter') }}">USD Converter</a>{% if is_admin %}<a href="{{ url_for('admin_notifications') }}">Admin Notices</a><a href="{{ url_for('admin_currency_rate') }}">Set USD Rate</a>{% endif %}<a href="{{ url_for('logout') }}">Logout</a>{% else %}<a href="{{ url_for('login') }}">Login</a><a href="{{ url_for('signup') }}">Sign Up</a>{% endif %}</nav>
<main class="wrap"><section class="panel">{{ content|safe }}</section></main><footer>© 2026 MD Rifat Sheikh · Bangladesh 🇧🇩</footer>{% if username %}<a class="telegram-support" href="https://t.me/rifatbys" target="_blank" rel="noopener noreferrer">✈️ Telegram Support</a>{% endif %}</body></html>'''


def page(title, content, **context):
    rendered = render_template_string(content, csrf_token=csrf_token(), username=session.get("username"), **context)
    user_id = session.get("user_id")
    return render_template_string(BASE_TEMPLATE, title=title, content=rendered, username=session.get("username"), is_admin=is_admin_user(), unread_count=unread_notification_count(user_id) if user_id else 0)


@app.route("/", methods=["GET", "POST"])
@login_required
def home():
    status = ""
    if request.method == "POST":
        verify_csrf()
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        message = request.form.get("message", "").strip()
        if not name or not email or not message or len(name)>100 or len(email)>254 or len(message)>5000 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            status = '<div class="notice error">Please check your form details.</div>'
        else:
            mail_user, mail_pass = os.environ.get("MAIL_USERNAME"), os.environ.get("MAIL_PASSWORD")
            if not mail_user or not mail_pass:
                status = '<div class="notice error">Email service is not configured yet.</div>'
            else:
                try:
                    mail = EmailMessage(); mail["Subject"] = "Website message from " + name; mail["From"] = mail_user; mail["To"] = EMAIL_TO; mail["Reply-To"] = email
                    mail.set_content(f"Name: {name}\nEmail: {email}\n\nMessage:\n{message}")
                    with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as server:
                        server.starttls(); server.login(mail_user, mail_pass); server.send_message(mail)
                    status = '<div class="notice success">Message sent successfully!</div>'
                except Exception:
                    app.logger.exception("Contact email failed")
                    status = '<div class="notice error">Message could not be sent. Please try later.</div>'
    content = '''<div class="hero"><img class="logo" src="/static/logo.png" alt="MD Rifat Sheikh" onerror="this.style.display='none'"><h1>MD Rifat Sheikh</h1><p style="color:#55eaff;font-size:20px;font-weight:bold">Welcome to My Official Website ✨</p><p class="muted">Bangladesh current time</p><h2 id="clock">--:--:--</h2><p id="date"></p></div><h2>🌐 My Social Media</h2><div class="grid"><a class="button" href="https://www.facebook.com/share/1FwFV17jmB/" target="_blank" rel="noopener">Facebook</a><a class="button" href="https://www.instagram.com/happy2538832?vrfl=MWg0YzRsd3lzZ3Fibw==" target="_blank" rel="noopener">Instagram</a><a class="button" href="https://www.youtube.com/" target="_blank" rel="noopener">YouTube</a><a class="button" href="https://www.tiktok.com/" target="_blank" rel="noopener">TikTok</a><a class="button" href="https://www.whatsapp.com/" target="_blank" rel="noopener">WhatsApp</a></div><h2>📩 Contact Me</h2>''' + status + '''<form method="POST" action="/"><input type="hidden" name="csrf_token" value="{{ csrf_token }}"><label for="contact-name">Your name</label><input id="contact-name" name="name" maxlength="100" required><label for="contact-email">Your email</label><input id="contact-email" name="email" type="email" maxlength="254" required><label for="contact-message">Your message</label><textarea id="contact-message" name="message" maxlength="5000" rows="5" required></textarea><button type="submit">Send Message ✉️</button></form><script>function updateClock(){const n=new Date();document.getElementById('clock').textContent=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Dhaka',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:true}).format(n);document.getElementById('date').textContent=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Dhaka',weekday:'long',year:'numeric',month:'long',day:'numeric'}).format(n)}updateClock();setInterval(updateClock,1000);</script>'''
    return page("Home", content)


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    error = ""
    created = request.args.get("created") == "1"
    next_page = request.args.get("next", "dashboard")
    if next_page not in ("dashboard", "home"):
        next_page = "dashboard"
    if request.method == "POST":
        verify_csrf()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        with get_db() as db:
            user = db.execute("SELECT id,username,password_hash FROM users WHERE username=?", (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear(); session["user_id"] = user["id"]; session["username"] = user["username"]; session["csrf_token"] = secrets.token_urlsafe(32)
            return redirect(url_for(next_page))
        error = "Incorrect username or password."
    content = '''<h1>Login</h1><p class="center muted">Welcome back!</p>{% if created %}<div class="notice success">Account created successfully. Please log in.</div>{% endif %}{% if error %}<div class="notice error">{{ error }}</div>{% endif %}<form method="POST" action="/login"><input type="hidden" name="csrf_token" value="{{ csrf_token }}"><input type="hidden" name="next" value="{{ next_page }}"><label for="username">Username</label><input id="username" name="username" autocomplete="username" maxlength="30" required><label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" required><button type="submit">Login</button></form><p class="center">No account? <a href="/signup">Sign Up</a></p>'''
    return page("Login", content, error=error, created=created, next_page=next_page)


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    error = ""
    if request.method == "POST":
        verify_csrf(); username = request.form.get("username", "").strip(); password = request.form.get("password", ""); confirm = request.form.get("confirm_password", "")
        if not re.fullmatch(r"[A-Za-z0-9_]{3,30}", username): error = "Username must be 3–30 characters: letters, numbers, or underscore."
        elif len(password)<10 or len(password)>128: error = "Password must be 10–128 characters long."
        elif password != confirm: error = "Passwords do not match."
        else:
            try:
                with get_db() as db: db.execute("INSERT INTO users(username,password_hash) VALUES(?,?)", (username, generate_password_hash(password)))
                return redirect(url_for("login", created="1"))
            except sqlite3.IntegrityError: error = "That username is already taken. Choose another."
            except Exception:
                app.logger.exception("Account creation failed"); error = "Account could not be created. Please try again."
    content = '''<h1>Create Account</h1><p class="center muted">Join MD Rifat Sheikh's website.</p>{% if error %}<div class="notice error">{{ error }}</div>{% endif %}<form method="POST" action="/signup"><input type="hidden" name="csrf_token" value="{{ csrf_token }}"><label for="username">Username</label><input id="username" name="username" autocomplete="username" minlength="3" maxlength="30" pattern="[A-Za-z0-9_]{3,30}" required><label for="password">Password (at least 10 characters)</label><input id="password" name="password" type="password" autocomplete="new-password" minlength="10" maxlength="128" required><label for="confirm_password">Confirm password</label><input id="confirm_password" name="confirm_password" type="password" autocomplete="new-password" minlength="10" maxlength="128" required><button type="submit">Sign Up</button></form><p class="center">Already registered? <a href="/login">Login</a></p>'''
    return page("Sign Up", content, error=error)


@app.route("/dashboard")
@login_required
def dashboard():
    with get_db() as db:
        count = db.execute("SELECT COUNT(*) AS n FROM notifications").fetchone()["n"]
        created = db.execute("SELECT created_at FROM users WHERE id=?", (session["user_id"],)).fetchone()
    content = f'''<h1>Dashboard</h1><p class="center">Welcome, <strong>{session['username']}</strong>!</p><div class="grid"><div class="tile"><h2>🔔 {count}</h2><p class="center">Website notices</p><p class="center"><a href="{url_for('notifications')}">View notifications</a></p></div><div class="tile"><h2>💵 USD → BDT</h2><p class="center">Convert US dollars to Bangladeshi taka.</p><p class="center"><a href="{url_for('currency_converter')}">Open converter</a></p></div></div><p class="center"><a class="button" href="{url_for('home')}">Go to Home</a></p>'''
    return page("Dashboard", content)


@app.route("/logout", methods=["GET", "POST"])
@login_required
def logout():
    if request.method == "POST": verify_csrf()
    session.clear()
    return redirect(url_for("login"))


@app.route("/notifications")
@login_required
def notifications():
    uid = session["user_id"]
    with get_db() as db:
        rows = db.execute("SELECT n.id,n.title,n.message,n.created_by,n.created_at, r.notification_id AS read_id FROM notifications n LEFT JOIN notification_reads r ON r.notification_id=n.id AND r.user_id=? ORDER BY n.id DESC", (uid,)).fetchall()
        db.execute("INSERT OR IGNORE INTO notification_reads(notification_id,user_id) SELECT id,? FROM notifications", (uid,))
    if rows:
        content = '<h1>Notifications</h1>' + ''.join(f'<article class="notification-item"><h3>{escape(row["title"])}</h3><p>{escape(row["message"])}</p><p class="notification-meta">Posted by {escape(row["created_by"])} · {escape(row["created_at"])}</p></article>' for row in rows)
    else: content = '<h1>Notifications</h1><p class="center muted">There are no notifications yet.</p>'
    return page("Notifications", content)


@app.route("/admin/notifications", methods=["GET", "POST"])
@admin_required
def admin_notifications():
    message = ""
    if request.method == "POST":
        verify_csrf(); action = request.form.get("action", "")
        with get_db() as db:
            if action == "create":
                title = request.form.get("title", "").strip(); body = request.form.get("message", "").strip()
                if not title or not body or len(title)>120 or len(body)>3000: message = "Enter a title (max 120 characters) and message (max 3000 characters)."
                else: db.execute("INSERT INTO notifications(title,message,created_by) VALUES(?,?,?)", (title, body, session["username"])); message = "Notice published."
            elif action == "delete":
                try: notice_id = int(request.form.get("notice_id", "0"))
                except ValueError: notice_id = 0
                db.execute("DELETE FROM notifications WHERE id=?", (notice_id,)); message = "Notice deleted if it existed."
    with get_db() as db: rows = db.execute("SELECT id,title,message,created_at FROM notifications ORDER BY id DESC").fetchall()
    content = '<h1>Admin Notices</h1>' + (f'<div class="notice success">{escape(message)}</div>' if message and message in ("Notice published.", "Notice deleted if it existed.") else (f'<div class="notice error">{escape(message)}</div>' if message else '')) + '''<h2>Publish a notice</h2><form method="POST"><input type="hidden" name="csrf_token" value="{{ csrf_token }}"><input type="hidden" name="action" value="create"><label>Title</label><input name="title" maxlength="120" required><label>Message</label><textarea name="message" maxlength="3000" rows="4" required></textarea><button type="submit">Publish Notice</button></form><h2>Existing notices</h2>'''
    for row in rows:
        content += f'''<article class="notification-item"><h3>{escape(row['title'])}</h3><p>{escape(row['message'])}</p><p class="notification-meta">{escape(row['created_at'])}</p><form method="POST"><input type="hidden" name="csrf_token" value="{{{{ csrf_token }}}}"><input type="hidden" name="action" value="delete"><input type="hidden" name="notice_id" value="{row['id']}"><button type="submit">Delete</button></form></article>'''
    return page("Admi
