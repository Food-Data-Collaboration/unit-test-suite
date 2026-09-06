#!/usr/bin/env bash
set -euo pipefail
# Local runner for DFC Postman suite → results/postman/results.xml (JUnit).
# Usage:
#   ./postman/run.sh [--env v2.0.0|v1.16.0] [--baseUrl https://...] [--bearer TOKEN]
#                    [--seedOrgId URL] [--sample 10] [--contextUrl URL]
#                    [--oidcClientId ID] [--oidcClientSecret SECRET] [--oidcUsername USER] [--oidcPassword PASS]
#                    [--oidcGrantType client_credentials|password] [--oidcScope openid] [--oidcTokenUrl URL]
# Defaults: env=v2.0.0, baseUrl from environment file, bearer empty.
# OIDC auto-fetch: if --oidc* or OIDC env vars are set, 0.3 will derive token endpoint from
# hasIdentityService in 0.2 (e.g. https://login.lescommuns.org/.../protocol/openid-connect/token)
# and obtain/refresh bearerToken automatically. If --bearer is given, it is used as-is and 0.3 is skipped.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
COLLECTION="$REPO_ROOT/postman/DFC-v2.postman_collection.json"
ENV_NAME="v2.0.0"
BASE_URL=""
BEARER=""
SEED_ORG=""
SAMPLE=""
CONTEXT_URL=""
# OIDC auto-fetch vars (also read from env if not passed)
OIDC_CLIENT_ID="${OIDC_CLIENT_ID:-}"
OIDC_CLIENT_SECRET="${OIDC_CLIENT_SECRET:-}"
OIDC_USERNAME="${OIDC_USERNAME:-}"
OIDC_PASSWORD="${OIDC_PASSWORD:-}"
OIDC_GRANT_TYPE="${OIDC_GRANT_TYPE:-}"
OIDC_SCOPE="${OIDC_SCOPE:-}"
OIDC_TOKEN_URL="${OIDC_TOKEN_URL:-}"
RESULTS_DIR="$REPO_ROOT/results/postman"
RESULTS_FILE="$RESULTS_DIR/results.xml"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --env) ENV_NAME="$2"; shift 2 ;;
    --baseUrl) BASE_URL="$2"; shift 2 ;;
    --bearer) BEARER="$2"; shift 2 ;;
    --seedOrgId) SEED_ORG="$2"; shift 2 ;;
    --sample) SAMPLE="$2"; shift 2 ;;
    --contextUrl) CONTEXT_URL="$2"; shift 2 ;;
    --oidcClientId) OIDC_CLIENT_ID="$2"; shift 2 ;;
    --oidcClientSecret) OIDC_CLIENT_SECRET="$2"; shift 2 ;;
    --oidcUsername) OIDC_USERNAME="$2"; shift 2 ;;
    --oidcPassword) OIDC_PASSWORD="$2"; shift 2 ;;
    --oidcGrantType) OIDC_GRANT_TYPE="$2"; shift 2 ;;
    --oidcScope) OIDC_SCOPE="$2"; shift 2 ;;
    --oidcTokenUrl) OIDC_TOKEN_URL="$2"; shift 2 ;;
    *) echo "Unknown arg $1" >&2; exit 2 ;;
  esac
done

ENV_FILE="$REPO_ROOT/postman/environments/${ENV_NAME}.postman_environment.json"
if [[ ! -f "$ENV_FILE" ]]; then
  echo "Environment not found: $ENV_FILE (try v2.0.0 or v1.16.0)" >&2
  exit 2
fi
if [[ ! -f "$COLLECTION" ]]; then
  echo "Collection not found: $COLLECTION" >&2
  exit 2
fi

NEWMAN_BIN=""
if command -v newman >/dev/null 2>&1; then NEWMAN_BIN="newman"
elif npx --yes newman --version >/dev/null 2>&1; then NEWMAN_BIN="npx --yes newman"
else
  echo "newman not found. Install with: npm i -g newman" >&2
  exit 2
fi

mkdir -p "$RESULTS_DIR"

EXTRA_ENV_VARS=()
[[ -n "$BASE_URL" ]] && EXTRA_ENV_VARS+=(--env-var "baseUrl=$BASE_URL")
[[ -n "$BEARER" ]] && EXTRA_ENV_VARS+=(--env-var "bearerToken=$BEARER")
[[ -n "$SEED_ORG" ]] && EXTRA_ENV_VARS+=(--env-var "seedOrgId=$SEED_ORG")
[[ -n "$SAMPLE" ]] && EXTRA_ENV_VARS+=(--env-var "sampleSize=$SAMPLE")
[[ -n "$CONTEXT_URL" ]] && EXTRA_ENV_VARS+=(--env-var "contextUrl=$CONTEXT_URL")
[[ -n "$OIDC_CLIENT_ID" ]] && EXTRA_ENV_VARS+=(--env-var "oidcClientId=$OIDC_CLIENT_ID")
[[ -n "$OIDC_CLIENT_SECRET" ]] && EXTRA_ENV_VARS+=(--env-var "oidcClientSecret=$OIDC_CLIENT_SECRET")
[[ -n "$OIDC_USERNAME" ]] && EXTRA_ENV_VARS+=(--env-var "oidcUsername=$OIDC_USERNAME")
[[ -n "$OIDC_PASSWORD" ]] && EXTRA_ENV_VARS+=(--env-var "oidcPassword=$OIDC_PASSWORD")
[[ -n "$OIDC_GRANT_TYPE" ]] && EXTRA_ENV_VARS+=(--env-var "oidcGrantType=$OIDC_GRANT_TYPE")
[[ -n "$OIDC_SCOPE" ]] && EXTRA_ENV_VARS+=(--env-var "oidcScope=$OIDC_SCOPE")
[[ -n "$OIDC_TOKEN_URL" ]] && EXTRA_ENV_VARS+=(--env-var "oidcTokenUrl=$OIDC_TOKEN_URL")

