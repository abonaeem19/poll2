"""
نظام استبيان الرضا + تسجيل الحضور عبر QR + لوحة تحكم
Satisfaction Survey + QR Attendance Check-in + Admin Dashboard
--------------------------------------------------------------
Stack: Flask + SQLite (single file DB, aggregates all devices on the LAN)
Run:   pip install -r requirements.txt  ->  python app.py
"""

import os
import io
import csv
import base64
import socket
import sqlite3
import uuid
from datetime import datetime
from functools import wraps

from flask import (
    Flask, request, jsonify, render_template, redirect,
    url_for, session, Response, abort, g
)
from werkzeug.security import generate_password_hash, check_password_hash
import qrcode

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH") or os.path.join(BASE_DIR, "poll.db")
PORT = int(os.environ.get("PORT", "5000"))
RATINGS = ("satisfied", "neutral", "unsatisfied")
DEFAULT_ADMIN_PASSWORD = "admin123"  # غيّرها من الإعدادات بعد أول دخول

app = Flask(__name__)


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
def get_db():
    db = getattr(g, "_db", None)
    if db is None:
        db = g._db = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
    return db


@app.teardown_appcontext
def close_db(exc):
    db = getattr(g, "_db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS responses (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            token         TEXT UNIQUE NOT NULL,
            rating        TEXT NOT NULL,
            lang          TEXT DEFAULT 'ar',
            created_at    TEXT NOT NULL,
            checked_in    INTEGER DEFAULT 0,
            checked_in_at TEXT
        );
        CREATE TABLE IF NOT EXISTS settings (
            key   TEXT PRIMARY KEY,
            value TEXT
        );
        """
    )
    # seed default settings
    defaults = {
        "event_name_ar": "فعاليتنا",
        "event_name_en": "Our Event",
        "survey_open": "1",
        "secret_key": uuid.uuid4().hex,
        "admin_password_hash": generate_password_hash(DEFAULT_ADMIN_PASSWORD),
    }
    cur = db.cursor()
    for k, v in defaults.items():
        cur.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v)
        )
    db.commit()
    db.close()


def get_setting(key, default=None):
    row = get_db().execute(
        "SELECT value FROM settings WHERE key = ?", (key,)
    ).fetchone()
    return row["value"] if row else default


def set_setting(key, value):
    db = get_db()
    db.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )
    db.commit()


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------
def get_lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
    except Exception:
        ip = "127.0.0.1"
    finally:
        s.close()
    return ip


LAN_IP = get_lan_ip()


def checkin_url(token):
    """رابط تسجيل الحضور المضمّن داخل الـ QR.
    يفضّل الرابط العام الحقيقي (يعمل على Railway/أي استضافة)، ويرجع للشبكة المحلية كحل بديل.
    """
    base = os.environ.get("PUBLIC_URL")
    if not base:
        try:
            base = request.host_url  # العنوان الفعلي الذي وصل منه الزائر (عام أو محلي)
        except RuntimeError:
            base = f"http://{LAN_IP}:{PORT}/"
    return base.rstrip("/") + "/c/" + token


def make_qr_data_uri(data):
    qr = qrcode.QRCode(box_size=10, border=2)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#1f2937", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def event_names():
    return {
        "ar": get_setting("event_name_ar", "فعاليتنا"),
        "en": get_setting("event_name_en", "Our Event"),
    }


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "unauthorized"}), 401
            return redirect(url_for("admin_login"))
        return f(*args, **kwargs)

    return wrapper


# ---------------------------------------------------------------------------
# Public routes
# ---------------------------------------------------------------------------
@app.route("/")
def survey():
    return render_template(
        "survey.html",
        events=event_names(),
        survey_open=get_setting("survey_open", "1") == "1",
    )


@app.route("/api/vote", methods=["POST"])
def api_vote():
    if get_setting("survey_open", "1") != "1":
        return jsonify({"error": "closed"}), 403

    data = request.get_json(silent=True) or {}
    rating = data.get("rating")
    lang = data.get("lang", "ar")
    if rating not in RATINGS:
        return jsonify({"error": "invalid_rating"}), 400

    token = uuid.uuid4().hex[:12]
    get_db().execute(
        "INSERT INTO responses (token, rating, lang, created_at) "
        "VALUES (?, ?, ?, ?)",
        (token, rating, lang, datetime.now().isoformat(timespec="seconds")),
    )
    get_db().commit()

    url = checkin_url(token)
    return jsonify(
        {
            "token": token,
            "rating": rating,
            "checkin_url": url,
            "qr": make_qr_data_uri(url),
        }
    )


@app.route("/c/<token>")
def checkin(token):
    """يُفتح عند مسح الـ QR — يسجّل الحضور."""
    db = get_db()
    row = db.execute(
        "SELECT * FROM responses WHERE token = ?", (token,)
    ).fetchone()

    if not row:
        status = "invalid"
    elif row["checked_in"]:
        status = "already"
    else:
        db.execute(
            "UPDATE responses SET checked_in = 1, checked_in_at = ? "
            "WHERE token = ?",
            (datetime.now().isoformat(timespec="seconds"), token),
        )
        db.commit()
        status = "success"

    return render_template(
        "checkin.html",
        status=status,
        token=token,
        events=event_names(),
        when=row["checked_in_at"] if (row and row["checked_in"]) else None,
    )


# ---------------------------------------------------------------------------
# Admin auth routes
# ---------------------------------------------------------------------------
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    error = None
    if request.method == "POST":
        password = request.form.get("password", "")
        if check_password_hash(get_setting("admin_password_hash", ""), password):
            session["admin"] = True
            return redirect(url_for("dashboard"))
        error = True
    return render_template("login.html", error=error, events=event_names())


@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect(url_for("admin_login"))


# ---------------------------------------------------------------------------
# Admin dashboard + API
# ---------------------------------------------------------------------------
@app.route("/admin")
@login_required
def dashboard():
    return render_template(
        "dashboard.html",
        events=event_names(),
        survey_open=get_setting("survey_open", "1") == "1",
        lan_ip=LAN_IP,
        port=PORT,
    )


@app.route("/scan")
@login_required
def scan_page():
    return render_template("scan.html", events=event_names())


@app.route("/api/stats")
@login_required
def api_stats():
    db = get_db()
    total = db.execute("SELECT COUNT(*) c FROM responses").fetchone()["c"]
    attended = db.execute(
        "SELECT COUNT(*) c FROM responses WHERE checked_in = 1"
    ).fetchone()["c"]

    breakdown = {r: 0 for r in RATINGS}
    for row in db.execute(
        "SELECT rating, COUNT(*) c FROM responses GROUP BY rating"
    ):
        breakdown[row["rating"]] = row["c"]

    timeline = [
        {"date": row["d"], "count": row["c"]}
        for row in db.execute(
            "SELECT substr(created_at,1,10) d, COUNT(*) c "
            "FROM responses GROUP BY d ORDER BY d DESC LIMIT 14"
        )
    ][::-1]

    satisfied = breakdown["satisfied"]
    score = round((satisfied / total) * 100) if total else 0

    return jsonify(
        {
            "total": total,
            "attended": attended,
            "attendance_rate": round((attended / total) * 100) if total else 0,
            "breakdown": breakdown,
            "satisfaction_score": score,
            "timeline": timeline,
            "survey_open": get_setting("survey_open", "1") == "1",
        }
    )


@app.route("/api/responses")
@login_required
def api_responses():
    rows = get_db().execute(
        "SELECT id, token, rating, lang, created_at, checked_in, checked_in_at "
        "FROM responses ORDER BY id DESC LIMIT 500"
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/checkin/<token>", methods=["POST"])
@login_required
def api_manual_checkin(token):
    """تسجيل حضور يدوي من الماسح داخل اللوحة."""
    db = get_db()
    row = db.execute(
        "SELECT * FROM responses WHERE token = ?", (token,)
    ).fetchone()
    if not row:
        return jsonify({"status": "invalid"}), 404
    if row["checked_in"]:
        return jsonify({"status": "already", "rating": row["rating"]})
    db.execute(
        "UPDATE responses SET checked_in = 1, checked_in_at = ? WHERE token = ?",
        (datetime.now().isoformat(timespec="seconds"), token),
    )
    db.commit()
    return jsonify({"status": "success", "rating": row["rating"]})


@app.route("/api/settings", methods=["POST"])
@login_required
def api_settings():
    data = request.get_json(silent=True) or {}
    if "event_name_ar" in data:
        set_setting("event_name_ar", data["event_name_ar"].strip() or "فعاليتنا")
    if "event_name_en" in data:
        set_setting("event_name_en", data["event_name_en"].strip() or "Our Event")
    if "survey_open" in data:
        set_setting("survey_open", "1" if data["survey_open"] else "0")
    return jsonify({"ok": True})


@app.route("/api/change-password", methods=["POST"])
@login_required
def api_change_password():
    data = request.get_json(silent=True) or {}
    current = data.get("current", "")
    new = data.get("new", "")
    if not check_password_hash(get_setting("admin_password_hash", ""), current):
        return jsonify({"error": "wrong_current"}), 400
    if len(new) < 4:
        return jsonify({"error": "too_short"}), 400
    set_setting("admin_password_hash", generate_password_hash(new))
    return jsonify({"ok": True})


@app.route("/api/reset", methods=["POST"])
@login_required
def api_reset():
    db = get_db()
    db.execute("DELETE FROM responses")
    db.commit()
    return jsonify({"ok": True})


@app.route("/admin/export")
@login_required
def export_csv():
    rows = get_db().execute(
        "SELECT id, token, rating, lang, created_at, checked_in, checked_in_at "
        "FROM responses ORDER BY id"
    ).fetchall()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        ["id", "token", "rating", "lang", "created_at", "checked_in", "checked_in_at"]
    )
    for r in rows:
        w.writerow([r[k] for k in r.keys()])
    out = buf.getvalue()
    fname = f"survey_export_{datetime.now():%Y%m%d_%H%M}.csv"
    return Response(
        "\ufeff" + out,  # BOM for Excel Arabic support
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )


# ---------------------------------------------------------------------------
# Boot
# ---------------------------------------------------------------------------
init_db()
with app.app_context():
    app.secret_key = get_setting("secret_key", uuid.uuid4().hex)


if __name__ == "__main__":
    print("=" * 60)
    print("  استبيان الرضا + تسجيل الحضور")
    print("=" * 60)
    print(f"  الاستبيان (الجهاز الحالي):  http://127.0.0.1:{PORT}/")
    print(f"  الاستبيان (الأجهزة الأخرى): http://{LAN_IP}:{PORT}/")
    print(f"  لوحة التحكم:                http://127.0.0.1:{PORT}/admin")
    print(f"  كلمة المرور الافتراضية:     {DEFAULT_ADMIN_PASSWORD}")
    print("=" * 60)
    app.run(host="0.0.0.0", port=PORT, debug=False)
