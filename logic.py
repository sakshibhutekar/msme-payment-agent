"""Rule-based reply reading. Anything unsure goes to a human."""
import re
from datetime import date, timedelta

DISPUTE = {"wrong", "galat", "dispute", "damaged", "defective", "kharab", "nahi", "nahin",
           "not", "never", "cant", "cannot", "wont", "गलत", "नहीं"}
SENSITIVE = {"died", "death", "dead", "funeral", "hospital", "sick", "ill", "unwell", "illness",
             "accident", "bimar", "bimaar", "beemar", "nidhan", "mrityu", "guzar", "antim",
             "अस्पताल", "बीमार", "निधन"}
PAID = ("paid", "transferred", "kar diya", "bhej diya", "ho gaya", "कर दिया")
DAYS = [("monday", "somvar", "सोमवार"), ("tuesday", "mangalvar", "मंगलवार"),
        ("wednesday", "budhvar", "बुधवार"), ("thursday", "guruvar", "गुरुवार"),
        ("friday", "shukravar", "शुक्रवार"), ("saturday", "shanivar", "शनिवार"),
        ("sunday", "ravivar", "रविवार")]
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()

def tokens(text):
    return re.findall(r"[a-z0-9]+|[\u0900-\u097F]+", text.lower().replace("'", "").replace("’", ""))

def promise_date(words, today):
    text = " ".join(words)
    if m := re.search(r"\b(\d{1,2}) (?:days?|din)\b", text):
        return today + timedelta(days=int(m[1]))
    if m := re.search(r"\b(\d{1,2}) (%s)[a-z]*" % "|".join(MONTHS), text):
        try:
            d = date(today.year, MONTHS.index(m[2]) + 1, int(m[1]))
            return d if d >= today else d.replace(year=today.year + 1)
        except ValueError:
            return None
    for offset, names in ((0, {"today", "aaj", "आज"}), (1, {"tomorrow", "kal", "कल"}),
                          (2, {"parso", "parson", "परसों"})):
        if names & set(words):
            return today + timedelta(days=offset)
    for i, names in enumerate(DAYS):
        if set(names) & set(words):
            return today + timedelta(days=(i - today.weekday()) % 7 or 7)
    return None

def read_reply(text, today):
    words = tokens(text)
    joined = f" {' '.join(words)} "
    if SENSITIVE & set(words) or " passed away " in joined:
        return "sensitive", None
    if DISPUTE & set(words):
        return "disputed", None
    if any(f" {p} " in joined for p in PAID):
        return "claims_paid", None
    d = promise_date(words, today)
    return ("promised", d) if d else ("escalated", None)
