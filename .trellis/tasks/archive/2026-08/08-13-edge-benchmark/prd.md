# Edge performance benchmark engineering

## Goal

把 EvatarFramework 的“低延迟”从宣传变成可复现、可回归、可优化的工程资产：在现有开发机上建立双轨基准（阶段夹具 + 脚本化 LiveKit 会话），采集 ASR 首字、LLM TTFT、TTS TTFB、端到端首播的 p50/p95，形成 JSONL 报告、控制台对比页和延迟预算门槛；跑出真实基线后执行第一轮优化闭环，用门槛验证收益。

## Background / Confirmed Facts

- 延迟口径已在 README/docs 固定：ASR 首字延迟 = `speech_started` 到首个非空 transcript；LLM TTFT；TTS TTFB = 首个句子块提交到首个 audio frame；`duration_ms` 不是首响应指标。
- 现有运行链路：sherpa-onnx 流式 Zipformer（CPU/ONNX）+ Ollama `qwen2.5:1.5b-instruct-q4_K_M` + sherpa-onnx MeloTTS VITS；`AgentSession` 是唯一执行器。
- 已有资产：`AgentSessionEventProjector.pipeline_metric`、`runtime/telemetry.py` JSONL、`/api/voice/health`、Provider CRUD/测试、`tooling/acoustic.py` 的 PCM16 WAV 读写、`tooling/native_soak.py` 的 CLI 模式、前端 `/session` 指标展示。
- `resolve_livekit_providers()` 已能从 Provider 记录构造生产同款 STT/LLM/TTS 适配器；插件包提供 `SherpaOnnxSTT`、`SherpaMeloTTS`、`PiperTTS` 等。
- 预算数字必须来自真实基线（基线 p95 + 可配置余量），禁止把历史目标值写成实测。

## Requirements

- R1: 提供 `python -m evatar_framework.benchmark init|run|compare|report` CLI。
  - `init` 生成硬件画像、夹具清单、预算模板（可再生成首轮基线）。
  - `run --track stage|session --repeat N` 采集首响应指标并写 JSONL/run 报告。
  - `compare --base <run> --budget <file>` 对比两次运行，超预算或劣化超过余量时非零退出。
  - `report` 输出 run 摘要。
- R2: 阶段夹具覆盖 ASR（固定中文/英文 WAV）、LLM（固定 prompt）、TTS（固定句子），复用 Provider 契约，不改动 `AgentSession` 执行链。
- R3: 脚本化会话：Python 参与者向唯一 LiveKit room 发布预录 WAV，接收 Agent 音频轨与会话事件，采集 `speech_started → 首 transcript → LLM TTFT → TTS TTFB → 首播放音频`；复用 `pipeline_metric` 事件口径，不破坏 session event v1。
- R4: 后端新增只读 `GET /api/benchmarks` 与 `GET /api/benchmarks/{run_id}`；控制台新增 `/benchmarks` 页展示运行列表、硬件画像、分阶段 waterfall、多 run 对比。
- R5: 预算门槛：预算文件含每阶段 p50/p95 目标与宽松余量；首次基线运行后由实测值生成默认预算；`compare` 超预算或相对基线劣化超过余量时失败。
- R6: 首轮优化闭环：提供可配置的 tuning 参数（endpointing、TTS 分块/线程、ASR 线程、预热），改动后重跑双轨基准并用 `compare` 验证；只有 p95 提升且质量检查不劣化才保留。
- R7: 新增 `docs/benchmark.md` 并更新 README；所有发布数值标注硬件与运行环境。

## Acceptance Criteria

- [x] CLI 四个子命令可用，`--help` 完整，非法参数报错非零退出。
- [x] `run --track stage` 对每个能力生成包含 `first_response_ms`、`duration_ms`、`ok` 的样本并聚合成 p50/p95 摘要。
- [x] `run --track session` 能采集完整链路指标；测试用假事件验证聚合逻辑，不依赖真实模型。
- [x] 预算门槛：预算低于基线时 `compare` 必须失败；基线 + 余量时通过。
- [x] `/api/benchmarks` 与 `/api/benchmarks/{run_id}` 只读可用，无副作用。
- [x] 前端 `/benchmarks` 页可渲染运行列表、硬件画像、阶段 p50/p95 与 waterfall；typecheck/build 通过。
- [x] `pytest`（新增测试 + 原有 99 个）、`ruff`、前端检查通过；`mypy` 在可用环境下通过或仅记录环境性失败。
- [x] 文档明确：如何跑、如何解读、如何发布性能数据；报告不含未标注环境的数值。

## Out of Scope

- 浏览器自动化 E2E（第一版脚本化会话用 Python 参与者）。
- 更换模型栈（FunASR/CosyVoice/vLLM 等不在本期）。
- 在框架内启动/监督模型服务。
- 持久化会话历史与多用户账号体系。

## Risks / Deferred

- 真实双轨验收依赖开发机上的模型文件、Ollama、LiveKit 与插件包；CI 只用注入假适配器验证逻辑。
- session track 的端到端数值受本机音频/网络影响，报告中必须记录运行环境。
- `mypy` 在本机 Python 3.11 环境可能因 numpy 3.12 语法 stub 失败；不作为本次阻塞项。
