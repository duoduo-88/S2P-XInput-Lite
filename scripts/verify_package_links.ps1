param(
    [Parameter(Mandatory = $true)]
    [string]$ApplicationDirectory
)

# Fail when a packaged document links to, or shows, a file that the package
# does not contain. Third-party texts and the firmware source keep the links of
# their own projects and are not checked.
$ErrorActionPreference = "Stop"
$root = (Resolve-Path -LiteralPath $ApplicationDirectory).Path.TrimEnd("\") + "\"
$documents = @(Get-ChildItem -LiteralPath $root -File -Filter "*.md")
foreach ($name in @("docs", "manual")) {
    $directory = Join-Path $root $name
    if (Test-Path -LiteralPath $directory -PathType Container) {
        $documents += @(
            Get-ChildItem -LiteralPath $directory -File -Filter "*.md" -Recurse
        )
    }
}

$missing = @()
$linkPattern = '\]\(\s*<?([^)\s>]+)|(?:src|href)="([^"]+)"'
foreach ($document in $documents) {
    $text = [System.IO.File]::ReadAllText($document.FullName)
    foreach ($match in [regex]::Matches($text, $linkPattern)) {
        $link = $match.Groups[1].Value + $match.Groups[2].Value
        $target = [System.Uri]::UnescapeDataString(($link -split "[#?]", 2)[0])
        # Anchors, and addresses such as https: or mailto:.
        if (-not $target -or $target -match '^(?:[A-Za-z][A-Za-z0-9+.-]*:|//)') {
            continue
        }
        if (-not (Test-Path -LiteralPath (Join-Path $document.DirectoryName $target))) {
            $missing += "$($document.FullName.Substring($root.Length)) -> $link"
        }
    }
}
if ($missing.Count) {
    throw (
        "Packaged documents link to missing files:`n  " +
        (($missing | Sort-Object -Unique) -join "`n  ")
    )
}
Write-Output "Checked the links of $($documents.Count) packaged documents"
