# Run Export_SymbolSpec in the portable terminal on the account it last used and print the newest CSV path.
# Usage: run_spec.ps1 [-Symbols "EURUSD,GBPUSD,XAUUSD"]
param([string]$Symbols = "EURUSD,GBPUSD,XAUUSD", [int]$TimeoutSec = 90)
$ErrorActionPreference = "Stop"
$term = Join-Path $PSScriptRoot "terminal"
$running = Get-Process terminal64 -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$term*" }
foreach ($p in $running) { $null = $p.CloseMainWindow(); if (-not $p.WaitForExit(40000)) { throw "the open terminal did not close; close it by hand and retry" } }
$presets = Join-Path $term "MQL5\Presets"
New-Item -ItemType Directory -Force $presets | Out-Null
Set-Content -Path (Join-Path $presets "spec_export.set") -Value @("InpSymbols=$Symbols") -Encoding Unicode
$ini = Join-Path $PSScriptRoot "spec_export.ini"
Set-Content -Path $ini -Value @("[Experts]", "AllowLiveTrading=0", "AllowDllImport=0", "Enabled=1", "[StartUp]", "Script=Spec\Export_SymbolSpec", "Symbol=EURUSD", "Period=H1", "ScriptParameters=spec_export.set") -Encoding Unicode
$dir = Join-Path $term "MQL5\Files\spec"
New-Item -ItemType Directory -Force $dir | Out-Null
$before = @(Get-ChildItem $dir -Filter *.csv).Count
$p = Start-Process -FilePath (Join-Path $term "terminal64.exe") -ArgumentList "/portable", ("/config:`"$ini`"") -PassThru
$deadline = (Get-Date).AddSeconds($TimeoutSec)
while ((Get-Date) -lt $deadline -and @(Get-ChildItem $dir -Filter *.csv).Count -le $before) { Start-Sleep -Milliseconds 500 }
Start-Sleep -Seconds 3
$null = $p.CloseMainWindow()
if (-not $p.WaitForExit(40000)) { Stop-Process -Id $p.Id -Force -Confirm:$false; "terminal force-stopped" }
$f = Get-ChildItem $dir -Filter *.csv | Sort-Object LastWriteTime | Select-Object -Last 1
if (@(Get-ChildItem $dir -Filter *.csv).Count -le $before) { throw "no new spec file was written" }
$f.FullName
