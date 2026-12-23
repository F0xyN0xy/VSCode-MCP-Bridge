[CmdletBinding()]
param(
    [ValidateSet("amd64", "arm64")]
    [string]$Architecture = "amd64",
    [string]$Version = "0.12.0",
    [string]$OutputDirectory = "dist\release",
    [switch]$SkipManagerBuild
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$BuildScript = Join-Path $Root "build.ps1"
$BuildPython = Join-Path $Root ".venv\Scripts\python.exe"
$ManagerDirectory = Join-Path $Root "dist\VSCodeMCPBridge"
$ManagerExecutable = Join-Path $ManagerDirectory "VSCodeMCPBridge.exe"

if ($Architecture -eq "amd64" -and $env:PROCESSOR_ARCHITECTURE -notin @("AMD64")) {
    throw "AMD64 packaging must run on a native AMD64 Windows runner."
}
if ($Architecture -eq "arm64" -and $env:PROCESSOR_ARCHITECTURE -notin @("ARM64")) {
    throw "ARM64 packaging must run on a native ARM64 Windows runner so dependencies match the target architecture."
}

if (-not $SkipManagerBuild) {
    Write-Host "Rebuilding the Windows manager from the current source..."
    if (-not (Test-Path -LiteralPath $BuildScript -PathType Leaf)) {
        throw "Manager build script not found: $BuildScript"
    }

    & $BuildScript
    if (-not (Test-Path -LiteralPath $ManagerExecutable -PathType Leaf)) {
        throw "Manager build completed without producing $ManagerExecutable"
    }
} else {
    Write-Host "Skipping manager rebuild because -SkipManagerBuild was explicitly supplied."
}

if (-not (Test-Path -LiteralPath $BuildPython -PathType Leaf)) {
    throw "Build environment missing. Run .\build.ps1 first, or omit -SkipManagerBuild."
}
if (-not (Test-Path -LiteralPath $ManagerExecutable -PathType Leaf)) {
    throw "Manager build missing. Run .\build.ps1 first, or omit -SkipManagerBuild."
}

$OutputRoot = Join-Path $Root $OutputDirectory
$Stage = Join-Path $Root "build\portable-windows-$Architecture"
$ArchiveName = "VSCodeMCPBridge-$Version-windows-$Architecture.zip"
$ArchivePath = Join-Path $OutputRoot $ArchiveName
$PythonVersion = "3.12.10"
$PythonArch = if ($Architecture -eq "amd64") { "amd64" } else { "arm64" }
$PythonArchive = Join-Path $Root "build\python-embed-$PythonArch.zip"
$PythonUrl = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-$PythonArch.zip"

New-Item -ItemType Directory -Force -Path (Split-Path $PythonArchive), $OutputRoot | Out-Null
if (Test-Path $Stage) { Remove-Item -Recurse -Force $Stage }
New-Item -ItemType Directory -Force -Path $Stage | Out-Null

# Resolve the newest stable upstream release that actually publishes the matching
# full-client archive and its checksum manifest for this target architecture.
Write-Host "Resolving the latest compatible OpenAI tunnel-client release..."
$GitHubHeaders = @{
    Accept = "application/vnd.github+json"
    "User-Agent" = "VSCodeMCPBridge-Packager"
}
$TunnelReleases = Invoke-RestMethod -Uri "https://api.github.com/repos/openai/tunnel-client/releases?per_page=100" -Headers $GitHubHeaders
$TunnelRelease = $null
$TunnelClientVersion = $null
$TunnelArchiveName = $null
$TunnelArchive = $null
$TunnelChecksum = $null

foreach ($Candidate in $TunnelReleases) {
    if ($Candidate.draft -or $Candidate.prerelease) { continue }

    $CandidateTag = [string]$Candidate.tag_name
    $CandidateArchiveName = "tunnel-client-$CandidateTag-windows-$Architecture.zip"
    $CandidateArchiveAsset = $Candidate.assets | Where-Object { $_.name -eq $CandidateArchiveName } | Select-Object -First 1
    $CandidateChecksumAsset = $Candidate.assets | Where-Object { $_.name -eq "SHA256SUMS.txt" } | Select-Object -First 1

    if ($CandidateArchiveAsset -and $CandidateChecksumAsset) {
        $TunnelRelease = $Candidate
        $TunnelClientVersion = $CandidateTag
        $TunnelArchiveName = $CandidateArchiveName
        $TunnelArchive = Join-Path $Root "build\$TunnelArchiveName"
        $TunnelChecksumFile = Join-Path $Root "build\tunnel-client-SHA256SUMS-$TunnelClientVersion.txt"
        $TunnelArchiveUrl = $CandidateArchiveAsset.browser_download_url
        $TunnelChecksumUrl = $CandidateChecksumAsset.browser_download_url
        break
    }
}
if (-not $TunnelRelease) {
    throw "No stable OpenAI tunnel-client release with a matching Windows $Architecture archive and SHA256SUMS.txt was found."
}

Write-Host "Selected OpenAI tunnel-client $TunnelClientVersion ($Architecture)."
Invoke-WebRequest -Uri $TunnelArchiveUrl -OutFile $TunnelArchive
Invoke-WebRequest -Uri $TunnelChecksumUrl -OutFile $TunnelChecksumFile

$ChecksumLine = Get-Content -LiteralPath $TunnelChecksumFile |
    Where-Object { $_ -match [regex]::Escape($TunnelArchiveName) } |
    Select-Object -First 1
if (-not $ChecksumLine) {
    throw "The upstream checksum manifest does not contain an entry for $TunnelArchiveName."
}
if ($ChecksumLine -match '^\s*([0-9a-fA-F]{64})\s+\*?(.+?)\s*$') {
    $ExpectedChecksum = $Matches[1].ToLowerInvariant()
    $ChecksumFilename = $Matches[2].Trim()
} else {
    throw "The upstream checksum entry for $TunnelArchiveName is malformed."
}
if ($ChecksumFilename -ne $TunnelArchiveName) {
    throw "The upstream checksum entry refers to an unexpected file: $ChecksumFilename"
}
$TunnelChecksum = (Get-FileHash -Algorithm SHA256 -LiteralPath $TunnelArchive).Hash.ToLowerInvariant()
if ($TunnelChecksum -ne $ExpectedChecksum) {
    throw "Tunnel-client SHA-256 verification failed. Expected $ExpectedChecksum, received $TunnelChecksum."
}
Write-Host "Verified tunnel-client SHA-256: $TunnelChecksum"

Write-Host "Downloading Python $PythonVersion embeddable runtime ($Architecture)..."
Invoke-WebRequest -Uri $PythonUrl -OutFile $PythonArchive
$RuntimeDirectory = Join-Path $Stage "runtime"
New-Item -ItemType Directory -Force -Path $RuntimeDirectory | Out-Null
Expand-Archive -LiteralPath $PythonArchive -DestinationPath $RuntimeDirectory -Force

$Pth = Get-ChildItem $RuntimeDirectory -Filter "python*._pth" | Select-Object -First 1
if (-not $Pth) { throw "Python embeddable path configuration was not found." }
$PthContent = Get-Content $Pth.FullName
$PthContent = $PthContent | ForEach-Object { if ($_ -eq "#import site") { "import site" } else { $_ } }
$PthContent += "Lib\site-packages"
Set-Content -Path $Pth.FullName -Value $PthContent -Encoding ascii

$GetPip = Join-Path $Stage "get-pip.py"
Invoke-WebRequest -Uri "https://bootstrap.pypa.io/get-pip.py" -OutFile $GetPip
$RuntimePython = Join-Path $RuntimeDirectory "python.exe"
& $RuntimePython -s $GetPip --no-warn-script-location
if ($LASTEXITCODE -ne 0) { throw "Could not bootstrap pip into the embedded runtime." }
& $RuntimePython -s -m pip install --disable-pip-version-check --no-warn-script-location -r (Join-Path $Root "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Could not install MCP server dependencies into the embedded runtime." }
& $RuntimePython -s -m pip check
if ($LASTEXITCODE -ne 0) { throw "The embedded Python runtime has unresolved package dependencies." }
Remove-Item $GetPip -Force

Copy-Item (Join-Path $ManagerDirectory "*") $Stage -Recurse
$ServerDirectory = Join-Path $Stage "server"
New-Item -ItemType Directory -Force -Path $ServerDirectory | Out-Null
$ServerFiles = @("server.py", "activity_log.py", "tool_errors.py", "git_tools.py", "git_workflow_tools.py", "vscode_diagnostics.py", "vscode_editor.py", "godot_proxy.py")
foreach ($File in $ServerFiles) { Copy-Item (Join-Path $Root $File) $ServerDirectory }
Copy-Item (Join-Path $Root "bridge_manager") (Join-Path $ServerDirectory "bridge_manager") -Recurse
Get-ChildItem (Join-Path $ServerDirectory "bridge_manager") -Directory -Filter "__pycache__" -Recurse | Remove-Item -Recurse -Force
Get-ChildItem (Join-Path $ServerDirectory "bridge_manager") -File -Filter "*.pyc" -Recurse | Remove-Item -Force

Write-Host "Extracting verified OpenAI tunnel-client $TunnelClientVersion ($Architecture)..."
$TunnelExtract = Join-Path $Stage "tunnel-extract"
New-Item -ItemType Directory -Force -Path $TunnelExtract | Out-Null
Expand-Archive -LiteralPath $TunnelArchive -DestinationPath $TunnelExtract -Force
$TunnelBinary = Get-ChildItem $TunnelExtract -Filter "tunnel-client.exe" -Recurse | Select-Object -First 1
$CloudflaredBinary = Get-ChildItem $TunnelExtract -Filter "cloudflared.exe" -Recurse | Select-Object -First 1
if (-not $TunnelBinary -or -not $CloudflaredBinary) {
    throw "The official tunnel-client archive did not contain both expected Windows executables."
}
Copy-Item $TunnelBinary.FullName (Join-Path $Stage "tunnel-client.exe")
Copy-Item $CloudflaredBinary.FullName (Join-Path $Stage "cloudflared.exe")
Get-ChildItem $TunnelExtract -File -Include "*licenses.txt", "*.spdx.json", "NOTICE", "LICENSE" -Recurse |
    Copy-Item -Destination $Stage

Copy-Item (Join-Path $Root "LICENSE") $Stage
Copy-Item (Join-Path $Root "README.md") (Join-Path $Stage "README.txt")
$Notices = @"
VS Code MCP Bridge - Third-party notices

This distribution includes the official OpenAI tunnel-client and its bundled
cloudflared runtime. Their corresponding license reports, SPDX documents,
LICENSE and NOTICE files from the upstream archive are included where supplied.
The tunnel-client is not part of this project's MIT-licensed source code.
Resolved upstream version: $TunnelClientVersion
Verified upstream archive SHA-256: $TunnelChecksum

Python runtime: Python $PythonVersion. See https://docs.python.org/3/license.html
Python package dependencies: see requirements.txt in the source repository and
the installed package metadata in runtime/Lib/site-packages.
"@
Set-Content -Path (Join-Path $Stage "THIRD-PARTY-NOTICES.txt") -Value $Notices -Encoding utf8
$TunnelMetadata = @"
version=$TunnelClientVersion
archive=$TunnelArchiveName
sha256=$TunnelChecksum
release_url=$($TunnelRelease.html_url)
"@
Set-Content -Path (Join-Path $Stage "TUNNEL-CLIENT-METADATA.txt") -Value $TunnelMetadata -Encoding ascii

if (Test-Path $ArchivePath) { Remove-Item $ArchivePath -Force }
Compress-Archive -Path (Join-Path $Stage "*") -DestinationPath $ArchivePath -CompressionLevel Optimal
$Hash = (Get-FileHash -Algorithm SHA256 $ArchivePath).Hash.ToLowerInvariant()
Set-Content -Path "$ArchivePath.sha256" -Value "$Hash  $ArchiveName" -Encoding ascii
Write-Host "Portable package created: $ArchivePath"
Write-Host "SHA256: $Hash"
