param(
    [string]$PackageDirectory,
    [string]$ZipPath
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$buildRoot = [System.IO.Path]::GetFullPath((Join-Path $repoRoot "build"))

function Assert-BuildPath {
    param([string]$Path)

    $resolved = [System.IO.Path]::GetFullPath($Path)
    $prefix = $buildRoot.TrimEnd("\") + "\"
    if (-not $resolved.StartsWith(
        $prefix,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        throw "Verification workspace must stay under the repository build directory."
    }
}

function Get-RelativePath {
    param(
        [string]$BasePath,
        [string]$Path
    )

    $baseUri = New-Object System.Uri(
        ([System.IO.Path]::GetFullPath($BasePath).TrimEnd("\") + "\")
    )
    $pathUri = New-Object System.Uri([System.IO.Path]::GetFullPath($Path))
    return [System.Uri]::UnescapeDataString(
        $baseUri.MakeRelativeUri($pathUri).ToString()
    ).Replace("/", "\")
}

if ([bool]$PackageDirectory -eq [bool]$ZipPath) {
    throw "Specify exactly one of -PackageDirectory or -ZipPath."
}

if ($ZipPath) {
    $ZipPath = [System.IO.Path]::GetFullPath($ZipPath)
    if (-not (Test-Path -LiteralPath $ZipPath -PathType Leaf)) {
        throw "Release ZIP was not found: $ZipPath"
    }
    $verificationRoot = Join-Path $buildRoot "verify-release"
    Assert-BuildPath $verificationRoot
    if (Test-Path -LiteralPath $verificationRoot) {
        Remove-Item -LiteralPath $verificationRoot -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $verificationRoot | Out-Null
    Expand-Archive -LiteralPath $ZipPath -DestinationPath $verificationRoot
    $packageDirectories = @(
        Get-ChildItem -LiteralPath $verificationRoot -Directory
    )
    if ($packageDirectories.Count -ne 1) {
        throw "Release ZIP must contain exactly one top-level directory."
    }
    $PackageDirectory = $packageDirectories[0].FullName
}

$PackageDirectory = [System.IO.Path]::GetFullPath($PackageDirectory)
if (-not (Test-Path -LiteralPath $PackageDirectory -PathType Container)) {
    throw "Release package directory was not found: $PackageDirectory"
}

$ApplicationDirectory = Join-Path $PackageDirectory "app"
$expectedRootEntries = @("app", "S2P-XInput-Lite.exe", "GamepadTester.exe", "START_HERE.txt")
$actualRootEntries = @(Get-ChildItem -LiteralPath $PackageDirectory -Force | Select-Object -ExpandProperty Name)
if (Compare-Object ($expectedRootEntries | Sort-Object) ($actualRootEntries | Sort-Object)) {
    throw "Package root must contain only app, the two launchers and START_HERE.txt."
}
$versionFile = Join-Path $ApplicationDirectory "src\version.py"
if (-not (Test-Path -LiteralPath $versionFile -PathType Leaf)) {
    throw "Release package is missing src\version.py."
}
$versionMatch = Select-String `
    -LiteralPath $versionFile `
    -Pattern '^\s*VERSION\s*=\s*"([^"]+)"\s*$'
if (-not $versionMatch) {
    throw "Could not read VERSION from packaged src\version.py."
}
$version = $versionMatch.Matches[0].Groups[1].Value
$versionSlug = $version -replace "\s+", "-"
$expectedName = "S2P-XInput-Lite-v$versionSlug"
if ((Split-Path -Leaf $PackageDirectory) -ne $expectedName) {
    throw "Package directory name does not match version: expected $expectedName."
}
$startHere = Get-Content -LiteralPath (Join-Path $PackageDirectory "START_HERE.txt") -Raw -Encoding utf8
if (-not $startHere.StartsWith("S2P-XInput-Lite v$version") -or
    -not $startHere.Contains("app\RELEASE_NOTES_v$versionSlug.md")) {
    throw "START_HERE.txt must match the packaged release version."
}

$required = @(
    "S2P-XInput-Lite.exe",
    "GamepadTester.exe",
    "START_HERE.txt",
    "LAUNCHER_BUILD.json",
    "LICENSE",
    "README.md",
    "README_zh-TW.md",
    "RELEASE_NOTES_v$versionSlug.md",
    "docs\aim-performance.md",
    "docs\bridge-host-shutdown.md",
    "docs\usb-hid-standardization.md",
    "image\icon.ico",
    "THIRD_PARTY_NOTICES.md",
    "third_party\README.md",
    "third_party\ASSET_PROVENANCE.md",
    "third_party\licenses\adafruit-tinyusb-xinput\LICENSE",
    "third_party\licenses\esp-idf-5.5.4\LICENSE",
    "third_party\licenses\esp-tinyusb-1.7.6\LICENSE",
    "third_party\licenses\esptool-4.11.0\LICENSE",
    "third_party\licenses\esptool-4.11.0\UPSTREAM_README.md",
    "third_party\licenses\fusion-1.2.11\LICENSE.md",
    "third_party\licenses\gp2040-ce\LICENSE",
    "third_party\licenses\pyserial-3.5\LICENSE.txt",
    "third_party\licenses\pywinrt-3.2.1\LICENSE",
    "third_party\licenses\tinyusb-0.19.0\LICENSE",
    "third_party\sources\esptool-v4.11.0-source.zip",
    "runtime\python.exe",
    "runtime\pythonw.exe",
    "runtime\Lib\site-packages\pyserial-3.5.dist-info\LICENSE.txt",
    "runtime\Lib\site-packages\winrt_runtime-3.2.1.dist-info\LICENSE",
    "src\config_gui.py",
    "src\gamepad_test_app.py",
    "src\update_manager.py",
    "src\main.py",
    "src\layers\mouse.json",
    "src\requirements.txt",
    "src\requirements-binary.txt",
    "src\fonts\S2PAimSans-Regular.ttf",
    "src\fonts\S2PAimSans-Bold.ttf",
    "src\fonts\OFL.txt",
    "src\raw_hid_probe.exe",
    "src\raw_hid_stream_probe.exe",
    "src\gamepad_render_native.dll",
    "src\profiles\System Default.ini",
    "esp32s3\firmware\bootloader.bin",
    "esp32s3\firmware\partition-table.bin",
    "esp32s3\firmware\esp32s3_bluedroid_bridge.bin",
    "esp32s3\firmware\usb-descriptors.json",
    "esp32s3\firmware\SHA256SUMS.txt",
    "esp32s3\source\README.md",
    "esp32s3\source\esp32s3_usb_bridge_bluedroid\CMakeLists.txt",
    "esp32s3\source\esp32s3_usb_bridge_bluedroid\dependencies.lock",
    "esp32s3\source\esp32s3_usb_bridge_bluedroid\sdkconfig.defaults",
    "esp32s3\source\esp32s3_usb_bridge_bluedroid\main\main.c",
    "esp32s3\source\esp32s3_usb_bridge_bluedroid\main\standalone_xinput.c",
    "esp32s3\tools\esptool.exe",
    "SHA256SUMS.txt"
)
foreach ($relative in $required) {
    $base = if ($relative -in @("S2P-XInput-Lite.exe", "GamepadTester.exe", "START_HERE.txt")) {
        $PackageDirectory
    } else { $ApplicationDirectory }
    $path = Join-Path $base $relative
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Release package is missing required file: $relative"
    }
}

& (Join-Path $PSScriptRoot "verify_package_links.ps1") `
    -ApplicationDirectory $ApplicationDirectory

$usbEvidence = Get-Content -LiteralPath (
    Join-Path $ApplicationDirectory "esp32s3\firmware\usb-descriptors.json"
) -Raw -Encoding utf8 | ConvertFrom-Json
$applicationHash = (Get-FileHash -LiteralPath (
    Join-Path $ApplicationDirectory "esp32s3\firmware\esp32s3_bluedroid_bridge.bin"
) -Algorithm SHA256).Hash
if (
    $usbEvidence.schema -ne 1 -or
    $usbEvidence.application_sha256 -ne $applicationHash -or
    $usbEvidence.personalities.bridge.vid_pid -ne "303A:4001" -or
    $usbEvidence.personalities.hid.vid_pid -ne "303A:4005" -or
    $usbEvidence.personalities.bridge_hid.vid_pid -ne "303A:4001"
) {
    throw "USB descriptor evidence does not match the bundled firmware personalities."
}

$esptoolPath = Join-Path $ApplicationDirectory "esp32s3\tools\esptool.exe"
$expectedEsptoolHash = (
    "71B8C5E129A44E26851BD8E59DC8D299" +
    "A1EB07BBD445A8E0A49ED64A0444ED1A"
)
$actualEsptoolHash = (
    Get-FileHash -LiteralPath $esptoolPath -Algorithm SHA256
).Hash
if ($actualEsptoolHash -ne $expectedEsptoolHash) {
    throw "Packaged esptool.exe is not the audited official v4.11.0 binary."
}

$esptoolSourcePath = Join-Path $ApplicationDirectory (
    "third_party\sources\esptool-v4.11.0-source.zip"
)
$expectedEsptoolSourceHash = (
    "18B07BF6307C659A7752F81113C4EBFF" +
    "56F656B95FDB4D08296240E4A6030793"
)
$actualEsptoolSourceHash = (
    Get-FileHash -LiteralPath $esptoolSourcePath -Algorithm SHA256
).Hash
if ($actualEsptoolSourceHash -ne $expectedEsptoolSourceHash) {
    throw "Packaged esptool source is not the audited v4.11.0 tag archive."
}

$launcherMetadataPath = Join-Path $ApplicationDirectory "LAUNCHER_BUILD.json"
try {
    $launcherMetadata = Get-Content `
        -LiteralPath $launcherMetadataPath `
        -Raw `
        -Encoding utf8 | ConvertFrom-Json
}
catch {
    throw "Launcher build metadata is invalid: $($_.Exception.Message)"
}
if (
    $launcherMetadata.schema_version -ne 1 -or
    $launcherMetadata.source_version -ne $version -or
    $launcherMetadata.portable_layout -ne 2
) {
    throw "Packaged launcher version does not match source VERSION $version."
}
foreach ($name in @("S2P-XInput-Lite.exe", "GamepadTester.exe")) {
    $entry = $launcherMetadata.launchers.PSObject.Properties[$name].Value
    if ($null -eq $entry -or $entry.sha256 -notmatch '^[0-9A-Fa-f]{64}$') {
        throw "Launcher build metadata is missing a valid hash for $name."
    }
    $actualHash = (
        Get-FileHash `
            -LiteralPath (Join-Path $PackageDirectory $name) `
            -Algorithm SHA256
    ).Hash
    if ($actualHash -ne $entry.sha256) {
        throw "Packaged launcher hash does not match $name."
    }
}

$forbiddenFiles = @(
    "src\config.ini",
    "src\controller_status.json",
    "src\profiles\ZZZ.ini",
    "esp32s3\source\esp32s3_usb_bridge_bluedroid\sdkconfig",
    "esp32s3\source\esp32s3_usb_bridge_bluedroid\build",
    "esp32s3\source\esp32s3_usb_bridge_bluedroid\managed_components"
)
foreach ($relative in $forbiddenFiles) {
    if (Test-Path -LiteralPath (Join-Path $ApplicationDirectory $relative)) {
        throw "Release package contains local state: $relative"
    }
}
$cacheDirectories = @(
    Get-ChildItem -LiteralPath $PackageDirectory -Directory -Recurse -Force |
        Where-Object { $_.Name -eq "__pycache__" }
)
if ($cacheDirectories.Count) {
    throw "Release package contains __pycache__ directories."
}

$expectedProfiles = @(
    "Action.ini",
    "Audio.ini",
    "FPS-COMP.ini",
    "FPS-IMM.ini",
    "General.ini",
    "Movie.ini",
    "Racing.ini",
    "Rhythm.ini",
    "System Default.ini"
)
$profileDirectory = Join-Path $ApplicationDirectory "src\profiles"
$actualProfiles = @(
    Get-ChildItem -LiteralPath $profileDirectory -File -Filter "*.ini" |
        Select-Object -ExpandProperty Name |
        Sort-Object
)
$profileDifference = Compare-Object `
    -ReferenceObject ($expectedProfiles | Sort-Object) `
    -DifferenceObject $actualProfiles
if ($profileDifference) {
    throw "Release package profile allowlist does not match the bundled profiles."
}

$manifestPath = Join-Path $ApplicationDirectory "SHA256SUMS.txt"
$manifestLines = Get-Content -LiteralPath $manifestPath -Encoding utf8
$manifestEntries = [System.Collections.Generic.Dictionary[string,string]]::new(
    [System.StringComparer]::OrdinalIgnoreCase
)
$packagePrefix = $PackageDirectory.TrimEnd("\") + "\"
foreach ($line in $manifestLines) {
    if ($line -notmatch '^([0-9A-F]{64})  (.+)$') {
        throw "Malformed SHA256SUMS entry: $line"
    }
    $expectedHash = $Matches[1]
    $relative = $Matches[2].Replace("/", "\")
    $segments = @($relative -split "\\")
    if (
        [System.IO.Path]::IsPathRooted($relative) -or
        $segments.Count -eq 0 -or
        @($segments | Where-Object { $_ -in @("", ".", "..") }).Count
    ) {
        throw "Unsafe SHA256SUMS path: $relative"
    }
    $path = [System.IO.Path]::GetFullPath(
        (Join-Path $PackageDirectory $relative)
    )
    if (-not $path.StartsWith(
        $packagePrefix,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        throw "SHA256SUMS path escapes the package: $relative"
    }
    $normalizedRelative = Get-RelativePath `
        -BasePath $PackageDirectory `
        -Path $path
    if ($path -eq $manifestPath) {
        throw "SHA256SUMS must not contain a hash for itself."
    }
    if ($manifestEntries.ContainsKey($normalizedRelative)) {
        throw "Duplicate SHA256SUMS entry: $normalizedRelative"
    }
    $manifestEntries.Add($normalizedRelative, $expectedHash)
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "SHA256SUMS references a missing file: $normalizedRelative"
    }
    $actualHash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
    if ($actualHash -ne $expectedHash) {
        throw "SHA-256 mismatch for $normalizedRelative."
    }
}

$actualPayload = [System.Collections.Generic.HashSet[string]]::new(
    [System.StringComparer]::OrdinalIgnoreCase
)
foreach ($file in (
    Get-ChildItem -LiteralPath $PackageDirectory -File -Recurse
)) {
    if ($file.FullName -eq $manifestPath) {
        continue
    }
    $relative = Get-RelativePath `
        -BasePath $PackageDirectory `
        -Path $file.FullName
    [void]$actualPayload.Add($relative)
}
$unlistedPayload = @(
    $actualPayload |
        Where-Object { -not $manifestEntries.ContainsKey($_) } |
        Sort-Object
)
$missingPayload = @(
    $manifestEntries.Keys |
        Where-Object { -not $actualPayload.Contains($_) } |
        Sort-Object
)
if (
    $manifestEntries.Count -ne $actualPayload.Count -or
    $unlistedPayload.Count -or
    $missingPayload.Count
) {
    $details = @()
    if ($unlistedPayload.Count) {
        $details += "unlisted: $($unlistedPayload -join ', ')"
    }
    if ($missingPayload.Count) {
        $details += "missing: $($missingPayload -join ', ')"
    }
    throw "SHA256SUMS does not exactly cover the package payload ($($details -join '; '))."
}

$runtimePython = Join-Path $ApplicationDirectory "runtime\python.exe"
$importCheck = (
    "import config_gui, gamepad_test_window, main; " +
    "from gamepad_render_native import load_render_library; " +
    "native = load_render_library(); " +
    "assert native is not None and native.aim_project_tiles and native.s2p_trail_update; " +
    "print('release import smoke test passed')"
)
& $runtimePython -B -c $importCheck
if ($LASTEXITCODE -ne 0) {
    throw "Packaged runtime import smoke test failed."
}

$fileCount = @(
    Get-ChildItem -LiteralPath $PackageDirectory -File -Recurse
).Count
$relativePackage = Get-RelativePath -BasePath $repoRoot -Path $PackageDirectory
Write-Output "Verified $expectedName ($fileCount files) at $relativePackage"
