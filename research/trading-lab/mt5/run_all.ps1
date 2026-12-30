# Import every Gate 2 fixture, run the scripted-order EA in the Strategy Tester and collect MT5 outputs.
# Usage: run_all.ps1 [-Only GT-05,GT-11]
param([string[]]$Only = @())
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$fixtures = Join-Path $root "data\gate2_fixtures"
$outDir = Join-Path $root "data\gate2_mt5_out"
$common = Join-Path $env:APPDATA "MetaQuotes\Terminal\Common\Files\gate2"
$files = Join-Path $PSScriptRoot "terminal\MQL5\Files\gate2"
New-Item -ItemType Directory -Force $outDir, $files | Out-Null
Copy-Item (Join-Path $fixtures "*.csv") $files -Force
$epoch = [DateTime]::new(1970, 1, 1, 0, 0, 0, [DateTimeKind]::Utc)
foreach ($json in Get-ChildItem $fixtures -Filter *.json | Sort-Object Name) {
    $fx = Get-Content $json.FullName -Raw | ConvertFrom-Json
    if ($Only.Count -gt 0 -and $Only -notcontains $fx.id) { continue }
    $first = $epoch.AddMilliseconds([double]$fx.ticks[0][0])
    $last = $epoch.AddMilliseconds([double]$fx.ticks[-1][0])
    $from = $first.ToString("yyyy.MM.dd")
    $to = $last.Date.AddDays(1).ToString("yyyy.MM.dd")
    $imp = & (Join-Path $PSScriptRoot "run_import.ps1") -Fixture $fx.id -Digits $fx.digits -Warmup 300 -TimeoutSec 90
    $rt = ($imp | Where-Object { $_ -match "$([regex]::Escape($fx.id)): source" } | Select-Object -Last 1) -replace ".*-> ", ""
    $tst = & (Join-Path $PSScriptRoot "run_tester.ps1") -Fixture $fx.id -Digits $fx.digits -Orders $fx.orders_spec -From $from -To $to -TimeoutSec 120 -ExtraBars -EndMsc $(if ($fx.expected.end_ms) { $fx.expected.end_ms } else { 0 })
    foreach ($s in "ticks", "fills", "bars", "bars_H4", "bars_D1") { $f = Join-Path $common "$($fx.id).$s.csv"; if (Test-Path $f) { Copy-Item $f $outDir -Force } }
    Copy-Item (Join-Path $files "$($fx.id).readback.csv") $outDir -Force -ErrorAction SilentlyContinue
    "{0,-12} import: {1,-18} tester: {2}" -f $fx.id, $rt, (($tst | Where-Object { $_ -match "file:|force|exited by itself: False" }) -join "; ")
}
