#Requires -Version 5.1
<#
.SYNOPSIS
    install.ps1 - check the machine, and fetch what is missing.

.DESCRIPTION
    The checker and the downloader of Vollen Studio on Windows.

    It asks ComfyUI what it holds:

    * whether ComfyUI answers at all,
    * which node classes it carries (/object_info), so that the custom
      node packs the graphs need can be named,
    * which model files it holds (/models/<folder>), so that the files
      that are missing can be listed with their address and their
      checksum.

    The list of the node classes and the list of the model files come
    from the product itself (python -m studio_mac.installer manifest),
    so that the installer and the product never disagree.

    With -Download the missing files are fetched into the models folder
    that is named, and every file is checked with Get-FileHash against
    the checksum the product knows. A file whose checksum does not match
    is reported and removed: it is never left behind.

    Nothing here starts ComfyUI and nothing here installs ComfyUI.

.PARAMETER ComfyUrl
    The address of the ComfyUI that is already running.

.PARAMETER ModelsDir
    The models folder of ComfyUI: the folder the files are put into when
    -Download is given. The default is %USERPROFILE%\ComfyUI\models.

.PARAMETER Download
    Fetch the files that are missing.

.PARAMETER SkipComfy
    Only list what the product needs. ComfyUI is not asked at all.
