<#
.SYNOPSIS
  Install local Elasticsearch + Kibana for DART Insight (Windows, no Docker).

.DESCRIPTION
  Downloads the official Windows zips from artifacts.elastic.co, verifies their SHA-512,
  extracts them, applies the configs in .\config and installs the nori Korean analyzer.
  Safe to re-run: finished steps are skipped and the config block is replaced in place.
  The binaries (~1.1 GB) live in -InstallDir, outside the git repository.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File infra\elastic\install-elastic.ps1
  powershell -ExecutionPolicy Bypass -File infra\elastic\install-elastic.ps1 -InstallDir D:\elastic
#>
param(
    [string]$InstallDir = 'C:\SSAFY\elastic',
    [string]$Version = '9.5.7'
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is very slow with the progress bar
$here = $PSScriptRoot
$base = 'https://artifacts.elastic.co/downloads'
$utf8 = New-Object System.Text.UTF8Encoding($false)
$begin = '# >>> DART Insight (managed by infra/elastic/install-elastic.ps1) >>>'
$end = '# <<< DART Insight <<<'

function Get-Package([string]$product) {
    $zip = "$product-$Version-windows-x86_64.zip"
    $zipPath = Join-Path $InstallDir $zip
    $dir = Join-Path $InstallDir "$product-$Version"
    if (Test-Path $dir) { Write-Host "[skip] $product-$Version already extracted"; return $dir }
    if (-not (Test-Path $zipPath)) {
        Write-Host "[download] $zip"
        Invoke-WebRequest "$base/$product/$zip" -OutFile $zipPath -UseBasicParsing
    }
    # DownloadString always yields text (Invoke-WebRequest returns bytes for this content type).
    $expected = ((New-Object Net.WebClient).DownloadString("$base/$product/$zip.sha512").Trim() -split '\s+')[0]
    $actual = (Get-FileHash $zipPath -Algorithm SHA512).Hash
    if ($actual -ne $expected.ToUpper()) {
        throw "SHA-512 mismatch for $zip. Delete it and run again."
    }
    Write-Host "[ok] SHA-512 verified: $zip"
    Write-Host "[extract] $zip"
    & "$env:SystemRoot\System32\tar.exe" -xf $zipPath -C $InstallDir
    if ($LASTEXITCODE -ne 0) { throw "Extraction failed: $zip" }
    return $dir
}

function Set-ConfigBlock([string]$target, [string]$blockFile) {
    $text = [IO.File]::ReadAllText($target)
    # Drop a previous managed block, or the legacy hand-appended block (it ran to end of file).
    $text = [regex]::Replace($text, "(?s)\r?\n?$([regex]::Escape($begin)).*?$([regex]::Escape($end))\r?\n?", "`n")
    $text = [regex]::Replace($text, "(?s)\r?\n# --- Local (single-node )?dev setup for DART Insight.*$", "`n")
    $block = [IO.File]::ReadAllText($blockFile).TrimEnd()
    $text = $text.TrimEnd() + "`n`n$begin`n$block`n$end`n"
    [IO.File]::WriteAllText($target, $text, $utf8)
    Write-Host "[config] $target"
}

New-Item -ItemType Directory -Force $InstallDir | Out-Null
$es = Get-Package 'elasticsearch'
$kb = Get-Package 'kibana'

Set-ConfigBlock (Join-Path $es 'config\elasticsearch.yml') (Join-Path $here 'config\elasticsearch.dart.yml')
Set-ConfigBlock (Join-Path $kb 'config\kibana.yml') (Join-Path $here 'config\kibana.dart.yml')
Copy-Item (Join-Path $here 'config\heap.options') (Join-Path $es 'config\jvm.options.d\heap.options') -Force
Write-Host '[config] JVM heap 1g'

if (Test-Path (Join-Path $es 'plugins\analysis-nori')) {
    Write-Host '[skip] analysis-nori already installed'
} else {
    Write-Host '[plugin] installing analysis-nori'
    & (Join-Path $es 'bin\elasticsearch-plugin.bat') install --batch analysis-nori
    if ($LASTEXITCODE -ne 0) { throw 'analysis-nori install failed' }
}

Write-Host ''
Write-Host "Done. Start both servers with: infra\elastic\start-elastic.ps1 -InstallDir $InstallDir"
