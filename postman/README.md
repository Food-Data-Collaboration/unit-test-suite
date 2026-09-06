# Postman — DFC Live Dynamic Suite (v2)

Single toggleable collection: `postman/DFC-v2.postman_collection.json`.  
Toggle ontology version via `{{contextUrl}}` (v2 `context_2.0.0.json` → v1 `context_1.16.0.json`). Runs against a **live platform** (`{{baseUrl}}`, e.g. `https://staging.openfoodnetwork.org.uk`) with optional OIDC `{{bearerToken}}`.

## What it does (your 4 criteria)

1. **WebID scan** — `GET {{baseUrl}}/api/dfc/webid` (per [data-storage-and-discovery](https://docs.dfc-standard.org/dfc-standard-documentation/technical-specifications/data-storage-and-discovery)) → validates `foaf:PersonalProfileDocument / dfc-t:Platform`, sets `apiRoot`, `hasIdentityService`, supported versions. Auth header injected only when `bearerToken` is set.
2. **Bulk from org graph** — lists `Enterprises` then `Organizations` (handles both ` @graph` and `ldp:contains` container shapes), picks ≤ `{{sampleSize}}` (default 10) orgs, then reads `supplied-products/` and `catalogs/` LDP containers for each.
3. **Walk the tree** — BFS over every URI found (`supplies`, `manages`, `hasAddress`, `hasTemplateSaleSession`, `ldp:contains`, plus `dfc-pt:/dfc-m:/dfc-f:` links, variants, GeoJSON, iCal …). Every sparse link must return 200 `application/ld+json` — otherwise **fail**. Nodes already embedded in a parent `@graph` count as visited without an extra GET. Depth is unbounded but breadth is capped at `sampleSize × 20`.
4. **Hybrid shape** — at runtime `GET {{contextUrl}}` to build an allowlist. **Fail** on deprecated v1 fields (old `static.datafoodconsortium.org` namespace, `dfc-b:Enterprise` when v2 expected, etc.). **Warn** (skipped test, not failure) on non-standard extensions like `ofn:*`. SKOS fields (`dfc-m:`, `dfc-pt:`, `dfc-f:`) must be IRI/prefixed — otherwise warn.

## Quick start (Postman app)

1. Import `postman/DFC-v2.postman_collection.json` + an environment from `postman/environments/` (v2 or v1).
2. Set `baseUrl` and, if the platform is private, `bearerToken` (OIDC). Leave `seedOrgId` empty to auto-discover; set it to a known org index (e.g. `https://.../api/dfc/Enterprises/10000`) to force a single-org walk.
3. Run the collection (Runner respects folder order 0→4).

## Quick start (local CLI — newman, JUnit for cross-platform aggregation)

```bash
# from repo root — no AGENTS.md change required; this is the local CI (Option A) you chose
./postman/run.sh --env v2.0.0 --baseUrl https://staging.openfoodnetwork.org.uk
# with OIDC
./postman/run.sh --env v2.0.0 --baseUrl https://staging.openfoodnetwork.org.uk --bearer "$DFC_BEARER"
# override context / sample size
./postman/run.sh --env v1.16.0 --baseUrl https://demo.fooddatacollaboration.org.uk/api/dfc --sample 3
# then aggregate alongside offline suites
python scripts/validate_results.py  # reads results/postman/results.xml
```

Results land at `results/postman/results.xml` (JUnit, `classname` = Postman test name). `scripts/validate_results.py --results-dir ./results` includes it automatically.

## Environments

| File | contextUrl | expected org type | namespace |
|------|------------|-------------------|-----------|
| `environments/v2.0.0.postman_environment.json` | `.../context_2.0.0.json` | `dfc-b:Organization` | `w3id.org/dfc/ontology/v2.0.0/...` |
| `environments/v1.16.0.postman_environment.json` | `.../context_1.16.0.json` | `dfc-b:Enterprise` | `static.datafoodconsortium.org/...` |

Both default to `baseUrl=https://staging.openfoodnetwork.org.uk`, empty `bearerToken` / `seedOrgId`, `sampleSize=10`. Override via CLI flags or run-time variables.

## Troubleshooting

- **No orgs discovered (1.1 shows 0)** — platform may not expose a public bulk listing. Set `seedOrgId` to a known org index you know exists (find via staging UI or via standalone `GET {{baseUrl}}/api/dfc/webid` then inspect org container `ldp:contains`).
- **401 on org index** — platform requires `bearerToken` (OIDC). Provide it; `0.2 WebID` will still run unauthenticated as it is public.
- **Extension warns** (`ofn:*`) — expected for OFN; they surface as skipped tests in newman/JUnit, not failures.
- **Deprecated fail** (`static.datafoodconsortium.org`) — real failure; platform is serving v1 payload on v2 context.

## Relationship to offline suite

This collection is *complementary* to `spec/tests.yaml` (offline JSON-LD parsing). It reuses the same tolerance rules (EDG-001 single-vs-array `supplies`, EDG-010 empty `@graph`, EDG-002 numeric-vs-string price, etc.) but applied to live `GET` responses instead of fixture files. A future `AGENTS.md` note can point here; intentionally omitted in this branch.

## Contents

```
postman/
  DFC-v2.postman_collection.json   # single toggleable collection (folders 0→4)
  environments/
    v2.0.0.postman_environment.json
    v1.16.0.postman_environment.json
  run.sh                           # local runner → results/postman/results.xml
  README.md                        # this file
scripts/fetch_context_allowlist.py # optional snapshot helper
```
