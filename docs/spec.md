# llmboot CLI 工具 Spec

## Why
本地大模型部署对新手与开发者都存在痛点：需手动编写启动参数、调整 GPU 层数、寻找模型下载地址；国内用户下载模型慢且缺少统一的模型生命周期管理。llmboot 提供零配置、单文件分发、国内友好的命令行工具，自动检测硬件并生成最优推理配置，开箱即用暴露 OpenAI 兼容 API。

## What Changes
- 新增 `llmboot` CLI 入口（基于 Typer），注册 doctor / search / download / list / delete / run / status / stop / restart / logs / config / service 全套子命令
- 新增硬件检测模块（CPU / 内存 / GPU 类型 / 显存），自动输出推荐模型与配置
- 新增模型管理（搜索 / 下载 / 列表 / 删除），默认 ModelScope 国内源，支持 HuggingFace 备选与断点续传
- 新增推理引擎封装（llama-cpp-python），依据硬件自动生成 n_ctx / n_gpu_layers / n_threads / f16_kv
- 新增 OpenAI 兼容 API 服务（FastAPI + Uvicorn），支持 SSE 流式输出
- 新增进程管理（前台 / 后台守护进程、PID 文件、status / stop / restart / logs）
- 新增配置管理（Pydantic + YAML，`~/.llmboot/config.yaml`，全局默认 + 单模型覆盖）
- 新增系统服务化注册（Windows 服务优先适配用户环境，兼顾 Linux systemd / macOS launchd）
- 新增打包分发（PyInstaller 单文件二进制、pip 安装入口）

## Impact
- Affected specs: 无（全新项目）
- Affected code: 全新代码库。关键模块：
  - `llmboot/cli/main.py`（CLI 入口与子命令调度）
  - `llmboot/core/hardware.py`（硬件检测）
  - `llmboot/core/config.py`（配置生成与读写）
  - `llmboot/core/model_manager.py`（搜索 / 下载 / 列表 / 删除）
  - `llmboot/core/engine.py`（推理引擎封装）
  - `llmboot/api/server.py`（OpenAI 兼容 API）
  - `llmboot/core/process.py`（守护进程与 PID 管理）

## ADDED Requirements

### Requirement: 硬件检测与诊断
系统 SHALL 提供 `llmboot doctor` 命令，自动检测 CPU 核数、内存大小、GPU 类型与显存，并输出推荐量化档位、GPU 卸载策略、上下文长度与可流畅运行的推荐模型列表。

#### Scenario: 检测到 NVIDIA GPU
- **WHEN** 用户执行 `llmboot doctor` 且机器具备 NVIDIA RTX 4070（8GB+ 显存）
- **THEN** 输出 CPU 物理核数、内存大小、GPU 型号与显存
- **AND** 推荐全量 GPU 卸载（n_gpu_layers=-1）、8192 上下文、Q4_K_M 量化
- **AND** 列出该硬件下可流畅运行的推荐模型

#### Scenario: 无独立 GPU
- **WHEN** 检测到无独立 GPU
- **THEN** 推荐纯 CPU 配置（n_gpu_layers=0、较小上下文）
- **AND** 提示性能预期

### Requirement: 模型搜索
系统 SHALL 提供 `llmboot search <关键词>` 命令，从 ModelScope（默认）与 HuggingFace 检索可用模型，返回名称、量化档位与简介。

### Requirement: 模型下载
系统 SHALL 提供 `llmboot download <model>[:quant]` 命令：
- 默认使用 ModelScope 源（国内加速）
- 支持指定量化档位（如 `:q4_k_m`、`:q8_0`），未指定时自动选最优档位
- 支持断点续传
- 下载完成后写入本地模型元数据

### Requirement: 模型列表与删除
系统 SHALL 提供 `llmboot list` 列出本地已下载模型（含名称、量化、大小、下载时间），`llmboot delete <model>[:quant]` 删除指定模型文件与元数据。

### Requirement: 自动配置生成
系统 SHALL 根据硬件检测结果与模型元数据自动生成推理参数（n_ctx、n_gpu_layers、n_threads、f16_kv），用户通过 CLI 显式传入的参数覆盖默认值。

