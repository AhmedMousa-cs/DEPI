<#
.SYNOPSIS
    Snapshot the NEXUS database into backups/ so a demo project can be restored.

.DESCRIPTION
    Runs pg_dump inside the db container (custom format), copies the file to
    backups/, records a sha256 and a short manifest of the demo project's state,
    then prunes old dumps.

    Approving a plan is irreversible through the API: it writes task dates, closes
    the gate and archives the draft risks. A dump is the only way back.

.PARAMETER Name
    File name for the dump. Default: nexus-<yyyy-MM-dd-HHmm>-pre-demo.dump

.PARAMETER Keep
    How many dumps to keep in backups/. Default 10.

.EXAMPLE
    pwsh scripts/backup-demo.ps1

.EXAMPLE
    pwsh scripts/backup-demo.ps1 -Name nexus-frozen.dump
#>
param(
    [string]$Name = "",
    [int]$Keep = 10
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
    $backupDir = Join-Path $repo "backups"
    New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

    if (-not $Name) {
        $Name = "nexus-{0}-pre-demo.dump" -f (Get-Date -Format "yyyy-MM-dd-HHmm")
    }
    if (-not $Name.EndsWith(".dump")) { $Name = "$Name.dump" }

    Write-Host ""
    Write-Host "NEXUS database snapshot" -ForegroundColor Cyan

    docker compose up -d db | Out-Null
    $healthy = $false
    for ($i = 0; $i -lt 30 -and -not $healthy; $i++) {
        $status = (docker compose ps db --format "{{.Health}}" 2>&1 | Out-String).Trim()
        if ($status -eq "healthy" -or $status -like "Up*") { $healthy = $true } else { Start-Sleep -Seconds 2 }
    }
    if (-not $healthy) { throw "The db container is not running." }

    $dbId = (docker compose ps -q db | Out-String).Trim()
    if (-not $dbId) { throw "Could not find the db container." }

    $remote = "/tmp/$Name"
    Write-Host "  dumping nexus -> $remote"
    docker compose exec -T db pg_dump -U nexus -d nexus -Fc -f $remote
    if ($LASTEXITCODE -ne 0) { throw "pg_dump failed with exit code $LASTEXITCODE" }

    $local = Join-Path $backupDir $Name
    docker cp "${dbId}:$remote" $local | Out-Null
    docker compose exec -T db rm -f $remote | Out-Null
    if (-not (Test-Path $local)) { throw "The dump was not copied to $local" }

    $file = Get-Item $local
    $sha = (Get-FileHash -Path $local -Algorithm SHA256).Hash

    function Scalar {
        param([string]$Sql)
        $raw = (docker compose exec -T db psql -U nexus -d nexus -tAc $Sql 2>&1 | Out-String)
        $lines = @($raw -split "`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne "" })
        if ($lines.Count -eq 0) { return "" }
        return $lines[$lines.Count - 1]
    }

    $alembic = Scalar "select version_num from alembic_version;"
    $versions = Scalar "select string_agg('v' || version || ':' || status, ', ' order by version) from plan_versions where project_id = 17;"
    $tasks = Scalar "select count(*) || ' tasks, ' || count(*) filter (where start is not null) || ' dated, ' || count(*) filter (where review_status = 'approved') || ' approved' from tasks where project_id = 17;"
    $changes = Scalar "select count(*) from change_requests where project_id = 17;"
    $risks = Scalar "select count(*) from risks r join plan_versions v on v.id = r.plan_version_id where v.project_id = 17 and v.status = 'draft';"
    $gates = Scalar "select count(*) from checkpoints where thread_id like 'project:17:plan:%';"
    $openJobs = Scalar "select count(*) from jobs where status in ('queued', 'running');"

    $manifest = @(
        "dump      : backups/$Name"
        "created   : $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')"
        "size      : $('{0:N2} MB' -f ($file.Length / 1MB))"
        "sha256    : $sha"
        "alembic   : $alembic"
        "project 17: $versions"
        "tasks     : $tasks"
        "changes   : $changes"
        "draft risks: $risks"
        "gate checkpoints: $gates (project:17:plan:*)"
        "open jobs : $openJobs"
    )
    $manifestPath = [IO.Path]::ChangeExtension($local, ".txt")
    $manifest | Set-Content -Path $manifestPath -Encoding UTF8

    Write-Host ""
    $manifest | ForEach-Object { Write-Host "  $_" }
    Write-Host ""

    $old = @(Get-ChildItem $backupDir -Filter "*.dump" | Sort-Object LastWriteTime -Descending | Select-Object -Skip $Keep)
    foreach ($item in $old) {
        $sidecar = [IO.Path]::ChangeExtension($item.FullName, ".txt")
        if (Test-Path $sidecar) { Remove-Item $sidecar -Force }
        Remove-Item $item.FullName -Force
        Write-Host ("  pruned " + $item.Name) -ForegroundColor DarkGray
    }

    Write-Host ("Snapshot ready: {0}" -f $local) -ForegroundColor Green
    Write-Host ("Restore with:  pwsh scripts/restore-demo.ps1 -Dump '{0}'" -f $local)
} finally {
    Pop-Location
}
