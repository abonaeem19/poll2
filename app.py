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
import random
from datetime import datetime
from functools import wraps

from flask import (
    Flask, request, jsonify, render_template_string, redirect,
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

# =========================================================================
# Embedded templates + CSS (single-file deploy, no subfolders needed)
# =========================================================================
CSS = r""":root {
  --bg: #0b2742;
  --bg-soft: #123a5e;
  --card: #ffffff;
  --ink: #0f172a;
  --muted: #64748b;
  --line: #e2e8f0;
  --brand: #15b8cc;
  --brand-2: #0d5a78;
  --good: #10b981;
  --mid: #f59e0b;
  --bad: #ef4444;
  --radius: 18px;
  --shadow: 0 10px 30px rgba(2, 6, 23, 0.12);
  --shadow-lg: 0 20px 50px rgba(2, 6, 23, 0.25);
}

* { box-sizing: border-box; margin: 0; padding: 0; }

body {
  font-family: "Segoe UI", "Tahoma", system-ui, -apple-system, sans-serif;
  color: var(--ink);
  -webkit-font-smoothing: antialiased;
}

/* ---------- Public (survey / checkin / login) ---------- */
.public {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: #0b2747 url("/bg.svg") center center / cover no-repeat;
}

.brand-logo {
  position: fixed;
  top: 16px;
  inset-inline-start: 22px;
  width: 60px;
  height: 60px;
  background: url("/logo.svg") center / contain no-repeat;
  z-index: 60;
  pointer-events: none;
  filter: drop-shadow(0 2px 6px rgba(0,0,0,.25));
}

.lang-switch {
  position: fixed;
  top: 18px;
  inset-inline-end: 18px;
  display: flex;
  gap: 6px;
  background: rgba(255, 255, 255, 0.18);
  padding: 5px;
  border-radius: 999px;
  backdrop-filter: blur(6px);
  z-index: 50;
}
.lang-switch button {
  border: 0;
  background: transparent;
  color: #fff;
  font-weight: 700;
  padding: 7px 16px;
  border-radius: 999px;
  cursor: pointer;
  font-size: 14px;
  transition: .2s;
}
.lang-switch button.active { background: #fff; color: var(--brand); }

.card {
  background: var(--card);
  border-radius: 28px;
  box-shadow: var(--shadow-lg);
  padding: 44px 38px;
  width: 100%;
  max-width: 540px;
  text-align: center;
  animation: rise .5s ease;
}
@keyframes rise { from { opacity: 0; transform: translateY(18px); } to { opacity: 1; transform: none; } }

.event-badge {
  display: inline-block;
  background: #e0f7fb;
  color: var(--brand);
  font-weight: 700;
  font-size: 14px;
  padding: 7px 18px;
  border-radius: 999px;
  margin-bottom: 18px;
}
.card h1 { font-size: 28px; margin-bottom: 8px; }
.card .sub { color: var(--muted); font-size: 16px; margin-bottom: 32px; }

.emojis { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
.emoji-btn {
  border: 2px solid var(--line);
  background: #fff;
  border-radius: var(--radius);
  padding: 22px 10px;
  cursor: pointer;
  transition: .22s;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}
.emoji-btn .face { font-size: 52px; line-height: 1; transition: .22s; }
.emoji-btn .label { font-weight: 700; font-size: 15px; }
.emoji-btn:hover { transform: translateY(-6px); box-shadow: var(--shadow); }
.emoji-btn.good:hover { border-color: var(--good); }
.emoji-btn.mid:hover  { border-color: var(--mid); }
.emoji-btn.bad:hover  { border-color: var(--bad); }
.emoji-btn:hover .face { transform: scale(1.15); }
.emoji-btn:active { transform: scale(.96); }

/* result + QR */
.result { animation: rise .45s ease; }
.result .face { font-size: 72px; margin-bottom: 6px; }
.result h2 { font-size: 24px; margin-bottom: 6px; }
.result p { color: var(--muted); margin-bottom: 22px; }
.qr-box {
  background: #f8fafc;
  border: 1px dashed var(--line);
  border-radius: var(--radius);
  padding: 20px;
  display: inline-block;
}
.qr-box img { width: 220px; height: 220px; display: block; }
.qr-hint { margin-top: 16px; color: var(--muted); font-size: 14px; }
.token-pill {
  margin-top: 14px;
  font-family: monospace;
  background: #e0f7fb;
  color: var(--brand);
  padding: 6px 14px;
  border-radius: 999px;
  display: inline-block;
  letter-spacing: 2px;
  font-weight: 700;
}

.btn {
  border: 0;
  border-radius: 12px;
  padding: 13px 24px;
  font-weight: 700;
  font-size: 15px;
  cursor: pointer;
  background: var(--brand);
  color: #fff;
  transition: .2s;
}
.btn:hover { filter: brightness(1.07); }
.btn.ghost { background: #f1f5f9; color: var(--ink); }
.btn.block { width: 100%; margin-top: 18px; }

.state-icon { font-size: 78px; margin-bottom: 14px; }
.closed-note { color: var(--muted); font-size: 17px; line-height: 1.7; }

/* login */
.field { text-align: start; margin-bottom: 16px; }
.field label { display: block; font-weight: 700; margin-bottom: 7px; font-size: 14px; }
.field input {
  width: 100%;
  border: 2px solid var(--line);
  border-radius: 12px;
  padding: 12px 14px;
  font-size: 15px;
  font-family: inherit;
}
.field input:focus { outline: none; border-color: var(--brand); }
.error-msg { color: var(--bad); font-size: 14px; margin-bottom: 12px; font-weight: 600; }

/* ---------- Dashboard ---------- */
.dash { background: #f1f5f9; min-height: 100vh; }
.topbar {
  background: var(--bg);
  color: #fff;
  padding: 16px 26px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}
.topbar .brand { display: flex; align-items: center; gap: 12px; font-weight: 800; font-size: 19px; }
.topbar .brand .dot { width: 12px; height: 12px; border-radius: 50%; background: var(--good); box-shadow: 0 0 0 4px rgba(16,185,129,.25); }
.topbar nav { display: flex; gap: 8px; flex-wrap: wrap; }
.topbar nav a {
  color: #cbd5e1; text-decoration: none; font-weight: 600;
  padding: 8px 14px; border-radius: 10px; font-size: 14px; transition: .2s;
}
.topbar nav a:hover, .topbar nav a.active { background: rgba(255,255,255,.12); color: #fff; }

.wrap { max-width: 1180px; margin: 0 auto; padding: 26px; }

.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 16px; }
.kpi {
  background: #fff; border-radius: var(--radius); padding: 20px 22px;
  box-shadow: var(--shadow); border: 1px solid var(--line);
}
.kpi .k-label { color: var(--muted); font-size: 14px; font-weight: 600; }
.kpi .k-val { font-size: 34px; font-weight: 800; margin-top: 6px; }
.kpi .k-val.small { font-size: 26px; }
.kpi.accent { background: linear-gradient(135deg, var(--brand), var(--brand-2)); color: #fff; border: 0; }
.kpi.accent .k-label { color: rgba(255,255,255,.85); }

.grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-top: 16px; }
@media (max-width: 860px) { .grid-2 { grid-template-columns: 1fr; } }

.panel {
  background: #fff; border-radius: var(--radius); padding: 22px;
  box-shadow: var(--shadow); border: 1px solid var(--line); margin-top: 16px;
}
.panel h3 { font-size: 17px; margin-bottom: 16px; display: flex; align-items: center; justify-content: space-between; gap: 10px; }

/* satisfaction bars */
.bar-row { display: flex; align-items: center; gap: 12px; margin-bottom: 14px; }
.bar-row .b-face { font-size: 26px; width: 34px; text-align: center; }
.bar-row .b-track { flex: 1; background: #f1f5f9; border-radius: 999px; height: 26px; overflow: hidden; }
.bar-row .b-fill { height: 100%; border-radius: 999px; transition: width .8s ease; min-width: 2px; }
.bar-row .b-fill.good { background: var(--good); }
.bar-row .b-fill.mid  { background: var(--mid); }
.bar-row .b-fill.bad  { background: var(--bad); }
.bar-row .b-num { width: 66px; text-align: end; font-weight: 700; font-variant-numeric: tabular-nums; }

/* donut */
.donut-wrap { display: flex; align-items: center; gap: 22px; flex-wrap: wrap; justify-content: center; }
.donut { width: 160px; height: 160px; }
.donut-center { font-size: 30px; font-weight: 800; }
.legend { display: flex; flex-direction: column; gap: 8px; }
.legend div { display: flex; align-items: center; gap: 8px; font-size: 14px; font-weight: 600; }
.legend .sw { width: 14px; height: 14px; border-radius: 4px; }

/* timeline */
.timeline { display: flex; align-items: flex-end; gap: 8px; height: 150px; padding-top: 10px; }
.timeline .t-col { flex: 1; display: flex; flex-direction: column; align-items: center; gap: 6px; height: 100%; justify-content: flex-end; }
.timeline .t-bar { width: 70%; background: linear-gradient(180deg, var(--brand), var(--brand-2)); border-radius: 6px 6px 0 0; min-height: 3px; transition: height .6s ease; }
.timeline .t-lbl { font-size: 11px; color: var(--muted); }

/* table */
.table-scroll { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; }
th, td { padding: 11px 12px; text-align: start; font-size: 14px; border-bottom: 1px solid var(--line); white-space: nowrap; }
th { color: var(--muted); font-weight: 700; font-size: 13px; }
.tag { padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; }
.tag.good { background: #dcfce7; color: #15803d; }
.tag.mid  { background: #fef3c7; color: #b45309; }
.tag.bad  { background: #fee2e2; color: #b91c1c; }
.tag.in   { background: #dbeafe; color: #1d4ed8; }
.tag.out  { background: #f1f5f9; color: #64748b; }

/* settings */
.set-row { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 14px 0; border-bottom: 1px solid var(--line); flex-wrap: wrap; }
.set-row:last-child { border-bottom: 0; }
.set-row label { font-weight: 700; }
.set-row .hint { color: var(--muted); font-size: 13px; font-weight: 400; }
.set-row input[type=text], .set-row input[type=password] {
  border: 2px solid var(--line); border-radius: 10px; padding: 9px 12px; font-family: inherit; min-width: 200px;
}
.switch { position: relative; width: 52px; height: 30px; }
.switch input { display: none; }
.switch .sl { position: absolute; inset: 0; background: #cbd5e1; border-radius: 999px; cursor: pointer; transition: .2s; }
.switch .sl::before { content: ""; position: absolute; width: 24px; height: 24px; border-radius: 50%; background: #fff; top: 3px; inset-inline-start: 3px; transition: .2s; }
.switch input:checked + .sl { background: var(--good); }
[dir=ltr] .switch input:checked + .sl::before { transform: translateX(22px); }
[dir=rtl] .switch input:checked + .sl::before { transform: translateX(-22px); }

.btn.sm { padding: 9px 16px; font-size: 14px; }
.btn.danger { background: var(--bad); }
.btn.green { background: var(--good); }
.row-actions { display: flex; gap: 8px; flex-wrap: wrap; }

.toast {
  position: fixed; bottom: 24px; inset-inline-start: 50%; transform: translateX(-50%) translateY(20px);
  background: var(--ink); color: #fff; padding: 13px 24px; border-radius: 12px;
  font-weight: 600; opacity: 0; pointer-events: none; transition: .3s; z-index: 99;
}
.toast.show { opacity: 1; transform: translateX(-50%) translateY(0); }

.empty { text-align: center; color: var(--muted); padding: 30px; }

#reader { width: 100%; max-width: 380px; margin: 0 auto; border-radius: var(--radius); overflow: hidden; }
.scan-result { text-align: center; margin-top: 18px; font-size: 18px; font-weight: 700; min-height: 28px; }
"""

LOGO_SVG = r"""<svg xmlns="http://www.w3.org/2000/svg" width="500" height="500" viewBox="0 0 500 500" fill="none">
  <path d="M 261.0 413.5 L 235.0 413.5 L 205.0 405.5 L 180.0 390.5 L 163.5 374.0 L 153.5 360.0 L 146.5 346.0 L 141.5 330.0 L 138.5 309.0 L 139.5 256.0 L 144.5 245.0 L 158.0 233.5 L 169.0 230.5 L 208.0 230.5 L 211.5 228.0 L 213.5 183.0 L 218.5 172.0 L 227.0 163.5 L 235.0 159.5 L 244.0 157.5 L 282.0 157.5 L 285.5 154.0 L 286.5 110.0 L 291.5 99.0 L 300.0 90.5 L 307.0 86.5 L 315.0 84.5 L 359.0 84.5 L 360.5 87.0 L 359.5 132.0 L 352.5 146.0 L 343.0 154.5 L 331.0 158.5 L 291.0 158.5 L 286.5 164.0 L 285.5 206.0 L 280.5 217.0 L 269.0 227.5 L 258.0 231.5 L 219.0 231.5 L 216.0 232.5 L 213.5 236.0 L 214.5 314.0 L 219.5 324.0 L 232.0 335.5 L 243.0 339.5 L 256.0 339.5 L 270.0 333.5 L 279.5 324.0 L 284.5 314.0 L 285.5 260.0 L 287.5 252.0 L 292.5 243.0 L 302.0 234.5 L 312.0 230.5 L 354.0 229.5 L 359.5 231.0 L 358.5 321.0 L 353.5 341.0 L 345.5 358.0 L 327.5 381.0 L 309.0 396.5 L 290.0 406.5 L 278.0 410.5 L 261.0 413.5 Z" fill="#FFFFFF" fill-rule="evenodd"/>
</svg>"""

TPL_SURVEY = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>استبيان الرضا / Satisfaction Survey</title>
  <link rel="stylesheet" href="/style.css">
</head>
<body class="public">
  <div class="brand-logo"></div>

  <div class="lang-switch">
    <button data-lang="ar" class="active" onclick="setLang('ar')">العربية</button>
    <button data-lang="en" onclick="setLang('en')">English</button>
  </div>

  <div class="card">

    {% if not survey_open %}
    <!-- الاستبيان مغلق -->
    <div class="state-icon">🚧</div>
    <h1 data-i18n="closedTitle">الاستبيان مغلق حالياً</h1>
    <p class="closed-note" data-i18n="closedBody">شكراً لاهتمامك، الاستبيان غير متاح في الوقت الحالي.</p>
    {% else %}

    <!-- شاشة التصويت -->
    <div id="voteScreen">
      <span class="event-badge" id="eventBadge">{{ events.ar }}</span>
      <h1 data-i18n="title">سجل حضورك وقيّم الفعالية</h1>
      <p class="sub" data-i18n="subtitle">اختر الوجه الذي يعبّر عن رأيك</p>

      <div class="emojis">
        <button class="emoji-btn good" onclick="vote('satisfied')">
          <span class="face">😀</span>
          <span class="label" data-i18n="satisfied">راضي</span>
        </button>
        <button class="emoji-btn mid" onclick="vote('neutral')">
          <span class="face">😐</span>
          <span class="label" data-i18n="neutral">عادي</span>
        </button>
        <button class="emoji-btn bad" onclick="vote('unsatisfied')">
          <span class="face">🙁</span>
          <span class="label" data-i18n="unsatisfied">غير راضي</span>
        </button>
      </div>
    </div>

    <!-- شاشة النتيجة + الباركود -->
    <div id="resultScreen" class="result" style="display:none">
      <div class="face" id="resFace">🎉</div>
      <h2 data-i18n="thanks">شكراً لك!</h2>
      <p data-i18n="qrIntro">اعرض هذا الباركود عند المدخل لتسجيل حضورك</p>

      <div class="qr-box">
        <img id="qrImg" alt="QR">
      </div>
      <div class="token-pill" id="tokenPill"></div>
      <p class="qr-hint" data-i18n="qrHint">يقوم المنظّم بمسح الكود بكاميرا الجوال لتأكيد الحضور</p>

      <button class="btn ghost block" onclick="location.reload()" data-i18n="again">استبيان جديد</button>
    </div>

    {% endif %}
  </div>

  <script>
    const EVENTS = { ar: {{ events.ar | tojson }}, en: {{ events.en | tojson }} };
    const I18N = {
      ar: {
        title: "سجل حضورك وقيّم الفعالية", subtitle: "اختر الوجه الذي يعبّر عن رأيك",
        satisfied: "راضي", neutral: "عادي", unsatisfied: "غير راضي",
        thanks: "شكراً لك!", qrIntro: "اعرض هذا الباركود عند المدخل لتسجيل حضورك",
        qrHint: "يقوم المنظّم بمسح الكود بكاميرا الجوال لتأكيد الحضور",
        again: "استبيان جديد",
        closedTitle: "الاستبيان مغلق حالياً", closedBody: "شكراً لاهتمامك، الاستبيان غير متاح في الوقت الحالي.",
        err: "حدث خطأ، حاول مرة أخرى"
      },
      en: {
        title: "Check in & rate the event", subtitle: "Pick the face that fits your opinion",
        satisfied: "Satisfied", neutral: "Neutral", unsatisfied: "Unsatisfied",
        thanks: "Thank you!", qrIntro: "Show this QR code at the entrance to register your attendance",
        qrHint: "The organizer scans the code with a phone camera to confirm attendance",
        again: "New survey",
        closedTitle: "Survey is currently closed", closedBody: "Thanks for your interest, the survey is not available right now.",
        err: "Something went wrong, please try again"
      }
    };
    let lang = "ar";

    function setLang(l) {
      lang = l;
      document.documentElement.lang = l;
      document.documentElement.dir = l === "ar" ? "rtl" : "ltr";
      document.querySelectorAll(".lang-switch button").forEach(b =>
        b.classList.toggle("active", b.dataset.lang === l));
      document.querySelectorAll("[data-i18n]").forEach(el => {
        const k = el.dataset.i18n;
        if (I18N[l][k]) el.textContent = I18N[l][k];
      });
      const badge = document.getElementById("eventBadge");
      if (badge) badge.textContent = EVENTS[l];
    }

    async function vote(rating) {
      try {
        const res = await fetch("/api/vote", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ rating, lang })
        });
        if (!res.ok) throw new Error("vote failed");
        const data = await res.json();
        const faces = { satisfied: "😀", neutral: "😐", unsatisfied: "🙁" };
        document.getElementById("resFace").textContent = faces[rating] || "🎉";
        document.getElementById("qrImg").src = data.qr;
        document.getElementById("tokenPill").textContent = data.token;
        document.getElementById("voteScreen").style.display = "none";
        document.getElementById("resultScreen").style.display = "block";
      } catch (e) {
        alert(I18N[lang].err);
      }
    }
  </script>
