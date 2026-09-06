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
2. Set `baseUrl`. For private platforms **either** set `bearerToken` manually **or** fill OIDC vars: `oidcClientId` (+ `oidcClientSecret` if confidential), and for `password` grant also `oidcUsername`/`oidcPassword`; pick `oidcGrantType` (`client_credentials` default). Leave `oidcTokenUrl` empty to auto-derive from WebID's `hasIdentityService`. Leave `seedOrgId` empty to auto-discover; set it to a known org index (e.g. `https://.../api/dfc/Enterprises/10000`) to force a single-org walk.
3. Run the collection (Runner respects folder order 0→4: context → WebID → 0.3 OIDC → discovery → bulk → walk → shape).

## Quick start (local CLI — newman, JUnit for cross-platform aggregation)

```bash
# from repo root — no AGENTS.md change required; this is the local CI (Option A) you chose
./postman/run.sh --env v2.0.0 --baseUrl https://staging.openfoodnetwork.org.uk
# with manual bearer (as before)
./postman/run.sh --env v2.0.0 --baseUrl https://staging.openfoodnetwork.org.uk --bearer "$DFC_BEARER"
# with OIDC auto-fetch (recommended) — token endpoint derived from WebID's hasIdentityService
#   e.g. Keycloak at https://login.lescommuns.org/auth/realms/data-food-consortium
./postman/run.sh --env v2.0.0 --baseUrl https://staging.openfoodnetwork.org.uk \
  --oidcClientId dfc-client --oidcClientSecret "$SECRET" \
  --oidcGrantType client_credentials
# or password grant
./postman/run.sh --env v2.0.0 --baseUrl https://staging.openfoodnetwork.org.uk \
  --oidcClientId dfc-client --oidcUsername "test@example.org" --oidcPassword "$PASS" \
  --oidcGrantType password --oidcScope openid
# env vars also work: OIDC_CLIENT_ID / OIDC_CLIENT_SECRET / OIDC_USERNAME / OIDC_PASSWORD / OIDC_GRANT_TYPE / OIDC_TOKEN_URL
# override context / sample size
./postman/run.sh --env v1.16.0 --baseUrl https://demo.fooddatacollaboration.org.uk/api/dfc --sample 3
# then aggregate alongside offline suites
python scripts/validate_results.py  # reads results/postman/results.xml
```

Results land at `results/postman/results.xml` (JUnit, `classname` = Postman test name). `scripts/validate_results.py --results-dir ./results` includes it automatically.

### OIDC auto-fetch details

- `0.2 WebID` exposes `dfc-t:hasIdentityService` (e.g. `https://login.lescommuns.org/auth/realms/data-food-consortium`). `0.3` derives `oidcTokenUrl` as `{hasIdentityService}/protocol/openid-connect/token` unless you override `oidcTokenUrl`.
- `0.3` picks `grant_type` from `oidcGrantType` (`client_credentials` default), but **auto-switches to `refresh_token`** when a `refreshToken` is present and `bearerToken` is expired/missing (expiry tracked via `tokenExpiresAt` from `expires_in`, refresh 30s early).
- All failures name the exact missing field: `field 'oidcClientId'`, `field 'access_token'`, `field 'refresh_token'`, plus provider `error` / `error_description` (e.g. `invalid_grant` → check `oidcUsername/Password`, `invalid_client` → check `oidcClientId/Secret`).
- If `oidcClientId` is empty **and** `bearerToken` is already set, `0.3` is `SKIP` (manual bearer mode). If both empty, `0.3` is `SKIP` and private endpoints will 401 with guidance to set either.
- In Postman app: fill the `oidc*` variables in the environment (they are now part of `postman/environments/*.json`), run the collection — `0.3` will log `grant_type=… body={…}` (password/secret redacted) and set `bearerToken` for all subsequent requests.

## Environments

| File | contextUrl | expected org type | namespace |
|------|------------|-------------------|-----------|
| `environments/v2.0.0.postman_environment.json` | `.../context_2.0.0.json` | `dfc-b:Organization` | `w3id.org/dfc/ontology/v2.0.0/...` |
| `environments/v1.16.0.postman_environment.json` | `.../context_1.16.0.json` | `dfc-b:Enterprise` | `static.datafoodconsortium.org/...` |

Both default to `baseUrl=https://staging.openfoodnetwork.org.uk`, empty `bearerToken` / `seedOrgId`, `sampleSize=10`, `oidcGrantType=client_credentials`. OIDC fields (`oidcClientId/Secret`, `oidcUsername/Password`, `oidcScope`, `oidcTokenUrl`, `refreshToken`, `tokenExpiresAt`) are empty/auto-filled. Override via CLI flags or run-time variables.

## Reading the (now verbose) output

Every test name is `… — field 'X' — expected …, got …` so you don't have to open the body:

```
[FAIL] 1.2 Seed org — node https://…/Enterprises/1 — field 'dfc-b:name' — MISSING — expected string "Fred's Farm" — node keys seen: @id, @type
[FAIL] 3.1 Shape — URL https://…/SuppliedProducts/2 — node https://…/SuppliedProducts/2 [dfc-b:SuppliedProduct] — field 'dfc-b:hasType' — MISSING (required for @type dfc-b:SuppliedProduct)
[FAIL] 3.1 Walk — GET URL https://…/supplied-products/99 (referenced from https://…/Enterprises/1 via field 'dfc-b:supplies') — HTTP 404 — expected 200 with LD+JSON — field 'dfc-b:supplies' on parent … points to unretrievable URI
[WARN] 3.1 Shape — URL https://… — node … — field 'ofn:spree-product-id' — non-standard extension (value: "42") — expected term from https://w3id.org/dfc/ontology/context/context_2.0.0.json (184 terms)
```

- **FAIL** = hard failure (JUnit `<failure>`). Always includes **URL + node @id/@type + field + expected vs got** + HTTP code + body preview (truncated).
- **WARN** = skipped test (JUnit `<skipped>`) for allowed extensions (`ofn:*`) or bare SKOS strings (`dfc-pt:`/`dfc-m:` without IRI). Not a failure.
- **PASS/INFO** = informational (queue size, allowlist sample, predicates present).

`./postman/run.sh` prints a **Field-level failure summary** after newman: each failed testcase with its message snippet, plus counts. Full details remain in `results/postman/results.xml` and `newman` CLI output.

## Troubleshooting

- **No orgs discovered (1.1 shows 0)** — platform may not expose a public bulk listing. Look for message `field 'ldp:contains' / '@type'` showing what was checked; set `seedOrgId` to a known org index you know exists (find via staging UI or via standalone `GET {{baseUrl}}/api/dfc/webid` then inspect org container `ldp:contains`).
- **401/403 on org index** — message now reads `field 'Authorization' — expected bearerToken … got 401`. Platform requires `bearerToken` (OIDC). Provide it; `0.2 WebID` will still run unauthenticated as it is public.
- **Extension warns** (`ofn:*`) — expected for OFN; they surface as skipped tests in newman/JUnit, not failures. Message shows `field 'ofn:…' — non-standard extension (value: …) — expected term from {{contextUrl}}`.
- **Deprecated fail** (`static.datafoodconsortium.org`) — real failure; message shows exact field (`field 'dfc-b:Enterprise'` or snippet) + `expected w3id.org/dfc/ontology/v2.0.0` + `contextUrl`.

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
