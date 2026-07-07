param(
    [ValidateSet("chrome", "edge")]
    [string]$Browser = "chrome",
    [int]$Port = 9222
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProfileRoot = Join-Path $ProjectRoot ".manual_browser_profile\$Browser"
New-Item -ItemType Directory -Force -Path $ProfileRoot | Out-Null

if ($Browser -eq "edge") {
    $BrowserExe = Get-Command msedge.exe -ErrorAction SilentlyContinue
    if (-not $BrowserExe) {
        $Candidates = @(
            "$env:ProgramFiles (x86)\Microsoft\Edge\Application\msedge.exe",
            "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe"
        )
        $BrowserExe = $Candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    } else {
        $BrowserExe = $BrowserExe.Source
    }
} else {
    $BrowserExe = Get-Command chrome.exe -ErrorAction SilentlyContinue
    if (-not $BrowserExe) {
        $Candidates = @(
            "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
            "$env:ProgramFiles (x86)\Google\Chrome\Application\chrome.exe",
            "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
        )
        $BrowserExe = $Candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    } else {
        $BrowserExe = $BrowserExe.Source
    }
}

if (-not $BrowserExe) {
    throw "找不到 $Browser 瀏覽器執行檔。"
}

$Arguments = @(
    "--remote-debugging-port=$Port",
    "--user-data-dir=$ProfileRoot",
    "https://tw.stock.yahoo.com/portfolios/1"
)

Start-Process -FilePath $BrowserExe -ArgumentList $Arguments

Write-Host "已開啟 $Browser debug browser。"
Write-Host "Profile: $ProfileRoot"
Write-Host "Debugger: 127.0.0.1:$Port"
Write-Host ""
Write-Host "登入成功並看到自選股後，另開一個 PowerShell 執行："
Write-Host "python main.py scrape --browser $Browser --debugger-address 127.0.0.1:$Port"
Write-Host ""
Write-Host "如果要給每日排程沿用這份登入狀態，請先關閉這個瀏覽器，再執行："
Write-Host "python main.py scrape --browser $Browser --profile-dir `"$ProfileRoot`""
