#!/usr/bin/env python3
"""Seed TemplateSaleSession test data (and dependent classes) into a DjangoLDP server.

Targets the LDP containers exposed by a DjangoLDP/StartinBlox instance, e.g.
https://dev.data.sioldata.com/ (OpenAPI contract at /schema/). The server's
model is a flattened snake_case subset of the DFC ontology:

  PhysicalPlaceAddress -> PhysicalPlace -> ShippingOption
                                           TemplateSaleSession -> (organization)
  SaleSession (start_date/end_date carry the schedule the server's
               TemplateSaleSession cannot express; no iCal Vevent)
  Coordination (manages SaleSessions)

CSV files in fixtures/sale-session-seed/ are the source of truth; a `urlid`
column keys each row and other rows reference it. References that already
look like IRIs (http...) pass through untouched, so the pre-existing
proxied organization (e.g. /organizations/6/) can be referenced directly.

Also emits ontology-shaped JSON-LD graphs (dfc-b:isTemplateSaleSessionOf,
dfc-b:occursAt -> cal:Vevent with rrule, dfc-b:hostedAt, dfc-b:hasOption)
into ontology_shaped/ for comparison against spec fixtures; these are NOT
posted to the server.

Usage:
  python scripts/seed_template_sale_sessions.py --dry-run
  python scripts/seed_template_sale_sessions.py --target https://dev.data.sioldata.com
  python scripts/seed_template_sale_sessions.py --verify
  python scripts/seed_template_sale_sessions.py --emit-ontology   # offline, no POSTs
"""

from __future__ import annotations

import argparse
import csv
import datetime as _dt
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CSV_DIR = REPO_ROOT / "fixtures" / "sale-session-seed"
ONTOLOGY_OUT = CSV_DIR / "ontology_shaped"
STATE_FILE = CSV_DIR / "seed_state.json"

JSONLD_CT = "application/ld+json"
SIOBLX_CONTEXT = "https://cdn.startinblox.com/owl/context.jsonld"
DFC_CONTEXT = "https://w3id.org/dfc/ontology/context/context_2.0.0.json"

# POST order = dependency order. value: (csv file, container path, field map)
# field map: csv column -> server field (None = skip / handled specially)
STEPS = [
    ("addresses", "01_place_addresses.csv", "physicalplaceaddresss/", {
        "city": "city", "country": "country", "latitude": "latitude", "longitude": "longitude",
        "postcode": "postcode", "region": "region", "street": "street",
    }),
    ("places", "02_physical_places.csv", "physicalplaces/", {"name": "name", "address": "address", "URL": "URL"}),
    ("shipping_options", "03_shipping_options.csv", "shippingoptions/", {
        "has_type": "has_type", "fee": "fee", "quantity": "quantity",
        "start_date": "start_date", "end_date": "end_date",
        "delivers_at": "delivers_at", "picked_up_at": "picked_up_at",
    }),
    ("template_sale_sessions", "04_template_sale_sessions.csv", "templatesalesessions/", {
        "organization": "organization", "hosted_at": "hosted_at",
    }),
    ("sales_sessions", "05_sales_sessions.csv", "salesessions/", {
        "start_date": "start_date", "end_date": "end_date", "quantity": "quantity",
        "hosted_at": "hosted_at", "shipping_options": "shipping_options",  # list
    }),
    ("coordinations", "06_coordinations.csv", "coordinations/", {
        "name": "name", "margin_percent": "margin_percent", "sale_sessions": "sale_sessions",  # list
    }),
]

LIST_FIELDS = {"shipping_options", "sale_sessions"}
REF_FIELDS = {"address", "delivers_at", "picked_up_at", "organization", "hosted_at"}


