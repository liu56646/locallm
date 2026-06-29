# llmboot

> 本地大模型一键部署 CLI 工具 —— 检测硬件 → 下载模型 → 启动 OpenAI 兼容 API，一条命令搞定。

`llmboot` 是一个纯命令行工具，封装了 `llama-cpp-python` 推理引擎，自动检测硬件、推荐配置、下载模型并暴露 **OpenAI 兼容 API**，让本地大模型像调用 OpenAI 一样简单。无需 GUI、无需 Docker，开箱即用。

---

## 特性

- **硬件检测**：自动识别 CPU / 内存 / NVIDIA GPU（解析 `nvidia-smi`），并推导推荐配置（量化档位、GPU 卸载层数、上下文长度、线程数）
- **模型管理**：内置 ModelScope / HuggingFace 双源下载，支持断点续传、量化档位选择、进度条
- **配置系统**：Pydantic v2 配置模型，全局默认 + 单模型覆盖，优先级链 `CLI > 模型覆盖 > 硬件推导 > 全局默认`
- **OpenAI 兼容 API**：FastAPI 实现 `/v1/chat/completions`（流式 SSE + 非流式）、`/v1/models`、`/health`，可直接替换 OpenAI SDK 的 `base_url`
- **进程管理**：前台运行 / `--daemon` 后台守护进程，PID 文件管理，`status` / `stop` / `restart` / `logs -f` 全套命令
- **系统服务化**：Windows 注册表 Run 键、Linux systemd user unit、macOS launchd plist，支持开机自启
- **友好错误提示**：7 类异常（模型不存在 / 显存不足 / 端口占用 / 下载中断 / 驱动异常 / 配置非法 / 引擎不可用），全中文提示与恢复建议
- **跨平台打包**：PyInstaller 单文件可执行程序（Windows），`pip install` 全平台可用
- **国内友好**：默认使用 ModelScope 源，国内下载速度更快

---

## 系统要求

- **Python** 3.9+
- **操作系统**：Windows 10/11、Linux（主流发行版）、macOS（Intel & Apple Silicon）
- **可选 GPU**：
  - NVIDIA GPU（CUDA 12.1，RTX 30/40 系列推荐）
  - Apple Silicon（M1/M2/M3/M4，Metal 加速自动启用）
  - 无 GPU 也可使用 CPU 推理

---

## 安装

提供三种安装方式，任选其一。

### 方式一：一键安装脚本（推荐）

#### Windows（PowerShell）

```powershell
# 在线安装（一行命令）
irm https://raw.githubusercontent.com/liu56646/locallm/main/scripts/install_windows.ps1 | iex

# 或下载后运行
powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1
```

脚本会自动：检查 Python → 安装 llmboot → 检测 NVIDIA GPU → 提示安装 CUDA 版推理引擎 → 验证安装。

#### Linux（Ubuntu / Debian / CentOS / Arch / Fedora）

```bash
# 在线安装
curl -fsSL https://raw.githubusercontent.com/liu56646/locallm/main/scripts/install_linux.sh | bash

# 或下载后运行
bash scripts/install_linux.sh
```

脚本会自动识别发行版并提示对应的包管理器命令，检测 NVIDIA GPU 并提示安装 CUDA 版推理引擎。

#### macOS（Intel & Apple Silicon）

```bash
# 在线安装
curl -fsSL https://raw.githubusercontent.com/liu56646/locallm/main/scripts/install_macos.sh | bash

# 或下载后运行
bash scripts/install_macos.sh
```

脚本会检测 Apple Silicon 并提示 Metal 加速版推理引擎，同时兼容外接 NVIDIA eGPU 的 Intel Mac。

### 方式二：pip 安装

```bash
pip install llmboot
```

安装后还需单独安装推理引擎（llmboot 本身不强制依赖，避免拖慢安装）：

```bash
# NVIDIA GPU（CUDA 12.1）
pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu121

# Apple Silicon / CPU
pip install llama-cpp-python
```

### 方式三：从源码安装

```bash
git clone https://github.com/liu56646/locallm.git
cd locallm
pip install .
# 开发模式：pip install -e ".[dev]"
```

### Windows 单文件可执行程序

如需在没有 Python 环境的 Windows 机器上运行，可使用 PyInstaller 打包为单文件 exe：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
# 产物：dist\llmboot.exe
```

---

## 快速开始

四步上手：检测硬件 → 搜索模型 → 下载模型 → 启动服务。

```bash
# 1. 检测硬件，获取推荐配置与推荐模型列表
llmboot doctor

# 2. 搜索模型（默认从 ModelScope 搜索）
llmboot search qwen

# 3. 下载模型（格式：模型名:量化档位，默认 q4_k_m）
llmboot download qwen2.5-7b-instruct:q4_k_m

