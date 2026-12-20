"""
run_suiteql_query.py

Generellt skript for att kora VILKEN SuiteQL-fraga som helst mot
NetSuite och exportera resultatet till CSV eller JSON.

Tva hamtningsvagar (backends):
    restlet (standard) - egen RESTlet "SuiteQL Bulk Extract" (script 6810,
                         deploy 1). Hamtar upp till ~25 000 rader per anrop
                         och fortsatter med en resume-markor (nextPage).
    rest               - REST-endpointen /services/rest/query/v1/suiteql
                         (1 000 rader per anrop, max 100 000 rader totalt).

Om RESTlet-anropet misslyckas av tekniska skal (inloggning/behorighet,
HTTP 5xx, natverksfel) byter skriptet automatiskt till REST. Ett fel i
sjalva SuiteQL-fragan (t.ex. stavfel) visas direkt - ingen fallback.

Exportformatet ar detsamma oavsett backend (semikolon, UTF-8 med BOM,
kolumner i bokstavsordning, NULL-kolumner utelamnade som i REST).

Anvander samma autentisering (.env-filen) som ovriga skript i mappen.

Kor:
    # Fraga fran en .sql-fil (rekommenderas)
    python run_suiteql_query.py --query-file vendor_bills_settlements.sql --export-format csv

    # Fraga direkt pa kommandoraden (kort fraga)
    python run_suiteql_query.py --query "SELECT id, tranid FROM transaction WHERE type='Journal' ORDER BY id"

    # Begransa antal rader (annars hamtas allt)
    python run_suiteql_query.py --query-file min_fraga.sql --limit 5000 --export-format json

    # Tvinga gamla REST-vagen
    python run_suiteql_query.py --query-file min_fraga.sql --backend rest

Valfria miljovariabler (.env):
    NETSUITE_RESTLET_SCRIPT   RESTlet script-id   (standard 6810)
    NETSUITE_RESTLET_DEPLOY   RESTlet deploy-id   (standard 1)
    (NS_RESTLET_SCRIPT / NS_RESTLET_DEPLOY accepteras ocksa)
"""

import os
import re
import csv
import sys
import json
import time
import argparse
import requests
from requests_oauthlib import OAuth1
from dotenv import load_dotenv

load_dotenv()

ACCOUNT_ID = os.getenv("NETSUITE_ACCOUNT_ID")
CONSUMER_KEY = os.getenv("NETSUITE_CONSUMER_KEY")
CONSUMER_SECRET = os.getenv("NETSUITE_CONSUMER_SECRET")
TOKEN_ID = os.getenv("NETSUITE_TOKEN_ID")
TOKEN_SECRET = os.getenv("NETSUITE_TOKEN_SECRET")
REALM = os.getenv("NETSUITE_REALM", ACCOUNT_ID.upper() if ACCOUNT_ID else None)

QUERY_URL = f"https://{ACCOUNT_ID}.suitetalk.api.netsuite.com/services/rest/query/v1/suiteql"

# RESTlet: host uses lowercase + dash (6096494-sb1), realm uppercase + underscore.
RESTLET_HOST = (ACCOUNT_ID or "").lower().replace("_", "-")
RESTLET_URL = f"https://{RESTLET_HOST}.restlets.api.netsuite.com/app/site/hosting/restlet.nl"
RESTLET_SCRIPT = os.getenv("NETSUITE_RESTLET_SCRIPT") or os.getenv("NS_RESTLET_SCRIPT") or "6810"
RESTLET_DEPLOY = os.getenv("NETSUITE_RESTLET_DEPLOY") or os.getenv("NS_RESTLET_DEPLOY") or "1"
RESTLET_PAGE_SIZE = 1000
RESTLET_MAX_ROWS_PER_CALL = 25000
RESTLET_TIMEOUT = 330          # RESTlet runs max ~5 min server-side
RESTLET_MAX_RETRIES = 4
RESTLET_RETRY_STATUS = (429, 502, 503, 504)   # concurrency/gateway - never 500


class SuiteQLQueryError(RuntimeError):
    """The SuiteQL query itself is wrong (returned by the RESTlet). No fallback."""


class RestletUnavailable(RuntimeError):
    """Technical RESTlet failure (auth, HTTP 5xx, network). Fallback to REST is OK."""


def get_auth():
    if not all([ACCOUNT_ID, CONSUMER_KEY, CONSUMER_SECRET, TOKEN_ID, TOKEN_SECRET]):
        raise RuntimeError("En eller flera NETSUITE_-miljovariabler saknas i .env")
    return OAuth1(
        client_key=CONSUMER_KEY,
        client_secret=CONSUMER_SECRET,
        resource_owner_key=TOKEN_ID,
        resource_owner_secret=TOKEN_SECRET,
        signature_method="HMAC-SHA256",
        realm=REALM,
    )


