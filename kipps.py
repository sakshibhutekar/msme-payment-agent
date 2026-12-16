import os
import requests

URL = "https://backend.kipps.ai/api/v1/contacts/contacts/"

def sync_contact(name, phone):
    if os.getenv("KIPPS_SYNC", "false").lower() != "true":
        return "skipped"
    headers = {"Authorization": f"Api-Key {os.environ['KIPPS_API_KEY']}"}
    try:
        found = requests.get(URL, headers=headers, params={"search": phone}, timeout=15)
        found.raise_for_status()
        data = found.json()
        rows = data.get("results", []) if isinstance(data, dict) else data
        if any(r.get("phone_number") == phone for r in rows):
            return "exists"
        r = requests.post(URL, headers=headers, timeout=15,
                          json={"first_name": name, "last_name": "-", "phone_number": phone})
        return "created" if r.status_code == 201 else f"error {r.status_code}"
    except requests.RequestException as e:
        return f"error {type(e).__name__}"

def send_whatsapp(phone, message):
    # SIMULATED. Replace once the WhatsApp endpoint's request fields are confirmed.
    print(f"[SIMULATED WhatsApp] {phone}: {message}")
