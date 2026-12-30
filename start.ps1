# Mechanism Studio を起動する (初回は仮想環境を作成して依存を入れる)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
    py -3.12 -m venv .venv
    & $py -m pip install -r requirements.txt
}
Start-Process 'http://127.0.0.1:8765/'
& $py -X utf8 -m mechstudio serve --port 8765