</body>
</html>
"""

TPL_CHECKIN = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>تسجيل الحضور / Check-in</title>
  <link rel="stylesheet" href="/style.css">
</head>
<body class="public">
  <div class="brand-logo"></div>
  <div class="lang-switch">
    <button data-lang="ar" class="active" onclick="setLang('ar')">العربية</button>
    <button data-lang="en" onclick="setLang('en')">English</button>
  </div>

  <div class="card">
    {% if status == 'success' %}
      <div class="state-icon">✅</div>
      <h1 data-i18n="okTitle">تم تسجيل الحضور</h1>
      <p class="closed-note" data-i18n="okBody">تم تأكيد حضورك بنجاح. أهلاً وسهلاً بك!</p>
    {% elif status == 'already' %}
      <div class="state-icon">ℹ️</div>
      <h1 data-i18n="dupTitle">مسجّل مسبقاً</h1>
      <p class="closed-note" data-i18n="dupBody">هذا الباركود تم تسجيل حضوره من قبل.</p>
      {% if when %}<div class="token-pill">{{ when }}</div>{% endif %}
    {% else %}
      <div class="state-icon">❌</div>
      <h1 data-i18n="badTitle">باركود غير صالح</h1>
      <p class="closed-note" data-i18n="badBody">لم يتم العثور على هذا الباركود في النظام.</p>
    {% endif %}
    <div class="token-pill" style="margin-top:18px">{{ token }}</div>
  </div>

  <script>
    const I18N = {
      ar: {
        okTitle: "تم تسجيل الحضور", okBody: "تم تأكيد حضورك بنجاح. أهلاً وسهلاً بك!",
        dupTitle: "مسجّل مسبقاً", dupBody: "هذا الباركود تم تسجيل حضوره من قبل.",
        badTitle: "باركود غير صالح", badBody: "لم يتم العثور على هذا الباركود في النظام."
      },
      en: {
        okTitle: "Checked in", okBody: "Your attendance has been confirmed. Welcome!",
        dupTitle: "Already checked in", dupBody: "This code was already used for check-in.",
        badTitle: "Invalid code", badBody: "This code was not found in the system."
      }
    };
    function setLang(l) {
      document.documentElement.lang = l;
      document.documentElement.dir = l === "ar" ? "rtl" : "ltr";
      document.querySelectorAll(".lang-switch button").forEach(b =>
        b.classList.toggle("active", b.dataset.lang === l));
      document.querySelectorAll("[data-i18n]").forEach(el => {
        const k = el.dataset.i18n; if (I18N[l][k]) el.textContent = I18N[l][k];
      });
    }
  </script>
</body>
</html>
"""