echo "=== DFC Postman Suite (local) ==="
echo "Collection: $COLLECTION"
echo "Environment: $ENV_FILE"
echo "Results: $RESULTS_FILE"
[[ -n "$BASE_URL" ]] && echo "Override baseUrl: $BASE_URL"
if [[ -n "$BEARER" ]]; then
  echo "Bearer: manual bearerToken (set, length ${#BEARER}) — 0.3 OIDC will be SKIPPED"
elif [[ -n "$OIDC_CLIENT_ID" || -n "$OIDC_USERNAME" ]]; then
  echo "OIDC: grant_type=${OIDC_GRANT_TYPE:-client_credentials (default)} clientId=${OIDC_CLIENT_ID:-MISSING} user=${OIDC_USERNAME:-<none>} scope=${OIDC_SCOPE:-openid}"
  echo "      hasIdentityService will be read from 0.2 WebID → derived oidcTokenUrl (or override: ${OIDC_TOKEN_URL:-<auto>}) — token auto-fetched in 0.3"
else
  echo "Auth: none (no bearerToken nor OIDC vars) — private endpoints will 401; set --bearer or --oidcClientId/--oidcPassword"
fi
echo ""

# Newman JUnit reporter uses classNameTemplate; we keep default (test suite name)
# Use --bail to stop on first hard failure if desired (not set here — full walk).

set +e
if [[ "$NEWMAN_BIN" == "npx --yes newman" ]]; then
  npx --yes newman run "$COLLECTION" -e "$ENV_FILE" "${EXTRA_ENV_VARS[@]}" \
    --reporters cli,junit --reporter-junit-export "$RESULTS_FILE"
else
  newman run "$COLLECTION" -e "$ENV_FILE" "${EXTRA_ENV_VARS[@]}" \
    --reporters cli,junit --reporter-junit-export "$RESULTS_FILE"
fi
RC=$?
set -e

echo ""
echo "Results written to: $RESULTS_FILE"

# --- Field-level failure summary (clearer output) ---
if [[ -f "$RESULTS_FILE" ]]; then
  echo ""
  echo "=== Field-level failure summary (from JUnit) ==="
  # Extract failure messages; newman JUnit puts them in <failure message="...">
  # We also show WARN lines (skipped) separately so extension warnings don't clutter failures.
  FAIL_COUNT=$(grep -c '<failure' "$RESULTS_FILE" 2>/dev/null || echo 0)
  SKIP_COUNT=$(grep -c '<skipped' "$RESULTS_FILE" 2>/dev/null || echo 0)
  echo "Failures: $FAIL_COUNT  |  Warnings (skipped): $SKIP_COUNT"
  if [[ "$FAIL_COUNT" -gt 0 ]]; then
    echo ""
    echo "Failed fields (each line = one pm.test with [FAIL] ... field '...' — see full message):"
    # Try xmlstarlet / python for pretty, fallback to grep
    if python3 -c "import xml.etree.ElementTree" 2>/dev/null; then
      python3 << 'PY' "$RESULTS_FILE"
import sys, xml.etree.ElementTree as ET, pathlib
path = pathlib.Path(sys.argv[1])
try:
    tree = ET.parse(path)
    root = tree.getroot()
    for tc in root.findall('.//testcase'):
        fail = tc.find('failure')
        if fail is not None:
            classname = tc.get('classname','')
            name = tc.get('name','')
            msg = fail.get('message','') or (fail.text or '')
            # Keep the verbose field-aware name as primary output
            print(f"  • {classname} — {name}")
            if msg and msg.strip() != name.strip():
                # Truncate long bodies but keep field/expected context
                snippet = msg.strip().replace('\n',' ')[:600]
                print(f"    ↳ {snippet}")
except Exception as e:
    print(f"(Could not parse JUnit: {e})", file=sys.stderr)
PY
    else
      grep -A2 '<failure' "$RESULTS_FILE" | sed 's/^/  /'
    fi
    echo ""
    echo "Tip: every [FAIL] line names URL + field + expected vs got (e.g. \"field 'dfc-b:name' — expected string \\\"Fred's Farm\\\", got MISSING\")."
    echo "     [WARN] lines are skipped tests for non-standard extensions (ofn:*) and SKOS — not failures."
  else
    echo "No failures — all required fields present. Check Warnings (skipped) for extension flags:"
    if python3 -c "import xml.etree.ElementTree" 2>/dev/null; then
      python3 << 'PY' "$RESULTS_FILE"
import sys, xml.etree.ElementTree as ET, pathlib
path = pathlib.Path(sys.argv[1])
try:
    tree = ET.parse(path)
    for tc in tree.getroot().findall('.//testcase'):
        sk = tc.find('skipped')
        if sk is not None:
            print(f"  • WARN {tc.get('name','')} — {sk.get('message','')}")
except: pass
PY
    fi
  fi
  echo ""
fi

python3 "$REPO_ROOT/scripts/validate_results.py" --results-dir "$REPO_ROOT/results" || true
exit $RC
