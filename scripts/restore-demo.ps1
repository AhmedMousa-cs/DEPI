<#
.SYNOPSIS
    Restore a NEXUS database snapshot, then re-check the demo state.

.DESCRIPTION
    Replaces a database with the contents of a dump taken by backup-demo.ps1.
    For the live database it stops the api and worker first (so nothing writes
    while the database is dropped), restores, runs `alembic upgrade head`, starts
    the services again and runs verify-demo.ps1.

    A dump restores data only - the schema comes with it, and the migration head
    must match the code. `alembic upgrade head` is a no-op when it already does.

.PARAMETER Dump
    Path to a .dump file. Default: the newest dump in backups/.

.PARAMETER TargetDb
    Database to replace. Default nexus (live). Any other name is treated as a
    scratch database: the api and worker keep running and nothing is verified
    through the API.

.PARAMETER Yes
    Skip the interactive confirmation for the live database.

.PARAMETER NoVerify
    Restore without running verify-demo.ps1 afterwards.

.EXAMPLE
    pwsh scripts/restore-demo.ps1 -Yes

.EXAMPLE
    # prove the dump is good without touching the live database
    pwsh scripts/restore-demo.ps1 -TargetDb nexus_restoretest
#>
param(
    [string]$Dump = "",
    [string]$TargetDb = "nexus",
    [switch]$Yes,
    [switch]$NoVerify
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
    if (-not $Dump) {
        $latest = Get-ChildItem (Join-Path $repo "backups") -Filter "*.dump" -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if (-not $latest) { throw "No dump found in backups/. Run scripts/backup-demo.ps1 first." }
        $Dump = $latest.FullName
    }
    if (-not (Test-Path $Dump)) { throw "Dump not found: $Dump" }
    $Dump = (Resolve-Path $Dump).Path
    $size = "{0:N2} MB" -f ((Get-Item $Dump).Length / 1MB)
    $live = ($TargetDb -eq "nexus")

    Write-Host ""
    Write-Host "NEXUS demo restore" -ForegroundColor Cyan
    Write-Host "  dump   : $Dump ($size)"
    Write-Host "  target : $TargetDb"
    if ($live) {
        Write-Host "  mode   : LIVE (api and worker are stopped while the database is replaced)" -ForegroundColor Yellow
    } else {
        Write-Host "  mode   : scratch (live services untouched)"
    }
    Write-Host ""

    if ($live -and -not $Yes) {
        $answer = Read-Host "This replaces the live database. Type RESTORE to continue"
        if ($answer -ne "RESTORE") { Write-Host "Aborted." -ForegroundColor Yellow; exit 1 }
    }

    docker compose up -d db | Out-Null
    $healthy = $false
    for ($i = 0; $i -lt 30 -and -not $healthy; $i++) {
        $status = (docker compose ps db --format "{{.Health}}" 2>&1 | Out-String).Trim()
        if ($status -eq "healthy" -or $status -like "Up*") { $healthy = $true } else { Start-Sleep -Seconds 2 }
    }
    if (-not $healthy) { throw "The db container is not running." }

    $dbId = (docker compose ps -q db | Out-String).Trim()
    docker cp $Dump "${dbId}:/tmp/nexus-restore.dump" | Out-Null

    if ($live) {
        Write-Host "  stopping api and worker"
        docker compose stop api worker | Out-Null
    }

    Write-Host "  terminating connections to $TargetDb"
    $terminate = "select pg_terminate_backend(pid) from pg_stat_activity where datname = '$TargetDb' and pid <> pg_backend_pid();"
    docker compose exec -T db psql -U nexus -d postgres -c $terminate | Out-Null

    Write-Host "  recreating $TargetDb"
    docker compose exec -T db psql -U nexus -d postgres -c "drop database if exists `"$TargetDb`";" | Out-Null
    docker compose exec -T db psql -U nexus -d postgres -c "create database `"$TargetDb`";" | Out-Null

    Write-Host "  restoring"
    docker compose exec -T db pg_restore -U nexus -d $TargetDb --no-owner --no-privileges /tmp/nexus-restore.dump 2>&1 |
        Select-Object -Last 5 | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkGray }
    $code = $LASTEXITCODE
    docker compose exec -T db rm -f /tmp/nexus-restore.dump | Out-Null
    if ($code -gt 1) { throw "pg_restore failed with exit code $code" }
    if ($code -eq 1) { Write-Host "  pg_restore reported warnings (exit 1) - verifying the data below" -ForegroundColor Yellow }

    if ($live) {
        Write-Host "  alembic upgrade head"
        # api is stopped at this point, so run a one-off container instead of exec
        docker compose run --rm --no-deps api alembic upgrade head
        if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head failed" }

        Write-Host "  starting api and worker"
        docker compose up -d api worker | Out-Null

        $up = $false
        for ($i = 0; $i -lt 40 -and -not $up; $i++) {
            try {
                $health = Invoke-RestMethod -Uri "http://localhost:8000/health" -TimeoutSec 5
                if ($health.status -eq "ok") { $up = $true }
            } catch { Start-Sleep -Seconds 2 }
        }
        if (-not $up) { throw "The api did not come back healthy." }
    }

    function Scalar {
        param([string]$Sql)
        $raw = (docker compose exec -T db psql -U nexus -d $TargetDb -tAc $Sql 2>&1 | Out-String)
        $lines = @($raw -split "`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne "" })
        if ($lines.Count -eq 0) { return "" }
        return $lines[$lines.Count - 1]
    }

    Write-Host ""
    Write-Host "Restored state ($TargetDb)" -ForegroundColor Cyan
    $rows = @(
        "alembic      : $(Scalar 'select version_num from alembic_version;')"
        "versions 17  : $(Scalar "select string_agg('v' || version || ':' || status, ', ' order by version) from plan_versions where project_id = 17;")"
        "tasks 17     : $(Scalar "select count(*) || ' tasks, ' || count(*) filter (where start is not null) || ' dated' from tasks where project_id = 17;")"
        "changes 17   : $(Scalar 'select count(*) from change_requests where project_id = 17;')"
        "gates 17     : $(Scalar "select count(*) from checkpoints where thread_id like 'project:17:plan:%';") checkpoint rows"
        "open jobs    : $(Scalar "select count(*) from jobs where status in ('queued', 'running');")"
    )
    $rows | ForEach-Object { Write-Host "  $_" }
    Write-Host ""

    if ($live -and -not $NoVerify) {
        & (Join-Path $PSScriptRoot "verify-demo.ps1")
        exit $LASTEXITCODE
    }

    Write-Host "Restore complete." -ForegroundColor Green
    if (-not $live) {
        Write-Host ("Clean up with:  docker compose exec -T db psql -U nexus -d postgres -c 'drop database {0};'" -f $TargetDb)
    }
} finally {
    Pop-Location
}
