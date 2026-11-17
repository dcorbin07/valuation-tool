# exam_mode.ps1 - pause, resume or check every scheduled task that could pop up a window.
#
#   EXAM_MODE_START.bat  runs  -Mode Pause   (before an exam)
#   EXAM_MODE_END.bat    runs  -Mode Resume  (after the exam)
#   EXAM_MODE_CHECK.bat  runs  -Mode Check   (read-only; changes nothing)
#
# What it pauses: EVERY scheduled task outside Windows' own \Microsoft\ folder - your project
# tasks (Valquo, On The Steps, the day-trade scanner, the options bot) and any app updaters -
# plus any task anywhere that runs a script from your user folder. Windows' own maintenance
# tasks are left alone; they run hidden.
#
# Every task it pauses is written to exam_mode_paused_tasks.log next to this script BEFORE it
# is paused, so EXAM_MODE_END.bat turns back on exactly those and nothing else.
param(
    [ValidateSet('Pause', 'Resume', 'Check')]
    [string]$Mode = 'Check'
)

$ErrorActionPreference = 'Continue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$stateFile = Join-Path $here 'exam_mode_paused_tasks.log'

# The tasks the project folders install, read from their own setup/install .bat files.
$known = [ordered]@{
    'ValuationToolAutoPush'       = 'Valquo nightly save to GitHub (8:00 PM)'
    'ValquoSyncCheckout'          = 'Valquo folder sync (7:30 PM)'
    'ValquoDriftCheck'            = 'Valquo drift check (8:30 PM)'
    'ValuationToolBackup'         = 'Valquo backup (every 6 hours)'
    'HotStocksDailyScan'          = 'Hot stocks scan (6:00 AM)'
    'Porkbelly Daily GitHub Push' = 'Options bot daily push'
    'OnTheSteps-Pipeline'         = 'On The Steps pipeline (every 3 hours)'
    'OnTheSteps-Signups'          = 'On The Steps signup check (every 5 minutes)'
    'OnTheSteps-Backup'           = 'On The Steps backup (11:30 PM)'
    'daytrade-scanner'            = 'Day-trade scanner (every 15 minutes, weekdays)'
}

$scriptish = '\.(bat|cmd|ps1|vbs|py)\b|powershell|pwsh|cmd\.exe|python|wscript|cscript'

function Get-Id($t) { return ($t.TaskPath + $t.TaskName) }

function Get-ActionText($t) {
    $parts = @()
    foreach ($a in @($t.Actions)) {
        $exe = ''
        $arg = ''
        if ($a.PSObject.Properties['Execute']) { $exe = [string]$a.Execute }
        if ($a.PSObject.Properties['Arguments']) { $arg = [string]$a.Arguments }
        $parts += (($exe + ' ' + $arg).Trim())
    }
    return ($parts -join ' ; ')
}

# Every task outside \Microsoft\, plus any \Microsoft\ task that runs something from the user folder.
function Get-Candidates {
    $userRoot = [string]$env:USERPROFILE
    $out = @()
    foreach ($t in @(Get-ScheduledTask -ErrorAction SilentlyContinue)) {
        $thirdParty = -not ($t.TaskPath -like '\Microsoft\*')
        $userScript = $false
        if ((-not $thirdParty) -and $userRoot) {
            $userScript = ((Get-ActionText $t).ToLower().Contains($userRoot.ToLower()))
        }
        if ($thirdParty -or $userScript) { $out += $t }
    }
    return $out
}

function Show-StartupItems {
    $pattern = '\.(bat|cmd|ps1|vbs|py)\b|powershell|pwsh|cmd\.exe|python|wscript|cscript'
    $items = @(Get-CimInstance Win32_StartupCommand -ErrorAction SilentlyContinue |
               Where-Object { $_.Command -match $pattern })
    if ($items.Count -eq 0) {
        Write-Host '  No sign-in startup item runs a script or a console program.' -ForegroundColor Green
    } else {
        Write-Host '  These start when you sign in and COULD open a window:' -ForegroundColor Yellow
        foreach ($i in $items) {
            Write-Host ('    ' + $i.Name + '  ->  ' + $i.Command) -ForegroundColor Yellow
        }
        Write-Host '  This script does not change them. Turn them off in Settings > Apps > Startup,' -ForegroundColor Yellow
        Write-Host '  or just do not restart or sign out of the PC before the exam.' -ForegroundColor Yellow
    }
}

function Show-Verdict {
    Write-Host ''
    Write-Host 'Your project tasks:' -ForegroundColor Cyan
    $byName = @{}
    foreach ($t in @(Get-ScheduledTask -ErrorAction SilentlyContinue)) { $byName[$t.TaskName] = $t }
    foreach ($k in $known.Keys) {
        if ($byName.ContainsKey($k)) {
            $s = [string]$byName[$k].State
            $c = 'Green'
            if ($s -ne 'Disabled') { $c = 'Red' }
            Write-Host ('  {0,-28} {1,-9} {2}' -f $k, $s, $known[$k]) -ForegroundColor $c
        } else {
            Write-Host ('  {0,-28} {1,-9} {2}' -f $k, 'not here', $known[$k]) -ForegroundColor DarkGray
        }
    }
    Write-Host ''
    Write-Host 'Sign-in startup items:' -ForegroundColor Cyan
    Show-StartupItems

    $on = @(Get-Candidates | Where-Object { $_.State -ne 'Disabled' })
    Write-Host ''
    if ($on.Count -eq 0) {
        Write-Host '============================================================' -ForegroundColor Green
        Write-Host ' ALL CLEAR: no scheduled task outside Windows itself can run.' -ForegroundColor Green
        Write-Host '============================================================' -ForegroundColor Green
    } else {
        Write-Host '============================================================' -ForegroundColor Red
        Write-Host (' NOT CLEAR: ' + $on.Count + ' task(s) can still run. Screenshot this.') -ForegroundColor Red
        foreach ($t in $on) {
            Write-Host ('   ' + (Get-Id $t) + '  [' + $t.State + ']  ' + (Get-ActionText $t)) -ForegroundColor Red
        }
        Write-Host '============================================================' -ForegroundColor Red
    }
}

