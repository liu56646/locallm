# llmboot Windows 一键安装脚本
# 用法：
#   方式1（下载后运行）：powershell -ExecutionPolicy Bypass -File install_windows.ps1
#   方式2（在线安装）：irm https://raw.githubusercontent.com/liu56646/locallm/main/scripts/install_windows.ps1 | iex
$ErrorActionPreference = "Stop"

function Write-Info($msg) { Write-Host "ℹ $msg" -ForegroundColor Cyan }
function Write-Ok($msg)   { Write-Host "✓ $msg" -ForegroundColor Green }
function Write-Warn($msg) { Write-Host "⚠ $msg" -ForegroundColor Yellow }
function Write-Err($msg)  { Write-Host "✗ $msg" -ForegroundColor Red }

Write-Host ""
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host "  llmboot Windows 安装脚本" -ForegroundColor Cyan
Write-Host "  本地大模型一键部署 CLI 工具" -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host ""

# 1. 检查 Python
Write-Info "检查 Python 环境..."
$pythonCmd = $null
foreach ($cmd in @("python", "py", "python3")) {
    try {
        $ver = & $cmd --version 2>&1
        if ($LASTEXITCODE -eq 0 -and $ver -match "Python (\d+)\.(\d+)") {
            $major = [int]$Matches[1]
            $minor = [int]$Matches[2]
            if ($major -ge 3 -and $minor -ge 9) {
                $pythonCmd = $cmd
                Write-Ok "检测到 $ver"
                break
            }
        }
    } catch { }
}

if (-not $pythonCmd) {
    Write-Err "未找到 Python 3.9+，请先安装："
    Write-Host "  https://www.python.org/downloads/windows/" -ForegroundColor White
    Write-Host "  安装时勾选 'Add Python to PATH'" -ForegroundColor White
    exit 1
}

# 2. 检查 pip
Write-Info "检查 pip..."
try {
    & $pythonCmd -m pip --version | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "pip 不可用" }
    Write-Ok "pip 可用"
} catch {
    Write-Err "pip 不可用，尝试安装..."
    & $pythonCmd -m ensurepip --upgrade
    if ($LASTEXITCODE -ne 0) {
        Write-Err "pip 安装失败，请手动安装 pip"
        exit 1
    }
}

# 3. 安装 llmboot
Write-Info "安装 llmboot..."
& $pythonCmd -m pip install --upgrade llmboot
if ($LASTEXITCODE -ne 0) {
    Write-Warn "从 PyPI 安装失败，尝试从 GitHub 源码安装..."
    & $pythonCmd -m pip install --upgrade "git+https://github.com/liu56646/locallm.git"
    if ($LASTEXITCODE -ne 0) {
        Write-Err "llmboot 安装失败"
        exit 1
    }
}
Write-Ok "llmboot 安装完成"

# 4. 检测 GPU 并提示安装推理引擎
Write-Info "检测显卡..."
$hasNvidia = $false
try {
    $null = & nvidia-smi --query-gpu=name --format=csv,noheader 2>&1
    if ($LASTEXITCODE -eq 0) {
        $gpuName = (& nvidia-smi --query-gpu=name --format=csv,noheader).Trim()
        $hasNvidia = $true
        Write-Ok "检测到 NVIDIA GPU：$gpuName"
    }
} catch { }

if ($hasNvidia) {
    Write-Host ""
    Write-Warn "检测到 NVIDIA GPU，建议安装 CUDA 加速版推理引擎："
    Write-Host "  pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu121" -ForegroundColor White
    Write-Host "  （需要 CUDA 12.1 驱动，RTX 30/40 系列推荐）" -ForegroundColor DarkGray
    Write-Host ""
    $installEngine = Read-Host "是否现在安装 CUDA 版推理引擎？(y/N)"
    if ($installEngine -eq "y" -or $installEngine -eq "Y") {
        Write-Info "安装 CUDA 版 llama-cpp-python..."
        & $pythonCmd -m pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu121
        if ($LASTEXITCODE -eq 0) {
            Write-Ok "推理引擎安装完成"
        } else {
            Write-Warn "CUDA 版安装失败，可稍后手动安装 CPU 版：pip install llama-cpp-python"
        }
    }
} else {
    Write-Warn "未检测到 NVIDIA GPU，可选安装 CPU 版推理引擎："
    Write-Host "  pip install llama-cpp-python" -ForegroundColor White
}

# 5. 验证
Write-Info "验证安装..."
try {
    $ver = & llmboot --version 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Ok "llmboot 命令可用：$ver"
    } else {
        # 可能 PATH 未刷新，用 python -m 验证
        & $pythonCmd -m llmboot.cli.main --version 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) {
            Write-Ok "llmboot 已安装（可能需要重启终端使命令生效）"
        }
    }
} catch {
    Write-Warn "验证命令时出错，请重启终端后重试 'llmboot --help'"
}

Write-Host ""
Write-Host "==========================================" -ForegroundColor Green
Write-Host "  安装完成！" -ForegroundColor Green
Write-Host "==========================================" -ForegroundColor Green
Write-Host ""
Write-Host "下一步：" -ForegroundColor Cyan
Write-Host "  llmboot doctor              检测硬件与推荐配置"
Write-Host "  llmboot search qwen         搜索模型"
Write-Host "  llmboot download qwen2.5-7b-instruct  下载模型"
Write-Host "  llmboot run qwen2.5-7b-instruct       启动推理服务"
Write-Host ""
