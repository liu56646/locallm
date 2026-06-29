#!/usr/bin/env bash
# llmboot macOS 一键安装脚本
# 用法：
#   方式1（下载后运行）：bash install_macos.sh
#   方式2（在线安装）：curl -fsSL https://raw.githubusercontent.com/liu56646/locallm/main/scripts/install_macos.sh | bash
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
echo -e "${CYAN}  llmboot macOS 安装脚本${NC}"
echo -e "${CYAN}  本地大模型一键部署 CLI 工具${NC}"
echo "=========================================="
echo ""

# 1. 检查 Python 3.9+
info "检查 Python 环境..."
PYTHON=""
for cmd in python3 python; do
    if command -v "$cmd" &> /dev/null; then
        ver=$("$cmd" --version 2>&1 | grep -oE '[0-9]+\.[0-9]+' | head -1)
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
    echo "  推荐使用 Homebrew："
    echo "    /bin/bash -c \"\$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)\""
    echo "    brew install python@3.12"
    echo ""
    echo "  或从官方下载：https://www.python.org/downloads/macos/"
    exit 1
fi

# 2. 检查 pip
info "检查 pip..."
if ! "$PYTHON" -m pip --version &> /dev/null; then
    warn "pip 不可用，尝试安装..."
    "$PYTHON" -m ensurepip --upgrade
    if ! "$PYTHON" -m pip --version &> /dev/null; then
        err "pip 安装失败，请手动安装"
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

# 4. 检测芯片并提示安装推理引擎
info "检测芯片架构..."
ARCH=$(uname -m)
if [ "$ARCH" = "arm64" ]; then
    ok "检测到 Apple Silicon (M1/M2/M3/M4)"
    echo ""
    warn "Apple Silicon 建议安装 Metal 加速版推理引擎："
    echo "  pip install llama-cpp-python"
    echo "  （Metal 加速自动启用，利用统一内存）"
    echo ""
    read -p "是否现在安装推理引擎？(y/N) " install_engine
    if [ "$install_engine" = "y" ] || [ "$install_engine" = "Y" ]; then
        info "安装 llama-cpp-python..."
        if "$PYTHON" -m pip install llama-cpp-python; then
            ok "推理引擎安装完成"
        else
            warn "安装失败，请稍后手动重试"
        fi
    fi
elif command -v nvidia-smi &> /dev/null; then
    # 外接 NVIDIA eGPU 的情况
    gpu=$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1)
    ok "检测到 NVIDIA GPU：${gpu}"
    warn "建议安装 CUDA 加速版推理引擎："
    echo "  pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu121"
else
    warn "检测到 Intel Mac，可选安装 CPU 版推理引擎："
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
        echo "  添加到 ~/.zshrc 后运行 source ~/.zshrc"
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
