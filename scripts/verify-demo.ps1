<#
.SYNOPSIS
    Read-only pre-flight for the NEXUS demo. No writes, no LLM calls.

.DESCRIPTION
    Checks the stack (api, alembic head, worker, frontend), the PM login, the demo
    project's plan-review state, its target end date and milestone, whether the
    draft was built from the current project dates, the computed decision options,
    the supervisor API, the PDF export, the portfolio risk summary and today's LLM
    token spend. Prints one PASS/FAIL line per check and exits 1 if anything fails,
    so it can gate the demo.

    Every check is a GET except the login and the read-only decision-options
    computation. Approving or rejecting a plan is the demo itself - this script
    never writes a draft, decision or event, and never calls the LLM (the
    supervisor route is verified from the OpenAPI schema, not by generating a
    recommendation).

.PARAMETER ProjectId
    The project whose plan-review state is checked. Default 17.

.PARAMETER ExpectGate
    The gate state the project should be in. Default waiting_for_pm (a frozen
    draft that is ready for the demo click).

.EXAMPLE
    pwsh scripts/verify-demo.ps1

.EXAMPLE
    # a project that is already approved and running
    pwsh scripts/verify-demo.ps1 -ProjectId 18 -ExpectGate completed -ExpectDated 21
#>
param(
    [string]$ApiBase = "http://localhost:8000",
    [string]$FrontendBase = "http://localhost:5500",
    [int]$ProjectId = 17,
    [string]$Email = "pm@nexus.test",
    [string]$Password = "pm12345",
    [string]$ExpectGate = "waiting_for_pm",
    [int]$ExpectDated = 0,
    [int]$ExpectChanges = 0,
    [int]$DailyTokenBudget = 200000
)

$ErrorActionPreference = "Stop"
$script:failures = 0
$script:total = 0

function Write-Check {
    param([bool]$Ok, [string]$Label, [string]$Detail)
    $script:total++
    if ($Ok) {
        Write-Host ("  [pass] {0,-30} {1}" -f $Label, $Detail) -ForegroundColor Green
    } else {
        $script:failures++
        Write-Host ("  [FAIL] {0,-30} {1}" -f $Label, $Detail) -ForegroundColor Red
    }
}

function Get-Json {
    param([string]$Uri, [hashtable]$Headers = @{})
    $resp = Invoke-WebRequest -Uri $Uri -Headers $Headers -UseBasicParsing -TimeoutSec 60
    return ($resp.Content | ConvertFrom-Json)
}

function Test-Compose {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { return $false }
    $null = docker compose ps 2>&1
    return ($LASTEXITCODE -eq 0)
}

Write-Host ""
Write-Host "NEXUS demo pre-flight" -ForegroundColor Cyan
Write-Host ("  api={0}  web={1}  project={2}  expect gate={3}" -f $ApiBase, $FrontendBase, $ProjectId, $ExpectGate)
Write-Host ""

Write-Host "Services"
try {
    $health = Invoke-RestMethod -Uri "$ApiBase/health" -TimeoutSec 15
    Write-Check ($health.status -eq "ok") "api /health" $health.status
} catch {
    Write-Check $false "api /health" $_.Exception.Message
}

try {
    $web = Invoke-WebRequest -Uri $FrontendBase -UseBasicParsing -TimeoutSec 15
    Write-Check ($web.StatusCode -eq 200) "frontend" $web.StatusCode
} catch {
    Write-Check $false "frontend" $_.Exception.Message
}

