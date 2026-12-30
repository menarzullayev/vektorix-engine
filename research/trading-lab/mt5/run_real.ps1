# Import one prepared real month (.tk) into a custom symbol, run the scripted-order EA in the tester, collect outputs.
# Usage: run_real.ps1 -Name EX_EURUSD_2017-10 [-ExtraBars]
param([Parameter(Mandatory = $true)][string]$Name, [switch]$ExtraBars, [int]$ImportTimeoutSec = 900, [int]$TesterTimeoutSec = 1800)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$work = Join-Path $root "data\gate2_real"
$meta = Get-Content (Join-Path $work "$Name.json") -Raw | ConvertFrom-Json
$term = Join-Path $PSScriptRoot "terminal"
$files = Join-Path $term "MQL5\Files\gate2"
$common = Join-Path $env:APPDATA "MetaQuotes\Terminal\Common\Files\gate2"
$outDir = Join-Path $work "mt5_out"
New-Item -ItemType Directory -Force $files, $outDir | Out-Null
Copy-Item (Join-Path $work "$Name.tk") $files -Force
$symbol = $Name -replace "-", "_"
$customBefore = (Get-ChildItem (Join-Path $term "Bases\Custom") -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum

$sw = [Diagnostics.Stopwatch]::StartNew()
$imp = & (Join-Path $PSScriptRoot "run_import.ps1") -Fixture $Name -Digits $meta.digits -Binary -Warmup 300 -TimeoutSec $ImportTimeoutSec -Symbol $symbol
$importSec = [math]::Round($sw.Elapsed.TotalSeconds, 1)
$imp | Where-Object { $_ -match "$([regex]::Escape($Name)): (CustomTicksReplace|CopyTicksRange|source|M1 bars|warm)|terminal (closed|force)|exited" } | ForEach-Object { ($_ -split "`t")[-1] }
$customAfter = (Get-ChildItem (Join-Path $term "Bases\Custom") -Recurse -File | Measure-Object Length -Sum).Sum

$sw.Restart()
$args2 = @{ Fixture = $Name; Digits = $meta.digits; Orders = $meta.orders_spec; From = $meta.from; To = $meta.to; TimeoutSec = $TesterTimeoutSec; Symbol = $symbol; Quiet = $true; EndMsc = [long]$meta.last_ms }
if ($ExtraBars) { $args2.ExtraBars = $true }
& (Join-Path $PSScriptRoot "run_tester.ps1") @args2
$testerSec = [math]::Round($sw.Elapsed.TotalSeconds, 1)

Copy-Item (Join-Path $files "$Name.readback.csv") $outDir -Force -ErrorAction SilentlyContinue
foreach ($s in "ticks", "fills", "bars", "bars_H4", "bars_D1") { $f = Join-Path $common "$Name.$s.csv"; if (Test-Path $f) { Copy-Item $f $outDir -Force } }
$stats = [ordered]@{ name = $Name; import_seconds = $importSec; tester_seconds = $testerSec; custom_base_bytes_added = ($customAfter - $customBefore); tk_bytes = (Get-Item (Join-Path $work "$Name.tk")).Length }
$stats | ConvertTo-Json | Set-Content (Join-Path $work "$Name.mt5stats.json") -Encoding UTF8
"import $importSec s, tester $testerSec s, custom base grew by $([math]::Round(($customAfter - $customBefore) / 1MB, 1)) MB"
$a = Get-ChildItem (Join-Path $term "Tester\Agent-127.0.0.1-3000\logs") -Filter *.log | Sort-Object LastWriteTime | Select-Object -Last 1
Get-Content $a.FullName -Encoding Unicode | Select-Object -Last 60 | Where-Object { $_ -match "real ticks|generating|ticks, .* bars generated|GATE2\|(SUMMARY|ERROR)|start time changed|discard|mismatch|failed|EURUSD:" } | ForEach-Object { (($_ -split "`t")[-2..-1] -join " ") -replace "\b\d{8,}\b", "<login>" }