function Invoke-Pause {
    Write-Host ''
    Write-Host 'EXAM MODE: pausing scheduled tasks...' -ForegroundColor Cyan
    $already = @()
    if (Test-Path $stateFile) {
        $already = @(Get-Content $stateFile | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' })
    }
    $n = 0
    foreach ($t in @(Get-Candidates)) {
        if ($t.State -eq 'Disabled') { continue }
        $id = Get-Id $t
        # Recorded BEFORE it is paused, so EXAM_MODE_END can always find it.
        if ($already -notcontains $id) {
            Add-Content -Path $stateFile -Value $id -Encoding UTF8
            $already += $id
        }
        try {
            # A RUNNING script task (a .bat mid-run) is stopped so its window closes. A running
            # app process (Acer, CyberLink, Norton...) is left alone: it is already open in the
            # background, and pausing its task is what stops it starting again.
            if ($t.State -eq 'Running' -and ((Get-ActionText $t) -match $scriptish)) {
                Stop-ScheduledTask -TaskPath $t.TaskPath -TaskName $t.TaskName -ErrorAction SilentlyContinue
            }
            Disable-ScheduledTask -TaskPath $t.TaskPath -TaskName $t.TaskName -ErrorAction Stop | Out-Null
            Write-Host ('  paused   ' + $id) -ForegroundColor Green
            $n++
        } catch {
            Write-Host ('  FAILED   ' + $id + '  (' + $_.Exception.Message + ')') -ForegroundColor Red
        }
    }
    Write-Host ''
    Write-Host ('Paused ' + $n + ' task(s) on this run. The list is in ' + $stateFile)
    Show-Verdict
    Write-Host ''
    Write-Host 'After the exam, run EXAM_MODE_END.bat to turn exactly these back on.' -ForegroundColor Cyan
}

function Invoke-Resume {
    Write-Host ''
    Write-Host 'EXAM MODE END: turning back on the tasks EXAM_MODE_START paused...' -ForegroundColor Cyan
    if (-not (Test-Path $stateFile)) {
        Write-Host '  Nothing to resume: there is no paused-task list next to this script.' -ForegroundColor Yellow
        return
    }
    $ids = @(Get-Content $stateFile | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' } | Select-Object -Unique)
    $fail = 0
    foreach ($id in $ids) {
        $i = $id.LastIndexOf('\')
        if ($i -lt 0) { continue }
        $path = $id.Substring(0, $i + 1)
        $name = $id.Substring($i + 1)
        $t = Get-ScheduledTask -TaskPath $path -TaskName $name -ErrorAction SilentlyContinue
        if (-not $t) {
            Write-Host ('  gone     ' + $id + '  (no longer exists, skipped)') -ForegroundColor DarkGray
            continue
        }
        try {
            Enable-ScheduledTask -TaskPath $path -TaskName $name -ErrorAction Stop | Out-Null
            Write-Host ('  resumed  ' + $id) -ForegroundColor Green
        } catch {
            Write-Host ('  FAILED   ' + $id + '  (' + $_.Exception.Message + ')') -ForegroundColor Red
            $fail++
        }
    }
    Write-Host ''
    if ($fail -eq 0) {
        $stamp = Get-Date -Format 'yyyy-MM-dd_HHmm'
        Rename-Item -Path $stateFile -NewName ('exam_mode_resumed_' + $stamp + '.log')
        Write-Host 'Done. Every paused task is back on.' -ForegroundColor Green
    } else {
        Write-Host ('Done, but ' + $fail + ' task(s) failed. The list was kept so you can run this again.') -ForegroundColor Red
    }
}

function Invoke-Check {
    Write-Host ''
    Write-Host 'CHECK, read-only: every scheduled task on this PC outside Windows itself' -ForegroundColor Cyan
    foreach ($t in @(Get-Candidates | Sort-Object TaskPath, TaskName)) {
        $c = 'Green'
        if ($t.State -ne 'Disabled') { $c = 'Yellow' }
        Write-Host ('  [{0,-8}] {1}' -f $t.State, (Get-Id $t)) -ForegroundColor $c
        Write-Host ('             runs: ' + (Get-ActionText $t)) -ForegroundColor DarkGray
    }
    Write-Host ''
    if (Test-Path $stateFile) {
        Write-Host 'Exam mode is ON: a paused-task list exists, and EXAM_MODE_END.bat restores it.' -ForegroundColor Cyan
    } else {
        Write-Host 'Exam mode is OFF: no paused-task list exists.' -ForegroundColor Cyan
    }
    Show-Verdict
}

switch ($Mode) {
    'Pause'  { Invoke-Pause }
    'Resume' { Invoke-Resume }
    'Check'  { Invoke-Check }
}
Write-Host ''
Read-Host 'Press Enter to close this window'
