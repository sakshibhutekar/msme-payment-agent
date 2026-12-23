# 💸 DueDesk: AI Payment Follow-ups for Indian MSMEs

> A WhatsApp agent that chases late invoices for small shops, understands replies in Hindi and Hinglish (text and voice notes), remembers every promise, and tells the owner when a human is needed.

Built for the **Kipps.AI Developer Hackathon, Season 2 (Build for New Age India)**.

---

## 💡 Introduction

**Problem Statement:** Small shops and traders across India lose time and cash chasing late payments. Owners send the same reminder again and again, forget who promised what, and risk upsetting a customer who is going through a genuinely bad time (illness, a death in the family). Existing collection tools blast reminders and do not read the replies, so every promise and every dispute ends up in the owner's head or a paper notebook.

### 📉 Why this problem matters

- **The law already says 45 days.** Under Section 15 of the MSMED Act, 2006, buyers must pay micro and small suppliers within the agreed time, at most 45 days (15 days if nothing is agreed in writing). Late payment attracts compound interest at three times the RBI bank rate. ([PIB: MSMED Act payment protection](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2026/may/doc2026514869801.pdf))
- **Tax rules now back it up.** Section 43B(h) of the Income Tax Act lets a buyer deduct purchases from small suppliers only when they pay within that limit. ([ICAI Chartered Accountant Journal](https://cajournal.icai.org/article-details/unlocking-msme-liquidity-through-reforms))
- **The problem is still large.** The Economic Survey 2025-26 estimates about ₹8.1 lakh crore locked in delayed payments to MSMEs, and a Rajya Sabha committee called delayed payments one of the most critical structural challenges for the sector. ([PIB: Rajya Sabha committee report](https://pib.gov.in/PressReleasePage.aspx?PRID=2238242))
- **Claims pile up.** As of 14 August 2026, MSME Samadhaan showed 2,56,892 applications worth ₹55,244 crore, with ₹20,979 crore still pending. ([The Tribune, citing Crisil Intelligence](https://www.tribuneindia.com/news/business/msme-bill-could-be-an-ibc-moment-for-delayed-payments-if-implemented-well-crisil-intelligence/))
- **The government is acting.** Parliament passed the MSMED (Amendment) Bill in August 2026 to address delayed payments, and new cases must be filed on the MSME ODR portal. ([PIB factsheet](https://pib.gov.in/FactsheetDetails.aspx?Id=150826))
- **Where DueDesk fits.** These tools help after a payment is long overdue. DueDesk works earlier, with polite follow-ups and promise tracking, so fewer invoices reach a dispute.

**Solution:** DueDesk is a WhatsApp-first collections assistant built on Kipps.AI. It stores every invoice, sends reminders in a tone that matches the customer's payment history, and reads each reply with a Hindi and Hinglish aware classifier. Promises are saved with their dates and checked later. Disputes and unclear replies are flagged for the owner. A sensitive reply (for example a hospital or bereavement message) pauses reminders and raises a red alert, so the owner never assumes the agent is still handling it. Owners watch everything on a clean dashboard with customers, invoices, live conversations and alerts.

---

## 🎬 Demo Video

<!-- Replace the link below with your video (max 5 minutes). Keep this section. -->

[▶ Watch the DueDesk demo](https://youtu.be/Z9Z9fBCIsE0)

---

## ✅ Hackathon Requirements

| Requirement | How DueDesk meets it |
|---|---|
| Dual channel: Kipps CMS and WhatsApp Agent | The WhatsApp agent `MSME Payment Helper` talks to customers, and every customer is synced to Kipps Contacts through the Kipps API. |
| Minimum 3 automated steps | **SAVE:** invoices, customers and promise dates are stored. **ACTION:** each reply is classified and answered. **FOLLOW-UP:** a daily check finds broken promises, lowers the payer score and sends the next reminder. |
| Direct API integration | A Kipps API function, `whatsapp_action`, calls this FastAPI backend for every customer message. |
| Public repo with documentation | This README, with diagrams, setup steps and how Kipps.AI is used. |

---

## 🔁 Workflow

```mermaid
flowchart TD
    A["Owner adds an invoice<br/>(dashboard or POST /invoices)"] --> B["SAVE<br/>Invoice and customer stored in SQLite<br/>Contact synced to Kipps Contacts"]
    B --> C["Daily check<br/>POST /tick"]
    C --> D{"Invoice due<br/>and customer not paused?"}
    D -- No --> C
    D -- Yes --> E["FOLLOW-UP<br/>Reminder sent<br/>tone chosen by payer score"]
    E --> F["Customer replies on WhatsApp<br/>(text or voice note)"]
    F --> G["Kipps WhatsApp agent<br/>calls function whatsapp_action"]
    G --> H["FastAPI reads the reply<br/>POST /webhook/whatsapp-action"]
    H --> I{"What did the<br/>customer say?"}
    I -- "Promised a date" --> J["ACTION<br/>Promise date saved<br/>confirmation sent"]
    I -- "Disputed or unclear" --> K["Flagged for the owner"]
    I -- "Says already paid" --> L["Marked for owner to verify"]
    I -- "Sensitive situation" --> M["Reminders paused<br/>red alert for the owner"]
    J --> N{"Promise date passed<br/>without payment?"}
    N -- Yes --> O["Broken promise<br/>score drops by 20"]
    O --> C
    N -- "No, paid" --> P["Receipt with UPI link<br/>score rises by 5"]
```

### Message sequence

```mermaid
sequenceDiagram
    participant C as Customer (WhatsApp)
    participant K as Kipps WhatsApp Agent
    participant F as FastAPI backend
    participant D as SQLite
    participant O as Owner dashboard

    C->>K: "Friday tak dunga" (text or voice note)
    K->>F: whatsapp_action (message, x-app-secret header)
    F->>F: read_reply classifies the message
    F->>D: save promise date, log event, store messages
    F-->>K: reply_text and result
    K-->>C: "Thank you. We have noted payment by 25 Dec."
    O->>F: GET /status and GET /events (polling)
    F-->>O: invoices, conversations, alerts
```

---

## 📚 Technical Architecture & Documentation

```mermaid
flowchart LR
    Cust["Customer<br/>(WhatsApp)"]
    Own["Shop owner<br/>(browser)"]
    UI["Owner dashboard<br/>dashboard.html"]
    subgraph Kipps["Kipps.AI"]
        WA["WhatsApp Agent<br/>MSME Payment Helper"]
        CT["Contacts"]
        IN["Inbox"]
    end
    subgraph Backend["FastAPI backend (app.py)"]
        API["Webhooks and REST endpoints"]
        LG["logic.py<br/>reply classifier"]
        DB[("SQLite<br/>agent.db")]
    end
    Cust <--> WA
    WA -- "whatsapp_action<br/>x-app-secret header" --> API
    API --> LG
    API --> DB
    API -- "sync contact" --> CT
    WA --- IN
    Own --> UI
    UI -- "status, events, payments" --> API
```

**Inside this section you will find:**

- ⚙️ **Tech stack:** FastAPI (Python), SQLite, a single-file HTML dashboard, Kipps.AI agent and API, Cloudflare Tunnel for local development.
- 🧠 **Algorithms and logic:**
  - **Reply classifier** (`logic.py`): reads Hindi and Hinglish replies and extracts promise dates, for example "Friday tak dunga".
  - **Payer score:** starts at 100, drops by 20 for each broken promise, rises by 5 when a promise is kept. Three broken promises escalate to the owner.
  - **Tone by score:** three fixed reminder templates (gentle, firm, strict). No discounts and no threats.
  - **Calm mode:** a sensitive reply pauses that customer's reminders and raises a red alert on the dashboard until the owner marks it done. The owner can also pause the whole shop.
  - **Duplicate guard:** repeated webhook calls with the same message id are ignored.
  - **Receipts:** a recorded payment sends a receipt with the balance left and a UPI pay link.
- 🏗️ **System architecture:** the Kipps agent calls the FastAPI backend through a webhook secured with a shared secret header. The backend writes to SQLite and syncs contacts back to Kipps. The dashboard reads the same data.

### How one customer reply is processed

```mermaid
flowchart TD
    A["Customer message arrives<br/>from the Kipps agent"] --> B{"Message id<br/>seen before?"}
    B -- Yes --> B1["Ignored<br/>Already recorded"]
    B -- No --> C["read_reply classifies the text<br/>and finds any date"]
    C --> D{"Sensitive<br/>situation?"}
    D -- Yes --> D1["Customer paused<br/>Open invoices escalated<br/>Event logged, owner alerted<br/>Reply: reminders paused"]
    D -- No --> E{"Open invoice<br/>for this phone?"}
    E -- No --> E1["Nothing changed<br/>Reply: noted for review<br/>Owner checks manually"]
    E -- Yes --> F["Invoice status and promise date updated<br/>promised, disputed, claims_paid or escalated<br/>Event logged for the dashboard"]
    F --> G{"Promise date<br/>found?"}
    G -- Yes --> G1["Reply: noted payment by the date"]
    G -- No --> G2["Reply: a team member will check"]
    B1 --> H["Both messages stored<br/>Shown on the Conversations page"]
    D1 --> H
    E1 --> H
    G1 --> H
    G2 --> H
```

### Invoice lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending : invoice added
    pending --> promised : customer gives a date
    promised --> pending : date passed, score minus 20
    pending --> disputed : customer says the bill is wrong
    pending --> claims_paid : customer says already paid
    pending --> escalated : unclear or sensitive reply
    promised --> escalated : third broken promise
    escalated --> pending : owner resumes reminders
    pending --> paid : payment recorded
    promised --> paid : payment recorded
    paid --> [*]
```

### Payer score and reminder tone

```mermaid
flowchart LR
    G["Gentle tone<br/>score 100"] -->|"broken promise, score -20"| F["Firm tone<br/>score 70 to 99"]
    F -->|"broken promise, score -20"| S["Strict tone<br/>score below 70"]
    S -->|"third broken promise"| X["Owner takes over"]
    F -->|"promise kept, score +5"| G
    S -->|"promise kept, score +5"| F
```

### Data model

```mermaid
erDiagram
    debtors ||--o{ invoices : has
    debtors ||--o{ messages : has
    debtors ||--o{ events : has
    debtors {
        text phone PK
        text name
        int score
        int broken
        int paused
    }
    invoices {
        int id PK
        text phone FK
        text number UK
        real amount
        real paid_amount
        text due
        text status
        text promise
        text reminded
    }
    messages {
        int id PK
        text message_id UK
        text phone FK
        text direction
        text body
    }
    events {
        int id PK
        text ts
        text kind
        text phone FK
        text detail
    }
```

---

## ⚙️ Local Development Setup

### 1. Prerequisites

- Python 3.10 or newer
- [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-apps) (only needed to let Kipps reach your laptop)
- A Kipps.AI account with a WhatsApp agent

### 2. Clone the repository

```bash
git clone https://github.com/sakshibhutekar/msme-payment-agent.git
cd msme-payment-agent
```

### 3. Environment variables

Copy the example file and fill in your own values. Never commit `.env`.

```bash
cp .env.example .env
```

```
APP_SECRET=choose-a-long-random-secret
KIPPS_API_KEY=your_kipps_api_key
TEST_PHONE=91XXXXXXXXXX          # used when Kipps sends no phone
UPI_ID=yourshop@upi              # optional, for receipts
SHOP_NAME=Your Shop              # optional, for receipts
```

See `.env.example` for the full list.

### 4. Run the backend

```bash
pip install -r requirements.txt
uvicorn app:app --reload
# API docs: http://localhost:8000/docs
```

### 5. Open the dashboard

Go to `http://localhost:8000/dashboard` and enter your `APP_SECRET`.

### 6. Connect Kipps

```bash
cloudflared tunnel --url http://localhost:8000
```

In your Kipps WhatsApp agent, create an API function named `whatsapp_action`:

| Field | Value |
|---|---|
| URL | `https://<your-tunnel>.trycloudflare.com/webhook/whatsapp-action` |
| Method | POST |
| Header | `x-app-secret` = the same value as `APP_SECRET` |
| Attribute | `message` (string, required): the customer's exact message |
| Attribute | `phone` (string, optional): the server falls back to `TEST_PHONE` |

In the agent's settings, switch on **Voice notes support** so voice notes are transcribed and sent through the same function.

> **Note:** a quick Cloudflare tunnel gets a new link every time it restarts. Update the function URL in Kipps when that happens.

---

## 🚀 Getting Started

1. Open the dashboard and add an invoice for a test customer with **Add invoice**.
2. Open **Reply tester** and send `Friday tak dunga`. DueDesk saves the promise and answers.
3. Open **Conversations** to see both sides of the chat.
4. Pick a date after the promise in the top bar and click **Run daily check**. The promise is marked broken, the score drops, and an alert appears under **Activity**.
5. Send `Ma Hospital mai hai` to see calm mode: a red alert appears, the customer is paused, and the owner clicks **Done** or **Resume reminders**.

---

## ✨ Key Features

- Hindi and Hinglish reply understanding with promise date extraction.
- Voice notes are transcribed by Kipps and handled like any text reply.
- Promise-to-pay tracking and automatic broken-promise follow-up.
- Payer score, with reminder tone matched to it.
- Calm mode: sensitive replies pause reminders and raise a red alert that stays until the owner clicks Done.
- Owner dashboard with overview cards, filters, customer panels, conversations and activity alerts.
- Record payments and send receipts with a UPI link.
- Duplicate message guard and shared-secret security on every data endpoint.

---

## 🧰 How Kipps.AI is Used

| Kipps feature | How this project uses it |
|---|---|
| **WhatsApp Agent** (`MSME Payment Helper`) | Talks to customers in Hindi, Hinglish or English. Its `whatsapp_action` API function sends each reply to the backend, and the agent says back the `reply_text` it receives. |
| **Voice Agent** (`msme-payment-reminder`) | A Hindi voice agent answers calls to a Kipps number. It calls the same `whatsapp_action` backend function, so promises made by phone appear on the dashboard. |
| **Voice notes support** | The agent's model transcribes customer voice notes, and the transcript goes through the same function. |
| **Contacts (CMS)** | Every customer added in DueDesk is synced to Kipps Contacts through the Kipps API with an `Api-Key` header. |
| **Inbox** | Shows each conversation and every function call so a human can step in. |
| **API functions** | Connect the agent to the FastAPI logic through a secured webhook. |

---

## 🔌 API Endpoints

| Endpoint | Purpose |
|---|---|
| `POST /invoices` | Add an invoice and customer, sync the contact to Kipps |
| `POST /webhook/whatsapp-action` | Called by the Kipps WhatsApp agent for each customer reply |
| `POST /tick` | Daily check: broken promises, score changes, reminders |
| `POST /payment/{number}` | Record a payment and send a receipt |
| `POST /pause/{phone}`, `POST /pause-shop` | Pause one customer or the whole shop |
| `GET /status`, `GET /events` | Data for the dashboard |
| `GET /dashboard` | The owner dashboard |

All data endpoints require the `x-app-secret` header.

---

## ⚠️ Known Limitations

- **Live WhatsApp delivery is blocked by Meta.** The agent receives each message (text or voice note), calls the backend and writes the correct reply, as the Kipps Inbox shows. Delivery to the customer's phone fails with error 131037, because the display name for the Kipps-provided WhatsApp number is still waiting for Meta's approval. The dashboard's Reply tester and Conversations page show the same flow end to end.
- Images sent by customers are only acknowledged by the agent. They are not read, and the owner is not alerted.
- Reply understanding is rule-based and tuned for Hindi and Hinglish phrasing. Unusual phrasing falls back to "unclear, owner to check".
- The tunnel link changes every time cloudflared restarts, so the Kipps function URL must be updated.

## 🔒 Security

- Every data endpoint requires a shared secret in the `x-app-secret` header.
- Secrets live only in `.env`, which is excluded from the repository.
- The dashboard asks for the secret in the browser and keeps it only for the session.

---

## 📖 Resources & References

- [Kipps.AI API documentation](https://backend.kipps.ai/api/docs/): contacts API and authentication
- [WhatsApp Business Platform documentation](https://developers.facebook.com/docs/whatsapp/): messaging rules, templates and error codes
- [FastAPI documentation](https://fastapi.tiangolo.com/): the web framework used for the backend
- [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-apps): exposing the local server to Kipps

---

Made for the Kipps.AI Developer Hackathon, Season 2.