TPL_LOGIN = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>دخول لوحة التحكم / Admin Login</title>
  <link rel="stylesheet" href="/style.css">
</head>
<body class="public">
  <div class="brand-logo"></div>
  <div class="card" style="max-width:420px">
    <div class="event-badge">🔐 لوحة التحكم · Dashboard</div>
    <h1 style="margin-bottom:6px">تسجيل الدخول</h1>
    <p class="sub" style="margin-bottom:26px">Admin sign in</p>

    {% if error %}<div class="error-msg">كلمة المرور غير صحيحة · Wrong password</div>{% endif %}

    <form method="POST" action="{{ url_for('admin_login') }}">
      <div class="field">
        <label>كلمة المرور · Password</label>
        <input type="password" name="password" autofocus required>
      </div>
      <button class="btn block" type="submit">دخول · Login</button>
    </form>
  </div>
</body>
</html>
"""

TPL_DASHBOARD = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>لوحة التحكم · Dashboard</title>
  <link rel="stylesheet" href="/style.css">
</head>
<body class="dash">

  <div class="topbar">
    <div class="brand"><span class="dot"></span> لوحة التحكم · Control Panel</div>
    <nav>
      <a href="{{ url_for('survey') }}" target="_blank">📋 الاستبيان</a>
      <a href="{{ url_for('scan_page') }}">📷 مسح الحضور</a>
      <a href="{{ url_for('export_csv') }}">⬇️ تصدير CSV</a>
      <a href="{{ url_for('admin_logout') }}">🚪 خروج</a>
    </nav>
  </div>

  <div class="wrap">

    <!-- KPIs -->
    <div class="kpis">
      <div class="kpi accent">
        <div class="k-label">مؤشر الرضا · Satisfaction</div>
        <div class="k-val" id="kpiScore">—</div>
      </div>
      <div class="kpi">
        <div class="k-label">إجمالي الردود · Responses</div>
        <div class="k-val" id="kpiTotal">—</div>
      </div>
      <div class="kpi">
        <div class="k-label">الحضور المؤكد · Checked in</div>
        <div class="k-val" id="kpiAttended">—</div>
      </div>
      <div class="kpi">
        <div class="k-label">نسبة الحضور · Attendance</div>
        <div class="k-val small" id="kpiRate">—</div>
      </div>
    </div>

    <div class="grid-2">
      <!-- Satisfaction breakdown -->
      <div class="panel">
        <h3>توزيع الرضا · Satisfaction breakdown</h3>
        <div class="bar-row">
          <span class="b-face">😀</span>
          <div class="b-track"><div class="b-fill good" id="barGood"></div></div>
          <span class="b-num" id="numGood">0</span>
        </div>
        <div class="bar-row">
          <span class="b-face">😐</span>
          <div class="b-track"><div class="b-fill mid" id="barMid"></div></div>
          <span class="b-num" id="numMid">0</span>
        </div>
        <div class="bar-row">
          <span class="b-face">🙁</span>
          <div class="b-track"><div class="b-fill bad" id="barBad"></div></div>
          <span class="b-num" id="numBad">0</span>
        </div>
      </div>

      <!-- Donut -->
      <div class="panel">
        <h3>النسبة المئوية · Share</h3>
        <div class="donut-wrap">
          <svg class="donut" viewBox="0 0 36 36" id="donut">
            <circle cx="18" cy="18" r="15.915" fill="none" stroke="#f1f5f9" stroke-width="4"></circle>
            <circle cx="18" cy="18" r="15.915" fill="none" stroke="#10b981" stroke-width="4"
                    id="dGood" stroke-dasharray="0 100" stroke-dashoffset="25"></circle>
            <circle cx="18" cy="18" r="15.915" fill="none" stroke="#f59e0b" stroke-width="4"
                    id="dMid" stroke-dasharray="0 100" stroke-dashoffset="25"></circle>
            <circle cx="18" cy="18" r="15.915" fill="none" stroke="#ef4444" stroke-width="4"
                    id="dBad" stroke-dasharray="0 100" stroke-dashoffset="25"></circle>
            <text x="18" y="20.5" text-anchor="middle" class="donut-center" id="donutTotal">0</text>
          </svg>
          <div class="legend">
            <div><span class="sw" style="background:#10b981"></span> راضي · Satisfied</div>
            <div><span class="sw" style="background:#f59e0b"></span> عادي · Neutral</div>
            <div><span class="sw" style="background:#ef4444"></span> غير راضي · Unsatisfied</div>
          </div>
        </div>
      </div>
    </div>

    <!-- Timeline -->
    <div class="panel">
      <h3>الردود حسب اليوم · Responses by day</h3>
      <div class="timeline" id="timeline"><div class="empty">لا توجد بيانات بعد</div></div>
    </div>

    <!-- Responses table -->
    <div class="panel">
      <h3>
        <span>سجل الردود · Responses log</span>
        <button class="btn ghost sm" onclick="loadAll()">🔄 تحديث</button>
      </h3>
      <div class="table-scroll">
        <table>
          <thead>
            <tr>
              <th>#</th><th>الكود · Code</th><th>التقييم · Rating</th>
              <th>اللغة</th><th>الوقت · Time</th><th>الحضور · Status</th>
            </tr>
          </thead>
          <tbody id="rowsBody">
            <tr><td colspan="6" class="empty">جاري التحميل…</td></tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Settings -->
    <div class="panel">
      <h3>⚙️ الإعدادات · Settings</h3>

      <div class="set-row">
        <div>
          <label>اسم الفعالية (عربي)</label>
          <div class="hint">يظهر أعلى الاستبيان</div>
        </div>
        <input type="text" id="evAr" value="{{ events.ar }}">
      </div>
      <div class="set-row">
        <div>
          <label>Event name (English)</label>
          <div class="hint">Shown on the survey</div>
        </div>
        <input type="text" id="evEn" value="{{ events.en }}">
      </div>
      <div class="set-row">
        <div>
          <label>حالة الاستبيان · Survey open</label>
          <div class="hint">إيقاف/تشغيل استقبال الردود</div>
        </div>
        <label class="switch">
          <input type="checkbox" id="openToggle" {% if survey_open %}checked{% endif %}>
          <span class="sl"></span>
        </label>
      </div>
      <div class="set-row">
        <button class="btn green sm" onclick="saveSettings()">💾 حفظ الإعدادات · Save</button>
      </div>

      <div class="set-row" style="margin-top:10px">
        <div>
          <label>تغيير كلمة المرور · Change password</label>
          <div class="hint">الحالية ثم الجديدة</div>
        </div>
        <div class="row-actions">
          <input type="password" id="pwCur" placeholder="الحالية">
          <input type="password" id="pwNew" placeholder="الجديدة">
          <button class="btn sm" onclick="changePw()">تحديث</button>
        </div>
      </div>

      <div class="set-row">
        <div>
          <label style="color:var(--bad)">تصفير جميع البيانات · Reset</label>
          <div class="hint">يحذف كل الردود وسجل الحضور نهائياً</div>
        </div>
        <button class="btn danger sm" onclick="resetData()">🗑️ تصفير</button>
      </div>

      <div class="set-row">
        <div>
          <label>رابط الاستبيان للأجهزة · Share link</label>
          <div class="hint">افتحه من جوالات الحضور على نفس الشبكة</div>
        </div>
        <div class="token-pill" style="user-select:all">http://{{ lan_ip }}:{{ port }}/</div>
      </div>
    </div>

  </div>

  <div class="toast" id="toast"></div>

  <script>
    function toast(msg) {
      const t = document.getElementById("toast");
      t.textContent = msg; t.classList.add("show");
      setTimeout(() => t.classList.remove("show"), 2200);
    }
    function esc(s){ return (s||"").replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c])); }

    const RATING_MAP = {
      satisfied: { f: "😀", cls: "good", ar: "راضي" },
      neutral:   { f: "😐", cls: "mid",  ar: "عادي" },
      unsatisfied:{ f: "🙁", cls: "bad", ar: "غير راضي" }
    };

    async function loadStats() {
      const s = await (await fetch("/api/stats")).json();
      document.getElementById("kpiScore").textContent = s.satisfaction_score + "%";
      document.getElementById("kpiTotal").textContent = s.total;
      document.getElementById("kpiAttended").textContent = s.attended;
      document.getElementById("kpiRate").textContent = s.attendance_rate + "%";

      const b = s.breakdown, total = s.total || 1;
      const pct = n => Math.round((n / total) * 100);
      document.getElementById("barGood").style.width = pct(b.satisfied) + "%";
      document.getElementById("barMid").style.width  = pct(b.neutral) + "%";
      document.getElementById("barBad").style.width  = pct(b.unsatisfied) + "%";
      document.getElementById("numGood").textContent = b.satisfied + " · " + pct(b.satisfied) + "%";
      document.getElementById("numMid").textContent  = b.neutral + " · " + pct(b.neutral) + "%";
      document.getElementById("numBad").textContent  = b.unsatisfied + " · " + pct(b.unsatisfied) + "%";

      // donut (stacked dasharrays)
      document.getElementById("donutTotal").textContent = s.total;
      let off = 25;
      const seg = (id, val) => {
        const p = (val / total) * 100;
        const el = document.getElementById(id);
        el.setAttribute("stroke-dasharray", p + " " + (100 - p));
        el.setAttribute("stroke-dashoffset", off);
        off -= p;
      };
      seg("dGood", b.satisfied); seg("dMid", b.neutral); seg("dBad", b.unsatisfied);

      // timeline
      const tl = document.getElementById("timeline");
      if (!s.timeline.length) { tl.innerHTML = '<div class="empty">لا توجد بيانات بعد</div>'; }
      else {
        const max = Math.max(...s.timeline.map(d => d.count), 1);
        tl.innerHTML = s.timeline.map(d => `
          <div class="t-col" title="${d.date}: ${d.count}">
            <div class="t-bar" style="height:${(d.count / max) * 100}%"></div>
            <div class="t-lbl">${d.date.slice(5)}</div>
          </div>`).join("");
      }
    }

    async function loadResponses() {
      const rows = await (await fetch("/api/responses")).json();
      const body = document.getElementById("rowsBody");
      if (!rows.length) { body.innerHTML = '<tr><td colspan="6" class="empty">لا توجد ردود بعد</td></tr>'; return; }
      body.innerHTML = rows.map(r => {
        const m = RATING_MAP[r.rating] || {};
        const inTag = r.checked_in
          ? '<span class="tag in">✓ حاضر</span>'
          : '<span class="tag out">— لم يحضر</span>';
        return `<tr>
          <td>${r.id}</td>
          <td><code>${esc(r.token)}</code></td>
          <td><span class="tag ${m.cls}">${m.f} ${m.ar}</span></td>
          <td>${r.lang}</td>
          <td>${esc(r.created_at).replace('T',' ')}</td>
          <td>${inTag}</td>
        </tr>`;
      }).join("");
    }

    function loadAll() { loadStats(); loadResponses(); }

    async function saveSettings() {
      await fetch("/api/settings", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          event_name_ar: document.getElementById("evAr").value,
          event_name_en: document.getElementById("evEn").value,
          survey_open: document.getElementById("openToggle").checked
        })
      });
      toast("تم حفظ الإعدادات ✓");
    }

    async function changePw() {
      const cur = document.getElementById("pwCur").value;
      const nw = document.getElementById("pwNew").value;
      const res = await fetch("/api/change-password", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ current: cur, new: nw })
      });
      if (res.ok) { toast("تم تغيير كلمة المرور ✓"); document.getElementById("pwCur").value=""; document.getElementById("pwNew").value=""; }
      else {
        const e = await res.json();
        toast(e.error === "wrong_current" ? "كلمة المرور الحالية خاطئة" : "كلمة المرور قصيرة (4 أحرف على الأقل)");
      }
    }

    async function resetData() {
      if (!confirm("سيتم حذف جميع الردود وسجل الحضور نهائياً. متأكد؟")) return;
      await fetch("/api/reset", { method: "POST" });
      toast("تم تصفير البيانات ✓");
      loadAll();
    }

    loadAll();
    setInterval(loadStats, 8000); // تحديث حيّ كل 8 ثوانٍ
  </script>
</body>
</html>
"""

