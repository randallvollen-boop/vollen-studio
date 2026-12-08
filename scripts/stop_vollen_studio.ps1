#Requires -Version 5.1
<#
.SYNOPSIS
    stop_vollen_studio.ps1 - stop Vollen Studio on this computer.

.DESCRIPTION
    Only the PID in the PID file is stopped, and only after its command
    line has been checked: this script never stops a process it cannot
    prove is our uvicorn, and it never uses a broad "stop every python".

    The product is asked to stop first and is killed only when it is
    still alive after the grace period.
#>
[CmdletBinding()]
param(
    [string] $DataRoot = ""
)

$ErrorActionPreference = "Stop"

#: How long the process gets to exit before it is killed.
$StopGraceSeconds = 15

function Fail([string] $Text) {
    Write-Error $Text
    exit 1
}

function Get-CommandLine([int] $ProcessId) {
    <#
        The command line of a process, or an empty string. It is what
        tells our uvicorn apart from a process that took its place.
    #>
    try {
        $item = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId=$ProcessId" -ErrorAction Stop
        if ($item -and $item.CommandLine) {
            return [string] $item.CommandLine
        }
    } catch {
        # The process is gone, or the machine will not say.
    }
    return ""
}

# ---------------------------------------------------------------------------
# (a) The paths
# ---------------------------------------------------------------------------

if (-not $DataRoot) {
    if ($env:STUDIO_MAC_DATA_ROOT) {
        $DataRoot = $env:STUDIO_MAC_DATA_ROOT
    } else {
        $DataRoot = Join-Path $env:LOCALAPPDATA "VollenStudio"
    }
}

$PidFile = Join-Path (Join-Path $DataRoot "runtime") "studio-mac.pid"

# ---------------------------------------------------------------------------
# (b) The PID file
# ---------------------------------------------------------------------------

if (-not (Test-Path $PidFile)) {
    Write-Host "not running"
    exit 0
}

$pidText = ([string] (Get-Content $PidFile -Raw)).Trim()
if ($pidText -notmatch '^\d+$') {
    Remove-Item $PidFile -ErrorAction SilentlyContinue
    Write-Host "not running"
    exit 0
}

$TargetPid = [int] $pidText

$process = Get-Process -Id $TargetPid -ErrorAction SilentlyContinue
if (-not $process) {
    Remove-Item $PidFile -ErrorAction SilentlyContinue
    Write-Host "not running"
    exit 0
}

# The PID is alive: it must still be our uvicorn. A reused PID is NOT ours.
$command = Get-CommandLine $TargetPid
if (-not ($command -like "*studio_mac.app:app*" -or $command -like "*studio_mac*")) {
    Fail "process $TargetPid is not Vollen Studio, refusing to stop it"
}

# ---------------------------------------------------------------------------
# (c) Stop first, then kill
# ---------------------------------------------------------------------------

Stop-Process -Id $TargetPid -ErrorAction SilentlyContinue

$waited = 0
while ($waited -lt $StopGraceSeconds) {
    if (-not (Get-Process -Id $TargetPid -ErrorAction SilentlyContinue)) {
        break
    }
    Start-Sleep -Seconds 1
    $waited = $waited + 1
}

if (Get-Process -Id $TargetPid -ErrorAction SilentlyContinue) {
    Stop-Process -Id $TargetPid -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1
}

Remove-Item $PidFile -ErrorAction SilentlyContinue
Write-Host "stopped"
