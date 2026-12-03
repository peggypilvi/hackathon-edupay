# Start the API in AWS mode for the approved synthetic-PDF demo (Windows PowerShell).
#
#   .\scripts\aws-demo\up.ps1 -AwsProfile <profile>          # start AWS mode
#   .\scripts\aws-demo\up.ps1 -AwsProfile <profile> -Check   # only check login and credentials
#
# Credentials are exported from `aws login` and removed from this session before the script ends.
# Only one Bedrock process may run for the whole team: get D's agreement first.
# Full background: docs/tasks/A_DOCUMENT_PAYMENT.md
param(
  [Parameter(Mandatory = $true)][string]$AwsProfile,
  [switch]$Check,
  [string]$Region = 'us-west-2',
  [string]$ModelId = 'us.anthropic.claude-haiku-4-5-20251001-v1:0'
)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..\..')

$override = 'docker-compose.aws-demo.local'
$apiPort = if ($env:EDUPAY_API_PORT) { $env:EDUPAY_API_PORT } else { '18180' }
$minMinutes = 5

if (-not (Test-Path $override)) {
  @"
# Local only (ignored by git via *.local). No secrets in this file.
services:
  api:
    environment:
      BEDROCK_MODE: aws
      BEDROCK_APPROVED_PDF_DEMO: "true"
      BEDROCK_SINGLE_GATEWAY_OWNER: "true"
      AWS_REGION: $Region
      AWS_DEFAULT_REGION: $Region
      BEDROCK_MODEL_ID: $ModelId
"@ | ForEach-Object { [IO.File]::WriteAllText((Join-Path (Get-Location) $override), $_, (New-Object Text.UTF8Encoding($false))) }
  Write-Host "已建立 $override（不會進 git）。"
}

if (-not $Check) {
  $answer = Read-Host '已取得 D 同意的時段，而且沒有其他人在用 Bedrock？(y/N)'
  if ($answer -notmatch '^[Yy]$') { Write-Host '已取消，沒有變更任何容器。'; exit 1 }
}

function Test-Login {
  aws sts get-caller-identity --profile $AwsProfile --region $Region *> $null
  return $LASTEXITCODE -eq 0
}

function Get-Credentials {
  $raw = aws configure export-credentials --profile $AwsProfile --region $Region --format process 2>$null
  if ($LASTEXITCODE -ne 0 -or -not $raw) { return $null }
  return $raw | ConvertFrom-Json
}

function Get-MinutesLeft($creds) {
  return [math]::Floor((([datetime]$creds.Expiration).ToUniversalTime() - (Get-Date).ToUniversalTime()).TotalMinutes)
}

try {
  if (-not (Test-Login)) {
    Write-Host '登入已失效，開啟瀏覽器重新登入…'
    aws login --profile $AwsProfile
  }
  $creds = Get-Credentials
  if (-not $creds) { throw '無法匯出憑證。' }
  $left = Get-MinutesLeft $creds
  if ($left -lt $minMinutes) {
    # The CLI can hand out an expired cached credential; a fresh login refreshes the cache.
    Write-Host "憑證只剩 $left 分鐘，重新登入以取得新的憑證…"
    aws login --profile $AwsProfile
    $creds = Get-Credentials
    if (-not $creds) { throw '無法匯出憑證。' }
    $left = Get-MinutesLeft $creds
    if ($left -lt $minMinutes) { throw "重新登入後憑證仍只剩 $left 分鐘，停止。" }
  }
  Write-Host "憑證到期 $($creds.Expiration)（剩約 $left 分鐘）。"

  if ($Check) { Write-Host '檢查完成（-Check）：沒有變更任何容器。'; exit 0 }

  $env:AWS_ACCESS_KEY_ID = $creds.AccessKeyId
  $env:AWS_SECRET_ACCESS_KEY = $creds.SecretAccessKey
  $env:AWS_SESSION_TOKEN = $creds.SessionToken

  docker compose up -d db
  docker compose -f docker-compose.yml -f $override up -d --build --no-deps --force-recreate api
  if (-not (docker compose ps -q web)) { docker compose up -d --no-deps web }
} finally {
  # PowerShell scripts run in the caller's session, so remove the credentials explicitly.
  Remove-Item Env:AWS_ACCESS_KEY_ID, Env:AWS_SECRET_ACCESS_KEY, Env:AWS_SESSION_TOKEN -ErrorAction SilentlyContinue
  Remove-Variable creds -ErrorAction SilentlyContinue
}

for ($i = 0; $i -lt 40; $i++) {
  $code = curl.exe -s -o NUL -w '%{http_code}' "http://127.0.0.1:$apiPort/health"
  if ($code -eq '200') { break }
  Start-Sleep -Seconds 2
}

$apiEnv = docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' (docker compose ps -q api)
if (-not ($apiEnv -contains 'BEDROCK_MODE=aws') -or -not ($apiEnv -contains 'BEDROCK_APPROVED_PDF_DEMO=true')) {
  Write-Error 'API 沒有進入 AWS 模式，請不要上傳。可執行 .\scripts\aws-demo\down.ps1 回到 Mock。'
  exit 1
}

Write-Host @"
AWS 模式已啟動（$Region，$ModelId）。
- 只上傳 fixtures/documents/sample_set/ 的 PDF，一次一份，手動欄位留空。
- 憑證約 $left 分鐘後過期；過期後重新執行本腳本。
- AWS 模式期間不要執行沒有 --no-deps 的 docker compose up，也不要執行 docker compose down。
- 測完執行：.\scripts\aws-demo\down.ps1
"@
