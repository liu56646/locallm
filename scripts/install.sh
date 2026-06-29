#!/usr/bin/env bash
# llmboot 一键安装脚本（Linux / macOS）
set -e

echo "🚀 安装 llmboot..."

# 检查 Python
if ! command -v python3 &> /dev/null; then
    echo "✗ 未找到 python3，请先安装 Python 3.9+"
    exit 1
fi

# 检查 pip
if ! command -v pip3 &> /dev/null; then
    echo "✗ 未找到 pip3"
    exit 1
fi

# 安装 llmboot
pip3 install llmboot

# 检测 GPU 并提示安装推理引擎
if command -v nvidia-smi &> /dev/null; then
    echo "✓ 检测到 NVIDIA GPU，建议安装 CUDA 版推理引擎："
    echo "  pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu121"
elif [[ "$(uname)" == "Darwin" ]] && [[ "$(uname -m)" == "arm64" ]]; then
    echo "✓ 检测到 Apple Silicon，建议安装 Metal 加速版："
    echo "  pip install llama-cpp-python"
else
    echo "ℹ 未检测到 GPU，安装 CPU 版推理引擎："
    echo "  pip install llama-cpp-python"
fi

echo "✅ 安装完成！运行 llmboot doctor 检测硬件并获取推荐配置。"
