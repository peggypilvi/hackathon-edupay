# Put the API back in the shared Mock mode and drop any AWS credentials from the container (Windows PowerShell).
#
#   .\scripts\aws-demo\down.ps1
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..\..')

# Recreate without the AWS override and without credentials, even if this session still has some.
Remove-Item Env:AWS_ACCESS_KEY_ID, Env:AWS_SECRET_ACCESS_KEY, Env:AWS_SESSION_TOKEN -ErrorAction SilentlyContinue
docker compose up -d --no-deps --force-recreate api

$apiEnv = docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' (docker compose ps -q api)
$hasToken = [bool]($apiEnv | Where-Object { $_ -match '^AWS_SESSION_TOKEN=.+' })
if (($apiEnv -contains 'BEDROCK_MODE=mock') -and -not $hasToken) {
  Write-Host '已回到 Mock 模式，容器內沒有 AWS 憑證。'
} else {
  Write-Error 'API 似乎仍不是 Mock 模式或仍有憑證，請檢查 docker compose 設定。'
  exit 1
}
