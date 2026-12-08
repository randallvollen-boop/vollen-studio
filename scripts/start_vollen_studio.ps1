#Requires -Version 5.1
<#
.SYNOPSIS
    start_vollen_studio.ps1 - start Vollen Studio on this computer.

.DESCRIPTION
    One uvicorn worker on 127.0.0.1:8189, in front of the ComfyUI that is
    already running on 127.0.0.1:8188. This script binds loopback only,
    NEVER starts ComfyUI and NEVER downloads a model: the operator starts
    ComfyUI by hand.

    The venv is created when it is missing, and the product is installed
    into it when it is not there yet.

    Service keys live in the Windows Credential Manager. The product reads
    them itself when it starts: they are never echoed, never logged and
    never written to a file. That includes the keys of the services that
    carry a key and have no connector of their own: they are read into
    the environment of the process, and the studio waits for the day it
    can use them.

.PARAMETER Port
    The port to listen on. 8189 by default.

.PARAMETER DataRoot
    Where the product keeps its data. %LOCALAPPDATA%\VollenStudio by
    default; STUDIO_MAC_DATA_ROOT wins when it is set.

.PARAMETER ComfyUrl
    The address of the ComfyUI that draws the pictures.

.PARAMETER NoBrowser
    Do not open the browser when the product answers.
#>
[CmdletBinding()]
param(
    [Nullable[int]] $Port = $null,
    [string] $DataRoot = "",
    [string] $ComfyUrl = "",
    [switch] $NoBrowser
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectDir = Split-Path -Parent $ScriptDir

#: The address the product listens on. Loopback only, always.
$Loopback = "127.0.0.1"

#: How long the product gets to answer /api/health before it is stopped.
$StartWaitSeconds = 60

function Write-Note([string] $Text) {
    Write-Host $Text
}

function Fail([string] $Text) {
    Write-Error $Text
    exit 1
}

function Find-Python {
    <#
        The Python 3.12 of this machine, or nothing.
        The launcher of the Python installer is asked first, because it
        is the one that knows about the versions that are installed.
    #>
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) {
        try {
            $found = & py -3.12 -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $found) {
                return ([string] $found[0]).Trim()
            }
        } catch {
            # The launcher is there but says no: try the names below.
        }
    }
    foreach ($name in @("python3.12", "python")) {
        $command = Get-Command $name -ErrorAction SilentlyContinue
        if ($command) {
            return $command.Source
        }
    }
    return $null
}

function Test-PortInUse([int] $PortNumber) {
    <#
        Whether something already holds the port. A connection that is
        refused means the port is free.
    #>
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $client.Connect($Loopback, $PortNumber)
        $client.Close()
        return $true
    } catch {
        return $false
    }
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

$Runtime = Join-Path $DataRoot "runtime"
$Logs = Join-Path $DataRoot "logs"
$LogFile = Join-Path $Logs "errors.log"
$OutFile = Join-Path $Logs "uvicorn.out.log"
$PidFile = Join-Path $Runtime "studio-mac.pid"
$Venv = Join-Path $DataRoot "venv"
$PythonExe = Join-Path $Venv "Scripts\python.exe"

New-Item -ItemType Directory -Force -Path $Runtime | Out-Null
New-Item -ItemType Directory -Force -Path $Logs | Out-Null

# ---------------------------------------------------------------------------
# (b) Is it already running?
# ---------------------------------------------------------------------------

if (Test-Path $PidFile) {
    $running = ([string] (Get-Content $PidFile -Raw)).Trim()
    if ($running -match '^\d+$') {
        $command = Get-CommandLine ([int] $running)
        if ($command -and ($command -like "*studio_mac.app:app*" -or $command -like "*studio_mac*")) {
            Write-Note "already running at http://$($Loopback):$Port/"
            exit 0
        }
    }
}

# ---------------------------------------------------------------------------
# (c) Is the port free?
# ---------------------------------------------------------------------------

if (Test-PortInUse $Port) {
    Fail "port $Port is already in use by another process"
}

