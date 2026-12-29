#Requires -Version 5.1
<#
.SYNOPSIS
  Install transfuse on Windows from https://transfuse-releases.dstyv.lol
.EXAMPLE
  irm https://transfuse-releases.dstyv.lol/install.ps1 | iex
.EXAMPLE
  $env:TRANSFUSE_VERSION = "0.1.2"; irm https://transfuse-releases.dstyv.lol/install.ps1 | iex
#>
[CmdletBinding()]
param(
    [string]$Version = $env:TRANSFUSE_VERSION,
    [string]$InstallDir = $env:TRANSFUSE_INSTALL_DIR,
    [string]$BaseUrl = $env:TRANSFUSE_UPDATE_URL,
    [switch]$CliOnly,
    [switch]$NoModifyPath,
    [switch]$NoShortcut,
    [switch]$NoRegister,
    [switch]$NoDaemon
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
if (-not $NoRegister -and $env:TRANSFUSE_NO_REGISTER -eq '1') {
    $NoRegister = $true
}
if (-not $NoDaemon -and $env:TRANSFUSE_NO_DAEMON -eq '1') {
    $NoDaemon = $true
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

function Install-VcRuntime {
    param(
        [string]$SourceDir
    )
    $vcSrc = Join-Path $SourceDir 'vcruntime140.dll'
    if (-not (Test-Path $vcSrc)) {
        return
    }
    $vcDest = Join-Path $InstallDir 'vcruntime140.dll'
    $suffix = [System.Guid]::NewGuid().ToString('N').Substring(0, 8)
    $vcStaging = Join-Path $InstallDir ".vcruntime140.dll.new.$PID.$suffix"
    $vcBackup = "$vcDest.old-$PID-$suffix"
    try {
        if (Test-Path $vcDest) {
            $srcHash = (Get-FileHash -Path $vcSrc -Algorithm SHA256).Hash
            $dstHash = (Get-FileHash -Path $vcDest -Algorithm SHA256).Hash
            if ($srcHash -eq $dstHash) {
                return
            }
        }
        Copy-Item -Path $vcSrc -Destination $vcStaging -Force
        $hadExisting = Test-Path $vcDest
        if ($hadExisting) {
            Move-Item -Path $vcDest -Destination $vcBackup -Force
        }
        try {
            Move-Item -Path $vcStaging -Destination $vcDest -Force
        } catch {
            Remove-Item -Path $vcStaging -Force -ErrorAction SilentlyContinue
            if ($hadExisting -and (Test-Path $vcBackup) -and -not (Test-Path $vcDest)) {
                Move-Item -Path $vcBackup -Destination $vcDest -Force -ErrorAction SilentlyContinue
            }
            throw
        }
        if ($hadExisting) {
            Remove-Item -Path $vcBackup -Force -ErrorAction SilentlyContinue
        }
    } catch {
        Remove-Item -Path $vcStaging -Force -ErrorAction SilentlyContinue
        Write-Warning "Could not update vcruntime140.dll (it may be in use by a running process): $_"
    }
}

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

    Install-VcRuntime -SourceDir $extractDir
}

function Write-UninstallRegistration {
    param(
        [string]$InstallDirPath,
        [string]$VersionStr,
        [bool]$HasGui
    )
    $parentDir = Split-Path -Parent $InstallDirPath
    $baseDir = if ((Split-Path -Leaf $InstallDirPath) -ieq 'bin' -and $parentDir) { $parentDir } else { $InstallDirPath }
    $uninstallPath = Join-Path $baseDir 'uninstall.ps1'
    $escapedInstallDir = $InstallDirPath.Replace("'", "''")
    $escapedBaseDir = $baseDir.Replace("'", "''")

    $uninstallBody = @"
#Requires -Version 5.1
param([switch]`$Purge)
`$ErrorActionPreference = 'SilentlyContinue'
Set-Location `$env:TEMP

`$installDir = '$escapedInstallDir'
`$baseDir = '$escapedBaseDir'
`$cliExe = Join-Path `$installDir 'transfuse.exe'

if (Test-Path `$cliExe) {
    try { & `$cliExe daemon uninstall 2>`$null | Out-Null } catch {}
    try { & `$cliExe daemon stop 2>`$null | Out-Null } catch {}
}
try { & schtasks.exe /End /TN Transfuse 2>`$null | Out-Null } catch {}
try { & schtasks.exe /Delete /TN Transfuse /F 2>`$null | Out-Null } catch {}

`$prefix = `$installDir.TrimEnd('\') + '\'
Get-Process -Name 'transfuse-gui','transfuse' -ErrorAction SilentlyContinue | ForEach-Object {
    try {
        if (`$_.Path -and `$_.Path.StartsWith(`$prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
            Stop-Process -Id `$_.Id -Force -ErrorAction SilentlyContinue
        }
    } catch {}
}
Start-Sleep -Milliseconds 500

if (Test-Path `$installDir) {
    Get-ChildItem -Path `$installDir -Force -ErrorAction SilentlyContinue | Where-Object {
        `$_.Name -like 'transfuse*.exe*' -or `$_.Name -like '.transfuse*' -or
        `$_.Name -like 'vcruntime140.dll' -or `$_.Name -like 'vcruntime140.dll.old-*' -or
        `$_.Name -like '.vcruntime*' -or `$_.Name -like '*.old-*'
    } | Remove-Item -Force -ErrorAction SilentlyContinue
    if (-not (Get-ChildItem -Path `$installDir -Force -ErrorAction SilentlyContinue)) {
        Remove-Item -Path `$installDir -Force -ErrorAction SilentlyContinue
    }
}

if (`$env:APPDATA) {
    `$lnk = Join-Path `$env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Transfuse.lnk'
    Remove-Item -Path `$lnk -Force -ErrorAction SilentlyContinue
}

`$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if (`$userPath) {
    `$trimmed = `$installDir.TrimEnd('\')
    `$kept = `$userPath.Split(';') | Where-Object { `$_ -ne '' -and `$_.TrimEnd('\') -ine `$trimmed }
    [Environment]::SetEnvironmentVariable('Path', (`$kept -join ';'), 'User')
}

Remove-Item -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Transfuse' -Force -ErrorAction SilentlyContinue

if (`$Purge -and `$env:USERPROFILE) {
    `$cfg = Join-Path `$env:USERPROFILE '.config\transfuse'
    Remove-Item -Path `$cfg -Recurse -Force -ErrorAction SilentlyContinue
}

Remove-Item -Path `$PSCommandPath -Force -ErrorAction SilentlyContinue
if (`$baseDir -ne `$installDir -and (Test-Path `$baseDir)) {
    if (-not (Get-ChildItem -Path `$baseDir -Force -ErrorAction SilentlyContinue)) {
        Remove-Item -Path `$baseDir -Force -ErrorAction SilentlyContinue
    }
}
"@
    Set-Content -Path $uninstallPath -Value $uninstallBody -Encoding UTF8

    $regKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Transfuse'
    New-Item -Path $regKey -Force | Out-Null
    $iconExe = if ($HasGui) { Join-Path $InstallDirPath 'transfuse-gui.exe' } else { Join-Path $InstallDirPath 'transfuse.exe' }
    $uninstallCmd = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$uninstallPath`""

    Set-ItemProperty -Path $regKey -Name 'DisplayName' -Value 'Transfuse' -Type String
    Set-ItemProperty -Path $regKey -Name 'DisplayVersion' -Value $VersionStr -Type String
    Set-ItemProperty -Path $regKey -Name 'Publisher' -Value 'transfuse' -Type String
    Set-ItemProperty -Path $regKey -Name 'InstallLocation' -Value $InstallDirPath -Type String
    Set-ItemProperty -Path $regKey -Name 'DisplayIcon' -Value "$iconExe,0" -Type String
    Set-ItemProperty -Path $regKey -Name 'UninstallString' -Value $uninstallCmd -Type String
    Set-ItemProperty -Path $regKey -Name 'URLInfoAbout' -Value 'https://github.com/ytsdv/transfuse' -Type String
    Set-ItemProperty -Path $regKey -Name 'NoModify' -Value 1 -Type DWord
    Set-ItemProperty -Path $regKey -Name 'NoRepair' -Value 1 -Type DWord
    Write-Host "  - Registered in Installed Apps (uninstall: $uninstallPath)"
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

    if (-not $NoRegister) {
        try {
            Write-UninstallRegistration -InstallDirPath $InstallDir -VersionStr $resolvedVersion -HasGui $installedGui
        } catch {
            Write-Warning "Could not register in Installed Apps: $_"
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

    $daemonInstalled = $false
    if (-not $NoDaemon) {
        $cliExe = Join-Path $InstallDir 'transfuse.exe'
        try {
            & $cliExe daemon install 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) {
                $daemonInstalled = $true
                Write-Host "  - Sync daemon installed and started"
            } else {
                Write-Warning "Could not register the background daemon automatically (run 'transfuse daemon install' manually if needed)."
            }
        } catch {
            Write-Warning "Could not register the background daemon automatically (run 'transfuse daemon install' manually if needed)."
        }
    }

    Write-Host ""
    Write-Host "Next steps:"
    if ($installedGui) {
        Write-Host "  Launch Transfuse from Start Menu, or run: transfuse login https://transfuse.dstyv.lol"
    } else {
        Write-Host "  transfuse login https://transfuse.dstyv.lol"
    }
    if (-not $daemonInstalled -and -not $NoDaemon) {
        Write-Host "  transfuse daemon install"
    }
} finally {
    Remove-Item -Path $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue
}
