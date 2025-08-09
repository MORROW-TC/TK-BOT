import os
import time
import sqlite3
import requests
from flask import Flask, request, jsonify

BOT_TOKEN = "7953249644:AAFcTHNpwJg1IavWlVsMTYWIEA0-ehOeqks"
OPENAI_API_KEY = "sk-...vT4A"
NOWPAYMENTS_API_KEY = "QPK9SYS-99GMYAK-GP5ZKSB-85SJYQF"
NOWPAYMENTS_IPN_SECRET = " +Wbv...X+DY "
ADMIN_ID = 6180917233
BASE_URL = "https://telebot-13ql.onrender.com"
PORT = int(os.getenv("PORT", "10000"))

API_TELE = f"https://api.telegram.org/bot{BOT_TOKEN}"
NOWPAY_INVOICE_URL = "https://api.nowpayments.io/v1/invoice"
OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"
DB_PATH = "bot_db.sqlite"

SERVICES = [
    ("graphic", {"ar": "تصميم الجرافيك", "en": "Graphic Design", "es": "Diseño Gráfico"}, 29.9),
    ("web", {"ar": "تصميم مواقع", "en": "Web Design", "es": "Diseño Web"}, 69.9),
    ("tech", {"ar": "استشارة تقنية", "en": "Tech Consulting", "es": "Consultoría Técnica"}, 19.9),
    ("data", {"ar": "تحليل بيانات", "en": "Data Analysis", "es": "Análisis de Datos"}, 9.99),
    ("bot", {"ar": "برمجة بوتات", "en": "Bot Development", "es": "Desarrollo de Bots"}, 59.9)
]

PAY_OPTIONS = [
    ("USDT (TRC20) 🟢", "USDTTRC20"),
    ("USDC (ETH) 🔷", "USDCE")
]

def init_db():
    c = sqlite3.connect(DB_PATH)
    cur = c.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS users(telegram_id INTEGER PRIMARY KEY, lang TEXT)")
    cur.execute("""CREATE TABLE IF NOT EXISTS orders(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER,
        service_code TEXT,
        question TEXT,
        price REAL,
        status TEXT,
        pay_currency TEXT,
        invoice_id TEXT,
        invoice_url TEXT,
        created_at INTEGER
    )""")
    c.commit()
    c.close()

init_db()
app = Flask(__name__)

def tg_send(chat_id, text, reply_markup=None):
    payload = {"chat_id": chat_id, "text": text}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    try:
        requests.post(f"{API_TELE}/sendMessage", json=payload, timeout=10)
    except Exception:
        pass

def create_order_row(tg_id, service_code):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("INSERT INTO orders (telegram_id, service_code, status, created_at) VALUES (?,?,?,?)",
                (tg_id, service_code, "awaiting_question", int(time.time())))
    oid = cur.lastrowid
    conn.commit()
    conn.close()
    return oid

def set_user_lang(tg_id, lang):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("INSERT OR IGNORE INTO users (telegram_id, lang) VALUES (?,?)", (tg_id, lang))
    cur.execute("UPDATE users SET lang=? WHERE telegram_id=?", (lang, tg_id))
    conn.commit()
    conn.close()

def get_user_lang(tg_id):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT lang FROM users WHERE telegram_id=?", (tg_id,))
    r = cur.fetchone()
    conn.close()
    return r[0] if r else "en"

def latest_awaiting_order(tg_id):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT id FROM orders WHERE telegram_id=? AND status='awaiting_question' ORDER BY created_at DESC LIMIT 1", (tg_id,))
    r = cur.fetchone()
    conn.close()
    return r[0] if r else None

def update_order_question(order_id, question, price):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("UPDATE orders SET question=?, price=?, status='awaiting_payment' WHERE id=?", (question, price, order_id))
    conn.commit()
    conn.close()

