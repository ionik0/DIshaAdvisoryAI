<#
Local TEST database for manual testing: Oracle Database Free in Docker, on this PC only.

Run from backend/ in PowerShell:   .\scripts\local-db.ps1
(If Windows blocks scripts:        powershell -ExecutionPolicy Bypass -File .\scripts\local-db.ps1)

What it does:
  1. Starts a container named disha-oracle-test from the gvenzl/oracle-free:slim image
     (downloads it the first time, about 1.5 GB). Port 1521 is opened on this PC only (127.0.0.1).
  2. Creates three TEST users: DISHA_TEST (for the alpha tables), DISHA_SESSIONS_TEST (for the
     sessions tables) and DISHA_MAINT_TEST (for the maint tables: deletion records). Names end in
     _TEST so nobody mistakes them for real data (CLAUDE.md Rule 0). DISHA_MAINT_TEST is also
     added to a container made by an older version of this script.
  3. Applies our migrations to all three.
  4. Starts a local Redis (Valkey) container named disha-valkey-test on 127.0.0.1:6379.
It never deletes anything. If a container already exists, it is only started.
To stop them later (data is kept):  docker stop disha-oracle-test disha-valkey-test
#>

$ErrorActionPreference = "Stop"
$Container = "disha-oracle-test"
$Image = "gvenzl/oracle-free:slim"
$Dsn = "localhost:1521/FREEPDB1"

docker info *> $null
if ($LASTEXITCODE -ne 0) { throw "Docker is not running. Start Docker Desktop, wait until it says it is running, then run this again." }

Write-Host "Choose a password for the local TEST database (8 to 30 letters and digits, starting with a letter)."
Write-Host "It is used only on this PC. You will put it in backend/.env yourself."
$secure = Read-Host "Password" -AsSecureString
$password = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
if ($password -notmatch '^[A-Za-z][A-Za-z0-9]{7,29}$') { throw "Use 8 to 30 letters and digits, starting with a letter." }

$existing = docker ps -a --filter "name=^$Container$" --format "{{.Names}}"
$isNew = -not $existing
if ($isNew) {
    Write-Host "Creating the test database container (the first download can take several minutes)..."
    docker run -d --name $Container -p 127.0.0.1:1521:1521 `
        -e ORACLE_PASSWORD=$password -e APP_USER=DISHA_TEST -e APP_USER_PASSWORD=$password `
        $Image | Out-Null
} else {
    Write-Host "The test database container already exists; starting it."
    docker start $Container | Out-Null
}

Write-Host "Waiting for the database to be ready (1 to 3 minutes the first time)..."
$deadline = (Get-Date).AddMinutes(10)
do {
    Start-Sleep -Seconds 5
    $ready = (docker logs $Container 2>&1 | Select-String "DATABASE IS READY TO USE" -Quiet)
} until ($ready -or (Get-Date) -gt $deadline)
if (-not $ready) { throw "The database did not become ready in 10 minutes. Check: docker logs $Container" }

if ($isNew) {
    Write-Host "Creating the second test user DISHA_SESSIONS_TEST..."
    docker exec $Container createAppUser DISHA_SESSIONS_TEST $password FREEPDB1 | Out-Null
}

# The maint TEST user came later, so check for it (read-only) in every container, old or new.
$MaintUser = "DISHA_MAINT_TEST"
$checkSql = "set heading off feedback off`nalter session set container=FREEPDB1;`nselect count(*) from dba_users where username = '$MaintUser';`nexit`n"
$maintExists = ($checkSql | docker exec -i $Container sqlplus -s / as sysdba | Out-String).Trim()
$maintIsNew = $maintExists -eq "0"
if ($maintIsNew) {
    Write-Host "Creating the third test user $MaintUser (uses the password you just typed)..."
    docker exec $Container createAppUser $MaintUser $password FREEPDB1 | Out-Null
}

# Redis for fair-use counters: Valkey (the BSD-licensed open-source Redis), on this PC only.
$RedisContainer = "disha-valkey-test"
$RedisImage = "valkey/valkey:9.2-alpine"
$redisExisting = docker ps -a --filter "name=^$RedisContainer$" --format "{{.Names}}"
if (-not $redisExisting) {
    Write-Host "Creating the local Redis (Valkey) container..."
    docker run -d --name $RedisContainer -p 127.0.0.1:6379:6379 $RedisImage | Out-Null
} else {
    docker start $RedisContainer | Out-Null
}

# These settings live only in this PowerShell window; the server started from it can use them.
$env:APP_ENV = "development"
$env:DB_ALPHA_DSN = $Dsn
$env:DB_ALPHA_USER = "DISHA_TEST"
$env:DB_ALPHA_PASSWORD = $password
$env:DB_SESSIONS_DSN = $Dsn
$env:DB_SESSIONS_USER = "DISHA_SESSIONS_TEST"
$env:DB_SESSIONS_PASSWORD = $password
$env:DB_MAINT_DSN = $Dsn
$env:DB_MAINT_USER = $MaintUser
$env:DB_MAINT_PASSWORD = $password

# Use the project's own Python (backend\.venv), so this works with or without the virtual
# environment switched on, and without uv on the PATH.
$Python = Join-Path $PSScriptRoot "..\.venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "backend\.venv is missing. From backend\ run: python -m uv sync" }
Push-Location (Join-Path $PSScriptRoot "..")
try {
    Write-Host "Applying migrations..."
    & $Python -m alembic --name alpha upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Alpha migrations failed (see above)." }
    & $Python -m alembic --name sessions upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Sessions migrations failed (see above)." }
    & $Python -m alembic --name maint upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Maint migrations failed (see above)." }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "Done. Put these lines in backend/.env (use the password you just chose)."
Write-Host "Keep DEV_SIGN_IN=false to sign in with Clerk; true turns Clerk off (Swagger testing only)."
Write-Host ""
Write-Host "APP_ENV=development"
Write-Host "DEV_SIGN_IN=false"
Write-Host "DB_ALPHA_DSN=$Dsn"
Write-Host "DB_ALPHA_USER=DISHA_TEST"
Write-Host "DB_ALPHA_PASSWORD=<your password>"
Write-Host "DB_SESSIONS_DSN=$Dsn"
Write-Host "DB_SESSIONS_USER=DISHA_SESSIONS_TEST"
Write-Host "DB_SESSIONS_PASSWORD=<your password>"
Write-Host "DB_MAINT_DSN=$Dsn"
Write-Host "DB_MAINT_USER=$MaintUser"
if ($maintIsNew) {
    Write-Host "DB_MAINT_PASSWORD=<the password you typed just now>"
} else {
    Write-Host "DB_MAINT_PASSWORD=<the password you typed when $MaintUser was created>"
}
Write-Host "REDIS_URL=redis://127.0.0.1:6379/0"
Write-Host ""
Write-Host "Then, from the backend folder, start the server:"
Write-Host "  .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000"
