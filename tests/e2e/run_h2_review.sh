#!/usr/bin/env bash
# Disposable PostgreSQL review environment; never uses the running Compose database.
set -euo pipefail

case "${1:---backend}" in
  --backend) mode=backend ;;
  --browser) mode=browser ;;
  --serve) mode=serve ;;
  *) echo "Usage: bash tests/e2e/run_h2_review.sh [--backend|--browser|--serve]" >&2; exit 2 ;;
esac

cd "$(dirname "$0")/../.."
api_image="${EDUPAY_REVIEW_API_IMAGE:-edupay-d-review-api}"
web_image="${EDUPAY_REVIEW_WEB_IMAGE:-edupay-d-review-web}"
if [[ -z "${EDUPAY_REVIEW_API_IMAGE:-}" ]]; then
  docker compose -p edupay-d-review build api
fi
if [[ "$mode" != backend && -z "${EDUPAY_REVIEW_WEB_IMAGE:-}" ]]; then
  docker compose -p edupay-d-review build web
fi

name="edupay-d-review-$(python3 -c 'import uuid; print(uuid.uuid4().hex[:12])')"
pg="$name-db"
api="$name-api"
web="$name-web"
database_url='postgresql+psycopg://postgres@db/edupay_review'

cleanup() {
  docker rm -f "$web" "$api" "$pg" >/dev/null 2>&1 || true
  docker network rm "$name" >/dev/null 2>&1 || true
}
docker network create "$name" >/dev/null
trap cleanup EXIT
trap 'exit 130' INT TERM

docker run -d --rm --name "$pg" --network "$name" --network-alias db \
  -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=edupay_review postgres:16 >/dev/null
for attempt in {1..30}; do
  if docker exec "$pg" pg_isready -h 127.0.0.1 -U postgres -d edupay_review >/dev/null 2>&1; then
    break
  fi
  if [[ "$attempt" == 30 ]]; then docker logs "$pg"; exit 1; fi
  sleep 1
done

if [[ "$mode" == backend ]]; then
  docker run --rm --network "$name" -v "$PWD/backend:/workspace/backend:ro" \
    -v "$PWD/tests:/workspace/tests:ro" -v "$PWD/docs/API.md:/workspace/docs/API.md:ro" \
    -v "$PWD/fixtures:/workspace/fixtures:ro" \
    -e "DATABASE_URL=$database_url" -e "EDUPAY_H2_TEST_DATABASE_URL=$database_url" \
    -e BEDROCK_MODE=mock -e C_AGENT_LLM=false "$api_image" \
    sh -c 'alembic upgrade head && alembic current && python -m pytest -p no:cacheprovider'
  exit
fi

docker run -d --rm --name "$api" --network "$name" --network-alias api \
  -v "$PWD/backend:/workspace/backend:ro" -v "$PWD/tests/e2e:/workspace/e2e:ro" \
  -v "$PWD/fixtures:/workspace/fixtures:ro" \
  -e "DATABASE_URL=$database_url" -e EDUPAY_H2_REVIEW=true -e BEDROCK_MODE=mock \
  -e C_AGENT_LLM=false -e BANK_RATES_MODE=off -e PYTHONPATH=/workspace/backend:/workspace/e2e "$api_image" sh -ec '
    printf "%s\n" "[alembic]" "script_location = /workspace/backend/migrations" \
      "prepend_sys_path = /workspace/backend" "version_path_separator = os" \
      "version_locations = /workspace/backend/migrations/versions:/workspace/backend/app/modules/huanan/migration_proposals" \
      > /tmp/h2-review.ini
    alembic -c /tmp/h2-review.ini upgrade head
    exec uvicorn huanan_review_app:app --host 0.0.0.0 --port 8000
  ' >/dev/null
docker run -d --rm --name "$web" --network "$name" -p 127.0.0.1::5173 \
  -v "$PWD/frontend/src:/app/src:ro" -v "$PWD/frontend/vite.config.ts:/app/vite.config.ts:ro" \
  -e VITE_HUANAN_DRAFTS_ENABLED=true -e VITE_DEMO_DOCUMENT_REPLAY=true \
  -e API_PROXY_TARGET=http://api:8000 "$web_image" >/dev/null
target="http://$(docker port "$web" 5173/tcp)"
for attempt in {1..30}; do
  if curl --fail --silent --max-time 2 "$target/api/v1/h2-review" | grep -q 'isolated_h2_review'; then
    break
  fi
  if [[ "$attempt" == 30 ]]; then docker logs "$api"; docker logs "$web"; exit 1; fi
  sleep 1
done

if [[ "$mode" == serve ]]; then
  printf 'Isolated demo: %s\nPress Ctrl-C to remove the demo containers. Run again for a clean database.\n' "$target"
  docker logs -f "$api"
else
  chrome=()
  if [[ -n "${EDUPAY_CHROME:-}" ]]; then chrome=(--chrome "$EDUPAY_CHROME"); fi
  "${EDUPAY_BROWSER_PYTHON:-python3}" tests/e2e/huanan_draft_browser.py "$target" "${chrome[@]}"
fi
