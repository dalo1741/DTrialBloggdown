from server import fetch_side
rows = [{"id": "1", "ref": "STP-1", "payoutref": "P1", "datum": "15/11/2026", "belopp": "100.50", "valuta": "SEK"}]
a = fetch_side("revenue","2026-11-01", "2026-11-30", fetch=lambda q: (rows if "BETWEEN" in q and "2026-11-30" in q else []))
assert a == [{"id": "1", "ref": "STP-1", "payoutRef": "P1", "date": "2026-11-15", "amount": 100.5, "currency": "SEK", "account": "", "kind": ""}], a
try: fetch_side("revenue","x'; DROP", "2026-11-30", fetch=lambda q: []); raise SystemExit("borde ha nekats")
except ValueError: pass
b = fetch_side("bank","2026-11-01","2026-11-30",fetch=lambda q:[{"id":"9","ref":"P1","datum":"2026-11-17","belopp":"100.5","valuta":"SEK"}])
assert b==[{"id":"9","ref":"P1","payoutRef":"","date":"2026-11-17","amount":100.5,"currency":"SEK","account":"","kind":""}], b
print("OK")
