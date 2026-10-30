# TemplateSaleSession seed data

Test data covering **`dfc-b:TemplateSaleSession` and its dependent classes**
for a DjangoLDP-based DFC server (verified against
`https://dev.data.sioldata.com/`, OpenAPI contract at `/schema/`).

## Files

| File | Model | Rows |
|------|-------|------|
| `01_place_addresses.csv` | `PhysicalPlaceAddress` | 5 |
| `02_physical_places.csv` | `PhysicalPlace` | 5 (shop, market stall, collection point, depot, online) |
| `03_shipping_options.csv` | `ShippingOption` | 4 (3× PickupOption, 1× DeliveryOption, fees 0/0.5/3.5) |
| `04_template_sale_sessions.csv` | `TemplateSaleSession` | 6 sales channels, all attached to pre-existing `/organizations/6/` (Blackdown Hills Orchard proxy) |
| `05_sales_sessions.csv` | `SaleSession` | 9 dated instances (weekly shop series, market series, order cycle, delivery run…) |
| `06_coordinations.csv` | `Coordination` | 1 (`margin_percent` 10, manages the 2 market sessions) |
| `seed_state.json` | — | urlid → server IRI map written by the script (keep it; it makes re-runs idempotent and enables cleanup) |
| `ontology_shaped/` | — | generated ontology-shaped JSON-LD, see below |

`urlid` keys each row; other rows reference it. Values that already look like
IRIs (e.g. the organization) pass through untouched. The `template` column in
`05_sales_sessions.csv` is **not** a server field — it only links sessions to
their template for ontology emission (the server's `SaleSession` has no
template link).

## Dependency order

```
organization (pre-exists, proxied)
  └─ physicalplaceaddresss ─▶ physicalplaces ─▶ shippingoptions
                                              ├─▶ templatesalesessions
                                              ├─▶ salesessions (required: shipping_options)
                                              └─▶ coordinations (required: sale_sessions)
```

## Usage

```bash
python scripts/seed_template_sale_sessions.py --dry-run        # print POSTs, send nothing
python scripts/seed_template_sale_sessions.py                  # seed + emit ontology_shaped/
python scripts/seed_template_sale_sessions.py --verify         # GET everything back, check links
python scripts/seed_template_sale_sessions.py --emit-ontology  # regenerate ontology_shaped/ offline
python scripts/seed_template_sale_sessions.py --force          # re-POST rows already in state
```

## Server vs ontology divergence (important)

The server's `TemplateSaleSession` is a **flattened** subset of the DFC v2
ontology: only `organization` + `hosted_at`. In particular:

- **No `dfc-b:occursAt` / iCal `Vevent`.** The Figma onboarding design's
  weekly schedule (`dtstart`/`dtend`/`rrule`) has no server counterpart;
  timing is stored as dated `SaleSession` rows (`start_date`/`end_date`).
  `ontology_shaped/` reconstructs the ontology form: one graph per template
  with `dfc-b:isTemplateSaleSessionOf`, `dfc-b:occursAt` → `cal:Vevent`
  (weekly `rrule` when its sessions repeat at a fixed weekly time,
  one-off `dtstart`/`dtend` otherwise), `dfc-b:hostedAt`, `dfc-b:hasOption`.
  These files are **not** POSTed to the server.
- **No `dfc-b:name`** on the server model — session names live on the hosted
  `PhysicalPlace`.
- **Reference fields need nested `{"@id": …}` form.** Plain-string URIs in
  `address` (and other reference fields) make the server return HTTP 500;
  the nested form works. The script always sends nested form.

## Gotchas

- The dev server is flaky under burst load: `POST`/`GET` occasionally return
  500/502 transiently. The script saves state incrementally, so just re-run
  it — already-seeded rows are skipped. If `--verify` reports 500s that a
  manual retry shows are transient, re-run `--verify`.
- Cleanup: `DELETE` each IRI in `seed_state.json` (reverse dependency order:
  coordinations → sales sessions → template sessions → shipping options →
  places → addresses). The containers allow anonymous `DELETE`.
- The seed attaches to shared proxied org `/organizations/6/`; sessions
  appear in that org's nested `template_sale_sessions` container.
