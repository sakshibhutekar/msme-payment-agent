import uuid
import io
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import date
from urllib.parse import quote

import requests
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, field_validator

import kipps
from logic import read_reply


try:
    from PIL import Image
    import pytesseract
except ImportError:
    Image = None
    pytesseract = None

load_dotenv()
OPEN = "('pending','promised')"


def check(request: Request, x_app_secret: str = Header("")):
    secret = os.getenv("APP_SECRET")
    if request.url.path in ("/dashboard", "/owner"):
        return
    if request.url.path == "/webhook/call-ended" and request.query_params.get("key") == secret:
        return
    if secret and x_app_secret != secret:
        raise HTTPException(401, "bad secret")


app = FastAPI(title="MSME Payment Agent", dependencies=[Depends(check)])
@app.exception_handler(RequestValidationError)
async def log_validation_error(request: Request, exc: RequestValidationError):
    print("RAW BODY:", await request.body())
    print("ERRORS:", exc.errors())
    return await request_validation_exception_handler(request, exc)


@contextmanager
def db():
    con = sqlite3.connect("agent.db")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE IF NOT EXISTS debtors(
            phone TEXT PRIMARY KEY,
            name TEXT,
            score INT DEFAULT 100,
            broken INT DEFAULT 0,
            paused INT DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS invoices(
            id INTEGER PRIMARY KEY,
            phone TEXT,
            number TEXT UNIQUE,
            amount REAL,
            due TEXT,
            status TEXT DEFAULT 'pending',
            promise TEXT,
            reminded TEXT,
            paid_amount REAL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY,
            message_id TEXT UNIQUE,
            phone TEXT,
            direction TEXT,
            body TEXT
        );
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY,
            ts TEXT DEFAULT CURRENT_TIMESTAMP,
            kind TEXT,
            phone TEXT,
            detail TEXT
        );
    """)
    try:
        with con:
            yield con
    finally:
        con.close()


def log_event(con, kind, phone, detail=""):
    con.execute(
        "INSERT INTO events(kind,phone,detail) VALUES(?,?,?)",
        (kind, phone, detail),
    )


def send(con, phone, text):
    kipps.send_whatsapp(phone, text)
    con.execute(
        "INSERT INTO messages(phone,direction,body) VALUES(?,'out',?)",
        (phone, text),
    )


def process_customer_reply(
    con,
    phone: str,
    text: str,
    message_id: str,
    today: date,
    send_outbound: bool = True,
):
    new = con.execute(
        "INSERT OR IGNORE INTO messages(message_id,phone,direction,body) VALUES(?,?,'in',?)",
        (message_id, phone, text),
    ).rowcount
    if not new:
        return {
            "result": "duplicate ignored",
            "promise": None,
            "reply_text": "Already recorded.",
        }

    status, promised = read_reply(text, today)
    promise_iso = promised.isoformat() if promised else None

    if status == "sensitive":
        con.execute("UPDATE debtors SET paused=1 WHERE phone=?", (phone,))
        con.execute(
            f"UPDATE invoices SET status='escalated', promise=NULL WHERE phone=? AND status IN {OPEN}",
            (phone,),
        )
        log_event(con, "sensitive", phone, text)
        return {
            "result": "sensitive: paused, no message sent, owner should handle",
            "promise": None,
            "reply_text": "I understand. We have paused reminders and flagged this for the account owner.",
        }

    changed = con.execute(
        f"UPDATE invoices SET status=?, promise=? WHERE phone=? AND status IN {OPEN}",
        (status, promise_iso, phone),
    ).rowcount
    if not changed:
        return {
            "result": "no open invoice, check manually",
            "promise": promise_iso,
            "reply_text": "Thank you. We have noted your message for review.",
        }

    log_event(con, status, phone, text)
    outbound_msg = (
        f"Thank you. We have noted payment by {promised:%d %b}."
        if promised
        else "Thank you. A team member will check this and get back to you."
    )
    if send_outbound:
        send(con, phone, outbound_msg)

    return {
        "result": status,
        "promise": promise_iso,
        "reply_text": outbound_msg,
    }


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


class WhatsAppAction(BaseModel):
    phone: str = " "
    message: str
    message_id: str | None = None
    today: date | None = None
    send_outbound: bool = False

    @field_validator("message_id", "today", "send_outbound", mode="before")
    @classmethod
    def blank_to_default(cls, v, info):
        if v == "":
            return False if info.field_name == "send_outbound" else None
        return v


class CampaignTrigger(BaseModel):
    phone: str
    first_name: str = ""
    webhook_url: str | None = None


@app.post("/invoices")
def add_invoice(i: Invoice):
    with db() as con:
        con.execute(
            "INSERT OR IGNORE INTO debtors(phone,name) VALUES(?,?)",
            (i.phone, i.name),
        )
        added = con.execute(
            "INSERT OR IGNORE INTO invoices(phone,number,amount,due) VALUES(?,?,?,?)",
            (i.phone, i.number, i.amount, i.due.isoformat()),
        ).rowcount
    return {"added": bool(added), "kipps": kipps.sync_contact(i.name, i.phone)}


@app.post("/reply")
def reply(r: Reply):
    today = r.today or date.today()
    with db() as con:
        outcome = process_customer_reply(
            con,
            phone=r.phone,
            text=r.text,
            message_id=r.message_id,
            today=today,
            send_outbound=True,
        )
    return {"result": outcome["result"], "promise": outcome["promise"]}


@app.post("/webhook/call-ended")
async def webhook_call_ended(request: Request):
    payload = await request.json()
    print("CALL PAYLOAD:", payload)
    contact = payload.get("contact") or {}
    transcript = payload.get("transcript") or []

    phone = (
        contact.get("phone_number")
        or contact.get("phone")
        or payload.get("phone")
        or ""
    )
    phone = re.sub(r"\D", "", phone) or re.sub(r"\D", "", os.getenv("TEST_PHONE", ""))
    user_turns = [
        turn.get("content", "").strip()
        for turn in transcript
        if isinstance(turn, dict)
        and turn.get("role") == "user"
        and turn.get("content")
    ]
    rank = {"sensitive": 0, "disputed": 1, "claims_paid": 2, "promised": 3, "escalated": 4}
    combined_text = min(
        user_turns,
        key=lambda t: rank[read_reply(t, date.today())[0]],
        default="",
    ).strip()
    call_id = (
        payload.get("call_id")
        or payload.get("id")
        or f"call-{abs(hash(combined_text + phone))}"
    )

    with db() as con:
        if phone and combined_text:
            outcome = process_customer_reply(
                con,
                phone=phone,
                text=combined_text,
                message_id=str(call_id),
                today=date.today(),
                send_outbound=False,
            )
        else:
            log_event(con, "call_ended", phone or "unknown", combined_text or "empty transcript")
            outcome = {"result": "logged without customer speech", "promise": None}

    return {
        "status": "ok",
        "phone": phone,
        "transcript_text": combined_text,
        "outcome": outcome,
    }


@app.post("/webhook/whatsapp-action")
def webhook_whatsapp_action(data: WhatsAppAction):
    test_phone = os.getenv("TEST_PHONE", "")
    data.phone = re.sub(r"\D", "", data.phone or test_phone)
    print("BODY:", data)

    today = data.today or date.today()
    msg_id = data.message_id or f"wa-{uuid.uuid4().hex}"
    with db() as con:
        outcome = process_customer_reply(
            con,
            phone=data.phone,
            text=data.message,
            message_id=msg_id,
            today=today,
            send_outbound=data.send_outbound,
        )
        if not data.send_outbound and outcome["result"] != "duplicate ignored":
            con.execute(
                "INSERT OR IGNORE INTO messages(message_id,phone,direction,body) VALUES(?,?,'out',?)",
                (f"{msg_id}-reply", data.phone, outcome["reply_text"]),
            )
    print("OUTCOME:", outcome)
    return {
        "status": "ok",
        "phone": data.phone,
        "result": outcome["result"],
        "promise": outcome["promise"],
        "reply_text": outcome["reply_text"],
    }


@app.post("/trigger/reminder")
def trigger_reminder(data: CampaignTrigger):
    target_url = data.webhook_url or os.getenv("KIPPS_CAMPAIGN_WEBHOOK", "")
    api_key = os.getenv("KIPPS_API_KEY", "")
    if not target_url or not api_key:
        raise HTTPException(
            400,
            "KIPPS_CAMPAIGN_WEBHOOK and KIPPS_API_KEY must be set in environment",
        )
    resp = requests.post(
        target_url,
        json={"phone": data.phone, "first_name": data.first_name},
        headers={
            "Authorization": f"Api-Key {api_key}",
            "Content-Type": "application/json",
        },
        timeout=15,
    )
    return {
        "kipps_status": resp.status_code,
        "kipps_response": resp.text,
    }


def reminder_text(i):
    left = f"Rs {i['amount'] - i['paid_amount']:,.0f}"
    if i["score"] >= 100:
        return (
            f"Hello {i['name']}, a gentle reminder: {left} for invoice {i['number']} "
            f"was due on {i['due']}. If you have already paid, please ignore this. "
            f"When can we expect it?"
        )
    if i["score"] >= 70:
        return (
            f"Hello {i['name']}, payment of {left} for invoice {i['number']} "
            f"was due on {i['due']}. When can we expect it?"
        )
    return (
        f"Hello {i['name']}, {left} for invoice {i['number']} is overdue since "
        f"{i['due']}. Please pay today or tell us the exact date you will pay. "
        f"If there is a problem with the invoice, reply and we will check it."
    )


@app.post("/tick")
def tick(today: date | None = None):
    today = today or date.today()
    t = today.isoformat()
    with db() as con:
        shop = con.execute("SELECT value FROM settings WHERE key='shop_paused'").fetchone()
        if shop and shop["value"] == "1":
            return {"reminders": 0, "broken_promises": 0, "paused": "shop"}
        late = con.execute(
            "SELECT DISTINCT phone FROM invoices WHERE status='promised' AND promise<? "
            "AND phone NOT IN (SELECT phone FROM debtors WHERE paused=1)",
            (t,),
        ).fetchall()
        for row in late:
            p = row["phone"]
            log_event(con, "broken_promise", p, "promise date passed")
            con.execute(
                "UPDATE debtors SET score=MAX(score-20,0), broken=broken+1 WHERE phone=?",
                (p,),
            )
            broken = con.execute("SELECT broken FROM debtors WHERE phone=?", (p,)).fetchone()[0]
            con.execute(
                "UPDATE invoices SET status=?, promise=NULL WHERE phone=? AND status='promised' AND promise<?",
                ("escalated" if broken >= 3 else "pending", p, t),
            )
        due = con.execute(
            """SELECT i.*, d.name, d.score FROM invoices i JOIN debtors d USING(phone)
            WHERE status='pending' AND due<=? AND (reminded IS NULL OR reminded<?)
            AND i.phone NOT IN (SELECT phone FROM debtors WHERE paused=1)""",
            (t, t),
        ).fetchall()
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
        text += (
            f" Pay the balance here: upi://pay?pa={quote(upi)}&pn={shop}"
            f"&am={left:.2f}&cu=INR&tn={quote(number)}"
        )
    return text


@app.post("/payment/{number}")
def payment(number: str, amount: float | None = None, today: date | None = None):
    t = (today or date.today()).isoformat()
    with db() as con:
        i = con.execute(
            "SELECT * FROM invoices WHERE number=? AND status!='paid'",
            (number,),
        ).fetchone()
        if not i:
            raise HTTPException(404, "no unpaid invoice with that number")
        balance = round(i["amount"] - i["paid_amount"], 2)
        amount = balance if amount is None else amount
        if amount <= 0 or amount > balance:
            raise HTTPException(400, f"amount must be between 0 and {balance}")
        new_paid = i["paid_amount"] + amount
        left = round(i["amount"] - new_paid, 2)
        if left <= 0:
            if i["status"] == "promised" and i["promise"] and t <= i["promise"]:
                con.execute(
                    "UPDATE debtors SET score=MIN(score+5,100) WHERE phone=?",
                    (i["phone"],),
                )
            con.execute(
                "UPDATE invoices SET paid_amount=?, status='paid' WHERE id=?",
                (new_paid, i["id"]),
            )
        else:
            con.execute(
                "UPDATE invoices SET paid_amount=? WHERE id=?",
                (new_paid, i["id"]),
            )
        debtor = con.execute(
            "SELECT name FROM debtors WHERE phone=?",
            (i["phone"],),
        ).fetchone()
        name = debtor["name"] if debtor else i["phone"]
        send(con, i["phone"], receipt_text(name, number, amount, left))
        log_event(
            con,
            "payment",
            i["phone"],
            f"Rs {amount:,.0f} paid, balance Rs {max(left, 0):,.0f}",
        )
        return {"paid_so_far": new_paid, "balance": max(left, 0)}


@app.get("/status")
def status():
    with db() as con:
        return {
            name: [dict(r) for r in con.execute(f"SELECT * FROM {name}")]
            for name in ("debtors", "invoices", "messages")
        }


@app.post("/pause/{phone}")
def pause(phone: str, on: bool = True):
    with db() as con:
        if not con.execute("SELECT 1 FROM debtors WHERE phone=?", (phone,)).fetchone():
            raise HTTPException(404, "no such customer")
        con.execute("UPDATE debtors SET paused=? WHERE phone=?", (int(on), phone))
        if not on:
            con.execute(
                "UPDATE invoices SET status='pending' WHERE phone=? AND status='escalated'",
                (phone,),
            )
    return {"phone": phone, "paused": on}


@app.post("/pause-shop")
def pause_shop(on: bool = True):
    with db() as con:
        con.execute(
            "INSERT OR REPLACE INTO settings(key,value) VALUES('shop_paused',?)",
            (str(int(on)),),
        )
    return {"shop_paused": on}


@app.get("/events")
def events():
    with db() as con:
        return [dict(r) for r in con.execute("SELECT * FROM events ORDER BY id DESC LIMIT 50")]


OWNER_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Owner alerts</title>
<style>
body{font-family:sans-serif;max-width:640px;margin:24px auto;padding:0 12px}
li{padding:8px;border-bottom:1px solid #ddd;list-style:none}
.toast{position:fixed;top:16px;right:16px;background:#1f2937;color:#fff;padding:12px 16px;border-radius:8px;max-width:320px}
#status{color:#666;font-size:14px}
</style></head><body><h2>Owner alerts</h2><p id="status">Loading...</p><ul id="list"></ul>
<script>
var LABEL={promised:"Promised to pay",disputed:"Disputed the bill - owner should check",
sensitive:"Sensitive situation - do not chase, owner to contact",broken_promise:"Promise broken",
payment:"Payment received",claims_paid:"Says already paid - please verify",escalated:"Unclear reply - owner to check"};
var seen=0, first=true;
function poll(){
  fetch("/events").then(function(r){
    if(!r.ok){throw new Error("HTTP "+r.status);}
    return r.json();
  }).then(function(events){
    document.getElementById("status").textContent="Connected. "+events.length+" events. Updated "+new Date().toLocaleTimeString();
    events.slice().reverse().forEach(function(e){
      if(e.id>seen){
        var li=document.createElement("li");
        li.textContent=e.ts+" | "+(LABEL[e.kind]||e.kind)+" | "+e.phone+" | "+e.detail;
        document.getElementById("list").prepend(li);
        if(!first){
          var d=document.createElement("div");d.className="toast";
          d.textContent=(LABEL[e.kind]||e.kind)+" - "+e.phone;
          document.body.appendChild(d);
          setTimeout(function(){d.remove();},6000);
        }
        seen=e.id;
      }
    });
    first=false;
  }).catch(function(err){
    document.getElementById("status").textContent="Error: "+err.message;
  });
}
poll();setInterval(poll,5000);
</script></body></html>"""