def set_order_payment_info(order_id, pay_currency, invoice_id, invoice_url):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("UPDATE orders SET pay_currency=?, invoice_id=?, invoice_url=? WHERE id=?", (pay_currency, invoice_id, invoice_url, order_id))
    conn.commit()
    conn.close()

def get_price_by_code(code):
    for c, labels, price in SERVICES:
        if c == code:
            return price
    return SERVICES[0][2]

def get_service_code_by_order(order_id):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT service_code FROM orders WHERE id=?", (order_id,))
    r = cur.fetchone()
    conn.close()
    return r[0] if r else SERVICES[0][0]

def create_nowpayments_invoice(amount, order_id, pay_currency):
    payload = {
        "price_amount": amount,
        "price_currency": "usd",
        "pay_currency": pay_currency,
        "order_id": str(order_id),
        "order_description": f"Order #{order_id}",
        "ipn_callback_url": f"{BASE_URL}/ipn"
    }
    headers = {"x-api-key": NOWPAYMENTS_API_KEY, "Content-Type": "application/json"}
    r = requests.post(NOWPAY_INVOICE_URL, json=payload, headers=headers, timeout=15)
    try:
        return r.json()
    except Exception:
        return {}

def openai_create_answer(question, service_label, lang):
    system = "أنت مستشار فني موجز وعملي." if lang == "ar" else ("Eres un consultor técnico conciso y profesional." if lang == "es" else "You are a concise professional technical consultant.")
    target = "Arabic" if lang == "ar" else ("Spanish" if lang == "es" else "English")
    prompt = f"Service: {service_label}\nQuestion: {question}\nProvide a clear helpful answer in {target}."
    headers = {"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"}
    data = {"model":"gpt-3.5-turbo","messages":[{"role":"system","content":system},{"role":"user","content":prompt}],"max_tokens":800,"temperature":0.2}
    r = requests.post(OPENAI_CHAT_URL, json=data, headers=headers, timeout=30)
    if r.ok:
        return r.json()["choices"][0]["message"]["content"].strip()
    return ("عذراً حدث خطأ في خدمة الذكاء الاصطناعي." if lang=="ar" else ("Lo siento, error del servicio de IA." if lang=="es" else "Sorry, AI service error."))

