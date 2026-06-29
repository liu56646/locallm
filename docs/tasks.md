# Tasks

- [x] Task 1: 搭建项目骨架与 CLI 框架
  - [x] SubTask 1.1: 创建项目结构（pyproject.toml、`llmboot/` 包目录、`llmboot/cli/main.py`）
  - [x] SubTask 1.2: 集成 Typer，注册 doctor / search / download / list / delete / run / status / stop / restart / logs / config / service 子命令骨架（占位实现）
  - [x] SubTask 1.3: 实现终端输出格式化工具（树形报告、彩色状态、emoji 图标）与日志配置

- [x] Task 2: 实现硬件检测模块
  - [x] SubTask 2.1: 使用 psutil 检测 CPU 物理核数 / 逻辑线程、内存大小
  - [x] SubTask 2.2: 检测 NVIDIA GPU（解析 nvidia-smi 输出显存与型号），兼容无 GPU 与非 NVIDIA 场景
  - [x] SubTask 2.3: 实现 `llmboot doctor` 命令，输出硬件报告 + 推荐配置 + 推荐模型列表

- [x] Task 3: 实现配置生成与模型元数据
  - [x] SubTask 3.1: 定义 Pydantic 配置模型（全局默认 + 单模型覆盖字段）
  - [x] SubTask 3.2: 实现 `generate_config(model_name, overrides)`，依据硬件自动计算 n_ctx / n_gpu_layers / n_threads / f16_kv
  - [x] SubTask 3.3: 实现配置文件读写（`~/.llmboot/config.yaml`）与 `config init/show/validate` 命令

- [x] Task 4: 实现模型管理
  - [x] SubTask 4.1: 实现 ModelScope / HuggingFace 模型搜索（`llmboot search <关键词>`）
  - [x] SubTask 4.2: 实现下载器：ModelScope 默认源、HF 备选、断点续传、量化档位选择、进度条
  - [x] SubTask 4.3: 实现本地模型元数据存储（`~/.llmboot/models/`）与 `llmboot list` / `llmboot delete` 命令

- [x] Task 5: 集成推理引擎
  - [x] SubTask 5.1: 封装 llama-cpp-python，实现 `InferenceEngine`（加载 / 卸载 / 同步推理 / 流式推理）
  - [x] SubTask 5.2: 自动选择 GPU 加速后端（NVIDIA CUDA 优先，RTX 4070 全量卸载）

- [x] Task 6: 实现 OpenAI 兼容 API 服务
  - [x] SubTask 6.1: 使用 FastAPI 实现 `/v1/chat/completions`（请求体校验 + 流式 SSE + 非流式响应，格式兼容 OpenAI SDK）
  - [x] SubTask 6.2: 启动后输出 API 地址、API Key 状态、OpenAI SDK 兼容性提示

- [x] Task 7: 实现 run 命令与进程管理
  - [x] SubTask 7.1: `llmboot run <model>` 前台启动模式：自动生成配置 → 加载引擎 → 启动 API
  - [x] SubTask 7.2: `--daemon` 后台守护进程模式 + PID 文件管理（`~/.llmboot/run/<model>.pid`）
  - [x] SubTask 7.3: `llmboot status` / `stop` / `restart` / `logs -f` 命令

- [x] Task 8: 错误处理与友好提示
  - [x] SubTask 8.1: 统一异常处理层，针对模型不存在、显存不足、端口占用、下载中断、驱动异常、配置非法输出中文提示与恢复建议

- [x] Task 9: 系统服务化（Windows 优先）
  - [x] SubTask 9.1: 实现 `llmboot service install <model> [--autostart]` / `uninstall`（Windows 服务 + 开机自启，适配 Windows 10）
  - [x] SubTask 9.2: 兼容 Linux systemd / macOS launchd 注册逻辑

- [x] Task 10: 打包分发
  - [x] SubTask 10.1: PyInstaller 打包为 Windows 单文件可执行程序
  - [x] SubTask 10.2: 配置 `pyproject.toml` console_scripts，使 `pip install llmboot` 后 `llmboot` 命令可用
  - [x] SubTask 10.3: 提供 Linux/macOS 一键安装脚本（curl | bash）

# Task Dependencies
- Task 1 为所有任务的基础（CLI 框架先就位）
- Task 2 → Task 3（配置生成依赖硬件检测结果）
- Task 3 + Task 4 → Task 5（引擎依赖配置与模型路径）
- Task 5 → Task 6（API 依赖推理引擎）
- Task 6 → Task 7（run 命令依赖 API 服务）
- Task 7 → Task 8（进程管理稳定后再补全错误处理）
- Task 7 → Task 9（服务化依赖守护进程能力）
- Task 1-9 → Task 10（打包在功能完成后进行）

# 验证后修复任务（来自 checklist 验证）
- [x] Task 11: 修复 ModelScope 下载源支持
  - [x] SubTask 11.1: model_manager.py 的 KNOWN_MODELS 内置模型增加 ModelScope 仓库映射，使 `--source modelscope` 真正生效
  - [x] SubTask 11.2: 验证 `llmboot download qwen2.5-7b-instruct:q4_k_m --source modelscope` 构造的 URL 指向 ModelScope

- [x] Task 12: 补充关键模块单元测试与 API 集成测试
  - [x] SubTask 12.1: 为 hardware / config / model_manager 编写单元测试（tests/ 目录）
  - [x] SubTask 12.2: 为 API server 编写集成测试（流式 + 非流式，用 mock 引擎）
