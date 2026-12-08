#Requires -Version 5.1
<#
.SYNOPSIS
    restart_vollen_studio.ps1 - stop Vollen Studio and start it again.

.DESCRIPTION
    This script is started by Vollen Studio itself, when the operator asks
    for a restart in Settings. It waits a moment, so that the answer to
    the request reaches the phone, then it stops this computer and starts
    it again with the same STUDIO_MAC_* environment it was given.

    It never stops a picture that is being made: the request that starts
    this script is refused while the studio is busy.
#>
[CmdletBinding()]
param(
    [Nullable[int]] $Port = $null,
    [string] $DataRoot = "",
    [switch] $NoBrowser
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

#: How long this computer waits before it stops itself.
$RestartWaitSeconds = 1

Start-Sleep -Seconds $RestartWaitSeconds

$stopArgs = @()
if ($DataRoot) {
    $stopArgs = @("-DataRoot", $DataRoot)
}
& (Join-Path $ScriptDir "stop_vollen_studio.ps1") @stopArgs

$currentPort = if ($PSBoundParameters.ContainsKey("Port")) { "$Port" } elseif ($env:STUDIO_MAC_PORT) { $env:STUDIO_MAC_PORT } else { "8189" }
$startArgs = @("-Port", $currentPort)
if ($DataRoot) {
    $startArgs = @("-Port", $currentPort, "-DataRoot", $DataRoot)
}
if ($NoBrowser) {
    $startArgs = $startArgs + "-NoBrowser"
}
& (Join-Path $ScriptDir "start_vollen_studio.ps1") @startArgs
