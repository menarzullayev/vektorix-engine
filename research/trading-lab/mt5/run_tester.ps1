# Run Gate2_ScriptedOrders for one fixture in the Strategy Tester of the portable terminal.
# Usage: run_tester.ps1 -Fixture GT-06-A -Digits 5 -Orders "0:BUY:0.10:109950:110200" -From 2024.02.06 -To 2024.02.07
param(
    [Parameter(Mandatory = $true)][string]$Fixture,
    [int]$Digits = 5,
    [string]$Orders = "",
    [Parameter(Mandatory = $true)][string]$From,
    [Parameter(Mandatory = $true)][string]$To,
    [int]$Model = 4,
    [switch]$Quiet,
    [switch]$ExtraBars,
    [long]$EndMsc = 0,
    [int]$TimeoutSec = 180,
    [string]$Symbol = ""
)
$ErrorActionPreference = "Stop"
$term = Join-Path $PSScriptRoot "terminal"
if ($Symbol -eq "") { $Symbol = ($Fixture -replace "-", "_") }
$common = Join-Path $env:APPDATA "MetaQuotes\Terminal\Common\Files\gate2"
New-Item -ItemType Directory -Force $common | Out-Null
foreach ($s in "ticks", "fills", "bars", "bars_H4", "bars_D1") { $f = Join-Path $common "$Fixture.$s.csv"; if (Test-Path $f) { Remove-Item $f -Confirm:$false } }

$presets = Join-Path $term "MQL5\Profiles\Tester"
New-Item -ItemType Directory -Force $presets | Out-Null
$set = @("InpFixture=$Fixture", "InpOrders=$Orders", "InpDigits=$Digits", "InpCommon=true", "InpJournal=$(if ($Quiet) { 'false' } else { 'true' })", "InpExtraBars=$(if ($ExtraBars) { 'true' } else { 'false' })", "InpEndMsc=$EndMsc")
Set-Content -Path (Join-Path $presets "gate2_ea.set") -Value $set -Encoding Unicode

$ini = Join-Path $PSScriptRoot "gate2_tester.ini"
$cfg = @(
    "[Experts]", "AllowLiveTrading=0", "AllowDllImport=0", "Enabled=1",
    "[Tester]",
    "Expert=Gate2\Gate2_ScriptedOrders",
    "ExpertParameters=gate2_ea.set",
    "Symbol=$Symbol",
    "Period=M1",
    "Model=$Model",
    "ExecutionMode=0",
    "Optimization=0",
    "FromDate=$From",
    "ToDate=$To",
    "ForwardMode=0",
    "Deposit=1000000",
    "Currency=USD",
    "Leverage=100",
    "Visual=0",
    "Report=gate2_$Fixture",
    "ReplaceReport=1",
    "ShutdownTerminal=1"
)
Set-Content -Path $ini -Value $cfg -Encoding Unicode

$p = Start-Process -FilePath (Join-Path $term "terminal64.exe") -ArgumentList "/portable", ("/config:`"$ini`"") -PassThru
$exited = $p.WaitForExit($TimeoutSec * 1000)
"terminal exited by itself: $exited"
if (-not $exited) { Stop-Process -Id $p.Id -Force -Confirm:$false; "terminal force-stopped after timeout" }
Get-Process metatester64 -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$term*" } | ForEach-Object { Stop-Process -Id $_.Id -Force -Confirm:$false; "tester agent stopped" }
foreach ($s in "ticks", "fills", "bars") { $f = Join-Path $common "$Fixture.$s.csv"; "$s file: " + $(if (Test-Path $f) { "$([math]::Round((Get-Item $f).Length / 1KB)) KB" } else { "MISSING" }) }
