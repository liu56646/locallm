# llmboot Windows 打包脚本
# 用法：powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
$ErrorActionPreference = "Stop"

Write-Host "🚀 开始打包 llmboot..." -ForegroundColor Cyan

# 切换到项目根目录（脚本所在目录的上一级）
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot
Write-Host "工作目录：$projectRoot" -ForegroundColor Cyan

# 检查 spec 文件
if (-not (Test-Path "llmboot.spec")) {
    Write-Host "✗ 未找到 llmboot.spec 文件" -ForegroundColor Red
    exit 1
}

# 检查 PyInstaller
$needInstall = $false
try {
    $null = python -c "import PyInstaller" 2>&1
    if ($LASTEXITCODE -ne 0) {
        $needInstall = $true
    }
} catch {
    $needInstall = $true
}

if ($needInstall) {
    Write-Host "安装 PyInstaller..." -ForegroundColor Yellow
    pip install pyinstaller
    if ($LASTEXITCODE -ne 0) {
        Write-Host "✗ PyInstaller 安装失败" -ForegroundColor Red
        exit 1
    }
}

# 清理旧的构建产物（避免缓存问题）
Write-Host "清理旧构建产物..." -ForegroundColor Cyan
if (Test-Path "build") { Remove-Item -Recurse -Force "build" }
if (Test-Path "dist\llmboot.exe") { Remove-Item -Force "dist\llmboot.exe" }

# 打包
Write-Host "执行 PyInstaller 打包..." -ForegroundColor Cyan
pyinstaller llmboot.spec --noconfirm
if ($LASTEXITCODE -ne 0) {
    Write-Host "✗ PyInstaller 打包失败" -ForegroundColor Red
    exit 1
}

# 验证输出
$exePath = "dist\llmboot.exe"
if (Test-Path $exePath) {
    $size = (Get-Item $exePath).Length / 1MB
    Write-Host "✅ 打包成功：$exePath ($([math]::Round($size, 2)) MB)" -ForegroundColor Green
    Write-Host "测试运行 --help：" -ForegroundColor Cyan
    & $exePath --help
    if ($LASTEXITCODE -ne 0) {
        Write-Host "⚠ 打包后的 exe 运行 --help 失败" -ForegroundColor Yellow
    }
} else {
    Write-Host "✗ 打包失败，未找到 dist\llmboot.exe" -ForegroundColor Red
    exit 1
}
