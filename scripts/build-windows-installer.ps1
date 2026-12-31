#Requires -Version 5.1
<#
.SYNOPSIS
  Build the unsigned per-user Transfuse Windows x64 Inno Setup installer.
.EXAMPLE
  ./scripts/build-windows-installer.ps1 -SourceDir dist/windows-x64 -OutDir dist -Version 0.1.5
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$SourceDir,
    [Parameter(Mandatory = $true)][string]$OutDir,
    [Parameter(Mandatory = $true)][string]$Version,
    [string]$IsccPath = $env:ISCC_PATH
)

$ErrorActionPreference = 'Stop'

function Find-Iscc {
    param([string]$ExplicitPath)
    if (-not [string]::IsNullOrWhiteSpace($ExplicitPath)) {
        if (Test-Path -LiteralPath $ExplicitPath -PathType Leaf) {
            return (Resolve-Path -LiteralPath $ExplicitPath).Path
        }
        throw "ISCC.exe not found at specified path: $ExplicitPath"
    }

    $cmd = Get-Command 'ISCC.exe' -ErrorAction SilentlyContinue
    if ($cmd) {
        return $cmd.Source
    }

    $candidates = @()
    foreach ($root in @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA)) {
        if ([string]::IsNullOrWhiteSpace($root)) { continue }
        if ($root -eq $env:LOCALAPPDATA) {
            $candidates += (Join-Path $root 'Programs\Inno Setup 6\ISCC.exe')
            $candidates += (Join-Path $root 'Inno Setup 6\ISCC.exe')
        } else {
            $candidates += (Join-Path $root 'Inno Setup 6\ISCC.exe')
        }
    }
    $regKeys = @(
        'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1',
        'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1',
        'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1',
        'HKCU:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1'
    )
    foreach ($key in $regKeys) {
        try {
            $loc = (Get-ItemProperty -Path $key -Name 'InstallLocation' -ErrorAction Stop).InstallLocation
            if (-not [string]::IsNullOrWhiteSpace($loc)) {
                $candidates += (Join-Path $loc 'ISCC.exe')
            }
        } catch {
        }
    }
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    throw "Could not locate Inno Setup compiler (ISCC.exe). Install Inno Setup 6 or pass -IsccPath."
}

$cleanVersion = $Version.Trim().TrimStart('v')
if ($cleanVersion -notmatch '^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?$') {
    throw "Invalid semver version: $Version"
}

$sourceRoot = (Resolve-Path -LiteralPath $SourceDir).Path
foreach ($required in @('transfuse.exe', 'transfuse-gui.exe')) {
    $path = Join-Path $sourceRoot $required
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Missing required file: $path"
    }
}

$iscc = Find-Iscc -ExplicitPath $IsccPath

$outRoot = if (Test-Path -LiteralPath $OutDir) { (Resolve-Path -LiteralPath $OutDir).Path } else {
    New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
    (Resolve-Path -LiteralPath $OutDir).Path
}

$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$issPath = Join-Path $repoRoot 'packaging\windows\transfuse.iss'
if (-not (Test-Path -LiteralPath $issPath -PathType Leaf)) {
    throw "Missing Inno Setup script: $issPath"
}

$stageDir = Join-Path ([System.IO.Path]::GetTempPath()) ("transfuse-installer-" + [System.Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $stageDir | Out-Null

$oldVersion = $env:TRANSFUSE_INSTALLER_VERSION
$oldSource = $env:TRANSFUSE_INSTALLER_SOURCE
$oldOutput = $env:TRANSFUSE_INSTALLER_OUTPUT

try {
    foreach ($name in @('transfuse.exe', 'transfuse-gui.exe', 'vcruntime140.dll')) {
        $src = Join-Path $sourceRoot $name
        if (Test-Path -LiteralPath $src -PathType Leaf) {
            Copy-Item -LiteralPath $src -Destination (Join-Path $stageDir $name) -Force
        }
    }

    Copy-Item -LiteralPath (Join-Path $repoRoot 'licenses') -Destination $stageDir -Recurse -Force

    $licenseCandidates = @(
        (Join-Path $sourceRoot 'LICENSE'),
        (Join-Path $sourceRoot 'LICENSE.txt'),
        (Join-Path $sourceRoot 'LICENSE.md'),
        (Join-Path $repoRoot 'LICENSE'),
        (Join-Path $repoRoot 'LICENSE.txt'),
        (Join-Path $repoRoot 'LICENSE.md')
    )
    foreach ($licensePath in $licenseCandidates) {
        if (Test-Path -LiteralPath $licensePath -PathType Leaf) {
            Copy-Item -LiteralPath $licensePath -Destination (Join-Path $stageDir 'LICENSE') -Force
            break
        }
    }

    $env:TRANSFUSE_INSTALLER_VERSION = $cleanVersion
    $env:TRANSFUSE_INSTALLER_SOURCE = $stageDir
    $env:TRANSFUSE_INSTALLER_OUTPUT = $outRoot

    Write-Host "Building transfuse v$cleanVersion Windows x64 installer with $iscc..."
    & $iscc $issPath
    if ($LASTEXITCODE -ne 0) {
        throw "ISCC.exe failed with exit code $LASTEXITCODE"
    }

    $outputName = "transfuse-$cleanVersion-windows-x64-setup.exe"
    $outputPath = Join-Path $outRoot $outputName
    if (-not (Test-Path -LiteralPath $outputPath -PathType Leaf)) {
        throw "Installer was not produced at expected path: $outputPath"
    }
    Write-Host "Built installer: $outputPath"
} finally {
    $env:TRANSFUSE_INSTALLER_VERSION = $oldVersion
    $env:TRANSFUSE_INSTALLER_SOURCE = $oldSource
    $env:TRANSFUSE_INSTALLER_OUTPUT = $oldOutput
    Remove-Item -LiteralPath $stageDir -Recurse -Force -ErrorAction SilentlyContinue
}