# --------------------------------------------------------------------------
# Backend: REST SuiteQL endpoint (unchanged)
# --------------------------------------------------------------------------
def run_suiteql(auth, query, offset=0, page_size=1000):
    headers = {"Content-Type": "application/json", "Prefer": "transient"}
    url = f"{QUERY_URL}?limit={page_size}&offset={offset}"
    response = requests.post(url, auth=auth, headers=headers, json={"q": query})
    if response.status_code != 200:
        print(f"SuiteQL-fel ({response.status_code}):")
        try:
            print(json.dumps(response.json(), indent=2, ensure_ascii=False))
        except ValueError:
            print(response.text)
        return None
    return response.json()


def run_suiteql_paginated(auth, query, max_rows=None, page_size=1000):
    all_items = []
    offset = 0
    while True:
        result = run_suiteql(auth, query, offset=offset, page_size=page_size)
        if result is None:
            break
        items = result.get("items", [])
        all_items.extend(items)
        print(f"  ... hamtade {len(all_items)} rader hittills")
        if not result.get("hasMore", False):
            break
        if max_rows is not None and len(all_items) >= max_rows:
            break
        offset += page_size
    if max_rows is not None:
        all_items = all_items[:max_rows]
    return all_items


# --------------------------------------------------------------------------
# Backend: RESTlet (SuiteQL Bulk Extract)
# --------------------------------------------------------------------------
def strip_leading_comments(sql):
    """Remove /* ... */ and -- comments before the first keyword.
    The RESTlet only accepts queries that start with SELECT/WITH.
    Comments inside the query are left alone (strings/URLs may contain --)."""
    sql = sql.strip()
    while True:
        if sql.startswith("/*"):
            end = sql.find("*/")
            if end == -1:
                return ""
            sql = sql[end + 2:].lstrip()
        elif sql.startswith("--"):
            nl = sql.find("\n")
            sql = "" if nl == -1 else sql[nl + 1:].lstrip()
        else:
            return sql


def _without_comments(sql):
    """Rough comment removal - only used for the warnings below, never sent."""
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    return re.sub(r"--[^\n]*", " ", sql)


def check_query_for_restlet(sql):
    """Warn (do not block) about things that make RESTlet paging unreliable."""
    body = _without_comments(sql)
    if not re.search(r"\border\s+by\b", body, re.I):
        print("  VARNING: fragan saknar ORDER BY. Sidindelningen mellan RESTlet-anrop")
        print("           kan da ge dubbletter eller tappade rader. Sortera pa unika")
        print("           nycklar (internal id) eller pa alla GROUP BY-kolumner.")
    if re.search(r"\bfetch\s+first\b|\brownum\b|\blimit\s+\d", body, re.I):
        print("  VARNING: fragan innehaller en radbegransning (FETCH FIRST/ROWNUM).")
        print("           RESTlet sidindelar sjalv - det kan misslyckas. Anvand")
        print("           --limit eller --backend rest om det blir fel.")


def call_restlet(auth, payload):
    """One RESTlet call. Returns the response dict.
    Raises SuiteQLQueryError for query errors, RestletUnavailable for technical errors."""
    # script/deploy via params= so they are part of the OAuth signature
    params = {"script": RESTLET_SCRIPT, "deploy": RESTLET_DEPLOY}
    headers = {"Content-Type": "application/json"}
    for attempt in range(1, RESTLET_MAX_RETRIES + 1):
        try:
            resp = requests.post(RESTLET_URL, params=params, auth=auth, headers=headers,
                                 json=payload, timeout=RESTLET_TIMEOUT)
        except requests.RequestException as exc:
            if attempt < RESTLET_MAX_RETRIES:
                wait = 2 ** attempt
                print(f"  Natverksfel mot RESTlet, nytt forsok {attempt} om {wait} s")
                time.sleep(wait)
                continue
            raise RestletUnavailable(f"natverksfel: {exc}") from exc

        if resp.status_code in RESTLET_RETRY_STATUS and attempt < RESTLET_MAX_RETRIES:
            wait = 2 ** attempt
            print(f"  HTTP {resp.status_code} fran RESTlet, nytt forsok {attempt} om {wait} s")
            time.sleep(wait)
            continue

        if resp.status_code != 200:
            # Deterministic (auth, permission, script load error, HTTP 500) - do not retry.
            raise RestletUnavailable(f"HTTP {resp.status_code}: {resp.text[:2000]}")

        try:
            # Numbers kept as text exactly as NetSuite sent them, like the REST endpoint.
            data = resp.json(parse_float=str, parse_int=str)
        except ValueError as exc:
            raise RestletUnavailable(f"ogiltigt svar (inte JSON): {resp.text[:500]}") from exc

        if isinstance(data, dict) and "error" in data:
            err = data["error"] or {}
            raise SuiteQLQueryError(f"{err.get('code', 'FEL')}: {err.get('message', err)}")
        if not isinstance(data, dict) or "rows" not in data:
            raise RestletUnavailable(f"ovantat svar: {str(data)[:500]}")
        return data
    raise RestletUnavailable("alla forsok forbrukade")


def _as_int(value):
    return None if value is None else int(value)


def _rest_style_row(row):
    """Make a RESTlet row look like a REST SuiteQL item:
    NULL values omitted and an empty 'links' list (keeps CSV/JSON identical)."""
    item = {"links": []}
    for key, value in row.items():
        if value is None:
            continue
        if isinstance(value, bool):
            value = "T" if value else "F"
        item[key] = value
    return item


