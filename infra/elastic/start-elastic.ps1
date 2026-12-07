<#
.SYNOPSIS
  Start local Elasticsearch + Kibana for DART Insight, each in its own window.
  Elasticsearch: http://localhost:9200   Kibana: http://localhost:5601 (ready in ~1-2 min)
  Close the two windows (or press Ctrl+C in them) to stop.
#>
param(
    [string]$InstallDir = 'C:\SSAFY\elastic',
    [string]$Version = '9.5.7'
)
$ErrorActionPreference = 'Stop'
$es = Join-Path $InstallDir "elasticsearch-$Version"
$kb = Join-Path $InstallDir "kibana-$Version"
foreach ($dir in $es, $kb) {
    if (-not (Test-Path $dir)) { throw "$dir not found. Run infra\elastic\install-elastic.ps1 first." }
}
Start-Process -FilePath (Join-Path $es 'bin\elasticsearch.bat') -WorkingDirectory $es
Start-Process -FilePath (Join-Path $kb 'bin\kibana.bat') -WorkingDirectory $kb
Write-Host 'Started. Dashboard: http://localhost:5601/app/dashboards#/view/dart-insight-dashboard'