# ---------------------------------------------------------------------------
# (d) The venv
# ---------------------------------------------------------------------------

if (-not (Test-Path $PythonExe)) {
    $base = Find-Python
    if (-not $base) {
        Fail "Python 3.12 is not installed and the venv is missing: $Venv"
    }
    & $base -m venv $Venv
    if ($LASTEXITCODE -ne 0) {
        Fail "could not create the venv at $Venv"
    }
}

# Check from the project folder: from the repo root, the project folder
# itself would shadow the package of the same name.
$installed = $false
Push-Location $ProjectDir
try {
    & $PythonExe -c "import studio_mac.app" 2>$null
    if ($LASTEXITCODE -eq 0) {
        $installed = $true
    }
} finally {
    Pop-Location
}

if (-not $installed) {
    & $PythonExe -m pip install --disable-pip-version-check -e $ProjectDir
    if ($LASTEXITCODE -ne 0) {
        Fail "could not install Vollen Studio into the venv at $Venv"
    }
}

# ---------------------------------------------------------------------------
# (e) The switches
# ---------------------------------------------------------------------------
#
# The on/off switches (no secrets) live in one env file, one NAME=value per
# line. The file is <data root>\connectors.env, and it is always there: the
# pointer that used to say where it lives is not read any more.
#
# The file is READ AS DATA, never run as a script: every line is split at
# its first `=` and only the STUDIO_MAC_* names below are read. A name that
# is not on this list is ignored, and a value may never hold a key.
#
# The list below is exactly the names the settings may write
# (studio_mac/config.py, RUNTIME_FIELDS). A name that the settings write
# and this list does not name would never reach a clean start.

$SwitchNames = @(
    "STUDIO_MAC_COMFY_AUTH_HEADER",
    "STUDIO_MAC_COMFY_ENABLED",
    "STUDIO_MAC_COMFY_MODELS_ROOT",
    "STUDIO_MAC_COMFY_OUTPUT_ROOT",
    "STUDIO_MAC_COMFY_OWNED_OUTPUT_ROOT",
    "STUDIO_MAC_COMFY_URL",
    "STUDIO_MAC_DISK_FLOOR_GB",
    "STUDIO_MAC_GEMINI_IMAGE_ENABLED",
    "STUDIO_MAC_GEMINI_IMAGE_MODEL",
    "STUDIO_MAC_GEMINI_IMAGE_TIMEOUT_S",
    "STUDIO_MAC_GEMINI_IMAGE_URL",
    "STUDIO_MAC_IMPORT_ALLOW_HOSTS",
    "STUDIO_MAC_META_MUSE_ENABLED",
    "STUDIO_MAC_META_MUSE_MODEL",
    "STUDIO_MAC_META_MUSE_TIMEOUT_S",
    "STUDIO_MAC_META_MUSE_URL",
    "STUDIO_MAC_MINIMAX_DESCRIBE_ENABLED",
    "STUDIO_MAC_MINIMAX_DESCRIBE_MODEL",
    "STUDIO_MAC_MINIMAX_DESCRIBE_TIMEOUT_S",
    "STUDIO_MAC_MINIMAX_DESCRIBE_URL",
    "STUDIO_MAC_MINIMAX_IMAGE_ENABLED",
    "STUDIO_MAC_MINIMAX_IMAGE_MODEL",
    "STUDIO_MAC_MINIMAX_IMAGE_TIMEOUT_S",
    "STUDIO_MAC_MINIMAX_IMAGE_URL",
    "STUDIO_MAC_MODEL_PROFILE",
    "STUDIO_MAC_QUEUE_LIMIT",
    "STUDIO_MAC_SEEDANCE_ENABLED",
    "STUDIO_MAC_SEEDANCE_MODEL",
    "STUDIO_MAC_SEEDANCE_TIMEOUT_S",
    "STUDIO_MAC_SEEDANCE_URL",
    "STUDIO_MAC_XAI_GROK_ENABLED",
    "STUDIO_MAC_XAI_GROK_MODEL",
    "STUDIO_MAC_XAI_GROK_TIMEOUT_S",
    "STUDIO_MAC_XAI_GROK_URL",
    "STUDIO_MAC_VENICE_ENABLED",
    "STUDIO_MAC_OPENAI_ENABLED"
)

