# Reels Bot — gizli anahtar kurulumu (bir kez çalıştır).
# Şifre ve token'lar sadece bu bilgisayarda ve Cloudflare'de saklanır; git'e girmez.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "worker")

function New-Token {
    # cryptographically secure random token (URL-safe)
    $bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
}
function Read-Plain([string]$prompt) {
    $sec = Read-Host -AsSecureString $prompt
    [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
}
function Set-WorkerSecret([string]$name, [string]$value) {
    $value | npx wrangler secret put $name | Out-Null
    Write-Host "  ✓ $name Cloudflare'e kaydedildi" -ForegroundColor Green
}

Write-Host "`n=== Reels Bot anahtar kurulumu ===`n" -ForegroundColor Cyan
$panel = Read-Plain "Panel şifresi belirle (telefondan girişte kullanacaksın)"
$gh    = Read-Plain "GitHub fine-grained token'ı yapıştır (reels-bot reposu, Actions: Read and write)"
$bot   = New-Token
$cron  = New-Token

Set-WorkerSecret "PANEL_PASSWORD" $panel
Set-WorkerSecret "GITHUB_TOKEN" $gh
Set-WorkerSecret "BOT_TOKEN" $bot
Set-WorkerSecret "CRON_TOKEN" $cron

$out = Join-Path $PSScriptRoot "secrets.local.txt"
@"
BOT_TOKEN=$bot
CRON_TOKEN=$cron
"@ | Set-Content -Encoding utf8 $out
Write-Host "`nYedek: $out (git'e girmez)`n"

Set-Clipboard $bot
Write-Host "1) BOT_TOKEN panoya kopyalandı." -ForegroundColor Yellow
Write-Host "   https://github.com/Elyasa7-web/reels-bot/settings/secrets/actions/new"
Write-Host "   Name: BOT_TOKEN   Secret: Ctrl+V   → Add secret"
Read-Host  "   Bitince Enter'a bas"

Set-Clipboard "Bearer $cron"
Write-Host "`n2) cron-job.org Authorization değeri panoya kopyalandı." -ForegroundColor Yellow
Write-Host "   cron-job.org görevinde: Advanced → Headers → Key: Authorization  Value: Ctrl+V"
Read-Host  "   Bitince Enter'a bas"

Set-Clipboard " "
Write-Host "`nTamam! Pano temizlendi.`n" -ForegroundColor Green