def http(method: str, url: str, body: dict | None = None, timeout: int = 30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data:
        req.add_header("Content-Type", JSONLD_CT)
    req.add_header("Accept", JSONLD_CT)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        return r.status, r.headers, (json.loads(raw) if raw else None)


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def resolve(value: str, state: dict) -> str:
    """Map a urlid reference to its IRI; pass through anything http(s)."""
    if not value:
        return value
    if value.startswith("http"):
        return value
    if value not in state:
        raise KeyError(f"unresolved urlid reference: {value!r} (post earlier steps first)")
    return state[value]


def coerce(col: str, val: str, state: dict):
    if val == "" or val is None:
        return None
    if col in LIST_FIELDS:
        return [{"@id": resolve(v.strip(), state)} for v in val.split(";") if v.strip()]
    if col in ("fee", "quantity", "margin_percent"):
        return float(val)
    if col in REF_FIELDS:
        # NOTE: this server 500s on plain-string URI references; nested @id form
        # is required (verified empirically against dev.data.sioldata.com).
        return {"@id": resolve(val, state)}
    return val


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def seed(args, state: dict) -> int:
    posted = 0
    for key, fname, container, fieldmap in STEPS:
        rows = read_csv(CSV_DIR / fname)
        for row in rows:
            urlid = row["urlid"]
            if urlid in state and not args.force:
                print(f"  = {urlid} already seeded ({state[urlid]})")
                continue
            body: dict = {"@context": SIOBLX_CONTEXT}
            for col, srv in fieldmap.items():
                v = coerce(col, row.get(col, ""), state)
                if v is not None:
                    body[srv] = v
            if args.dry_run:
                print(f"  ~ POST {container} {urlid}: {json.dumps(body)}")
                state[urlid] = f"http://dry-run.local/{container}{urlid}"  # local only, not saved
                continue
            status, headers, resp = http("POST", args.target.rstrip("/") + "/" + container, body)
            iri = (resp or {}).get("@id") or headers.get("Location")
            if status not in (200, 201) or not iri:
                print(f"  ! {urlid}: HTTP {status} {resp}", file=sys.stderr)
                return 1
            state[urlid] = iri
            save_state(state)  # incremental: safe to re-run after a failure
            posted += 1
            print(f"  + {urlid} -> {iri}")
    if not args.dry_run:
        print(f"seeded {posted} new resource(s); state in {STATE_FILE.relative_to(REPO_ROOT)}")
    return 0


def verify(args, state: dict) -> int:
    """GET every seeded IRI; check links resolve and required fields survive."""
    if not state:
        print("no state file — run a seed first", file=sys.stderr)
        return 1
    failures = 0
    reps: dict[str, dict] = {}
    for urlid, iri in sorted(state.items()):
        try:
            status, _, rep = http("GET", iri)
        except urllib.error.HTTPError as e:
            print(f"  ! {urlid}: GET {iri} -> HTTP {e.code}")
            failures += 1
            continue
        reps[urlid] = rep or {}
        print(f"  = {urlid}: HTTP {status}")
    # link checks
    def check(from_id: str, field: str, expect_kind: str | None = None):
        nonlocal failures
        rep = reps.get(from_id)
        if rep is None:
            return
        val = rep.get(field)
        targets = val if isinstance(val, list) else [val]
        for t in (x.get("@id") if isinstance(x, dict) else x for x in targets if x):
            try:
                st, _, tgt = http("GET", t)
                if expect_kind and expect_kind not in json.dumps(tgt.get("@type", "")):
                    print(f"  ! {from_id}.{field} -> {t}: unexpected type {tgt.get('@type')}")
                    failures += 1
            except Exception as e:  # noqa: BLE001
                print(f"  ! {from_id}.{field} -> {t}: {e}")
                failures += 1
    for urlid in state:
        if urlid.startswith("tss-"):
            check(urlid, "organization", "Organization")
            check(urlid, "hosted_at", "PhysicalPlace")
        elif urlid.startswith("ss-"):
            check(urlid, "hosted_at", "PhysicalPlace")
            check(urlid, "shipping_options", "ShippingOption")
        elif urlid.startswith("coord-"):
            check(urlid, "sale_sessions", "SaleSession")
        elif urlid.startswith("place-"):
            check(urlid, "address", "Address")
    print("verify:", "FAIL" if failures else "OK", f"({failures} problem(s))")
    return 1 if failures else 0


# ---------------------------------------------------------------------------
# Ontology-shaped output (not posted): full DFC v2 graph incl. cal:Vevent
# ---------------------------------------------------------------------------

ICAL = "http://www.w3.org/2002/12/cal/icaltz#"
WD = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def _vevent(session_rows: list[dict], tss_urlid: str) -> dict:
    """Build a cal:Vevent from the dated SaleSessions of one template.

    Sessions are matched via their `template` csv column (hosted_at is not
    unique per template). If the sessions are weekly repetitions (same
    time-of-day, 7-day steps), emit an rrule; otherwise a one-off dtstart/dtend.
    """
    rows = [r for r in session_rows if r.get("template") == tss_urlid]
    rows.sort(key=lambda r: r["start_date"])
    v: dict = {
        "@id": f"#vevent-{tss_urlid}",
        "@type": f"{ICAL}Vevent",
    }
    if not rows:  # template with no dated instances yet
        return v
    first = rows[0]
    weekly = False
    if len(rows) > 1:
        starts = [_dt.datetime.fromisoformat(r["start_date"]) for r in rows]
        weekly = all((b - a).days == 7 and (b.hour, b.minute) == (a.hour, a.minute)
                     for a, b in zip(starts, starts[1:]))
    v[f"{ICAL}dtstart"] = {"@type": "xsd:dateTime", "@value": first["start_date"]}
    v[f"{ICAL}dtend"] = {"@type": "xsd:dateTime", "@value": first["end_date"]}
    if weekly:
        v[f"{ICAL}rrule"] = {
            "@type": f"{ICAL}Value_RECUR",
            f"{ICAL}freq": "WEEKLY",
            f"{ICAL}byday": WD[_dt.datetime.fromisoformat(first["start_date"]).weekday()],
        }
    return v


def emit_ontology(state: dict) -> int:
    """Write one ontology-shaped JSON-LD graph per TemplateSaleSession."""
    tss_rows = read_csv(CSV_DIR / "04_template_sale_sessions.csv")
    ss_rows = read_csv(CSV_DIR / "05_sales_sessions.csv")
    so_rows = read_csv(CSV_DIR / "03_shipping_options.csv")
    pl_rows = read_csv(CSV_DIR / "02_physical_places.csv")

    def iri(urlid: str) -> str:
        return state.get(urlid, f"http://example.org/{urlid}")

    ONTOLOGY_OUT.mkdir(exist_ok=True)
    written = 0
    for t in tss_rows:
        org = t["organization"]
        place = iri(t["hosted_at"])
        # shipping options used by this template's sale sessions (the design's
        # hasOption is per-session-channel, not per-place)
        opts = sorted({u.strip() for ss in ss_rows if ss.get("template") == t["urlid"]
                       for u in ss["shipping_options"].split(";") if u.strip()})
        graph = [
            {
                "@id": org,
                "@type": "dfc-b:Organization",
                "dfc-b:hasTemplateSaleSession": iri(t["urlid"]),
            },
            {
                "@id": iri(t["urlid"]),
                "@type": "dfc-b:TemplateSaleSession",
                "dfc-b:isTemplateSaleSessionOf": org,
                "dfc-b:occursAt": f"#vevent-{t['urlid']}",
                "dfc-b:hostedAt": {"@id": place},
            },
            _vevent(ss_rows, t["urlid"]),
            {"@id": place, "@type": "dfc-b:PhysicalPlace",
             "dfc-b:name": next(p["name"] for p in pl_rows if p["urlid"] == t["hosted_at"])},
        ]
        if opts:
            graph[1]["dfc-b:hasOption"] = [iri(o) for o in opts]
            for o in opts:
                row = next(s for s in so_rows if s["urlid"] == o)
                fee = float(row["fee"]) if row.get("fee") else None
                node = {"@id": iri(o), "@type": "dfc-b:ShippingOption"}
                if fee is not None:
                    node["dfc-b:hasFee"] = fee
                graph.append(node)
        doc = {"@context": DFC_CONTEXT, "@graph": graph}
        out = ONTOLOGY_OUT / f"{t['urlid']}.jsonld"
        out.write_text(json.dumps(doc, indent=2) + "\n")
        written += 1
        print(f"  ~ {out.relative_to(REPO_ROOT)}")
    print(f"emitted {written} ontology-shaped graph(s) to {ONTOLOGY_OUT.relative_to(REPO_ROOT)}/")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--target", default="https://dev.data.sioldata.com",
                    help="DjangoLDP base URL (default: %(default)s)")
    ap.add_argument("--dry-run", action="store_true", help="print POSTs, send nothing")
    ap.add_argument("--force", action="store_true", help="re-POST rows already in state")
    ap.add_argument("--verify", action="store_true", help="GET seeded resources back and check links")
    ap.add_argument("--emit-ontology", action="store_true",
                    help="only write ontology-shaped JSON-LD (offline)")
    args = ap.parse_args()

    if args.emit_ontology:
        return emit_ontology(load_state())
    state = load_state()
    if args.verify:
        return verify(args, state)
    rc = seed(args, state)
    if rc == 0 and not args.dry_run:
        emit_ontology(state)
    return rc


if __name__ == "__main__":
    sys.exit(main())
