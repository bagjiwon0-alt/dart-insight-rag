# Run from the DART_Insight project root in Windows PowerShell.
$ErrorActionPreference = 'Stop'
if (-not (Test-Path 'app.py')) { throw 'Run this from the DART_Insight project root.' }
if (-not (Test-Path '.venv\Scripts\python.exe')) { py -3.12 -m venv .venv }
$Python = '.\.venv\Scripts\python.exe'
& $Python -m pip install --upgrade pip
& $Python -m pip install -r requirements.txt
if (-not (Test-Path '.env')) {
  Copy-Item '.env.example' '.env'
  Write-Host 'Created .env. Edit GMS_KEY before checking the live GMS connection.'
}
Write-Host 'Install complete. Next: python -m scripts.check_gms, prepare_data, build_index, then streamlit.'
