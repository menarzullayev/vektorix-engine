# Demo swap/commission test: run SwapTest.mq5 in the portable terminal with the account it last used.
# Usage: run_swaptest.ps1 -Action open|snapshot|close
# The script itself refuses to act unless the account is a DEMO account on a "Trial" server.
param([Parameter(Mandatory = $true)][ValidateSet("open", "snapshot", "close")][string]$Action, [int]$TimeoutSec = 180)
$ErrorActionPreference = "Stop"
$term = Join-Path $PSScriptRoot "terminal"
$log = Join-Path $PSScriptRoot "swaptest_runs.log"
"$(Get-Date -Format s) start $Action" | Add-Content $log
$running = Get-Process terminal64 -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$term*" }
foreach ($p in $running) { $null = $p.CloseMainWindow(); if (-not $p.WaitForExit(40000)) { "$(Get-Date -Format s) terminal busy, skipped" | Add-Content $log; throw "the open terminal did not close" } }
$presets = Join-Path $term "MQL5\Presets"
New-Item -ItemType Directory -Force $presets | Out-Null
# The expected account number lives only in a local file next to this script; it is never printed and never committed.
$acct = Join-Path $PSScriptRoot "swaptest_account.local"
$login = if (Test-Path $acct) { ((Get-Content $acct -TotalCount 1) -replace "\D", "") } else { "0" }
if ($Action -ne "snapshot" -and $login -eq "0") { "$(Get-Date -Format s) $Action refused: swaptest_account.local missing" | Add-Content $log; throw "swaptest_account.local with the demo account number is required for $Action" }
Set-Content -Path (Join-Path $presets "swaptest.set") -Value @("InpAction=$Action", "InpSymbols=EURUSD,XAUUSD", "InpMagic=20261116", "InpClose=true", "InpExpectedLogin=$login") -Encoding Unicode
$ini = Join-Path $PSScriptRoot "swaptest.ini"
# AllowLiveTrading=1 is the terminal's "algo trading" switch; the account is a demo account and the script checks it.
Set-Content -Path $ini -Value @("[Experts]", "AllowLiveTrading=1", "AllowDllImport=0", "Enabled=1", "[StartUp]", "Script=Spec\SwapTest", "Symbol=EURUSD", "Period=H1", "ScriptParameters=swaptest.set") -Encoding Unicode
$dir = Join-Path $term "MQL5\Files\swaptest"
New-Item -ItemType Directory -Force $dir | Out-Null
$before = @(Get-ChildItem $dir -Filter *.csv).Count
$p = Start-Process -FilePath (Join-Path $term "terminal64.exe") -ArgumentList "/portable", ("/config:`"$ini`"") -PassThru
if (-not $p.WaitForExit($TimeoutSec * 1000)) { $null = $p.CloseMainWindow(); if (-not $p.WaitForExit(30000)) { Stop-Process -Id $p.Id -Force -Confirm:$false } }
$f = Get-ChildItem $dir -Filter *.csv | Sort-Object LastWriteTime | Select-Object -Last 1
if (@(Get-ChildItem $dir -Filter *.csv).Count -le $before) { "$(Get-Date -Format s) $Action wrote no file" | Add-Content $log; throw "no output file was written" }
$dest = Join-Path (Split-Path $PSScriptRoot -Parent) "data\broker_spec\swaptest"
New-Item -ItemType Directory -Force $dest | Out-Null
Copy-Item $f.FullName $dest -Force
"$(Get-Date -Format s) $Action ok $($f.Name)" | Add-Content $log
Get-Content $f.FullName
