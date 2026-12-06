[CmdletBinding()]
param(
    [ValidateSet("amd64", "arm64")]
    [string]$Architecture = "amd64",
    [string]$TunnelClientVersion = "v0.0.21",
    [string]$Version = "0.12.0",
    [string]$OutputDirectory = "dist\release"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$BuildPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $BuildPython)) {
    throw "Build environment missing. Run .\build.ps1 first."
}

$ManagerDirectory = Join-Path $Root "dist\VSCodeMCPBridge"
if (-not (Test-Path (Join-Path $ManagerDirectory "VSCodeMCPBridge.exe"))) {
    throw "Manager build missing. Run .\build.ps1 first."
}

$OutputRoot = Join-Path $Root $OutputDirectory
$Stage = Join-Path $Root "build\portable-windows-$Architecture"
$ArchiveName = "VSCodeMCPBridge-$Version-windows-$Architecture.zip"
$ArchivePath = Join-Path $OutputRoot $ArchiveName
$PythonVersion = "3.12.10"
$PythonArch = if ($Architecture -eq "amd64") { "amd64" } else { "arm64" }
$PythonArchive = Join-Path $Root "build\python-embed-$PythonArch.zip"
$PythonUrl = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-$PythonArch.zip"
$TunnelArchive = Join-Path $Root "build\tunnel-client-$TunnelClientVersion-windows-$Architecture.zip"
$TunnelUrl = "https://github.com/openai/tunnel-client/releases/download/$TunnelClientVersion/tunnel-client-$TunnelClientVersion-windows-$Architecture.zip"

if ($Architecture -eq "arm64" -and $env:PROCESSOR_ARCHITECTURE -notin @("ARM64")) {
    throw "ARM64 packaging must run on a native ARM64 Windows runner so dependencies match the target architecture."
}

New-Item -ItemType Directory -Force -Path (Split-Path $PythonArchive), $OutputRoot | Out-Null
if (Test-Path $Stage) { Remove-Item -Recurse -Force $Stage }
New-Item -ItemType Directory -Force -Path $Stage | Out-Null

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
$ServerFiles = @("server.py", "git_tools.py", "git_workflow_tools.py", "vscode_diagnostics.py")
foreach ($File in $ServerFiles) { Copy-Item (Join-Path $Root $File) $ServerDirectory }
Copy-Item (Join-Path $Root "bridge_manager") (Join-Path $ServerDirectory "bridge_manager") -Recurse
Get-ChildItem (Join-Path $ServerDirectory "bridge_manager") -Directory -Filter "__pycache__" -Recurse | Remove-Item -Recurse -Force
Get-ChildItem (Join-Path $ServerDirectory "bridge_manager") -File -Filter "*.pyc" -Recurse | Remove-Item -Force

Write-Host "Downloading official OpenAI tunnel-client $TunnelClientVersion ($Architecture)..."
Invoke-WebRequest -Uri $TunnelUrl -OutFile $TunnelArchive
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

Python runtime: Python $PythonVersion. See https://docs.python.org/3/license.html
Python package dependencies: see requirements.txt in the source repository and
the installed package metadata in runtime/Lib/site-packages.
"@
Set-Content -Path (Join-Path $Stage "THIRD-PARTY-NOTICES.txt") -Value $Notices -Encoding utf8

if (Test-Path $ArchivePath) { Remove-Item $ArchivePath -Force }
Compress-Archive -Path (Join-Path $Stage "*") -DestinationPath $ArchivePath -CompressionLevel Optimal
$Hash = (Get-FileHash -Algorithm SHA256 $ArchivePath).Hash.ToLowerInvariant()
Set-Content -Path "$ArchivePath.sha256" -Value "$Hash  $ArchiveName" -Encoding ascii
Write-Host "Portable package created: $ArchivePath"
Write-Host "SHA256: $Hash"