# 4. 启动推理服务（前台模式，自动暴露 OpenAI 兼容 API）
llmboot run qwen2.5-7b-instruct
```

启动后终端会输出：

```
🚀 模型已加载完成
📡 API 地址：http://127.0.0.1:8000
🔑 API Key：未设置（可直接调用）
💡 兼容性：可直接替换 OpenAI SDK 的 base_url
```

---

## 命令参考

`llmboot` 基于 Typer 构建，所有命令均支持 `--help` 查看详细用法。

| 命令 | 说明 |
| --- | --- |
| `llmboot doctor` | 检测硬件并输出推荐配置与推荐模型列表 |
| `llmboot search <关键词>` | 搜索模型，支持 `--source modelscope\|huggingface` |
| `llmboot download <模型:量化>` | 下载模型，支持 `--source`、断点续传 |
| `llmboot list` | 列出本地已下载模型（名称、量化、大小、下载时间） |
| `llmboot delete <模型:量化>` | 删除模型文件与元数据 |
| `llmboot run <模型>` | 启动推理服务，支持 `--daemon`、`--port`、`--api-key` |
| `llmboot status` | 查看运行中的推理服务（端口、PID、显存占用） |
| `llmboot stop <模型>` | 停止后台进程并清理 PID 文件 |
| `llmboot restart <模型>` | 重启服务 |
| `llmboot logs [模型]` | 查看日志，`-f` 实时跟踪 |
| `llmboot config init\|show\|validate` | 配置管理（初始化 / 查看 / 校验） |
| `llmboot service install\|uninstall\|list` | 系统服务化（开机自启） |

### 常用示例

```bash
# 后台运行，指定端口与 API Key
llmboot run qwen2.5-7b-instruct --daemon --port 8000 --api-key sk-mykey

# 从 HuggingFace 下载
llmboot download qwen2.5-7b-instruct:q4_k_m --source huggingface

# 实时查看日志
llmboot logs -f

# 注册开机自启服务
llmboot service install qwen2.5-7b-instruct --autostart
llmboot service list
llmboot service uninstall qwen2.5-7b-instruct
```

## 内置模型库

llmboot 内置 **36 个**主流开源 GGUF 模型，覆盖以下系列：

| 系列 | 模型示例 |
| --- | --- |
| **Qwen 2.5 / 2.5-Coder / Qwen 3** | `qwen2.5-1.5b/3b/7b/14b/32b/72b-instruct`、`qwen2.5-coder-3b/7b/14b-instruct`、`qwen3-1.7b/4b/8b/32b` |
| **Llama 3.x** | `llama-3.1-8b/70b-instruct`、`llama-3.2-1b/3b-instruct`、`llama-3.3-70b-instruct` |
| **DeepSeek** | `deepseek-llm-7b-chat`、`deepseek-coder-6.7b-instruct`、`deepseek-coder-v2-lite-instruct`、`deepseek-r1-distill-qwen-7b/llama-8b` |
| **Mistral / Mixtral** | `mistral-7b-instruct`、`mistral-nemo-12b-instruct`、`mixtral-8x7b-instruct` |
| **Gemma 2** | `gemma-2-2b/9b-instruct` |
| **Phi-3** | `phi-3-mini-4k-instruct`、`phi-3-medium-4k-instruct` |
| **Yi 1.5** | `yi-1.5-6b/9b-chat` |
| **Baichuan 2** | `baichuan2-7b-chat` |
| **CodeLlama** | `codellama-7b-instruct` |
| **GLM-4 / InternLM 2.5** | `glm-4-9b-chat`、`internlm2.5-7b-chat` |

每个模型都同时映射了 **HuggingFace** 与 **ModelScope** 两个下载源，国内使用 ModelScope 速度更快。

```bash
# 查看当前所有支持的模型名
python -c "from llmboot.core.model_manager import KNOWN_MODELS; print('\n'.join(sorted(KNOWN_MODELS.keys())))"

# 下载示例
llmboot download qwen2.5-7b-instruct:q4_k_m
llmboot download llama-3.1-8b-instruct:q4_k_m
llmboot download deepseek-r1-distill-qwen-7b:q4_k_m
```

> 如果你要的模型不在内置列表里，可以编辑 `llmboot/core/model_manager.py` 的 `KNOWN_MODELS` 字典添加；或先用 `llmboot search <关键词>` 在 ModelScope/HuggingFace 上搜索获得仓库地址后手动添加。

---

## OpenAI 兼容 API

启动服务后，可直接使用 OpenAI SDK 调用，只需替换 `base_url`。

### Python（OpenAI SDK）

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:8000/v1",
    api_key="sk-mykey",  # 未设置 api-key 时填任意值
)

# 非流式
resp = client.chat.completions.create(
    model="qwen2.5-7b-instruct",
    messages=[{"role": "user", "content": "你好，介绍一下自己"}],
)
print(resp.choices[0].message.content)

# 流式
stream = client.chat.completions.create(
    model="qwen2.5-7b-instruct",
    messages=[{"role": "user", "content": "写一首关于秋天的诗"}],
    stream=True,
)
for chunk in stream:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="", flush=True)
```