TPL_SCAN = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>مسح الحضور · Scan Check-in</title>
  <link rel="stylesheet" href="/style.css">
  <script src="https://unpkg.com/html5-qrcode@2.3.8/html5-qrcode.min.js"></script>
</head>
<body class="dash">
  <div class="topbar">
    <div class="brand"><span class="dot"></span> مسح الحضور · Attendance Scanner</div>
    <nav><a href="{{ url_for('dashboard') }}">⬅️ رجوع للوحة</a></nav>
  </div>

  <div class="wrap" style="max-width:560px">
    <div class="panel">
      <h3>📷 وجّه الكاميرا نحو الباركود</h3>
      <p class="hint" style="color:var(--muted);margin-bottom:14px">
        امسح QR الحاضر لتسجيل حضوره تلقائياً · Scan attendee QR to check in
      </p>
      <div id="reader"></div>
      <div class="scan-result" id="scanRes"></div>

      <div style="text-align:center;margin-top:14px">
        <input type="text" id="manualCode" placeholder="أو أدخل الكود يدوياً"
               style="border:2px solid var(--line);border-radius:10px;padding:10px 14px;font-family:inherit">
        <button class="btn sm" onclick="manual()">تسجيل</button>
      </div>
    </div>
  </div>

  <script>
    const res = document.getElementById("scanRes");
    let busy = false, last = "", lastTime = 0;

    function tokenFromText(txt) {
      // الـ QR يحوي رابط .../c/<token> — نأخذ آخر مقطع
      try { const u = new URL(txt); return u.pathname.split("/").pop(); }
      catch { return txt.trim(); }
    }

    async function checkin(token) {
      if (!token || busy) return;
      busy = true;
      try {
        const r = await fetch("/api/checkin/" + encodeURIComponent(token), { method: "POST" });
        const d = await r.json();
        const faces = { satisfied:"😀", neutral:"😐", unsatisfied:"🙁" };
        if (d.status === "success") {
          res.style.color = "var(--good)";
          res.textContent = "✅ تم تسجيل الحضور " + (faces[d.rating] || "");
        } else if (d.status === "already") {
          res.style.color = "var(--mid)";
          res.textContent = "ℹ️ مسجّل مسبقاً";
        } else {
          res.style.color = "var(--bad)";
          res.textContent = "❌ كود غير صالح";
        }
      } catch {
        res.style.color = "var(--bad)"; res.textContent = "تعذّر الاتصال";
      }
      setTimeout(() => busy = false, 1200);
    }

    function manual() {
      const v = document.getElementById("manualCode").value;
      checkin(tokenFromText(v));
      document.getElementById("manualCode").value = "";
    }

    function onScan(decodedText) {
      const now = Date.now();
      if (decodedText === last && now - lastTime < 2500) return; // تجاهل التكرار السريع
      last = decodedText; lastTime = now;
      checkin(tokenFromText(decodedText));
    }

    const scanner = new Html5Qrcode("reader");
    Html5Qrcode.getCameras().then(cams => {
      if (cams && cams.length) {
        scanner.start(
          { facingMode: "environment" },
          { fps: 10, qrbox: 250 },
          onScan,
          () => {}
        ).catch(() => {
          res.style.color = "var(--bad)";
          res.textContent = "تعذّر تشغيل الكاميرا — استخدم الإدخال اليدوي";
        });
      } else {
        res.textContent = "لا توجد كاميرا متاحة";
      }
    }).catch(() => {
      res.style.color = "var(--bad)";
      res.textContent = "تعذّر الوصول للكاميرا — تأكد من السماح بالأذونات";
    });
  </script>
