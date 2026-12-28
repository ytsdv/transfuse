#Requires -Version 5.1
<#
.SYNOPSIS
  Install transfuse on Windows from https://transfuse-releases.dstyv.lol
.EXAMPLE
  irm https://transfuse-releases.dstyv.lol/install.ps1 | iex
.EXAMPLE
  $env:TRANSFUSE_VERSION = "0.1.0"; irm https://transfuse-releases.dstyv.lol/install.ps1 | iex
#>
[CmdletBinding()]
param(
    [string]$Version = $env:TRANSFUSE_VERSION,
    [string]$InstallDir = $env:TRANSFUSE_INSTALL_DIR,
    [string]$BaseUrl = $env:TRANSFUSE_UPDATE_URL,
    [switch]$CliOnly,
    [switch]$NoModifyPath,
    [switch]$NoShortcut
)

$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($BaseUrl)) {
    $BaseUrl = 'https://transfuse-releases.dstyv.lol'
}
$BaseUrl = $BaseUrl.TrimEnd('/')

if ([string]::IsNullOrWhiteSpace($InstallDir)) {
    $InstallDir = Join-Path $env:LOCALAPPDATA 'transfuse\bin'
}

if (-not $CliOnly -and $env:TRANSFUSE_CLI_ONLY -eq '1') {
    $CliOnly = $true
}
if (-not $NoModifyPath -and $env:TRANSFUSE_NO_MODIFY_PATH -eq '1') {
    $NoModifyPath = $true
}
if (-not $NoShortcut -and $env:TRANSFUSE_NO_SHORTCUT -eq '1') {
    $NoShortcut = $true
}

$arch = $env:PROCESSOR_ARCHITECTURE
if ($env:PROCESSOR_ARCHITEW6432) {
    $arch = $env:PROCESSOR_ARCHITEW6432
}
if ($arch -ne 'AMD64') {
    throw "Unsupported Windows architecture: $arch (prebuilt releases currently support windows-x86_64)."
}
$target = 'windows-x86_64'

if (-not [string]::IsNullOrWhiteSpace($Version)) {
    $cleanVersion = $Version.Trim().TrimStart('v')
    $manifestUrl = "$BaseUrl/releases/v$cleanVersion/manifest.json"
} else {
    $manifestUrl = "$BaseUrl/stable.json"
}

Write-Host "Fetching release manifest from $manifestUrl..."
$manifest = Invoke-RestMethod -Uri $manifestUrl -UseBasicParsing

$entry = $manifest.targets.$target
if (-not $entry -or -not $entry.cli) {
    throw "Target $target not found in release manifest."
}

$resolvedVersion = $manifest.version
$tmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("transfuse-install-" + [System.Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $tmpRoot | Out-Null
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null

function Install-Archive {
    param(
        [string]$RelPath,
        [string]$ExpectedSha,
        [string]$BinName
    )
    $archivePath = Join-Path $tmpRoot "$BinName.zip"
    $extractDir = Join-Path $tmpRoot "extract-$BinName"
    $url = "$BaseUrl/$RelPath"

    Write-Host "Downloading $BinName..."
    Invoke-WebRequest -Uri $url -OutFile $archivePath -UseBasicParsing

    $actualSha = (Get-FileHash -Path $archivePath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualSha -ne $ExpectedSha.ToLowerInvariant()) {
        throw "SHA-256 mismatch for $BinName (expected $ExpectedSha, got $actualSha)"
    }

    Expand-Archive -Path $archivePath -DestinationPath $extractDir -Force

    $src = Join-Path $extractDir $BinName
    if (-not (Test-Path $src)) {
        throw "Archive did not contain expected binary: $BinName"
    }

    $dest = Join-Path $InstallDir $BinName
    $suffix = [System.Guid]::NewGuid().ToString('N').Substring(0, 8)
    $staging = Join-Path $InstallDir ".$BinName.new.$PID.$suffix"
    $backup = "$dest.old-$PID-$suffix"
    Copy-Item -Path $src -Destination $staging -Force

    $hadExisting = Test-Path $dest
    if ($hadExisting) {
        if ($BinName -eq 'transfuse.exe') {
            try {
                & $dest daemon stop 2>$null | Out-Null
                Start-Sleep -Milliseconds 300
            } catch {
                # Daemon may not be running or binary may be a stub
            }
        }
        Move-Item -Path $dest -Destination $backup -Force
    }
    try {
        Move-Item -Path $staging -Destination $dest -Force
    } catch {
        Remove-Item -Path $staging -Force -ErrorAction SilentlyContinue
        if ($hadExisting -and (Test-Path $backup) -and -not (Test-Path $dest)) {
            Move-Item -Path $backup -Destination $dest -Force -ErrorAction SilentlyContinue
        }
        throw
    }
    if ($hadExisting) {
        Remove-Item -Path $backup -Force -ErrorAction SilentlyContinue
    }
}

try {
    Install-Archive -RelPath $entry.cli.path -ExpectedSha $entry.cli.sha256 -BinName 'transfuse.exe'

    $installedGui = $false
    if (-not $CliOnly -and $entry.gui -and $entry.gui.path -and $entry.gui.sha256) {
        Install-Archive -RelPath $entry.gui.path -ExpectedSha $entry.gui.sha256 -BinName 'transfuse-gui.exe'
        $installedGui = $true
    }

    Write-Host ""
    Write-Host "Installed transfuse v$resolvedVersion ($target) to $InstallDir"
    Write-Host "  - $(Join-Path $InstallDir 'transfuse.exe')"
    if ($installedGui) {
        $guiExe = Join-Path $InstallDir 'transfuse-gui.exe'
        Write-Host "  - $guiExe"
        if (-not $NoShortcut -and $env:APPDATA) {
            try {
                $programsDir = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'
                if (Test-Path $programsDir) {
                    $lnkPath = Join-Path $programsDir 'Transfuse.lnk'
                    $wsh = New-Object -ComObject WScript.Shell
                    $sc = $wsh.CreateShortcut($lnkPath)
                    $sc.TargetPath = $guiExe
                    $sc.WorkingDirectory = $InstallDir
                    $sc.IconLocation = "$guiExe,0"
                    $sc.Description = 'Cross-machine sync for AI coding agent skills and AGENTS.md'
                    $sc.Save()
                    Write-Host "  - Start Menu shortcut: $lnkPath"
                }
            } catch {
                Write-Warning "Could not create Start Menu shortcut: $_"
            }
        }
    }

    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    $parts = @()
    if ($userPath) {
        $parts = $userPath.Split(';') | Where-Object { $_ -ne '' }
    }
    $alreadyInPath = $parts | Where-Object { $_.TrimEnd('\') -ieq $InstallDir.TrimEnd('\') }
    if (-not $alreadyInPath) {
        if ($NoModifyPath) {
            Write-Host ""
            Write-Host "Add $InstallDir to your PATH to run transfuse from any terminal."
        } else {
            $newPath = if ($userPath) { "$InstallDir;$userPath" } else { $InstallDir }
            [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
            $env:Path = "$InstallDir;$env:Path"
            Write-Host ""
            Write-Host "Added $InstallDir to your User PATH (open a new terminal if needed)."
        }
    }

    Write-Host ""
    Write-Host "Next steps:"
    Write-Host "  transfuse login https://transfuse.dstyv.lol"
    Write-Host "  transfuse daemon install"
} finally {
    Remove-Item -Path $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue
}