#### Scenario: 自动选上下文长度
- **WHEN** 显存 ≥ 8GB
- **THEN** n_ctx = 8192
- **WHEN** 显存 ≥ 4GB 且 < 8GB
- **THEN** n_ctx = 4096
- **WHEN** 显存 < 4GB
- **THEN** n_ctx = 2048

### Requirement: 推理服务启动
系统 SHALL 提供 `llmboot run <model>` 命令，自动加载最优配置并启动 OpenAI 兼容 API 服务。
- 支持 `--port`（默认 8000）、`--daemon`、`--ctx`、`--gpu-layers`、`--threads` 参数
- 启动后输出 API 地址、API Key 状态、OpenAI SDK 兼容提示

#### Scenario: 前台启动
- **WHEN** 用户执行 `llmboot run qwen2.5-7b-instruct`
- **THEN** 加载模型、启动 FastAPI 服务监听指定端口
- **AND** 输出 `🚀 模型已加载完成`、`📡 API 地址: http://127.0.0.1:8000/v1`、API Key 状态、兼容性提示

#### Scenario: 后台守护进程
- **WHEN** 用户附加 `--daemon`
- **THEN** 服务后台运行，写入 PID 文件
- **AND** 输出 `✅ 服务已后台启动，端口 <port>`

### Requirement: OpenAI 兼容 API
系统 SHALL 暴露 `/v1/chat/completions` 接口：
- 请求体兼容 OpenAI Chat Completion（model / messages / max_tokens / temperature / stream）
- `stream=true` 时返回 SSE 流式响应（`data: {token}\n\n`，结尾 `data: [DONE]\n\n`）
- `stream=false` 时返回完整 OpenAI 格式响应
- 直接替换 OpenAI SDK 的 `base_url` 即可使用

### Requirement: 进程与服务管理
系统 SHALL 提供以下命令管理后台推理服务（基于 PID 文件）：
- `llmboot status`：列出运行中模型、端口、PID、显存占用
- `llmboot stop <model>`：停止指定模型的后台进程
- `llmboot restart <model>`：重启服务
- `llmboot logs -f`：实时查看日志

### Requirement: 配置管理
系统 SHALL 提供配置文件 `~/.llmboot/config.yaml`（Pydantic 校验）与命令：
- `llmboot config init`：生成默认配置
- `llmboot config show`：展示当前生效配置
- `llmboot config validate`：校验合法性
- 支持全局默认配置 + 单模型覆盖

### Requirement: 系统服务化
系统 SHALL 提供 `llmboot service install <model> [--autostart]` 与 `llmboot service uninstall` 命令，将推理服务注册为系统后台服务：
- **Windows 优先适配**（用户环境为 Windows 10 + RTX 4070）
- 兼顾 Linux systemd 与 macOS launchd
- 支持 `--autostart` 开机自启、静默运行

### Requirement: 错误处理与友好提示
系统 SHALL 对常见错误场景输出清晰中文提示与恢复建议：
- 模型不存在 / 未下载
- 显存不足 / 驱动异常
- 端口被占用
- 下载中断 / 网络异常
- 配置非法

### Requirement: 打包分发
系统 SHALL 支持以下分发方式：
- PyInstaller 打包为 Windows 单文件可执行程序（用户无需安装 Python）
- `pip install llmboot` 后 `llmboot` 命令可用（pyproject.toml console_scripts）
- 一键安装脚本（Linux/macOS curl | bash）

## 路线图分期
- **第一阶段（MVP，1-2 周）**：doctor、list、run、download、基础 OpenAI 兼容 API、ModelScope/HF 双源下载
- **第二阶段（1-2 周）**：search、delete、config、`--daemon` 守护进程、status/stop/restart/logs、YAML 配置、错误友好提示
- **第三阶段（2 周）**：系统服务注册、API 鉴权、多模型同部署 + 端口自动分配、性能指标（token/s、显存占用）
- **第四阶段**：PyInstaller 三平台单文件、一键安装脚本、pip 包发布、AMD/Intel/Apple Silicon 全硬件适配

## 环境约束
- 目标用户系统：Windows 10
- 目标 GPU：NVIDIA RTX 4070（CUDA 加速优先）
- 默认模型源：ModelScope（国内加速）
- 推理引擎：llama-cpp-python（主），vLLM（高性能可选，第三阶段接入）