@app.route("/telegram_webhook", methods=["POST"])
def telegram_webhook():
    data = request.get_json(force=True)
    if "message" in data:
        msg = data["message"]
        chat_id = msg["chat"]["id"]
        text = msg.get("text","").strip()
        if text == "/start":
            kb = {"inline_keyboard":[[
                {"text":"🇸🇦 العربية","callback_data":"lang:ar"},
                {"text":"🇬🇧 English","callback_data":"lang:en"},
                {"text":"🇪🇸 Español","callback_data":"lang:es"}
            ]]}
            tg_send(chat_id, "اختر لغتك / Choose your language / Elige tu idioma:", reply_markup=kb)
            return jsonify({"ok":True})
        order_id = latest_awaiting_order(chat_id)
        if order_id and text:
            code = get_service_code_by_order(order_id)
            price = get_price_by_code(code)
            update_order_question(order_id, text, price)
            lang = get_user_lang(chat_id)
            kb = {"inline_keyboard":[[
                {"text":PAY_OPTIONS[0][0],"callback_data":f"pay:{PAY_OPTIONS[0][1]}:{order_id}"},
                {"text":PAY_OPTIONS[1][0],"callback_data":f"pay:{PAY_OPTIONS[1][1]}:{order_id}"}
            ]]}
            msg_text = (f"سعر الإجابة: ${price:.2f}\nاختر عملة الدفع:" if lang=="ar" else (f"Precio: ${price:.2f}\nElige moneda de pago:" if lang=="es" else f"Price: ${price:.2f}\nChoose payment currency:"))
            tg_send(chat_id, msg_text, reply_markup=kb)
            return jsonify({"ok":True})
        tg_send(chat_id, "الرجاء الضغط على /start لاختيار اللغة والمجال أولاً.")
        return jsonify({"ok":True})
    if "callback_query" in data:
        cq = data["callback_query"]
        chat_id = cq["from"]["id"]
        cd = cq.get("data","")
        if cd.startswith("lang:"):
            lang = cd.split(":",1)[1]
            set_user_lang(chat_id, lang)
            rows = [[{"text": svc[1][lang] + f" - ${svc[2]}", "callback_data":f"domain:{i}"}] for i,svc in enumerate(SERVICES)]
            tg_send(chat_id, ("اختر المجال:" if lang=="ar" else ("Elige el campo:" if lang=="es" else "Choose a domain:")), reply_markup={"inline_keyboard":rows})
            return jsonify({"ok":True})
        if cd.startswith("domain:"):
            idx = int(cd.split(":",1)[1])
            code, labels, price = SERVICES[idx]
            create_order_row(chat_id, code)
            lang = get_user_lang(chat_id)
            tg_send(chat_id, ("اكتب سؤالك الآن:" if lang=="ar" else ("Envía tu pregunta ahora:" if lang=="es" else "Please type your question now:")))
            return jsonify({"ok":True})
        if cd.startswith("pay:"):
            parts = cd.split(":")
            pay_currency = parts[1]
            order_id = int(parts[2])
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute("SELECT price FROM orders WHERE id=?", (order_id,))
            r = cur.fetchone()
            conn.close()
            amount = r[0] if r else get_price_by_code(get_service_code_by_order(order_id))
            inv = create_nowpayments_invoice(amount, order_id, pay_currency)
            invoice_url = inv.get("invoice_url") or inv.get("hosted_url") or inv.get("payment_url")
            invoice_id = inv.get("id") or inv.get("invoice_id") or inv.get("payment_id")
            set_order_payment_info(order_id, pay_currency, invoice_id, invoice_url)
            lang = get_user_lang(chat_id)
            msg = (f"ادفع عبر الرابط:\n{invoice_url}" if lang=="ar" else (f"Pay via:\n{invoice_url}" if lang=="en" else f"Paga via:\n{invoice_url}"))
            tg_send(chat_id, msg)
            return jsonify({"ok":True})
    return jsonify({"ok":True})

@app.route("/ipn", methods=["POST"])
def ipn():
    raw = request.get_data()
    sig = request.headers.get("x-nowpayments-sig") or request.headers.get("X-Nowpayments-Sig")
    data = request.get_json(force=True)
    status = data.get("payment_status") or data.get("status")
    order_id = data.get("order_id")
    payment_id = data.get("payment_id") or data.get("paymentId")
    price = data.get("price_amount") or data.get("amount")
    currency = data.get("pay_currency") or data.get("currency")
    if order_id:
        conn = sqlite3.connect(DB_PATH); cur = conn.cursor()
        if status in ("finished","confirmed","paid","successful"):
            cur.execute("UPDATE orders SET status='paid', invoice_id=? WHERE id=?", (payment_id, order_id))
            conn.commit()
            cur.execute("SELECT telegram_id, question, service_code FROM orders WHERE id=?", (order_id,))
            row = cur.fetchone()
            if row:
                tg_id, question, service_code = row
                lang = get_user_lang(tg_id)
                label = next((labels[lang] for c,labels,p in SERVICES if c==service_code), service_code)
                answer = openai_create_answer(question, label, lang)
                tg_send(tg_id, answer)
                admin_text = f"Payment received\nOrder:{order_id}\nUser:{tg_id}\nAmount:{price} {currency}\nService:{label}\nStatus:{status}"
                tg_send(ADMIN_ID, admin_text)
        else:
            cur.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))
            conn.commit()
        conn.close()
    return jsonify({"ok":True})

if __name__=="__main__":
    try:
        requests.post(f"{API_TELE}/setWebhook", json={"url":f"{BASE_URL}/telegram_webhook"}, timeout=10)
    except Exception:
        pass
    app.run(host="0.0.0.0", port=PORT)