</body>
</html>
"""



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
        "event_name_ar": "#مُتواصِلين",
        "event_name_en": "#Mutawasilin",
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
# Static CSS (served inline so no static/ folder is required)
# ---------------------------------------------------------------------------
@app.route("/style.css")
def style_css():
    return Response(CSS, mimetype="text/css")


def make_bg_svg():
    """خلفية كريستالية هندسية مولّدة برمجياً (تركوازي إلى كحلي) مثل هوية الفعالية."""
    W, H = 1200, 760
    cols, rows = 7, 5
    rnd = random.Random(7)  # ثابتة لتكون النتيجة متطابقة كل مرة
    pts = {}
    for j in range(rows + 1):
        for i in range(cols + 1):
            x = i * W / cols
            y = j * H / rows
            if 0 < i < cols:
                x += rnd.uniform(-65, 65)
            if 0 < j < rows:
                y += rnd.uniform(-55, 55)
            pts[(i, j)] = (round(x, 1), round(y, 1))

    cyan = (26, 195, 214)
    navy = (8, 32, 58)

    def color(cx, cy):
        t = max(0.0, min(1.0, cx / W * 0.55 + cy / H * 0.45))
        d = rnd.uniform(-12, 12)
        ch = lambda a, b: max(0, min(255, int(a + (b - a) * t + d)))
        return "#%02x%02x%02x" % (ch(cyan[0], navy[0]), ch(cyan[1], navy[1]), ch(cyan[2], navy[2]))

    tris = []
    for j in range(rows):
        for i in range(cols):
            a, b, c, d = pts[(i, j)], pts[(i + 1, j)], pts[(i + 1, j + 1)], pts[(i, j + 1)]
            for tri in ((a, b, c), (a, c, d)):
                cx = sum(p[0] for p in tri) / 3
                cy = sum(p[1] for p in tri) / 3
                pstr = " ".join("%s,%s" % (p[0], p[1]) for p in tri)
                tris.append('<polygon points="%s" fill="%s"/>' % (pstr, color(cx, cy)))

    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" '
        'preserveAspectRatio="xMidYMid slice">'
        '<defs><radialGradient id="gl" cx="16%%" cy="10%%" r="60%%">'
        '<stop offset="0%%" stop-color="#48e8f2" stop-opacity="0.55"/>'
        '<stop offset="100%%" stop-color="#48e8f2" stop-opacity="0"/></radialGradient></defs>'
        '<rect width="%d" height="%d" fill="#0b2747"/>'
        % (W, H, W, H)
        + "".join(tris)
        + '<rect width="%d" height="%d" fill="url(#gl)"/>'
        '<rect width="%d" height="%d" fill="#0b2747" opacity="0.12"/></svg>'
        % (W, H, W, H)
    )


@app.route("/bg.svg")
def bg_svg():
    return Response(make_bg_svg(), mimetype="image/svg+xml")


@app.route("/logo.svg")
def logo_svg():
    return Response(LOGO_SVG, mimetype="image/svg+xml")



# ---------------------------------------------------------------------------
# Public routes
# ---------------------------------------------------------------------------
@app.route("/")
def survey():
    return render_template_string(
        TPL_SURVEY,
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

    return render_template_string(
        TPL_CHECKIN,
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
    return render_template_string(TPL_LOGIN, error=error, events=event_names())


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
    return render_template_string(
        TPL_DASHBOARD,
        events=event_names(),
        survey_open=get_setting("survey_open", "1") == "1",
        lan_ip=LAN_IP,
        port=PORT,
    )


@app.route("/scan")
@login_required
def scan_page():
    return render_template_string(TPL_SCAN, events=event_names())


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
