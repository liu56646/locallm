#!/usr/bin/env bash
# llmboot Linux 一键安装脚本
# 用法：
#   方式1（下载后运行）：bash install_linux.sh
#   方式2（在线安装）：curl -fsSL https://raw.githubusercontent.com/liu56646/locallm/main/scripts/install_linux.sh | bash
set -e

# 颜色输出
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

info()  { echo -e "${CYAN}ℹ $1${NC}"; }
ok()    { echo -e "${GREEN}✓ $1${NC}"; }
warn()  { echo -e "${YELLOW}⚠ $1${NC}"; }
err()   { echo -e "${RED}✗ $1${NC}"; }

echo ""
echo "=========================================="
echo -e "${CYAN}  llmboot Linux 安装脚本${NC}"
echo -e "${CYAN}  本地大模型一键部署 CLI 工具${NC}"
echo "=========================================="
echo ""

# 1. 检查 Python 3.9+
info "检查 Python 环境..."
PYTHON=""
for cmd in python3 python; do
    if command -v "$cmd" &> /dev/null; then
        ver=$("$cmd" --version 2>&1 | grep -oP '\d+\.\d+' | head -1)
        major=$(echo "$ver" | cut -d. -f1)
        minor=$(echo "$ver" | cut -d. -f2)
        if [ "$major" -ge 3 ] 2>/dev/null && [ "$minor" -ge 9 ] 2>/dev/null; then
            PYTHON="$cmd"
            ok "检测到 $("$cmd" --version 2>&1)"
            break
        fi
    fi
done

if [ -z "$PYTHON" ]; then
    err "未找到 Python 3.9+"
    echo ""
    echo "请先安装 Python 3.9+："
    echo "  Ubuntu/Debian:  sudo apt update && sudo apt install python3 python3-pip"
    echo "  CentOS/RHEL:    sudo yum install python3 python3-pip"
    echo "  Arch:           sudo pacman -S python python-pip"
    echo "  Fedora:         sudo dnf install python3 python3-pip"
    exit 1
fi

# 2. 检查 pip
info "检查 pip..."
if ! "$PYTHON" -m pip --version &> /dev/null; then
    warn "pip 不可用，尝试安装..."
    if command -v apt &> /dev/null; then
        sudo apt update && sudo apt install -y python3-pip
    elif command -v yum &> /dev/null; then
        sudo yum install -y python3-pip
    elif command -v dnf &> /dev/null; then
        sudo dnf install -y python3-pip
    else
        err "无法自动安装 pip，请手动安装后重试"
        exit 1
    fi
fi
ok "pip 可用"

# 3. 安装 llmboot
info "安装 llmboot..."
if ! "$PYTHON" -m pip install --user --upgrade llmboot 2>/dev/null; then
    warn "从 PyPI 安装失败，尝试从 GitHub 源码安装..."
    "$PYTHON" -m pip install --user --upgrade "git+https://github.com/liu56646/locallm.git"
fi
ok "llmboot 安装完成"

# 4. 检测 GPU 并提示安装推理引擎
info "检测显卡..."
if command -v nvidia-smi &> /dev/null; then
    gpu=$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1)
    ok "检测到 NVIDIA GPU：${gpu}"
    echo ""
    warn "检测到 NVIDIA GPU，建议安装 CUDA 加速版推理引擎："
    echo "  pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu121"
    echo "  （需要 CUDA 12.1 驱动）"
    echo ""
    read -p "是否现在安装 CUDA 版推理引擎？(y/N) " install_engine
    if [ "$install_engine" = "y" ] || [ "$install_engine" = "Y" ]; then
        info "安装 CUDA 版 llama-cpp-python..."
        if "$PYTHON" -m pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu121; then
            ok "推理引擎安装完成"
        else
            warn "CUDA 版安装失败，可稍后手动安装 CPU 版：pip install llama-cpp-python"
        fi
    fi
else
    warn "未检测到 NVIDIA GPU，可选安装 CPU 版推理引擎："
    echo "  pip install llama-cpp-python"
fi

# 5. 验证
info "验证安装..."
if command -v llmboot &> /dev/null; then
    ok "llmboot 命令可用"
else
    # --user 安装可能需要添加 PATH
    USER_BASE=$("$PYTHON" -m site --user-base 2>/dev/null)
    if [ -n "$USER_BASE" ]; then
        warn "llmboot 命令未在 PATH 中，建议添加："
        echo "  export PATH=\"$USER_BASE/bin:\$PATH\""
        echo "  添加到 ~/.bashrc 或 ~/.zshrc 后重新打开终端"
    fi
fi

echo ""
echo "=========================================="
echo -e "${GREEN}  安装完成！${NC}"
echo "=========================================="
echo ""
echo -e "${CYAN}下一步：${NC}"
echo "  llmboot doctor              检测硬件与推荐配置"
echo "  llmboot search qwen         搜索模型"
echo "  llmboot download qwen2.5-7b-instruct  下载模型"
echo "  llmboot run qwen2.5-7b-instruct       启动推理服务"
echo ""
