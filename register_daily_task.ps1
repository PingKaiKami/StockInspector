param(
    [string]$TaskName = "StockInspector Yahoo Watchlist",
    [string]$At = "13:40",
    [ValidateSet("chrome", "edge")]
    [string]$Browser = "chrome",
    [string]$ProfileDir = ""
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$MainScript = Join-Path $ProjectRoot "main.py"

$Python = Get-Command python.exe -ErrorAction SilentlyContinue
if ($Python) {
    $Execute = $Python.Source
    $Argument = "`"$MainScript`" scrape --browser $Browser"
} else {
    $Py = Get-Command py.exe -ErrorAction SilentlyContinue
    if (-not $Py) {
        throw "找不到 python.exe 或 py.exe，請先安裝 Python。"
    }
    $Execute = $Py.Source
    $Argument = "-3 `"$MainScript`" scrape --browser $Browser"
}

if ($ProfileDir) {
    $Argument = "$Argument --profile-dir `"$ProfileDir`""
}

$Action = New-ScheduledTaskAction -Execute $Execute -Argument $Argument -WorkingDirectory $ProjectRoot
$Trigger = New-ScheduledTaskTrigger -Daily -At $At
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -StartWhenAvailable

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Yahoo 台股自選股每日收盤後匯出 Excel" `
    -Force

Write-Host "已建立每日排程：$TaskName @ $At"
Write-Host "執行：$Execute $Argument"
