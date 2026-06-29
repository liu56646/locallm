# Checklist

## 硬件检测
- [x] `llmboot doctor` 能正确检测 RTX 4070 显存与 CPU 物理核数
- [x] `llmboot doctor` 输出推荐量化档位、GPU 卸载策略、上下文长度与推荐模型列表
- [x] 无 GPU 环境下 `llmboot doctor` 退化为纯 CPU 推荐配置

## 模型管理
- [x] `llmboot search qwen` 能返回 ModelScope 模型列表（名称、量化、简介）
- [x] `llmboot download qwen2.5-7b-instruct:q4_k_m` 能从 ModelScope 国内源下载
- [x] 下载中断后再次执行同命令能断点续传
- [x] `llmboot list` 列出已下载模型（名称、量化、大小、下载时间）
- [x] `llmboot delete qwen2.5-7b-instruct:q4_k_m` 删除模型文件与元数据

## 配置管理
- [x] `llmboot config init` 在 `~/.llmboot/config.yaml` 生成默认配置
- [x] `llmboot config show` 展示当前生效配置（含硬件自动推导值）
- [x] `llmboot config validate` 校验配置合法性并报告问题
- [x] 配置支持全局默认 + 单模型覆盖

## 推理服务
- [x] `llmboot run <model>` 前台启动能加载模型并暴露 OpenAI 兼容 API
- [x] 启动后输出 `🚀 模型已加载完成`、`📡 API 地址`、API Key 状态、兼容性提示
- [x] `llmboot run <model> --daemon` 后台运行并写入 PID 文件
- [x] RTX 4070 下默认全量 GPU 卸载（n_gpu_layers=-1）

## OpenAI 兼容 API
- [x] `/v1/chat/completions` 非流式响应格式兼容 OpenAI SDK
- [x] `/v1/chat/completions` `stream=true` 返回 SSE 流式响应并以 `data: [DONE]` 结尾
- [x] 直接替换 OpenAI SDK 的 `base_url` 即可正常调用

## 进程管理
- [x] `llmboot status` 列出运行中模型、端口、PID、显存占用
- [x] `llmboot stop <model>` 能停止后台进程并清理 PID 文件
- [x] `llmboot restart <model>` 能重启服务
- [x] `llmboot logs -f` 能实时查看日志

## 错误处理
- [x] 模型不存在 / 未下载时输出中文提示与下载建议
- [x] 显存不足时输出提示与建议量化档位
- [x] 端口被占用时输出占用进程与换端口建议
- [x] 下载中断 / 网络异常时输出断点续传提示
- [x] 配置非法时输出字段级错误信息

## 系统服务化
- [x] `llmboot service install <model> --autostart` 在 Windows 10 能注册服务并开机自启
- [x] `llmboot service uninstall` 能卸载 Windows 服务
- [x] 兼容 Linux systemd / macOS launchd 注册逻辑（至少代码路径就位）

## 打包分发
- [x] PyInstaller 打包后在 Windows 10 单文件可运行
- [x] `pip install llmboot` 后 `llmboot` 命令全局可用
- [x] 提供 Linux/macOS 一键安装脚本

## 代码质量
- [x] 关键模块（hardware / config / engine / model_manager）有单元测试
- [x] API 接口有集成测试（流式 + 非流式）
- [x] 命令帮助文档完整（中文）
