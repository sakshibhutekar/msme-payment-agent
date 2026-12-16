from datetime import date
from logic import read_reply

today = date(2026, 12, 14)  # Monday
assert read_reply("Friday tak kar dunga", today) == ("promised", date(2026, 12, 18))
assert read_reply("kal bhej dunga", today) == ("promised", date(2026, 12, 15))
assert read_reply("amount galat hai", today)[0] == "disputed"
assert read_reply("payment kar diya", today)[0] == "claims_paid"
assert read_reply("ok", today)[0] == "escalated"
print("All tests passed")