$repo = Split-Path -Parent $PSScriptRoot
if (Test-Compose) {
    Push-Location $repo
    try {
        $alembic = (docker compose exec -T api alembic current 2>&1 | Out-String)
        $heads = @($alembic -split "`n" | Where-Object { $_ -match "\(head\)" })
        Write-Check ($heads.Count -eq 1) "alembic single head" ($heads -join " | ").Trim()

        $worker = (docker compose ps worker --format "{{.Status}}" 2>&1 | Out-String).Trim()
        Write-Check ($worker -like "Up*") "worker" $worker

        $sql = "select coalesce(sum(total_tokens),0) from agent_runs where created_at >= current_date;"
        $raw = (docker compose exec -T db psql -U nexus -d nexus -tAc $sql 2>&1 | Out-String)
        $used = 0
        $parsed = $false
        foreach ($line in ($raw -split "`n")) {
            $trimmed = $line.Trim()
            if ($trimmed -match "^\d+$") { $used = [int]$trimmed; $parsed = $true }
        }
        if ($parsed) {
            Write-Check ($used -lt $DailyTokenBudget) "token headroom today" ("{0:N0} / {1:N0}" -f $used, $DailyTokenBudget)
        } else {
            Write-Check $false "token headroom today" "could not read agent_runs"
        }
    } finally {
        Pop-Location
    }
} else {
    Write-Host "  [skip] docker compose not available here (alembic, worker, tokens)" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Authentication"
$token = $null
try {
    $login = Invoke-RestMethod -Method Post -Uri "$ApiBase/auth/login" -ContentType "application/json" `
        -Body (@{ email = $Email; password = $Password } | ConvertTo-Json) -TimeoutSec 30
    $token = $login.access_token
    Write-Check ([bool]$token) "pm login" $Email
} catch {
    Write-Check $false "pm login" $_.Exception.Message
}

if (-not $token) {
    Write-Host ""
    Write-Host "Cannot continue without a token." -ForegroundColor Red
    exit 1
}
$H = @{ Authorization = "Bearer $token" }

Write-Host ""
Write-Host "Project $ProjectId - plan review"
try {
    $versions = Get-Json "$ApiBase/projects/$ProjectId/plan/versions" $H
    $draft = @($versions | Where-Object { $_.status -eq "draft" } | Sort-Object version -Descending)
    $hasDraft = $draft.Count -gt 0
    if ($hasDraft) {
        $v = $draft[0].version
        Write-Check $true "latest draft version" ("v{0} of {1}" -f $v, @($versions).Count)
    } else {
        Write-Check $false "latest draft version" "no draft (nothing to approve)"
        $v = $null
    }

    if ($hasDraft) {
        $gate = Get-Json "$ApiBase/projects/$ProjectId/plan/versions/$v/gate" $H
        Write-Check ($gate.state -eq $ExpectGate) "gate state" ("{0} (expected {1})" -f $gate.state, $ExpectGate)

        $detail = Get-Json "$ApiBase/projects/$ProjectId/plan/versions/$v" $H
        $warnings = @($detail.warnings).Count
        Write-Check ($warnings -eq 0) "warnings to acknowledge" $warnings

        $risks = @($detail.risks).Count
        Write-Check ($risks -gt 0) "review risks stored" $risks

        $review = $detail.snapshot.review
        Write-Check ($review.source -eq "agent4") "review source" ("{0} / {1} / {2}" -f $review.source, $review.verdict, $review.confidence)
    }
} catch {
    Write-Check $false "plan versions" $_.Exception.Message
}

try {
    $tasks = @(Get-Json "$ApiBase/projects/$ProjectId/tasks" $H)
    $dated = @($tasks | Where-Object { $_.start }).Count
    $approved = @($tasks | Where-Object { $_.review_status -eq "approved" }).Count
    Write-Check ($tasks.Count -gt 0) "tasks" $tasks.Count
    Write-Check ($approved -eq $tasks.Count) "tasks approved" ("{0}/{1}" -f $approved, $tasks.Count)
    Write-Check ($dated -eq $ExpectDated) "task dates written" ("{0} (expected {1})" -f $dated, $ExpectDated)
} catch {
    Write-Check $false "tasks" $_.Exception.Message
}

try {
    $changes = @(Get-Json "$ApiBase/projects/$ProjectId/changes" $H)
    Write-Check ($changes.Count -eq $ExpectChanges) "change requests" ("{0} (expected {1})" -f $changes.Count, $ExpectChanges)
} catch {
    Write-Check $false "change requests" $_.Exception.Message
}

try {
    $jobs = @(Get-Json "$ApiBase/projects/$ProjectId/jobs" $H)
    $open = @($jobs | Where-Object { $_.status -eq "queued" -or $_.status -eq "running" }).Count
    Write-Check ($open -eq 0) "open jobs" $open
} catch {
    Write-Check $false "open jobs" $_.Exception.Message
}

Write-Host ""
Write-Host "Project $ProjectId - demo controls"
try {
    $project = Get-Json "$ApiBase/projects/$ProjectId" $H
    $end = if ($project.end_date) { $project.end_date } else { "not set" }
    Write-Check ([bool]$project.end_date) "target end date" $end
} catch {
    Write-Check $false "target end date" $_.Exception.Message
}

try {
    if (-not $detail) { throw "no draft detail" }
    $snapProject = $detail.snapshot.project
    $sameDates = ([string]$snapProject.start_date -eq [string]$project.start_date) -and
                 ([string]$snapProject.end_date -eq [string]$project.end_date)
    Write-Check $sameDates "draft dates match project" ("draft {0}..{1} vs project {2}..{3}" -f
        $snapProject.start_date, $snapProject.end_date, $project.start_date, $project.end_date)
} catch {
    Write-Check $false "draft dates match project" $_.Exception.Message
}

try {
    $milestones = @(Get-Json "$ApiBase/projects/$ProjectId/milestones" $H)
    $withDue = @($milestones | Where-Object { $_.due_date }).Count
    Write-Check ($withDue -gt 0) "milestones with a due date" ("{0} of {1}" -f $withDue, $milestones.Count)
} catch {
    Write-Check $false "milestones with a due date" $_.Exception.Message
}

try {
    $optionsBody = @{ context_type = "general"; summary = "pre-flight" } | ConvertTo-Json
    $optionsRes = Invoke-RestMethod -Method Post -Uri "$ApiBase/projects/$ProjectId/decisions/options" `
        -Headers $H -ContentType "application/json" -Body $optionsBody -TimeoutSec 60
    $options = @($optionsRes.options)
    $feasible = @($options | Where-Object { $_.feasible }).Count
    Write-Check (($options.Count -eq 4) -and ($feasible -ge 3)) "decision options" ("{0} options, {1} feasible" -f $options.Count, $feasible)
} catch {
    Write-Check $false "decision options" $_.Exception.Message
}

Write-Host ""
Write-Host "Portfolio"
try {
    $pf = Get-Json "$ApiBase/portfolio/risks" $H
    $s = $pf.summary
    $sum = [int]$s.critical + [int]$s.high + [int]$s.medium + [int]$s.low
    Write-Check ($sum -eq [int]$s.total) "risk chips add up" ("{0} = {1}c + {2}h + {3}m + {4}l" -f $s.total, $s.critical, $s.high, $s.medium, $s.low)
} catch {
    Write-Check $false "portfolio risks" $_.Exception.Message
}

Write-Host ""
Write-Host "Supervisor"
try {
    $openapi = Get-Json "$ApiBase/openapi.json"
    $paths = @($openapi.paths.PSObject.Properties.Name)
    $hasSupervisor = $paths -contains "/supervisor/recommendations"
    Write-Check $hasSupervisor "recommendations route" "/supervisor/recommendations"
} catch {
    Write-Check $false "recommendations route" $_.Exception.Message
}

Write-Host ""
Write-Host "Exports"
$tmp = Join-Path $env:TEMP ("nexus-verify-{0}.pdf" -f $ProjectId)
try {
    Invoke-WebRequest -Uri "$ApiBase/projects/$ProjectId/report.pdf" -Headers $H -OutFile $tmp -UseBasicParsing -TimeoutSec 120
    $bytes = [IO.File]::ReadAllBytes($tmp)
    $magic = [Text.Encoding]::ASCII.GetString($bytes, 0, 5)
    Write-Check ($magic -eq "%PDF-") "PDF export" ("{0:N1} KB" -f ($bytes.Length / 1KB))
} catch {
    Write-Check $false "PDF export" $_.Exception.Message
} finally {
    if (Test-Path $tmp) { Remove-Item $tmp -Force }
}

Write-Host ""
if ($script:failures -eq 0) {
    Write-Host ("READY - {0}/{0} checks passed" -f $script:total) -ForegroundColor Green
    exit 0
}
Write-Host ("NOT READY - {0} of {1} checks failed" -f $script:failures, $script:total) -ForegroundColor Red
exit 1
