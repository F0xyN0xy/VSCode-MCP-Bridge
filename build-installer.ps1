[CmdletBinding()]
param(
    [ValidatePattern('^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$')]
    [string]$AppVersion = "0.12.0",
    [switch]$Bootstrap
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# A normal local build must package the current checkout. The architecture-neutral
# release bootstrap remains available explicitly for the cross-architecture CI job.
$LocalPackage = $null
$LocalArchitecture = $null
if (-not $Bootstrap) {
    $Architecture = switch ($env:PROCESSOR_ARCHITECTURE) {
        "AMD64" { "amd64" }
        "ARM64" { "arm64" }
        default { throw "A native AMD64 or ARM64 Windows host is required to build a local installer." }
    }

    $LocalArchitecture = $Architecture
    $PackageScript = Join-Path $Root "package-windows.ps1"
    if (-not (Test-Path -LiteralPath $PackageScript -PathType Leaf)) {
        throw "Windows package script not found: $PackageScript"
    }

    Write-Host "Building the installer payload from the current source ($Architecture)..."
    & $PackageScript -Architecture $Architecture -Version $AppVersion
    if ($LASTEXITCODE -ne 0) {
        throw "Building the current Windows package failed."
    }

    $PackageName = "VSCodeMCPBridge-$AppVersion-windows-$Architecture.zip"
    $PackageSource = Join-Path $Root "dist\release\$PackageName"
    $ChecksumSource = "$PackageSource.sha256"
    if (-not (Test-Path -LiteralPath $PackageSource -PathType Leaf) -or
        -not (Test-Path -LiteralPath $ChecksumSource -PathType Leaf)) {
        throw "The current-source package or its SHA-256 file was not created."
    }

    $InstallerOutput = Join-Path $Root "dist\installer"
    New-Item -ItemType Directory -Force -Path $InstallerOutput | Out-Null
    $LocalPackage = Join-Path $InstallerOutput "VSCodeMCPBridge-local.zip"
    $LocalChecksum = "$LocalPackage.sha256"
    Copy-Item -LiteralPath $PackageSource -Destination $LocalPackage -Force
    Copy-Item -LiteralPath $ChecksumSource -Destination $LocalChecksum -Force
}

# Prefer the newest installed Inno Setup, but also support PATH and an explicit
# ISCC environment variable. Never treat a partial value such as "C" as a
# compiler path.
$candidatePaths = [System.Collections.Generic.List[string]]::new()

if (-not [string]::IsNullOrWhiteSpace($env:ISCC)) {
    $configured = [Environment]::ExpandEnvironmentVariables($env:ISCC.Trim().Trim('"'))
    if (Test-Path -LiteralPath $configured -PathType Container) {
        $candidatePaths.Add((Join-Path $configured "ISCC.exe"))
    } else {
        $candidatePaths.Add($configured)
    }
}

$commandMatches = @(Get-Command "ISCC.exe" -All -ErrorAction SilentlyContinue)
foreach ($match in $commandMatches) {
    if ($match.Path) { $candidatePaths.Add($match.Path) }
    elseif ($match.Source) { $candidatePaths.Add($match.Source) }
}

$installRoots = @(
    (Join-Path $env:ProgramFiles "Inno Setup 7"),
    (Join-Path $env:ProgramFiles "Inno Setup 6"),
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 7"),
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6"),
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 7"),
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6")
) | Where-Object { $_ }

foreach ($installRoot in $installRoots) {
    $candidatePaths.Add((Join-Path $installRoot "ISCC.exe"))
}

$Compiler = $null
$seen = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
foreach ($candidate in $candidatePaths) {
    if ([string]::IsNullOrWhiteSpace($candidate)) { continue }
    $candidate = $candidate.Trim().Trim('"')

    if (-not $seen.Add($candidate)) { continue }
    if ((Split-Path -Leaf $candidate) -ne "ISCC.exe") { continue }

    if (Test-Path -LiteralPath $candidate -PathType Leaf) {
        $Compiler = (Resolve-Path -LiteralPath $candidate).Path
        break
    }
}

if (-not $Compiler) {
    $configuredValue = if ($env:ISCC) { $env:ISCC } else { "<not set>" }
    throw "Inno Setup ISCC.exe was not found. ISCC environment variable: $configuredValue. Install Inno Setup 6 or 7, add ISCC.exe to PATH, or set ISCC to its full executable path."
}

$ScriptPath = Join-Path $Root "installer\VSCodeMCPBridge.iss"
if (-not (Test-Path -LiteralPath $ScriptPath -PathType Leaf)) {
    throw "Installer definition not found: $ScriptPath"
}

Write-Host "Using Inno Setup compiler: $Compiler"
$CompilerArguments = @("/DAppVersion=$AppVersion")
if (-not $Bootstrap) {
    $CompilerArguments += "/DLocalPackage=1"
    $CompilerArguments += "/DLocalPackageArchitecture=$LocalArchitecture"
}
$CompilerArguments += $ScriptPath

& $Compiler @CompilerArguments
$CompileExitCode = $LASTEXITCODE
if ($CompileExitCode -ne 0) {
    throw "Inno Setup compilation failed with exit code $CompileExitCode."
}

$Installer = Join-Path $Root "dist\installer\VSCodeMCPBridge-Setup.exe"
if (-not (Test-Path -LiteralPath $Installer -PathType Leaf)) {
    throw "Inno Setup reported success but the installer was not created at: $Installer"
}

$Hash = (Get-FileHash -LiteralPath $Installer -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -LiteralPath "$Installer.sha256" -Value "$Hash  VSCodeMCPBridge-Setup.exe" -Encoding ascii

# The package is embedded in the setup executable; remove its temporary staging
# copy so the output directory contains only the distributable installer.
if (-not $Bootstrap) {
    Remove-Item -LiteralPath $LocalPackage, $LocalChecksum -Force
}

Write-Host ""
Write-Host "Installer created: $Installer"
Write-Host "SHA256: $Hash"
if ($Bootstrap) {
    Write-Host "Mode: architecture-neutral bootstrap (downloads the latest stable GitHub release at install time)."
} else {
    Write-Host "Mode: self-contained local build ($Architecture); includes the current checkout."
}