@app.get("/owner", response_class=HTMLResponse)
def owner():
    return OWNER_PAGE

class VoiceNoteRequest(BaseModel):
    phone: str = ""
    transcript: str
    message_id: str | None = None
    today: date | None = None
    send_outbound: bool = False


@app.post("/voice-note")
async def voice_note(body: VoiceNoteRequest):
    p = re.sub(r"\D", "", body.phone or os.getenv("TEST_PHONE", ""))
    text = body.transcript.strip()
    if not text:
        raise HTTPException(400, "transcript must not be empty")
    today = body.today or date.today()
    msg_id = body.message_id or f"vn-{uuid.uuid4().hex}"
    with db() as con:
        outcome = process_customer_reply(
            con,
            phone=p,
            text=text,
            message_id=msg_id,
            today=today,
            send_outbound=body.send_outbound,
        )
        if not body.send_outbound and outcome["result"] != "duplicate ignored":
            con.execute(
                "INSERT OR IGNORE INTO messages(message_id,phone,direction,body) VALUES(?,?,'out',?)",
                (f"{msg_id}-reply", p, outcome["reply_text"]),
            )
    return {
        "status": "ok",
        "phone": p,
        "transcript": text,
        "result": outcome["result"],
        "promise": outcome["promise"],
        "reply_text": outcome["reply_text"],
    }


@app.get("/dashboard")
def dashboard():
    return FileResponse(os.path.join(os.path.dirname(__file__), "dashboard.html"))