### cURL

```bash
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer sk-mykey" \
  -d '{
    "model": "qwen2.5-7b-instruct",
    "messages": [{"role": "user", "content": "你好"}],
    "stream": false
  }'
```

### API 端点

| 端点 | 方法 | 说明 |
| --- | --- | --- |
| `/v1/chat/completions` | POST | OpenAI 兼容聊天接口，支持 `stream: true` |
| `/v1/models` | GET | 已加载模型列表 |
| `/health` | GET | 健康检查 |

---

## 配置说明

配置文件位于 `~/.llmboot/config.yaml`，使用 Pydantic v2 模型校验。

```bash
llmboot config init       # 生成默认配置
llmboot config show       # 查看当前生效配置（含硬件推导值）
llmboot config validate   # 校验配置合法性
```

配置采用 **全局默认 + 单模型覆盖** 结构，优先级链：

```
CLI 参数  >  模型覆盖  >  硬件推导  >  全局默认
```

示例配置：

```yaml
# 全局默认配置
default:
  host: 127.0.0.1
  port: 8000
  n_ctx: 4096
  n_gpu_layers: -1   # -1 表示全量卸载
  n_threads: 8
  api_key: null       # null 表示不鉴权

# 单模型覆盖
models:
  qwen2.5-7b-instruct:
    port: 8001
    n_ctx: 8192
    api_key: sk-mykey
```

---

## 系统服务化

支持注册为系统服务，实现开机自启。

| 平台 | 实现方式 |
| --- | --- |
| Windows | 注册表 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` |
| Linux | systemd user unit（`~/.config/systemd/user/llmboot-*.service`） |
| macOS | launchd plist（`~/Library/LaunchAgents/ai.llmboot.*.plist`） |

```bash
# 注册并启用开机自启
llmboot service install qwen2.5-7b-instruct --autostart

# 查看已注册服务
llmboot service list

# 卸载服务
llmboot service uninstall qwen2.5-7b-instruct
```

---

## 项目结构

```
locallm/
├── llmboot/                    # 主包
│   ├── cli/
│   │   └── main.py             # Typer CLI 入口（12 个子命令）
│   ├── core/
│   │   ├── hardware.py         # 硬件检测与推荐配置
│   │   ├── config.py           # Pydantic 配置管理
│   │   ├── model_manager.py    # 模型搜索/下载/列表/删除
│   │   ├── engine.py           # llama-cpp-python 推理引擎封装
│   │   ├── process.py          # 守护进程与 PID 文件管理
│   │   ├── service.py          # 系统服务化（Win/Linux/macOS）
│   │   ├── exceptions.py       # 7 类异常定义
│   │   └── error_handler.py    # 错误格式化与 CLI 错误处理
│   ├── api/
│   │   └── server.py           # FastAPI OpenAI 兼容 API
│   └── utils/
│       └── console.py          # rich 终端输出工具
├── tests/                      # 24 个单元/集成测试
├── scripts/
│   ├── install_windows.ps1     # Windows 一键安装脚本
│   ├── install_linux.sh        # Linux 一键安装脚本
│   ├── install_macos.sh        # macOS 一键安装脚本
│   ├── install.sh              # 通用 Linux/macOS 安装脚本
│   ├── build_windows.ps1       # PyInstaller 打包脚本
│   └── pyi_runtime_hook.py     # UTF-8 编码 hook
├── docs/
│   ├── spec.md                 # 需求规格说明
│   ├── tasks.md                # 任务清单
│   └── checklist.md            # 验收检查清单
├── llmboot.spec                # PyInstaller 配置
├── pyproject.toml              # 项目元数据与依赖
└── README.md
```

---

## 开发

### 环境准备

```bash
git clone https://github.com/liu56646/locallm.git
cd locallm
pip install -e ".[dev]"
```

### 运行测试

```bash
python -m pytest tests/ -v
```

测试覆盖 `hardware` / `config` / `model_manager` / `api_server` 四个模块，共 24 个用例（含流式与非流式 API 集成测试）。

### 打包

```powershell
# Windows 单文件 exe
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
```

---

## 常见问题

**Q：下载速度慢？**
A：默认使用 ModelScope 国内源，国内网络环境下速度更快。如需切换源，使用 `--source huggingface`。

**Q：显存不足怎么办？**
A：`llmboot doctor` 会根据显存推荐合适的量化档位。也可手动下载更小的量化版本（如 `q3_k_m`、`q4_0`），或调整 `n_gpu_layers` 减少卸载层数。

**Q：Windows 下打包后的 exe 中文乱码？**
A：已通过 `pyi_runtime_hook.py` 强制 UTF-8 编码解决，无需额外处理。

**Q：未安装 llama-cpp-python 能用吗？**
A：`llmboot` 本体可正常安装运行（命令行、配置、模型管理均可用），但 `run` 命令需要推理引擎。运行时会提示安装命令。

---

## License

MIT