#>
[CmdletBinding()]
param(
    [string] $ComfyUrl = "http://127.0.0.1:8188",
    [string] $ModelsDir = "",
    [switch] $Download,
    [switch] $SkipComfy
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectDir = Split-Path -Parent $ScriptDir

#: The models folder of ComfyUI: where the files are put.
if (-not $ModelsDir) {
    $ModelsDir = Join-Path $env:USERPROFILE "ComfyUI\models"
}

function Write-Note([string] $Text) {
    Write-Host $Text
}

function Write-Warn([string] $Text) {
    Write-Host "warning: $Text" -ForegroundColor Yellow
}

function Fail([string] $Text) {
    Write-Error $Text
    exit 1
}

function Find-Python {
    <#
        The Python 3.12 of this machine, or nothing.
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

function Get-Manifest {
    <#
        What the product needs: the node classes and the model files.
        The venv is created when it is missing, and the product is
        installed into it when it is not there yet.
    #>
    $dataRoot = $env:STUDIO_MAC_DATA_ROOT
    if (-not $dataRoot) {
        $dataRoot = Join-Path $env:LOCALAPPDATA "VollenStudio"
    }
    $venv = Join-Path $dataRoot "venv"
    $python = Join-Path $venv "Scripts\python.exe"
    $script:VenvPython = $python

    if (-not (Test-Path $python)) {
        $base = Find-Python
        if (-not $base) {
            Fail "Python 3.12 is not installed. Install it and run this script again."
        }
        New-Item -ItemType Directory -Force -Path $dataRoot | Out-Null
        & $base -m venv $venv | Out-Host
        if ($LASTEXITCODE -ne 0) {
            Fail "could not create the venv at $venv"
        }
    }

    $installed = $false
    Push-Location $ProjectDir
    try {
        & $python -c "import studio_mac.installer" 2>$null
        if ($LASTEXITCODE -eq 0) {
            $installed = $true
        }
    } finally {
        Pop-Location
    }

    if (-not $installed) {
        Push-Location $ProjectDir
        try {
            # The output of pip is shown, but it is not part of the answer
            # of this function: only the manifest is.
            & $python -m pip install --disable-pip-version-check -e $ProjectDir | Out-Host
        } finally {
            Pop-Location
        }
        if ($LASTEXITCODE -ne 0) {
            Fail "could not install Vollen Studio into the venv at $venv"
        }
    }

    $json = & $python -m studio_mac.installer manifest
    if ($LASTEXITCODE -ne 0) {
        Fail "the product could not say what it needs"
    }
    return ($json -join "`n") | ConvertFrom-Json
}

function Get-ComfyJson([string] $Path) {
    <#
        One answer of ComfyUI, or nothing when ComfyUI does not answer.
    #>
    try {
        return Invoke-RestMethod -Uri "$ComfyUrl$Path" -TimeoutSec 20
    } catch {
        return $null
    }
}

function Format-Size([double] $Bytes) {
    if ($Bytes -ge 1GB) {
        return ("{0:N1} GB" -f ($Bytes / 1GB))
    }
    if ($Bytes -ge 1MB) {
        return ("{0:N0} MB" -f ($Bytes / 1MB))
    }
    return ("{0:N0} bytes" -f $Bytes)
}

function Save-File([string] $Url, [string] $Path) {
    <#
        Fetch one file into its place. The bytes go straight to the disk:
        a model file is too big to be held in memory.
    #>
    try {
        $client = New-Object System.Net.WebClient
        $client.DownloadFile($Url, $Path)
        $client.Dispose()
        return $true
    } catch {
        return $false
    }
}

# ---------------------------------------------------------------------------
# (a) What the product needs
# ---------------------------------------------------------------------------

Write-Note "Vollen Studio - what this machine needs"
$manifest = Get-Manifest

Write-Note "Recommended model set for this machine:"
& $script:VenvPython (Join-Path $ScriptDir "recommend_model.py") | Out-Host
if ($LASTEXITCODE -ne 0) {
    Fail "the model recommendation could not be read"
}

if ($Download) {
    $answer = Read-Host "Download the missing model files? [y/N]"
    if ($answer -notmatch '^(?i:y|yes)$') {
        $Download = $false
        Write-Note "Nothing will be downloaded."
    }
}

# ---------------------------------------------------------------------------
# (b) Is ComfyUI there?
# ---------------------------------------------------------------------------

$nodeClasses = @()
if ($manifest.node_classes) {
    $nodeClasses = @($manifest.node_classes)
}

if ($SkipComfy) {
    Write-Note "ComfyUI was not asked (-SkipComfy)."
} else {
    $stats = Get-ComfyJson "/system_stats"
    if ($null -eq $stats) {
        Fail "ComfyUI does not answer at $ComfyUrl. Start ComfyUI and run this script again."
    }
    Write-Note "ComfyUI answers at $ComfyUrl."

    # The node classes ComfyUI carries.
    $info = Get-ComfyJson "/object_info"
    if ($null -eq $info) {
        Write-Warn "ComfyUI did not answer /object_info: the custom nodes could not be checked."
    } else {
        $carried = @($info.PSObject.Properties.Name)
        $missing = @($nodeClasses | Where-Object { $carried -notcontains $_ })
        if ($missing.Count -eq 0) {
            Write-Note "Every node class the graphs need is there."
        } else {
            Write-Note "These node classes are missing:"
            $packs = @($manifest.custom_node_packs)
            foreach ($name in $missing) {
                $pack = ""
                foreach ($entry in $packs) {
                    if (@($entry.node_classes) -contains $name) {
                        $pack = " (needs $((@($entry.node_classes) -join ', ')))"
                        break
                    }
                }
                Write-Note "  - $name$pack"
            }
            Write-Note "Install the custom node packs that provide them, then restart ComfyUI."
        }
    }
}

# ---------------------------------------------------------------------------
# (c) The model files
# ---------------------------------------------------------------------------

$files = @()
if ($manifest.model_files) {
    $files = @($manifest.model_files)
}

$folders = @{}
foreach ($file in $files) {
    $folder = [string] $file.folder
    if (-not $folders.ContainsKey($folder)) {
        $folders[$folder] = @()
    }
    $folders[$folder] = @($folders[$folder] + $file)
}

$missingFiles = @()
foreach ($folder in ($folders.Keys | Sort-Object)) {
    $held = @()
    if (-not $SkipComfy) {
        $names = Get-ComfyJson "/models/$folder"
        if ($null -ne $names) {
            $held = @($names | ForEach-Object { [string] $_ })
        }
    }
    foreach ($file in $folders[$folder]) {
        if ($held -contains [string] $file.name) {
            continue
        }
        $missingFiles = @($missingFiles + $file)
    }
}

if ($missingFiles.Count -eq 0) {
    Write-Note "Every model file the product needs is there."
} else {
    Write-Note "These model files are missing:"
    foreach ($file in $missingFiles) {
        $line = "  - $($file.folder)/$($file.name)"
        if ($file.size_bytes) {
            $line = "$line ($(Format-Size $file.size_bytes))"
        }
        Write-Note $line
        if ($file.source) {
            Write-Note "      $($file.source)"
        }
        if ($file.sha256) {
            Write-Note "      sha256 $($file.sha256)"
        }
    }
}

# ---------------------------------------------------------------------------
# (d) Fetch what is missing
# ---------------------------------------------------------------------------

if (-not $Download) {
    Write-Note "Nothing was downloaded. Run this script again with -Download to fetch the files."
    exit 0
}

Write-Note "The files are put into $ModelsDir"

$failed = 0
foreach ($file in $missingFiles) {
    $source = [string] $file.source
    if (-not $source.StartsWith("http") -or $source.Contains(" ")) {
        Write-Warn "$($file.name): no address is known for this file. It has to be fetched by hand."
        $failed = $failed + 1
        continue
    }
    $folder = Join-Path $ModelsDir ([string] $file.folder)
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    $target = Join-Path $folder ([string] $file.name)
    $part = "$target.part.$PID"
    $expected = [string] $file.sha256
    if (-not $expected) {
        Write-Warn "$($file.name): no checksum is known; refusing the download."
        $failed = $failed + 1
        continue
    }
    Write-Note "Fetching $($file.name) ..."
    if (-not (Save-File $source $part)) {
        Write-Warn "$($file.name): the download failed."
        $failed = $failed + 1
        continue
    }
    if ((Get-Item $part).Length -ne [int64] $file.size_bytes) {
        Write-Warn "$($file.name): the size does not match."
        Remove-Item $part -ErrorAction SilentlyContinue
        $failed = $failed + 1
        continue
    }
    $actual = (Get-FileHash -Path $part -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $expected.ToLower()) {
        Write-Warn "$($file.name): the checksum does not match. The file is removed."
        Remove-Item $part -ErrorAction SilentlyContinue
        $failed = $failed + 1
        continue
    }
    Move-Item -Force $part $target
    Write-Note "$($file.name): fetched and checked."
}

if ($failed -gt 0) {
    Write-Note "$failed file(s) could not be fetched or checked."
    exit 1
}

Write-Note "Everything the product needs is there. Start Vollen Studio with start_vollen_studio.ps1"
