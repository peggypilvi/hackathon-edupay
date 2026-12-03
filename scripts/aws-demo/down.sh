#!/usr/bin/env bash
# Put the API back in the shared Mock mode and drop any AWS credentials from the container (macOS / Linux).
#
#   bash scripts/aws-demo/down.sh
set -euo pipefail

cd "$(dirname "$0")/../.."

# Recreate without the AWS override and without credentials, even if the caller's shell still has some.
env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN \
  docker compose up -d --no-deps --force-recreate api

api_env=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$(docker compose ps -q api)")
if grep -qx "BEDROCK_MODE=mock" <<<"$api_env" && ! grep -Eq "^AWS_SESSION_TOKEN=.+" <<<"$api_env"; then
  echo "已回到 Mock 模式，容器內沒有 AWS 憑證。"
else
  echo "API 似乎仍不是 Mock 模式或仍有憑證，請檢查 docker compose 設定。" >&2
  exit 1
fi
