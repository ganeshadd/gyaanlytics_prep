# Starts Gyaanlytics AI on this PC with real answers from your own Ollama.
# Open PowerShell in this folder and run:
#   powershell -ExecutionPolicy Bypass -File .\start-with-ollama.ps1
# Then open http://localhost:3100. Confirmation emails appear at http://localhost:3100/dev-mail
# To use another port, run with -Port, for example: .\start-with-ollama.ps1 -Port 3200

param([int]$Port = 3100)

$models = "qwen3.5:9b", "qwen3.5:4b", "nomic-embed-text"

function Stop-With($text) { Write-Host "`n$text" -ForegroundColor Red; exit 1 }

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) { Stop-With "Ollama isn't on this PC's path. Reinstall it from https://ollama.com/download, then run this again." }
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Stop-With "Docker Desktop isn't installed. Install it from https://www.docker.com/products/docker-desktop, start it, then run this again." }
docker info *> $null
if ($LASTEXITCODE -ne 0) { Stop-With "Docker Desktop isn't running. Start it, wait until it says it's running, then run this again." }
try { Invoke-RestMethod http://localhost:11434/api/tags -TimeoutSec 5 | Out-Null }
catch { Stop-With "Ollama isn't running. Open the Ollama app from the Start menu, then run this again." }

foreach ($m in $models) {
    Write-Host "Getting $m (skipped quickly if you already have it)" -ForegroundColor Cyan
    ollama pull $m
    if ($LASTEXITCODE -ne 0) { Stop-With "Couldn't download $m. Check your internet connection and run this again." }
}

# Loads the main model and measures its speed, so the first learner doesn't wait for it.
Write-Host "Checking how fast qwen3.5:9b answers on this PC" -ForegroundColor Cyan
$body = @{ model = "qwen3.5:9b"; stream = $false; think = $false; keep_alive = "30m"; messages = @(@{ role = "user"; content = "Explain a SQL left join in two sentences." }); options = @{ num_predict = 120 } } | ConvertTo-Json -Depth 5
try { $r = Invoke-RestMethod http://localhost:11434/api/chat -Method Post -Body $body -ContentType "application/json" -TimeoutSec 600 }
catch { Stop-With "qwen3.5:9b didn't answer. Restart the Ollama app and run this again." }
$speed = [math]::Round($r.eval_count / ($r.eval_duration / 1e9), 1)
Write-Host "qwen3.5:9b writes about $speed tokens a second here (roughly 0.75 words each)." -ForegroundColor Green
if ($speed -lt 8) {
    Write-Host "That's slow for chat, which usually means no graphics card is being used." -ForegroundColor Yellow
    Write-Host "After logging in as admin, open Administration > Models, edit Qwen 3.5 4B and tick 'Use as the default'." -ForegroundColor Yellow
}

$env:INFERENCE_ENGINE = "ollama"
$env:OLLAMA_URL = "http://host.docker.internal:11434"
$env:WEB_PORT = "$Port"
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) { Stop-With "Another program is already using port $Port. Run this again with another port, for example: .\start-with-ollama.ps1 -Port 3200" }
Write-Host "`nStarting the app. The first start builds it and takes several minutes." -ForegroundColor Cyan
Write-Host "When the log quietens, open http://localhost:$Port and log in as admin@gyaan.test with: marigold kettle river`n" -ForegroundColor Cyan
docker compose -f compose.demo.yaml up --build
