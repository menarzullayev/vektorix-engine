# Export the broker's tick history for one symbol and date range from the account the portable terminal last used.
# Usage: run_ticks.ps1 -Symbol EURUSD -From 2026.10.19 -To 2026.10.24
param([Parameter(Mandatory = $true)][string]$Symbol, [Parameter(Mandatory = $true)][string]$From, [Parameter(Mandatory = $true)][string]$To, [int]$TimeoutSec = 600)
$ErrorActionPreference = "Stop"
$term = Join-Path $PSScriptRoot "terminal"
$running = Get-Process terminal64 -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$term*" }
foreach ($p in $running) { $null = $p.CloseMainWindow(); if (-not $p.WaitForExit(40000)) { throw "the open terminal did not close; close it by hand and retry" } }
$presets = Join-Path $term "MQL5\Presets"
Set-Content -Path (Join-Path $presets "ticks_export.set") -Value @("InpSymbol=$Symbol", "InpFrom=$From", "InpTo=$To", "InpClose=true") -Encoding Unicode
$ini = Join-Path $PSScriptRoot "ticks_export.ini"
Set-Content -Path $ini -Value @("[Experts]", "AllowLiveTrading=0", "AllowDllImport=0", "Enabled=1", "[StartUp]", "Script=Spec\Export_Ticks", "Symbol=$Symbol", "Period=H1", "ScriptParameters=ticks_export.set") -Encoding Unicode
$out = Join-Path $term ("MQL5\Files\ticks\{0}_{1}_{2}.csv" -f $Symbol, ($From -replace "\.", ""), ($To -replace "\.", ""))
if (Test-Path $out) { Remove-Item $out -Confirm:$false }
$p = Start-Process -FilePath (Join-Path $term "terminal64.exe") -ArgumentList "/portable", ("/config:`"$ini`"") -PassThru
if (-not $p.WaitForExit($TimeoutSec * 1000)) { $null = $p.CloseMainWindow(); if (-not $p.WaitForExit(30000)) { Stop-Process -Id $p.Id -Force -Confirm:$false }; "terminal stopped after timeout" }
$log = Get-ChildItem (Join-Path $term "MQL5\Logs") -Filter *.log | Sort-Object LastWriteTime | Select-Object -Last 1
Get-Content $log.FullName -Encoding Unicode | Select-String "TICKS\|" | Select-Object -Last 12 | ForEach-Object { ($_.Line -split "`t")[-1] }
if (Test-Path $out) { "$out ($([math]::Round((Get-Item $out).Length / 1MB, 1)) MB)" } else { "no output file" }
