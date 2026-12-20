"""Lokal server: serverar webbappen och hämtar intäkter (sida A) från NetSuite
via run_suiteql_query.py. Nycklar läses ur .env och lämnar aldrig datorn.

Kör:  python server.py   ->  http://127.0.0.1:8765
"""
import json, os, re, sys
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "netsuite"))
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def to_iso(v):
    """NetSuite-datum kan komma som D/M/YYYY, YYYY-MM-DD m.m. -> YYYY-MM-DD."""
    v = str(v)
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(v[:10], f).strftime("%Y-%m-%d")
        except ValueError:
            pass
    raise ValueError(f"okänt datumformat: {v}")


def map_rows(rows, mp):
    out = []
    for i, r in enumerate(rows):
        out.append({
            "id": str(r.get(mp["id"], f"A{i+1}")), "ref": str(r.get(mp["ref"], "")),
            "payoutRef": str(r.get(mp["payoutRef"], "") or "") if "payoutRef" in mp else "",
            "date": to_iso(r[mp["date"]]), "amount": float(r[mp["amount"]]),
            "currency": str(r.get(mp.get("currency", ""), "") or "SEK"),
            "account": str(r.get(mp.get("account", ""), "") or ""),
            "kind": str(r.get(mp.get("kind", ""), "") or ""),
        })
    return out


def fetch_side(side, d_from, d_to, fetch=None):
    """side: 'revenue' (A) eller 'bank' (B). Läser netsuite/stp_<side>.sql och mapping.json."""
    if side not in ("revenue", "bank"):
        raise ValueError("okänd sida")
    if not (DATE.match(d_from) and DATE.match(d_to)):
        raise ValueError("Datum måste vara YYYY-MM-DD")
    with open(os.path.join(HERE, "netsuite", f"stp_{side}.sql"), encoding="utf-8") as f:
        sql = f.read().replace("{from}", d_from).replace("{to}", d_to)
    with open(os.path.join(HERE, "netsuite", "mapping.json"), encoding="utf-8") as f:
        mp = json.load(f)[side]
    if fetch is None:
        import run_suiteql_query as ns
        fetch = lambda q: ns.fetch_rows(ns.get_auth(), q)
    return map_rows(fetch(sql), mp)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=HERE, **k)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path != "/api/netsuite/data":
            return super().do_GET()
        q = parse_qs(u.query)
        try:
            body, code = {side_key: fetch_side(side, q.get("from", [""])[0], q.get("to", [""])[0]) for side, side_key in (("revenue", "A"), ("bank", "B"))}, 200
        except Exception as e:  # visas i UI:t
            body, code = {"error": str(e)}, 500
        data = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)


if __name__ == "__main__":
    print("http://127.0.0.1:8765")
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
