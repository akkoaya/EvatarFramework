# EvatarFramework

**简体中文** | [English](README_EN.md)

EvatarFramework 是面向实时语音交互的框架，提供统一会话运行时、Provider 配置、浏览器控制台、诊断能力和版本化会话事件。

## 核心能力

- 使用单一 `AgentSession` 管理 VAD、轮次检测、对话历史、ASR、LLM、TTS、播放、打断和超时。
- 通过 Provider 管理 ASR、LLM、TTS，支持启用、默认项、连接测试和响应测试。
- 使用 SQLite 保存配置，AES-GCM 加密 API Key 等敏感信息。
- 提供浏览器控制台、音频诊断、模型测试、会话测试和延迟指标。
- 内置双轨性能基准（阶段夹具 + 脚本化会话）与延迟预算门槛。
- 支持 `disabled`、`continuous`、`wake_each_turn` 三种唤醒模式。
- 支持 OpenAI-compatible HTTP Provider，以及 [EvatarFramework-plugins](https://github.com/akkoaya/EvatarFramework-plugins) 本地语音适配器。

## 实时延迟口径

### 本次实测基线

阶段轨道基准 `benchmark run --track stage --repeat 5`，夹具为本地 TTS 合成的两条中文语句（16 kHz 单声道 PCM16，峰值归一化到 0.6）：

| 阶段 | 首响应 p50 | 首响应 p95 | 样本 |
| --- | --- | --- | --- |
| ASR 首字（`speech_started` → 首个 transcript） | 59.35 ms | 79.75 ms | 10 |
| LLM TTFT（请求 → 首个文本 chunk） | 130.91 ms | 596.95 ms | 10 |
| TTS TTFB（句子块提交 → 首个 audio frame） | 192.93 ms | 472.95 ms | 10 |

测量环境：Windows 11（26100）、Intel i5-12600KF（16 线程）、32 GB 内存、NVIDIA RTX 3070 Ti、Python 3.12；模型组合为 sherpa-onnx `streaming-zipformer-zh-xlarge-int8-2025-06-30`（CPU）+ Ollama `qwen2.5:1.5b-instruct-q4_K_M`（GPU）+ sherpa-onnx `vits-melo-tts-zh_en`（CPU）。

## 差异化

- **可复现的性能基准与预算门槛**：双轨基准（阶段夹具 + 脚本化实时会话）直接驱动生产同款 STT/LLM/TTS 适配器，采集 ASR 首字、LLM TTFT、TTS TTFB、端到端首播的 p50/p95，JSONL 报告与只读 API 可对比多次运行；预算文件由真实基线生成，`compare` 可作为本地或 CI 回归门槛。这是大多数开源 voice agent 缺失的一层：它们要么不测量，要么用整段耗时冒充首响应。
- **诚实的延迟口径**：文档、会话事件与基准共用同一套定义，`duration_ms` 只用于吞吐与诊断；发布性能数值必须同时标注硬件、模型、音频输入与冷/热启动状态。
- **边缘 CPU-first 完整链路**：sherpa-onnx 流式 Zipformer、Ollama LLM 与 MeloTTS VITS 都是本地/进程内适配器，不依赖 GPU 推理服务，也不引入第二套会话状态机。
- **可审计的会话事件契约**：版本化 session event v1、partial/final 转写、助手流式文本、打断、可恢复错误、pipeline metric 与 correlation ID 贯穿一轮对话；业务应用面向框架事件，底层模型可以替换。
- **配置、诊断与会话一体化**：加密凭据、默认 Provider、连接/响应测试、健康检查和会话测试共用同一套 Provider 记录；`/providers`、`/models`、`/audio`、`/session` 与 `/benchmarks` 覆盖从配置到验收的完整链路。

## 语音链路

```text
浏览器麦克风 -> WebRTC 实时链路 -> Agent Worker -> AgentSession
           -> 唤醒门控 / Silero VAD / 轮次处理
           -> 流式 ASR -> 流式 LLM -> 句子级 TTS
-> 实时音频轨 -> 浏览器播放
```

`AgentSession` 是唯一会话执行器，框架事件只观察该会话。

## Agent 功能

- **单会话多轮对话**：每个会话 room 创建一个 `AgentSession`，用户 final 转写与助手回复会累积进会话上下文 `chat_ctx`，同一会话内连续多轮对话原生可用；partial 转写只投影给前端，不会写入对话历史。
- **上下文窗口**：框架不设硬上限，也不主动裁剪历史；实际窗口由模型与服务端决定。当前 Ollama `qwen2.5:1.5b-instruct-q4_K_M` 模型支持 32768 token 上下文，服务端实际生效值取决于 Ollama 的 `num_ctx` / `keep_alive` 配置。`memory_enabled` 目前只启用用户画像存储，不会把跨会话记忆注入 LLM prompt。
- **唤醒与轮次控制**：支持 `disabled`、`continuous`、`wake_each_turn` 三种模式，默认唤醒词 `Hi_Eva`；Silero VAD 负责语音活动检测，动态 endpointing 默认 `0.3s–2.0s`、alpha `0.9`；VAD 打断默认 `0.3s`，误打断恢复 `1.0s`。
- **流式语音链路**：流式 ASR 输出 partial/final 转写，LLM token 流式到达并在播报前先投影给前端，TTS 按自然句边界分块合成并立即播放。
- **会话事件契约**：版本化 session event v1，覆盖 partial/final transcript、助手文本、播放开始/停止、打断、`stage_failed`、`pipeline_metric` 与 correlation ID，通过可靠 data topic 传输。
- **浏览器控制**：客户端可发送 `interrupt`、`text`、`end` 命令；`text` 可注入文本输入并触发回复。
- **可恢复错误**：Provider 超时或 5xx 会发布结构化 `agent_error` / `stage_failed`，会话回到 listening 状态，不会直接销毁。
- **健康、诊断与基准**：`/api/voice/health` 报告实时媒体服务、Worker、ASR、LLM、TTS 就绪状态；telemetry JSONL 记录阶段耗时；`/benchmarks` 展示双轨基准与预算门槛。
- **Provider 可替换**：ASR、LLM、TTS 各自有启用的默认 Provider，凭据加密存储，配置、测试与会话共用同一套记录。

## 项目边界

EvatarFramework 负责 Provider 合同、配置加密、会话编排、浏览器连接、诊断和事件投影。模型服务、模型权重、GPU/CUDA/PyTorch 环境和第三方服务进程由部署环境提供。

## 项目结构

```text
src/evatar_framework/              Python 框架与运行时
examples/browser-voice-client/     React/Vite 浏览器控制台
deploy/livekit/                    实时媒体与 Compose 配置
docs/                              架构与使用文档
native/audio_gateway/              可选 Windows 音频网关
```

## 环境要求

- Python 3.11 或更高版本
- Node.js 18 或更高版本
- Docker Desktop（使用内置实时媒体服务部署时）
- Ollama 或其他 OpenAI-compatible 流式 LLM 地址
- 外部 ASR/TTS Provider，或本地语音模型文件

## 安装

```powershell
git clone https://github.com/akkoaya/EvatarFramework.git
cd EvatarFramework
python -m pip install -e ".[dev,runtime]"
npm --prefix examples/browser-voice-client ci
```

使用本地语音适配器时：

```powershell
git clone https://github.com/akkoaya/EvatarFramework-plugins.git
python -m pip install -e EvatarFramework-plugins
```

## Provider 配置

以 Ollama 为例：

```powershell
ollama serve
ollama pull qwen2.5:1.5b-instruct-q4_K_M
```

打开 `http://127.0.0.1:8000/providers`，分别创建并启用 ASR、LLM、TTS 默认 Provider。

| 能力 | Adapter | Base URL | 主要设置 |
| --- | --- | --- | --- |
| ASR | `sherpa-onnx-streaming` | `local://sherpa-onnx` | 模型路径、`model_type`、`sample_rate` |
| LLM | `openai-chat` | `http://127.0.0.1:11434/v1` | 模型名称、API Key |
| TTS | `sherpa-melo-tts` | `local://sherpa-melo-tts` | VITS、lexicon、tokens、可选 rule FST |

唤醒模式通过 `EVATAR_FRAMEWORK_WAKE_MODE` 设置：`disabled` 无需唤醒词，`continuous` 持续检测，`wake_each_turn` 每轮检测。

## 运行

分别打开三个终端：

```powershell
# 终端 1：实时媒体服务
docker compose -f deploy/livekit/docker-compose.yml up livekit
```

```powershell
# 终端 2：Agent Worker
python -m evatar_framework.runtime.agent dev
```

```powershell
# 终端 3：FastAPI 与控制台
python -m uvicorn evatar_framework.runtime.web_app:app --host 127.0.0.1 --port 8000
```

构建控制台并访问 `http://127.0.0.1:8000`：

```powershell
npm --prefix examples/browser-voice-client run build
```

常用页面：`/providers`、`/audio`、`/models`、`/session`、`/api/voice/health`。
基准页面：`/benchmarks`。

## 性能基准

框架内置可复现的双轨基准（阶段夹具 + 脚本化实时会话），采集 ASR 首字、LLM TTFT、TTS TTFB、端到端首播的 p50/p95，并提供延迟预算门槛：

```powershell
python -m evatar_framework.benchmark init
python -m evatar_framework.benchmark run --track stage --repeat 5
python -m evatar_framework.benchmark compare --base <baseline-run> --current <new-run>
```

所有报告只记录当前机器与配置下的实测值；预算目标由真实基线生成，不预设假数值。详见 [基准文档](docs/benchmark.md)。

## 文档

- [文档首页](docs/README.md)
- [架构说明](docs/architecture.md)
- [快速开始](docs/getting-started.md)
- [Provider 接入](docs/provider-integration.md)
- [LiveKit 会话](docs/livekit-session.md)
- [插件集成](docs/plugins-integration.md)
- [开发指南](docs/development.md)
- [迁移指南](docs/migration-to-framework.md)
- [性能基准](docs/benchmark.md)
- [English README](README_EN.md)

## 开发检查

```powershell
python -m ruff check src tests
python -m mypy src
python -m pytest -q
npm --prefix examples/browser-voice-client run typecheck
npm --prefix examples/browser-voice-client test
npm --prefix examples/browser-voice-client run build
```

## 贡献

欢迎通过 Issue 和 Pull Request 参与开发。新增 Provider、会话事件或运行时行为时，请同时补充配置校验、失败路径测试和文档，并确保后端与前端检查通过。

本项目的设计和实现参考了以下开源项目：

- [LiveKit Agents](https://github.com/livekit/agents)：`AgentSession`、WebRTC room、STT/LLM/TTS 接口、轮次处理、打断和指标。
- [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)：CPU/ONNX 流式 Zipformer ASR 与 VITS TTS。
- [MeloTTS](https://github.com/myshell-ai/MeloTTS)：中文语音模型和 TTS 资产。
- [Ollama](https://github.com/ollama/ollama)：本地 OpenAI-compatible LLM 服务。
- [openWakeWord](https://github.com/dscripka/openWakeWord)：本地唤醒词检测。
- [Dify](https://github.com/langgenius/dify)：Provider 管理、模型诊断和应用控制台的产品设计参考。
- [xiaozhi-esp32-server](https://github.com/xinnan-tech/xiaozhi-esp32-server)：语音设备接入、Provider 配置与管理页面参考。
- [local-livekit-plugins](https://github.com/CoreWorxLab/local-livekit-plugins)：本地 LiveKit 语音插件边界参考。
- [Hugging Face speech-to-speech](https://github.com/huggingface/speech-to-speech)：级联流式链路、取消传播和阶段测量参考。
- [Qwen Audio Agent](https://github.com/QwenAudio/qwen-audio-agent)：音频 Agent、流式交互和后台任务设计参考。

各项目及模型资产的许可证以其上游仓库说明为准。

## 许可证

本项目基于 [Apache License 2.0](LICENSE) 发布。
