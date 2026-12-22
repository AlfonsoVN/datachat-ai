# Arranca DataChat AI (backend Django + frontend Angular) en dos ventanas.
# Uso: clic derecho > "Ejecutar con PowerShell", o desde una terminal: .\iniciar.ps1
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"

if (-not (Test-Path (Join-Path $backend ".venv"))) {
    Write-Host "Creando entorno de Python..." -ForegroundColor Cyan
    python -m venv (Join-Path $backend ".venv")
    & (Join-Path $backend ".venv\Scripts\python.exe") -m pip install -r (Join-Path $backend "requirements.txt")
}
$envFile = Join-Path $backend ".env"
if (-not (Test-Path $envFile)) {
    Write-Host "Primera ejecución: creando backend\.env" -ForegroundColor Cyan
    $groq = Read-Host "Pega tu clave de Groq (gratis en https://console.groq.com/keys)"
    $py0 = Join-Path $backend ".venv\Scripts\python.exe"
    $secret = & $py0 -c "import secrets; print(secrets.token_urlsafe(50))"
    $fernet = & $py0 -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
    (Get-Content (Join-Path $backend ".env.example")) `
        -replace '^SECRET_KEY=.*', "SECRET_KEY=$secret" `
        -replace '^FIELD_ENCRYPTION_KEY=.*', "FIELD_ENCRYPTION_KEY=$fernet" `
        -replace '^GROQ_API_KEY=.*', "GROQ_API_KEY=$groq" | Set-Content -Encoding utf8 $envFile
}
if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    Write-Host "Instalando dependencias del frontend..." -ForegroundColor Cyan
    Push-Location $frontend; npm install; Pop-Location
}

$py = Join-Path $backend ".venv\Scripts\python.exe"
& $py (Join-Path $backend "manage.py") migrate --noinput | Out-Null
& $py (Join-Path $backend "manage.py") create_demo_db | Out-Null

Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$backend'; `$env:PYTHONIOENCODING='utf-8'; & '$py' manage.py runserver 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$frontend'; npm start"

Write-Host "Backend:  http://localhost:8000/api/" -ForegroundColor Green
Write-Host "Frontend: http://localhost:4200  (se abre en unos segundos)" -ForegroundColor Green
Start-Sleep -Seconds 12
Start-Process "http://localhost:4200"