$PointerFile = Join-Path $Runtime "config-location"
$Switches = Join-Path $DataRoot "connectors.env"
if (Test-Path $PointerFile) {
    Write-Warning "$PointerFile is no longer read; the settings file is $Switches"
}

if (Test-Path $Switches) {
    foreach ($line in (Get-Content $Switches)) {
        if (-not $line -or $line.StartsWith("#")) {
            continue
        }
        $index = $line.IndexOf("=")
        if ($index -lt 1) {
            continue
        }
        $name = $line.Substring(0, $index)
        $value = $line.Substring($index + 1)
        if ($SwitchNames -contains $name) {
            Set-Item -Path "env:$name" -Value $value
        }
    }
}

# ---------------------------------------------------------------------------
# (f) Start
# ---------------------------------------------------------------------------

$env:STUDIO_MAC_DATA_ROOT = $DataRoot
if ($PSBoundParameters.ContainsKey("Port")) {
    $env:STUDIO_MAC_PORT = "$Port"
} elseif (-not $env:STUDIO_MAC_PORT) {
    $env:STUDIO_MAC_PORT = "8189"
}
if (-not $PSBoundParameters.ContainsKey("ComfyUrl")) {
    $ComfyUrl = $env:STUDIO_MAC_COMFY_URL
}
if (-not $ComfyUrl) { $ComfyUrl = "http://127.0.0.1:8188" }
$env:STUDIO_MAC_HOST = $Loopback
$env:STUDIO_MAC_COMFY_URL = $ComfyUrl
$Port = [int] $env:STUDIO_MAC_PORT

$Arguments = @(
    "-m", "uvicorn", "studio_mac.app:app",
    "--host", $Loopback,
    "--port", "$Port",
    "--workers", "1",
    "--timeout-keep-alive", "75",
    "--no-access-log",
    "--log-level", "error"
)

$process = Start-Process `
    -FilePath $PythonExe `
    -ArgumentList $Arguments `
    -WorkingDirectory $ProjectDir `
    -RedirectStandardOutput $OutFile `
    -RedirectStandardError $LogFile `
    -WindowStyle Hidden `
    -PassThru

Set-Content -Path $PidFile -Value $process.Id -Encoding ascii

# ---------------------------------------------------------------------------
# (g) Wait for /api/health
# ---------------------------------------------------------------------------
#
# The wait is bounded by the clock, not by a loop counter: a slow answer
# must not stretch the 60 seconds into minutes.

$deadline = (Get-Date).AddSeconds($StartWaitSeconds)
$answered = $false
while ((Get-Date) -lt $deadline) {
    try {
        $answer = Invoke-WebRequest -Uri "http://$($Loopback):$Port/api/health" -UseBasicParsing -TimeoutSec 5
        if ($answer.StatusCode -eq 200) {
            $answered = $true
            break
        }
    } catch {
        # Not yet: the product is still starting.
    }
    if ($process.HasExited) {
        break
    }
    Start-Sleep -Seconds 1
}

if (-not $answered) {
    try {
        Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
    } catch {
        # The process is already gone.
    }
    Remove-Item $PidFile -ErrorAction SilentlyContinue
    if (Test-Path $LogFile) {
        Write-Error "--- last 20 lines of $LogFile ---"
        Get-Content $LogFile -Tail 20 | ForEach-Object { Write-Error $_ }
    }
    Fail "Vollen Studio did not answer /api/health within $StartWaitSeconds seconds"
}

if (-not $NoBrowser) {
    Start-Process "http://$($Loopback):$Port/"
}

Write-Note "Vollen Studio: http://$($Loopback):$Port/"