def run_suiteql_restlet(auth, query, max_rows=None):
    """Fetch all rows via the RESTlet, following nextPage until done."""
    sql = strip_leading_comments(query).rstrip().rstrip(";").rstrip()
    check_query_for_restlet(sql)

    all_items = []
    next_page = 0
    first_total = None
    while next_page is not None:
        per_call = RESTLET_MAX_ROWS_PER_CALL
        if max_rows is not None:
            per_call = max(min(per_call, max_rows - len(all_items)), RESTLET_PAGE_SIZE)
        data = call_restlet(auth, {
            "query": sql,
            "params": [],
            "pageSize": RESTLET_PAGE_SIZE,
            "startPage": next_page,
            "maxRows": per_call,
        })
        total = _as_int(data.get("totalRows"))
        if first_total is None:
            first_total = total
        elif total != first_total:
            print(f"  VARNING: antal rader i NetSuite andrades under hamtningen "
                  f"({first_total} -> {total}). Kontrollera dubbletter/tappade rader.")

        all_items.extend(_rest_style_row(r) for r in data["rows"])
        print(f"  ... hamtade {len(all_items)} rader hittills")

        next_page = _as_int(data.get("nextPage"))
        if max_rows is not None and len(all_items) >= max_rows:
            break

    if max_rows is not None:
        all_items = all_items[:max_rows]
    elif first_total is not None and len(all_items) != first_total:
        print(f"  VARNING: hamtade {len(all_items)} rader men NetSuite rapporterade {first_total}.")
    return all_items


# --------------------------------------------------------------------------
# Export (unchanged format)
# --------------------------------------------------------------------------
def write_export(rows, export_format, export_path):
    if not rows:
        print("Inget att exportera (tom resultatlista).")
        return

    if export_format == "json":
        with open(export_path, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=2, ensure_ascii=False)
    elif export_format == "csv":
        fieldnames = sorted({key for row in rows for key in row.keys()})
        with open(export_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";")
            writer.writeheader()
            writer.writerows(rows)
    else:
        raise ValueError(f"Okant exportformat: {export_format}")

    print(f"Export skriven till: {export_path}")


def format_seconds(seconds):
    """9.24 -> '9,2 s' (decimal comma)."""
    return f"{seconds:.1f}".replace(".", ",") + " s"


def fetch_rows(auth, query, backend="restlet", max_rows=None, fallback=True):
    """Fetch rows with the chosen backend. RESTlet falls back to REST on technical errors."""
    if backend == "rest":
        return run_suiteql_paginated(auth, query, max_rows=max_rows)
    try:
        return run_suiteql_restlet(auth, query, max_rows=max_rows)
    except RestletUnavailable as exc:
        print(f"\nRESTlet-anropet misslyckades: {exc}")
        if not fallback:
            raise
        print("Byter till REST SuiteQL (1 000 rader per anrop)...\n")
        return run_suiteql_paginated(auth, query, max_rows=max_rows)


def main():
    parser = argparse.ArgumentParser(description="Kor en SuiteQL-fraga mot NetSuite")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--query", type=str, help="SuiteQL-fraga direkt som text")
    group.add_argument("--query-file", type=str, help="Sokvag till en .sql-fil med fragan")
    parser.add_argument("--limit", type=int, default=None, help="Max antal rader (standard: allt)")
    parser.add_argument(
        "--export-format", choices=["csv", "json"], default="csv", help="Exportformat (standard csv)"
    )
    parser.add_argument("--export-path", type=str, default=None, help="Sokvag for exportfilen")
    parser.add_argument(
        "--backend", choices=["restlet", "rest"], default="restlet",
        help="Hamtningsvag: restlet (standard, snabb) eller rest (gamla REST SuiteQL)",
    )
    parser.add_argument(
        "--no-fallback", action="store_true",
        help="Byt inte till REST om RESTlet-anropet misslyckas tekniskt",
    )
    args = parser.parse_args()

    if args.query_file:
        # utf-8-sig: Windows editors often add a BOM
        with open(args.query_file, "r", encoding="utf-8-sig") as f:
            query = f.read()
    else:
        query = args.query

    print("Kor fraga...")
    auth = get_auth()
    started = time.perf_counter()
    try:
        rows = fetch_rows(auth, query, backend=args.backend, max_rows=args.limit,
                          fallback=not args.no_fallback)
    except SuiteQLQueryError as exc:
        print(f"\nSuiteQL-fel: {exc}")
        print("Fragan kordes inte klart - ingen fil skrevs.")
        sys.exit(1)
    except RestletUnavailable:
        print("Ingen fil skrevs.")
        sys.exit(1)
    elapsed = time.perf_counter() - started

    print(f"\nKlart: {len(rows)} rader hamtade pa {format_seconds(elapsed)}.")

    export_path = args.export_path or f"suiteql_result.{args.export_format}"
    write_export(rows, args.export_format, export_path)


if __name__ == "__main__":
    main()
