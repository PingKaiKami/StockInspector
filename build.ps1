# 打包成單一執行檔 dist\StockInspector.exe（需要先安裝 uv：https://docs.astral.sh/uv/）
# 註：不用 $ErrorActionPreference = "Stop"，因為 Windows PowerShell 5.1 會把外部程式寫到 stderr 的
#     一般訊息當成錯誤；改為逐步檢查 $LASTEXITCODE。
Set-Location $PSScriptRoot

function Assert-Ok($Step) {
    if ($LASTEXITCODE -ne 0) { Write-Error "$Step 失敗（exit $LASTEXITCODE）"; exit 1 }
}

$Venv = Join-Path $PSScriptRoot ".build-venv"
$Python = Join-Path $Venv "Scripts\python.exe"

if (-not (Test-Path $Python)) {
    # 用 uv 管理的 Python，避免被系統上其他 Python / Anaconda 干擾
    if (Test-Path $Venv) { Remove-Item -Recurse -Force $Venv }  # 上次建立到一半的殘留
    uv venv $Venv --python 3.12 --python-preference only-managed
    Assert-Ok "建立虛擬環境"
}
uv pip install --python $Python -r requirements.txt "pyinstaller>=6.10"
Assert-Ok "安裝套件"

& $Python -m unittest
Assert-Ok "單元測試"

& $Python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name StockInspector `
    --exclude-module numpy --exclude-module pandas `
    main.py
Assert-Ok "PyInstaller 打包"

Write-Host ""
Write-Host "完成：$(Join-Path $PSScriptRoot 'dist\StockInspector.exe')"
