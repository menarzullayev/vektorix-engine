# Measure the delay of the MT5 economic calendar in a portable terminal that is already logged in to a demo account.
# Read-only: algorithmic trading is switched off for the run. The terminal closes by itself after -Minutes; 0 = runs until stopped.
# Usage: run_calendar_lag.ps1 -Mt5Dir D:\path\mt5 -Minutes 480
param([Parameter(Mandatory = $true)][string]$Mt5Dir, [Parameter(Mandatory = $true)][int]$Minutes)
$ErrorActionPreference = "Stop"
$term = Join-Path $Mt5Dir "terminal"
if (Get-Process terminal64 -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$term\*" }) { throw "the terminal is already running (another job?); not touching it" }
$dir = Join-Path $term "MQL5\Scripts\Spec"
New-Item -ItemType Directory -Force $dir | Out-Null
Copy-Item (Join-Path $PSScriptRoot "..\..\mql5\News_CalendarLag.mq5") $dir -Force
$ex5 = Join-Path $dir "News_CalendarLag.ex5"
if (Test-Path $ex5) { Remove-Item $ex5 -Confirm:$false }
$log = Join-Path $dir "News_CalendarLag.log"
Start-Process (Join-Path $term "MetaEditor64.exe") -ArgumentList "/portable", "/compile:`"$dir\News_CalendarLag.mq5`"", "/log:`"$log`"" -Wait
Get-Content $log -Encoding Unicode | Select-Object -Last 3
if (-not (Test-Path $ex5)) { throw "compilation failed, see $log" }
New-Item -ItemType Directory -Force (Join-Path $term "MQL5\Files\news"), (Join-Path $term "MQL5\Presets") | Out-Null
Set-Content -Path (Join-Path $term "MQL5\Presets\calendar_lag.set") -Value @("InpMinutes=$Minutes", "InpClose=true") -Encoding Unicode
$ini = Join-Path $Mt5Dir "calendar_lag.ini"
Set-Content -Path $ini -Value @("[Experts]", "AllowLiveTrading=0", "AllowDllImport=0", "Enabled=1", "[StartUp]", "Script=Spec\News_CalendarLag", "Symbol=EURUSD", "Period=H1", "ScriptParameters=calendar_lag.set") -Encoding Unicode
$p = Start-Process -FilePath (Join-Path $term "terminal64.exe") -ArgumentList "/portable", ("/config:`"$ini`"") -PassThru
"started terminal pid $($p.Id) for $Minutes min; files: $term\MQL5\Files\news"
