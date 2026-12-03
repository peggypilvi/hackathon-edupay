#!/usr/bin/env bash
# Start the API in AWS mode for the approved synthetic-PDF demo (macOS / Linux).
#
#   bash scripts/aws-demo/up.sh <profile>            # start AWS mode
#   bash scripts/aws-demo/up.sh <profile> --check    # only check login and credentials; no container change
#
# Credentials are exported from `aws login` into this script's process only. They never touch a file
# and are gone when the script exits. Only one Bedrock process may run for the whole team: get D's
# agreement first. Full background: docs/tasks/A_DOCUMENT_PAYMENT.md
set -euo pipefail

cd "$(dirname "$0")/../.."

profile="${1:-${AWS_PROFILE:-}}"
check_only=false
[[ "${2:-}" == "--check" ]] && check_only=true
region="${AWS_DEMO_REGION:-us-west-2}"
model="${AWS_DEMO_MODEL_ID:-us.anthropic.claude-haiku-4-5-20251001-v1:0}"
override=docker-compose.aws-demo.local
api_port="${EDUPAY_API_PORT:-18180}"
min_minutes=5

if [[ -z "$profile" ]]; then
  echo "用法：bash scripts/aws-demo/up.sh <aws login 的 profile 名稱> [--check]" >&2
  exit 2
fi

if [[ ! -f "$override" ]]; then
  cat > "$override" <<EOF
# Local only (ignored by git via *.local). No secrets in this file.
services:
  api:
    environment:
      BEDROCK_MODE: aws
      BEDROCK_APPROVED_PDF_DEMO: "true"
      BEDROCK_SINGLE_GATEWAY_OWNER: "true"
      AWS_REGION: $region
      AWS_DEFAULT_REGION: $region
      BEDROCK_MODEL_ID: $model
EOF
  echo "已建立 $override（不會進 git）。"
fi

if [[ "$check_only" == false ]]; then
  read -r -p "已取得 D 同意的時段，而且沒有其他人在用 Bedrock？(y/N) " answer
  [[ "$answer" =~ ^[Yy]$ ]] || { echo "已取消，沒有變更任何容器。"; exit 1; }
fi

if ! aws sts get-caller-identity --profile "$profile" --region "$region" >/dev/null 2>&1; then
  echo "登入已失效，開啟瀏覽器重新登入…"
  aws login --profile "$profile"
fi

# Minutes until AWS_CREDENTIAL_EXPIRATION (format 2026-12-03T12:27:00+00:00). BSD date on macOS, GNU date elsewhere.
minutes_left() {
  local stamp="${AWS_CREDENTIAL_EXPIRATION:0:19}" expires
  expires=$(date -j -u -f "%Y-%m-%dT%H:%M:%S" "$stamp" +%s 2>/dev/null || date -u -d "${stamp}Z" +%s)
  echo $(( (expires - $(date -u +%s)) / 60 ))
}

load_credentials() {
  unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_CREDENTIAL_EXPIRATION
  eval "$(aws configure export-credentials --profile "$profile" --region "$region" --format env)"
  [[ -n "${AWS_CREDENTIAL_EXPIRATION:-}" && -n "${AWS_SESSION_TOKEN:-}" ]]
}

load_credentials || { echo "無法匯出憑證。" >&2; exit 1; }
left=$(minutes_left)
if (( left < min_minutes )); then
  # The CLI can hand out an expired cached credential; a fresh login refreshes the cache.
  echo "憑證只剩 ${left} 分鐘，重新登入以取得新的憑證…"
  aws login --profile "$profile"
  load_credentials || { echo "無法匯出憑證。" >&2; exit 1; }
  left=$(minutes_left)
  (( left >= min_minutes )) || { echo "重新登入後憑證仍只剩 ${left} 分鐘，停止。" >&2; exit 1; }
fi
echo "憑證到期 $AWS_CREDENTIAL_EXPIRATION（剩約 ${left} 分鐘）。"

if [[ "$check_only" == true ]]; then
  echo "檢查完成（--check）：沒有變更任何容器。"
  exit 0
fi

docker compose up -d db
docker compose -f docker-compose.yml -f "$override" up -d --build --no-deps --force-recreate api
if [[ -z "$(docker compose ps -q web)" ]]; then
  docker compose up -d --no-deps web
fi

for _ in $(seq 1 40); do
  if curl -fsS -o /dev/null "http://127.0.0.1:${api_port}/health"; then break; fi
  sleep 2
done

api_env=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$(docker compose ps -q api)")
if ! grep -qx "BEDROCK_MODE=aws" <<<"$api_env" || ! grep -qx "BEDROCK_APPROVED_PDF_DEMO=true" <<<"$api_env"; then
  echo "API 沒有進入 AWS 模式，請不要上傳。可執行 bash scripts/aws-demo/down.sh 回到 Mock。" >&2
  exit 1
fi

cat <<EOF
AWS 模式已啟動（${region}，${model}）。
- 只上傳 fixtures/documents/sample_set/ 的 PDF，一次一份，手動欄位留空。
- 憑證約 ${left} 分鐘後過期；過期後重新執行本腳本。
- AWS 模式期間不要執行沒有 --no-deps 的 docker compose up，也不要執行 docker compose down。
- 測完執行：bash scripts/aws-demo/down.sh
EOF
