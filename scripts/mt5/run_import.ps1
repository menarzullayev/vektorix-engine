# Run Gate2_ImportTicks for one fixture in the portable terminal and stop the terminal afterwards.
# Usage: run_import.ps1 -Fixture GT-02 -Digits 5 [-Rates] [-Binary] [-TimeoutSec 90]
param(
    [Parameter(Mandatory = $true)][string]$Fixture,
    [int]$Digits = 5,
    [switch]$Rates,
    [switch]$Binary,
    [int]$Warmup = 0,
    [int]$TimeoutSec = 90,
    [string]$Symbol = ""
)
$ErrorActionPreference = "Stop"
$term = Join-Path $PSScriptRoot "terminal"
if ($Symbol -eq "") { $Symbol = ($Fixture -replace "-", "_") }
$files = Join-Path $term "MQL5\Files\gate2"
$readback = Join-Path $files "$Fixture.readback.csv"
if (Test-Path $readback) { Remove-Item $readback -Confirm:$false }

$presets = Join-Path $term "MQL5\Presets"
New-Item -ItemType Directory -Force $presets | Out-Null
$set = @(
    "InpFixture=$Fixture",
    "InpSymbol=$Symbol",
    "InpDigits=$Digits",
    "InpRecreate=true",
    "InpBinary=$(if ($Binary) { 'true' } else { 'false' })",
    "InpRates=$(if ($Rates) { 'true' } else { 'false' })",
    "InpWarmup=$Warmup",
    "InpClose=true"
)
Set-Content -Path (Join-Path $presets "gate2_import.set") -Value $set -Encoding Unicode

$ini = Join-Path $PSScriptRoot "gate2_import.ini"
$cfg = @(
    "[Experts]",
    "AllowLiveTrading=0",
    "AllowDllImport=0",
    "Enabled=1",
    "Account=0",
    "Profile=0",
    "[StartUp]",
    "Script=Gate2\Gate2_ImportTicks",
    "Symbol=EURUSD",
    "Period=H1",
    "ScriptParameters=gate2_import.set"
)
Set-Content -Path $ini -Value $cfg -Encoding Unicode

$p = Start-Process -FilePath (Join-Path $term "terminal64.exe") -ArgumentList "/portable", ("/config:`"$ini`"") -PassThru
$deadline = (Get-Date).AddSeconds($TimeoutSec)
while ((Get-Date) -lt $deadline -and -not $p.HasExited) { Start-Sleep -Milliseconds 500 }
"terminal pid $($p.Id), exited: $($p.HasExited), readback exists: $(Test-Path $readback)"
if (-not $p.HasExited) {
    $null = $p.CloseMainWindow()
    if (-not $p.WaitForExit(45000)) { Stop-Process -Id $p.Id -Force -Confirm:$false; "terminal force-stopped" } else { "terminal closed" }
}
$log = Get-ChildItem (Join-Path $term "MQL5\Logs") -Filter *.log -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
if ($log) { "--- MQL5 log (" + $log.Name + ")"; Get-Content $log.FullName -Encoding Unicode | Where-Object { $_ -match "Gate2|$Fixture" } | Select-Object -Last 12 }

