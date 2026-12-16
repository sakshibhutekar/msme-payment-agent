# MSME Late-Payment Agent

Small businesses lose cash flow chasing unpaid invoices. This agent sends reminders, records
promise-to-pay dates from English/Hinglish/Hindi replies, scores payers and hands disputes to a human.

## Run (Windows PowerShell, Python 3.10+)
    py -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
    copy .env.example .env
    .venv\Scripts\python test_logic.py
    .venv\Scripts\python -m uvicorn app:app --reload

Open http://localhost:8000/docs

## Demo
1. POST /invoices: {"name":"Test","phone":"+910000000000","number":"INV-1","amount":5000,"due":"2026-12-10"}
2. POST /tick?today=2026-12-14  (reminder)
3. POST /reply: {"phone":"+910000000000","text":"Friday tak kar dunga","message_id":"m1","today":"2026-12-14"}
4. POST /tick?today=2026-12-19  (broken promise: score drops, follow-up)
5. GET /status

## How Kipps is used
- Contacts API: with KIPPS_SYNC=true, debtors are saved as contacts.
- WhatsApp: **simulated** (kipps.py), not yet connected.

## n8n
Import n8n/workflow.json. It expects n8n on the same machine (Docker: use host.docker.internal
instead of localhost; n8n Cloud cannot reach localhost). If APP_SECRET is set, add header
X-App-Secret to both HTTP nodes and to your /docs requests.

## Limits
Keyword rules, not an LLM. One reply applies to all open invoices of that number.
No login beyond the optional secret, so do not expose it publicly without one.
