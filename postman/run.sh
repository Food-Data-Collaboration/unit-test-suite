#!/usr/bin/env bash
set -euo pipefail
# Local runner for DFC Postman suite → results/postman/results.xml (JUnit).
# Usage:
#   ./postman/run.sh [--env v2.0.0|v1.16.0] [--baseUrl https://...] [--bearer TOKEN] [--seedOrgId URL] [--sample 10] [--contextUrl URL]
# Defaults: env=v2.0.0, baseUrl from environment file, bearer empty.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
COLLECTION="$REPO_ROOT/postman/DFC-v2.postman_collection.json"
ENV_NAME="v2.0.0"
BASE_URL=""
BEARER=""
SEED_ORG=""
SAMPLE=""
CONTEXT_URL=""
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

echo "=== DFC Postman Suite (local) ==="
echo "Collection: $COLLECTION"
echo "Environment: $ENV_FILE"
echo "Results: $RESULTS_FILE"
[[ -n "$BASE_URL" ]] && echo "Override baseUrl: $BASE_URL"
[[ -n "$BEARER" ]] && echo "Bearer: (set, length ${#BEARER})"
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
python3 "$REPO_ROOT/scripts/validate_results.py" --results-dir "$REPO_ROOT/results" || true
exit $RC
