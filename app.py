import os
import sqlite3
from contextlib import contextmanager
from datetime import date

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel
from urllib.parse import quote

import kipps
from logic import read_reply

load_dotenv()
OPEN = "('pending','promised')"

def check(x_app_secret: str = Header("")):
    secret = os.getenv("APP_SECRET")
    if secret and x_app_secret != secret:
        raise HTTPException(401, "bad secret")

app = FastAPI(title="MSME Payment Agent", dependencies=[Depends(check)])

@contextmanager
def db():
    con = sqlite3.connect("agent.db")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE IF NOT EXISTS debtors(phone TEXT PRIMARY KEY, name TEXT, score INT DEFAULT 100, broken INT DEFAULT 0, paused INT DEFAULT 0);
    CREATE TABLE IF NOT EXISTS invoices(id INTEGER PRIMARY KEY, phone TEXT, number TEXT UNIQUE, amount REAL,
                  due TEXT, status TEXT DEFAULT 'pending', promise TEXT, reminded TEXT, paid_amount REAL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, message_id TEXT UNIQUE, phone TEXT, direction TEXT, body TEXT);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
           CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, ts TEXT DEFAULT CURRENT_TIMESTAMP, kind TEXT, phone TEXT, detail TEXT);
    """)
    try:
        with con:
            yield con
    finally:
        con.close()

def log_event(con, kind, phone, detail=""):
    con.execute("INSERT INTO events(kind,phone,detail) VALUES(?,?,?)", (kind, phone, detail))

def send(con, phone, text):
    kipps.send_whatsapp(phone, text)
    con.execute("INSERT INTO messages(phone,direction,body) VALUES(?,'out',?)", (phone, text))

class Invoice(BaseModel):
    name: str
    phone: str
    number: str
    amount: float
    due: date

class Reply(BaseModel):
    phone: str
    text: str
    message_id: str
    today: date | None = None

@app.post("/invoices")
def add_invoice(i: Invoice):
    with db() as con:
        con.execute("INSERT OR IGNORE INTO debtors(phone,name) VALUES(?,?)", (i.phone, i.name))
        added = con.execute("INSERT OR IGNORE INTO invoices(phone,number,amount,due) VALUES(?,?,?,?)",
                            (i.phone, i.number, i.amount, i.due.isoformat())).rowcount
    return {"added": bool(added), "kipps": kipps.sync_contact(i.name, i.phone)}

@app.post("/reply")
def reply(r: Reply):
    today = r.today or date.today()
    with db() as con:
        new = con.execute("INSERT OR IGNORE INTO messages(message_id,phone,direction,body) VALUES(?,?,'in',?)",
                          (r.message_id, r.phone, r.text)).rowcount
        if not new:
            return {"result": "duplicate ignored"}
        status, promised = read_reply(r.text, today)
        if status == "sensitive":
            con.execute("UPDATE debtors SET paused=1 WHERE phone=?", (r.phone,))
            con.execute(f"UPDATE invoices SET status='escalated', promise=NULL WHERE phone=? AND status IN {OPEN}", (r.phone,))
            log_event(con, "sensitive", r.phone, r.text)
            return {"result": "sensitive: paused, no message sent, owner should handle"}
        changed = con.execute(f"UPDATE invoices SET status=?, promise=? WHERE phone=? AND status IN {OPEN}",
                              (status, promised and promised.isoformat(), r.phone)).rowcount
        if not changed:
            return {"result": "no open invoice, check manually"}
        log_event(con, status, r.phone, r.text)
        send(con, r.phone, f"Thank you. We have noted payment by {promised:%d %b}." if promised
             else "Thank you. A team member will check this and get back to you.")
    return {"result": status, "promise": promised}

def reminder_text(i):
    left = f"Rs {i['amount'] - i['paid_amount']:,.0f}"
    if i["score"] >= 100:
        return (f"Hello {i['name']}, a gentle reminder: {left} for invoice {i['number']} "
                f"was due on {i['due']}. If you have already paid, please ignore this. "
                f"When can we expect it?")
    if i["score"] >= 70:
        return (f"Hello {i['name']}, payment of {left} for invoice {i['number']} "
                f"was due on {i['due']}. When can we expect it?")
    return (f"Hello {i['name']}, {left} for invoice {i['number']} is overdue since "
            f"{i['due']}. Please pay today or tell us the exact date you will pay. "
            f"If there is a problem with the invoice, reply and we will check it.")

def reminder_text(i):
    left = f"Rs {i['amount'] - i['paid_amount']:,.0f}"
    if i["score"] >= 100:
        return (f"Hello {i['name']}, a gentle reminder: {left} for invoice {i['number']} "
                f"was due on {i['due']}. If you have already paid, please ignore this. "
                f"When can we expect it?")
    if i["score"] >= 70:
        return (f"Hello {i['name']}, payment of {left} for invoice {i['number']} "
                f"was due on {i['due']}. When can we expect it?")
    return (f"Hello {i['name']}, {left} for invoice {i['number']} is overdue since "
            f"{i['due']}. Please pay today or tell us the exact date you will pay. "
            f"If there is a problem with the invoice, reply and we will check it.")


@app.post("/tick")
def tick(today: date | None = None):
    today = today or date.today()
    t = today.isoformat()
    with db() as con:
        shop = con.execute("SELECT value FROM settings WHERE key='shop_paused'").fetchone()
        if shop and shop["value"] == "1":
            return {"reminders": 0, "broken_promises": 0, "paused": "shop"}
        late = con.execute("SELECT DISTINCT phone FROM invoices WHERE status='promised' AND promise<? AND phone NOT IN (SELECT phone FROM debtors WHERE paused=1)", (t,)).fetchall()
        for row in late:
            p = row["phone"]
            log_event(con, "broken_promise", p, "promise date passed")
            con.execute("UPDATE debtors SET score=MAX(score-20,0), broken=broken+1 WHERE phone=?", (p,))
            broken = con.execute("SELECT broken FROM debtors WHERE phone=?", (p,)).fetchone()[0]
            con.execute("UPDATE invoices SET status=?, promise=NULL WHERE phone=? AND status='promised' AND promise<?",
                        ("escalated" if broken >= 3 else "pending", p, t))
        due = con.execute("""SELECT i.*, d.name, d.score FROM invoices i JOIN debtors d USING(phone)
            WHERE status='pending' AND due<=? AND (reminded IS NULL OR reminded<?)
            AND i.phone NOT IN (SELECT phone FROM debtors WHERE paused=1)""", (t, t)).fetchall()
        for i in due:
            send(con, i["phone"], reminder_text(i))
            con.execute("UPDATE invoices SET reminded=? WHERE id=?", (t, i["id"]))
    return {"reminders": len(due), "broken_promises": len(late)}

def receipt_text(name, number, amount, left):
    text = f"Hello {name}, we received Rs {amount:,.0f} for invoice {number}. "
    if left <= 0:
        return text + "Your invoice is now fully paid. Balance: Rs 0. Thank you!"
    text += f"Balance remaining: Rs {left:,.0f}."
    upi = os.getenv("UPI_ID")
    if upi:
        shop = quote(os.getenv("SHOP_NAME", "Shop"))
        text += f" Pay the balance here: upi://pay?pa={quote(upi)}&pn={shop}&am={left:.2f}&cu=INR&tn={quote(number)}"
    return text

@app.post("/payment/{number}")
def payment(number: str, amount: float | None = None, today: date | None = None):
    t = (today or date.today()).isoformat()
    with db() as con:
        i = con.execute("SELECT * FROM invoices WHERE number=? AND status!='paid'", (number,)).fetchone()
        if not i:
            raise HTTPException(404, "no unpaid invoice with that number")
        balance = round(i["amount"] - i["paid_amount"], 2)
        amount = balance if amount is None else amount
        if amount <= 0 or amount > balance:
            raise HTTPException(400, f"amount must be between 0 and {balance}")
        new_paid = i["paid_amount"] + amount
        left = round(i["amount"] - new_paid, 2)
        if left <= 0:
            if i["status"] == "promised" and t <= i["promise"]:
                con.execute("UPDATE debtors SET score=MIN(score+5,100) WHERE phone=?", (i["phone"],))
            con.execute("UPDATE invoices SET paid_amount=?, status='paid' WHERE id=?", (new_paid, i["id"]))
        else:
            con.execute("UPDATE invoices SET paid_amount=? WHERE id=?", (new_paid, i["id"]))
        name = con.execute("SELECT name FROM debtors WHERE phone=?", (i["phone"],)).fetchone()["name"]
        send(con, i["phone"], receipt_text(name, number, amount, left))
        log_event(con, "payment", i["phone"], f"Rs {amount:,.0f} paid, balance Rs {max(left, 0):,.0f}")
        return {"paid_so_far": new_paid, "balance": max(left, 0)}

@app.get("/status")
def status():
    with db() as con:
        return {name: [dict(r) for r in con.execute(f"SELECT * FROM {name}")]
                for name in ("debtors", "invoices", "messages")}

@app.post("/pause/{phone}")
def pause(phone: str, on: bool = True):
    with db() as con:
        if not con.execute("SELECT 1 FROM debtors WHERE phone=?", (phone,)).fetchone():
            raise HTTPException(404, "no such customer")
        con.execute("UPDATE debtors SET paused=? WHERE phone=?", (int(on), phone))
        if not on:
            con.execute("UPDATE invoices SET status='pending' WHERE phone=? AND status='escalated'", (phone,))
    return {"phone": phone, "paused": on}

@app.post("/pause-shop")
def pause_shop(on: bool = True):
    with db() as con:
        con.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('shop_paused',?)", (str(int(on)),))
    return {"shop_paused": on}

@app.get("/events")
def events():
    with db() as con:
        return [dict(r) for r in con.execute("SELECT * FROM events ORDER BY id DESC LIMIT 50")]