[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$InstallDirectory,
    [string]$PackagePath = "",
    [string]$PackageChecksumPath = "",
    [string]$PackageArchitecture = ""
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Repository = "F0xyN0xy/VSCode-MCP-Bridge"
$LatestReleaseApi = "https://api.github.com/repos/$Repository/releases/latest"
$MaximumArchiveBytes = 512MB
$MaximumExtractedBytes = 1GB
$MaximumArchiveEntries = 20000
$LogPath = Join-Path $env:TEMP "VSCodeMCPBridge-install.log"
$TranscriptStarted = $false

$ProgressForm = $null
$ProgressLabel = $null
$ProgressBar = $null
$ProgressValue = 0

function Initialize-ProgressWindow {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing

    $script:ProgressForm = New-Object System.Windows.Forms.Form
    $script:ProgressForm.Text = "VS Code MCP Bridge Setup"
    $script:ProgressForm.Width = 520
    $script:ProgressForm.Height = 172
    $script:ProgressForm.StartPosition = "CenterScreen"
    $script:ProgressForm.FormBorderStyle = "FixedDialog"
    $script:ProgressForm.MaximizeBox = $false
    $script:ProgressForm.MinimizeBox = $false
    $script:ProgressForm.ControlBox = $false
    $script:ProgressForm.TopMost = $true

    $script:ProgressLabel = New-Object System.Windows.Forms.Label
    $script:ProgressLabel.Left = 18
    $script:ProgressLabel.Top = 18
    $script:ProgressLabel.Width = 465
    $script:ProgressLabel.Height = 38
    $script:ProgressLabel.Text = "Preparing installation..."
    $script:ProgressLabel.Font = [System.Drawing.Font]::new("Segoe UI", 10)

    $script:ProgressBar = New-Object System.Windows.Forms.ProgressBar
    $script:ProgressBar.Left = 18
    $script:ProgressBar.Top = 72
    $script:ProgressBar.Width = 465
    $script:ProgressBar.Height = 22
    $script:ProgressBar.Minimum = 0
    $script:ProgressBar.Maximum = 100
    $script:ProgressBar.Style = "Continuous"

    $percentLabel = New-Object System.Windows.Forms.Label
    $percentLabel.Name = "ProgressPercent"
    $percentLabel.Left = 18
    $percentLabel.Top = 104
    $percentLabel.Width = 465
    $percentLabel.Height = 22
    $percentLabel.TextAlign = "MiddleRight"
    $percentLabel.Text = "0%"

    $script:ProgressForm.Controls.Add($script:ProgressLabel)
    $script:ProgressForm.Controls.Add($script:ProgressBar)
    $script:ProgressForm.Controls.Add($percentLabel)
    $script:ProgressForm.Show()
    [System.Windows.Forms.Application]::DoEvents()
}

function Set-InstallProgress {
    param(
        [Parameter(Mandatory = $true)][string]$Status,
        [int]$Percent = -1,
        [switch]$Indeterminate
    )

    if ($Percent -ge 0) {
        $script:ProgressValue = [Math]::Max(0, [Math]::Min(100, $Percent))
    }
    Write-Host $Status
    if ($null -eq $script:ProgressForm -or $script:ProgressForm.IsDisposed) { return }

    $script:ProgressLabel.Text = $Status
    if ($Indeterminate) {
        $script:ProgressBar.Style = "Marquee"
        $script:ProgressBar.MarqueeAnimationSpeed = 25
        $percentText = "Working..."
    }
    else {
        $script:ProgressBar.Style = "Continuous"
        $script:ProgressBar.Value = $script:ProgressValue
        $percentText = "$script:ProgressValue%"
    }

    $percentControl = $script:ProgressForm.Controls["ProgressPercent"]
    if ($percentControl) { $percentControl.Text = $percentText }
    $script:ProgressForm.Refresh()
    [System.Windows.Forms.Application]::DoEvents()
}

function Invoke-DownloadWithProgress {
    param(
        [Parameter(Mandatory = $true)][string]$Url,
        [Parameter(Mandatory = $true)][string]$Destination,
        [Parameter(Mandatory = $true)][string]$Description,
        [int]$StartPercent = 18,
        [int]$PercentRange = 38
    )

    $request = [System.Net.HttpWebRequest]::Create($Url)
    $request.Method = "GET"
    $request.UserAgent = "VSCodeMCPBridge-Setup"
    $request.Timeout = 180000
    $request.ReadWriteTimeout = 180000
    $response = $null
    $inputStream = $null
    $outputStream = $null
    try {
        $response = $request.GetResponse()
        $totalBytes = [int64]$response.ContentLength
        $inputStream = $response.GetResponseStream()
        $outputStream = [IO.File]::Open(
            $Destination,
            [IO.FileMode]::Create,
            [IO.FileAccess]::Write,
            [IO.FileShare]::None
        )
        $buffer = New-Object byte[] 65536
        $downloadedBytes = [int64]0
        $lastUpdate = [DateTime]::MinValue

        while (($read = $inputStream.Read($buffer, 0, $buffer.Length)) -gt 0) {
            $outputStream.Write($buffer, 0, $read)
            $downloadedBytes += $read

            if (([DateTime]::UtcNow - $lastUpdate).TotalMilliseconds -ge 100) {
                if ($totalBytes -gt 0) {
                    $fraction = [Math]::Min(1.0, $downloadedBytes / [double]$totalBytes)
                    $percent = $StartPercent + [int][Math]::Floor($fraction * $PercentRange)
                    $downloadedMb = [Math]::Round($downloadedBytes / 1MB, 1)
                    $totalMb = [Math]::Round($totalBytes / 1MB, 1)
                    Set-InstallProgress -Status "$Description ($downloadedMb MB / $totalMb MB)" -Percent $percent
                }
                else {
                    $downloadedMb = [Math]::Round($downloadedBytes / 1MB, 1)
                    Set-InstallProgress -Status "$Description ($downloadedMb MB downloaded)" -Indeterminate
                }
                $lastUpdate = [DateTime]::UtcNow
            }
        }

        if ($totalBytes -gt 0 -and $downloadedBytes -ne $totalBytes) {
            throw "The download ended unexpectedly ($downloadedBytes of $totalBytes bytes received)."
        }
    }
    finally {
        if ($outputStream) { $outputStream.Dispose() }
        if ($inputStream) { $inputStream.Dispose() }
        if ($response) { $response.Dispose() }
    }
}

function Get-TargetArchitecture {
    $architecture = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
    switch ($architecture) {
        "X64"   { return "amd64" }
        "Arm64" { return "arm64" }
        default { throw "Unsupported Windows architecture '$architecture'. Supported architectures are AMD64 and ARM64." }
    }
}

function Assert-GitHubReleaseAssetUrl {
    param([Parameter(Mandatory = $true)][string]$Url)

    $uri = [Uri]$Url
    $expectedPrefix = "https://github.com/$Repository/releases/download/"
    if (-not $uri.IsAbsoluteUri -or $uri.Scheme -ne "https" -or $uri.Host -ne "github.com" -or
        -not $Url.StartsWith($expectedPrefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw "GitHub returned an unexpected release asset URL."
    }
}

function Expand-VerifiedArchive {
    param(
        [Parameter(Mandatory = $true)][string]$ArchivePath,
        [Parameter(Mandatory = $true)][string]$Destination
    )

    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem

    $root = [IO.Path]::GetFullPath($Destination)
    [IO.Directory]::CreateDirectory($root) | Out-Null
    $rootPrefix = $root.TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
    $archive = [IO.Compression.ZipFile]::OpenRead($ArchivePath)
    $totalBytes = [int64]0
    $expectedBytes = [int64](($archive.Entries | Measure-Object -Property Length -Sum).Sum)

    try {
        if ($archive.Entries.Count -gt $MaximumArchiveEntries) {
            throw "The release archive contains too many entries."
        }
        if ($expectedBytes -gt $MaximumExtractedBytes) {
            throw "The release archive exceeds the allowed extracted size."
        }
        Set-InstallProgress -Status "Extracting package files..." -Percent 62

        foreach ($entry in $archive.Entries) {
            if ([string]::IsNullOrWhiteSpace($entry.FullName) -or $entry.FullName.Contains(":")) {
                throw "The release archive contains an invalid path."
            }

            $relativePath = $entry.FullName.Replace("/", [IO.Path]::DirectorySeparatorChar)
            if ([IO.Path]::IsPathRooted($relativePath) -or
                $relativePath -match '(^|\\)\.\.(\\|$)') {
                throw "The release archive contains an absolute path."
            }

            $target = [IO.Path]::GetFullPath([IO.Path]::Combine($root, $relativePath))
            if (-not $target.StartsWith($rootPrefix, [StringComparison]::OrdinalIgnoreCase)) {
                throw "The release archive contains a path outside its installation directory."
            }

            # Reject Unix symbolic-link entries instead of materializing links.
            if ((($entry.ExternalAttributes -shr 16) -band 0xF000) -eq 0xA000) {
                throw "The release archive contains a symbolic link."
            }

            if ($entry.FullName.EndsWith("/") -or $entry.FullName.EndsWith("\")) {
                [IO.Directory]::CreateDirectory($target) | Out-Null
                continue
            }

            $parent = [IO.Path]::GetDirectoryName($target)
            [IO.Directory]::CreateDirectory($parent) | Out-Null
            $inputStream = $entry.Open()
            $lastProgressUpdate = [DateTime]::MinValue
            try {
                $outputStream = [IO.File]::Open(
                    $target,
                    [IO.FileMode]::CreateNew,
                    [IO.FileAccess]::Write,
                    [IO.FileShare]::None
                )
                try {
                    $buffer = New-Object byte[] 65536
                    while (($read = $inputStream.Read($buffer, 0, $buffer.Length)) -gt 0) {
                        $outputStream.Write($buffer, 0, $read)
                        $totalBytes += $read
                        if ($totalBytes -gt $MaximumExtractedBytes) {
                            throw "The release archive exceeds the allowed extracted size."
                        }

                        if ($expectedBytes -gt 0 -and
                            ([DateTime]::UtcNow - $lastProgressUpdate).TotalMilliseconds -ge 100) {
                            $fraction = [Math]::Min(1.0, $totalBytes / [double]$expectedBytes)
                            $percent = 62 + [int][Math]::Floor($fraction * 25)
                            Set-InstallProgress -Status "Extracting package files..." -Percent $percent
                            $lastProgressUpdate = [DateTime]::UtcNow
                        }
                    }
                }
                finally {
                    $outputStream.Dispose()
                }
            }
            finally {
                $inputStream.Dispose()
            }
        }
    }
    finally {
        $archive.Dispose()
    }
}

try {
    Start-Transcript -Path $LogPath -Force | Out-Null
    $TranscriptStarted = $true
    Initialize-ProgressWindow
    Set-InstallProgress -Status "Checking for running instances..." -Percent 2

    $runningInstances = @(Get-Process -Name "VSCodeMCPBridge" -ErrorAction SilentlyContinue)
    foreach ($instance in $runningInstances) {
        Set-InstallProgress -Status "Closing the running application..." -Percent 5

        # Ask the manager to close normally first so its tray icon and tunnel
        # runtime can shut down through the application's own exit handler.
        try {
            $null = $instance.CloseMainWindow()
            if ($instance.WaitForExit(8000)) {
                Set-InstallProgress -Status "The running application was closed." -Percent 8
                continue
            }
        }
        catch {
            Write-Host "A graceful close was not available: $($_.Exception.Message)"
        }

        # The manager may be minimized to the notification area and therefore
        # have no usable main-window handle. In that case, stop its process tree
        # so a child tunnel process cannot be left behind during replacement.
        Set-InstallProgress -Status "Finishing shutdown of the running application..." -Percent 7 -Indeterminate
        $taskkillPath = Join-Path $env:SystemRoot "System32\taskkill.exe"
        $stopResult = Start-Process -FilePath $taskkillPath -ArgumentList @(
            "/PID", [string]$instance.Id, "/T", "/F"
        ) -WindowStyle Hidden -Wait -PassThru

        $instance.Refresh()
        if (-not $instance.HasExited) {
            $null = $instance.WaitForExit(5000)
            $instance.Refresh()
        }
        if (-not $instance.HasExited) {
            throw "Could not close the running VS Code MCP Bridge process (PID $($instance.Id)). Close it manually and run Setup again. taskkill exit code: $($stopResult.ExitCode)"
        }
        Set-InstallProgress -Status "The running application was closed." -Percent 8
    }

    Set-InstallProgress -Status "Detecting Windows architecture..." -Percent 10
    $architecture = Get-TargetArchitecture
    $archiveAsset = $null
    $checksumAsset = $null
    $archiveName = ""
    $version = ""

    if (-not [string]::IsNullOrWhiteSpace($PackagePath)) {
        if (-not (Test-Path -LiteralPath $PackagePath -PathType Leaf) -or
            -not (Test-Path -LiteralPath $PackageChecksumPath -PathType Leaf)) {
            throw "The embedded local package or its SHA-256 file is missing."
        }
        if ($PackageArchitecture -cne $architecture) {
            throw "This installer contains a $PackageArchitecture package, but this computer requires $architecture. Build the installer on the matching Windows architecture."
        }

        $localChecksumText = (Get-Content -LiteralPath $PackageChecksumPath -Raw).Trim()
        if ($localChecksumText -notmatch "^[0-9a-fA-F]{64}\s+\*?(.+)\z") {
            throw "The embedded local package checksum has an invalid format."
        }
        $archiveName = $Matches[1].Trim()
        if ($archiveName -notmatch "^VSCodeMCPBridge-(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?)-windows-(amd64|arm64)\.zip\z") {
            throw "The embedded package checksum refers to an unexpected archive name."
        }
        $version = $Matches[1]
        if ($Matches[2] -cne $architecture) {
            throw "The embedded package checksum identifies a different Windows architecture."
        }
        $checksumName = "$archiveName.sha256"
        $localPackageSize = (Get-Item -LiteralPath $PackagePath).Length
        if ($localPackageSize -le 0 -or $localPackageSize -gt $MaximumArchiveBytes) {
            throw "The embedded local package size is outside the permitted limit."
        }
        Set-InstallProgress -Status "Using VS Code MCP Bridge $version built from the current source ($architecture)..." -Percent 14
    }
    else {
        Set-InstallProgress -Status "Checking GitHub for the latest stable release..." -Percent 16 -Indeterminate
        $release = Invoke-RestMethod -Uri $LatestReleaseApi -Headers @{
            Accept = "application/vnd.github+json"
            "User-Agent" = "VSCodeMCPBridge-Setup"
            "X-GitHub-Api-Version" = "2022-11-28"
        } -TimeoutSec 30

        if ($release.draft -or $release.prerelease) {
            throw "GitHub did not return a stable release."
        }

        $version = ([string]$release.tag_name) -replace "^v", ""
        if ($version -notmatch "^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?\z") {
            throw "The latest GitHub release has an unsupported version tag."
        }

        $archiveName = "VSCodeMCPBridge-$version-windows-$architecture.zip"
        $checksumName = "$archiveName.sha256"
        $archiveAsset = @($release.assets | Where-Object { $_.name -ceq $archiveName })
        $checksumAsset = @($release.assets | Where-Object { $_.name -ceq $checksumName })

        if ($archiveAsset.Count -ne 1 -or $checksumAsset.Count -ne 1) {
            throw "The latest release does not yet contain both $architecture package assets. Try again after the release packaging workflow completes."
        }

        if ([int64]$archiveAsset[0].size -le 0 -or [int64]$archiveAsset[0].size -gt $MaximumArchiveBytes) {
            throw "The release archive size is outside the permitted limit."
        }

        Assert-GitHubReleaseAssetUrl -Url ([string]$archiveAsset[0].browser_download_url)
        Assert-GitHubReleaseAssetUrl -Url ([string]$checksumAsset[0].browser_download_url)
    }

    $downloadDirectory = Join-Path ([IO.Path]::GetTempPath()) ("VSCodeMCPBridge-" + [Guid]::NewGuid().ToString("N"))
    $stageDirectory = "$InstallDirectory.staging-$PID"
    $backupDirectory = "$InstallDirectory.previous-$PID"
    [IO.Directory]::CreateDirectory($downloadDirectory) | Out-Null
    [IO.Directory]::CreateDirectory((Split-Path -Parent $InstallDirectory)) | Out-Null

    try {
        $archivePath = Join-Path $downloadDirectory $archiveName
        $checksumPath = Join-Path $downloadDirectory $checksumName

        if (-not [string]::IsNullOrWhiteSpace($PackagePath)) {
            Set-InstallProgress -Status "Preparing the embedded local package..." -Percent 18
            Copy-Item -LiteralPath $PackagePath -Destination $archivePath
            Copy-Item -LiteralPath $PackageChecksumPath -Destination $checksumPath
        }
        else {
            Set-InstallProgress -Status "Downloading VS Code MCP Bridge $version ($architecture)..." -Percent 18
            Invoke-DownloadWithProgress -Url ([string]$archiveAsset[0].browser_download_url) -Destination $archivePath -Description "Downloading package" -StartPercent 18 -PercentRange 38
            Set-InstallProgress -Status "Downloading checksum..." -Percent 57 -Indeterminate
            Invoke-WebRequest -Uri $checksumAsset[0].browser_download_url -OutFile $checksumPath -TimeoutSec 30

            if ((Get-Item -LiteralPath $archivePath).Length -ne [int64]$archiveAsset[0].size) {
                throw "The downloaded archive size does not match GitHub release metadata."
            }
        }

        Set-InstallProgress -Status "Verifying package integrity (SHA-256)..." -Percent 60 -Indeterminate
        $checksumText = Get-Content -LiteralPath $checksumPath -Raw
        if ($checksumText -notmatch "^\s*(?<hash>[0-9a-fA-F]{64})\s+\*?(?<name>\S+)\s*$") {
            throw "The release checksum file has an invalid format."
        }
        if ($Matches.name -cne $archiveName) {
            throw "The release checksum refers to a different archive."
        }

        $expectedHash = $Matches.hash
        $actualHash = (Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash
        if ($actualHash -ine $expectedHash) {
            throw "SHA-256 verification failed. The downloaded archive was not installed."
        }
        Set-InstallProgress -Status "Package integrity verified." -Percent 62

        if (Test-Path -LiteralPath $stageDirectory) {
            Remove-Item -LiteralPath $stageDirectory -Recurse -Force
        }
        Expand-VerifiedArchive -ArchivePath $archivePath -Destination $stageDirectory

        Set-InstallProgress -Status "Checking package contents..." -Percent 88
        $requiredFiles = @(
            "VSCodeMCPBridge.exe",
            "runtime\python.exe",
            "server\server.py",
            "tunnel-client.exe",
            "cloudflared.exe",
            "THIRD-PARTY-NOTICES.txt"
        )
        foreach ($relativeFile in $requiredFiles) {
            if (-not (Test-Path -LiteralPath (Join-Path $stageDirectory $relativeFile) -PathType Leaf)) {
                throw "The release package is incomplete: $relativeFile is missing."
            }
        }

        Set-InstallProgress -Status "Installing files..." -Percent 92
        $hadPreviousInstall = Test-Path -LiteralPath $InstallDirectory
        if (Test-Path -LiteralPath $backupDirectory) {
            Remove-Item -LiteralPath $backupDirectory -Recurse -Force
        }

        if ($hadPreviousInstall) {
            Move-Item -LiteralPath $InstallDirectory -Destination $backupDirectory
        }

        try {
            Move-Item -LiteralPath $stageDirectory -Destination $InstallDirectory
        }
        catch {
            if ($hadPreviousInstall -and (Test-Path -LiteralPath $backupDirectory) -and
                -not (Test-Path -LiteralPath $InstallDirectory)) {
                Move-Item -LiteralPath $backupDirectory -Destination $InstallDirectory
            }
            throw
        }

        if (Test-Path -LiteralPath $backupDirectory) {
            Remove-Item -LiteralPath $backupDirectory -Recurse -Force -ErrorAction SilentlyContinue
        }

        Set-InstallProgress -Status "VS Code MCP Bridge $version ($architecture) installed successfully." -Percent 100
        Start-Sleep -Milliseconds 900
    }
    finally {
        if (Test-Path -LiteralPath $stageDirectory) {
            Remove-Item -LiteralPath $stageDirectory -Recurse -Force -ErrorAction SilentlyContinue
        }
        if (Test-Path -LiteralPath $downloadDirectory) {
            Remove-Item -LiteralPath $downloadDirectory -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}
catch {
    Set-InstallProgress -Status "Installation failed. Preparing error details..." -Indeterminate
    $errorDetails = @(
        "Bootstrapper failure: $($_.Exception.Message)"
        "Exception type: $($_.Exception.GetType().FullName)"
        "Script: $($_.InvocationInfo.ScriptName)"
        "Line: $($_.InvocationInfo.ScriptLineNumber)"
        "Command: $($_.InvocationInfo.Line)"
        "Position: $($_.InvocationInfo.PositionMessage)"
        "Stack trace: $($_.ScriptStackTrace)"
        "Full error: $($_ | Format-List * -Force | Out-String)"
    ) -join [Environment]::NewLine

    $ErrorLogPath = Join-Path $env:TEMP "VSCodeMCPBridge-install-error.log"
    try {
        [IO.File]::WriteAllText(
            $ErrorLogPath,
            $errorDetails + [Environment]::NewLine,
            [Text.UTF8Encoding]::new($false)
        )
    }
    catch {
        [Console]::Error.WriteLine("Could not write installer diagnostics: $($_.Exception.Message)")
    }

    [Console]::Error.WriteLine($errorDetails)
    exit 1
}
finally {
    if ($null -ne $ProgressForm -and -not $ProgressForm.IsDisposed) {
        $ProgressForm.Close()
        $ProgressForm.Dispose()
    }
    if ($TranscriptStarted) {
        Stop-Transcript | Out-Null
    }
}
