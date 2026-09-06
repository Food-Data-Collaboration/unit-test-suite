# Plan: postman-v2-test-suite — Dynamic DFC Postman suite (branch `postman-v2-test-suite`)

## Goal
Add a single, version-toggleable Postman collection that exercises a **live DFC platform** the way the offline `spec/tests.yaml` exercises fixtures. Follows [Data storage and discovery](https://docs.dfc-standard.org/dfc-standard-documentation/technical-specifications/data-storage-and-discovery) and reuses the Hybrid strictness + deep-walk rules agreed in discussion.

**Branch:** `postman-v2-test-suite`  
**Local CI only (Option A)** — `newman` via `postman/run.sh` → `results/postman/results.xml` (JUnit). No GitHub Actions matrix in this feature. `AGENTS.md` is intentionally untouched; a follow-up can add a one-line pointer to `postman/README.md`.

## Context (why offline suite isn't enough)
- `spec/tests.yaml` (71 static tests) + fixture JSON-LD cover parsing/validation but never hit HTTP. Only `EDG-014` (`runtime_only: true`) mentions a live endpoint.
- Platforms expose `GET /api/dfc/webid` (platform WebID) as `foaf:PersonalProfileDocument / dfc-t:Platform` with `dfc-t:supportedProtocolVersion`, `dfc-t:supportedOntologyVersion`, `dfc-t:hasIdentityService` — verified live on `staging.openfoodnetwork.org.uk`. Organization discovery then goes via the org container / `ldp:contains` / `supplies` / `manages` graph, not a documented bulk index.

## Decisions locked
1. **WebID** = `GET {{baseUrl}}/api/dfc/webid` → parse and set `apiRoot`, `supportedProtocolVersion`, `supportedOntologyVersion`, `hasIdentityService`.
2. **Bulk via org graph** — `GET {{baseUrl}}/api/dfc/Enterprises` **or** `/Organizations` (try both; handle `@graph` vs `ldp:contains`), fall back to single `{{seedOrgId}}` if listing is empty/private. Derive SuppliedProducts / CatalogItems / Catalogs / SaleSessions from the org's `supplies`, `manages`, `hasTemplateSaleSession`, `ldp:contains`, etc.
3. **Deep walk** — BFS sample ≤ `{{sampleSize}}` (default 10), chase every URI found; embedded nodes in same `@graph` satisfy but are still shape-checked. Any sparse URI returning non-200 or non-JSON-LD **fails** the run.
4. **Hybrid shape** — `GET {{contextUrl}}` at runtime (default `https://w3id.org/dfc/ontology/context/context_2.0.0.json`, toggle to `context_1.16.0.json` for v1). **Fail** on deprecated v1 fields (old namespace `static.datafoodconsortium.org`, `@type: dfc-b:Enterprise` when `expectedOrgType=dfc-b:Organization`, removed predicates). **Warn** on non-standard extensions (`ofn:*`, unknown `*:*`) via `pm.test.skip` / console.warn so Newman shows warnings not failures.
5. **SKOS** — `dfc-m:` / `dfc-pt:` / `dfc-f:` values must be context-expandable IRIs or absolute IRIs; bare strings outside taxonomy → warn.
6. **Single collection, contextUrl toggle** — two environment files differing only in `contextUrl` / `expectedOrgType` / `contextNamespace`.
7. **Rebuild collection** (don't import StartinBlox private share); start fresh so it can be versioned and run offline via `newman`.

## Scope / non-goals
- In: platform WebID, org enumeration (≤10), bulk containers, deep BFS walk, JSON-LD shape + deprecated vs extension handling, SKOS checks, OIDC Bearer via `{{bearerToken}}`.
- Out (this feature): user WebID → `pim:preferencesFile` → `solid:privateTypeIndex` resolution (needs OIDC email flow + private index auth), `HEAD /identity-service` 303 dance, GitHub Actions matrix, `AGENTS.md` edits, any change to `spec/tests.yaml` or fixtures.

## Collection layout (single file: `postman/DFC-v2.postman_collection.json`)
```
0 — Prereqs & Config
  0.1 Fetch versioned context (GET {{contextUrl}}) → build allowlist + deprecated list in collectionVariables
  0.2 Get platform WebID (GET {{baseUrl}}/api/dfc/webid) → assert Platform, set apiRoot/hasIdentityService/supported versions
1 — Discovery
  1.1 List Enterprises/Organizations (tries /Enterprises then /Organizations; handles @graph and ldp:contains)
  1.2 Get seed org index (GET {{seedOrgId}} or first id from 1.1)
2 — Bulk (for each sampled org)
  2.1 Org supplied-products container (GET {{orgId}}/supplied-products/ → ldp:contains or supplies)
  2.2 Org catalogs container (GET {{orgId}}/catalogs/ → each catalog/index)
  2.3 Org sale sessions (GET {{saleSessionUrl}} from hasTemplateSaleSession)
3 — Walk (BFS)
  Pre-request: collect URIs from last response; Tests: enqueue, dedupe vs visited, GET each, assert 200 + LD+JSON, push new links
4 — Shape (runs as tests on every response in Walk)
  - no deprecated v1 fields (fail)
  - unknown extension fields (warn)
  - SKOS taxonomy terms expand (warn)
  - empty @graph is valid; ldp:contains present when container
```

## Variables
`baseUrl`, `bearerToken`, `contextUrl`, `apiRoot`, `seedOrgId`, `sampleSize`, `expectedOrgType`, `contextNamespace`, `supportedProtocolVersion`, `hasIdentityService`, plus runtime arrays `orgIds[]`, `queue[]`, `visited[]`.

## Auth
Collection-level `bearer` auth with `{{bearerToken}}`. Pre-request on each request: if `bearerToken` empty, run unauthenticated (covers EDG-014-style 401 on private endpoints). Header `Accept: application/ld+json` forced.

## Execution model (local CI)
```
postman/run.sh [--env v2.0.0|v1.16.0] [--baseUrl https://...] [--bearer TOKEN]
→ npx newman run postman/DFC-v2.postman_collection.json -e postman/environments/<env>.json
  --env-var baseUrl=... --env-var bearerToken=...
  --reporters cli,junit --reporter-junit-export results/postman/results.xml
```
`scripts/validate_results.py` can then ingest `results/postman/results.xml` alongside offline suites.

## Verification
- `python -m json.tool postman/DFC-v2.postman_collection.json`
- `npx newman run postman/DFC-v2... --dry-run` or with `--bail` against staging OFN (manual, needs network).
- `python -m json.tool postman/environments/*.json`

## Follow-ups (not in this branch)
- Add `AGENTS.md` bullet → `postman/README.md`.
- Optional user-flow WebID resolution (Identity Service 303).
- GitHub Actions nightly if platform secrets are provided.
