# EvatarFramework

**简体中文** | [English](README_EN.md)

EvatarFramework 是面向实时语音交互的 LiveKit 原生框架，提供统一会话运行时、Provider 配置、浏览器控制台、诊断能力和版本化会话事件。

## 核心能力

- 使用单一 `AgentSession` 管理 VAD、轮次检测、对话历史、ASR、LLM、TTS、播放、打断和超时。
- 通过 Provider 管理 ASR、LLM、TTS，支持启用、默认项、连接测试和响应测试。
- 使用 SQLite 保存配置，AES-GCM 加密 API Key 等敏感信息。
- 提供浏览器控制台、音频诊断、模型测试、会话测试和延迟指标。
- 支持 `disabled`、`continuous`、`wake_each_turn` 三种唤醒模式。
- 支持 OpenAI-compatible HTTP Provider，以及 [EvatarFramework-plugins](https://github.com/akkoaya/EvatarFramework-plugins) 本地语音适配器。

## 实时延迟口径

当前边缘设备方案使用 sherpa-onnx 流式 Zipformer ASR、Ollama 流式 LLM 和 sherpa-onnx MeloTTS VITS。实时交互首先关注“多久出现第一个有效结果”，而不是处理完整段落用了多久：

| 阶段 | 主要实时指标 | 起点 | 终点 |
| --- | --- | --- | --- |
| ASR | 首字延迟（First Transcript Latency） | LiveKit `speech_started` | 首个非空 interim 或 final transcript |
| LLM | 首 token 延迟（TTFT） | LLM 请求发出 | 首个可展示 token |
| TTS | 首音频延迟（TTFB） | 首个 TTS 文本块提交 | 首个 PCM / audio frame |
| 端到端 | 首播延迟 | 用户停止说话 | 浏览器开始播放回复音频 |

`duration_ms` 表示某阶段从开始到完成的整段处理时间，只用于吞吐、资源占用和故障分析；它不是 ASR 首字延迟、LLM TTFT 或 TTS TTFB。ASR final/EOU 延迟也会记录，但它描述定稿速度，不代替首字延迟。

MeloTTS VITS 本身不是声学帧级流式模型。框架先流式接收 LLM token，再按自然句边界提交 TTS；每个句子块完成离线 VITS 推理后立即播放，因此这里的 TTS TTFB 是“第一个句子块提交到首个音频帧”的时间，而不是整段回答的合成时间。

真实数值由 `/session` 在实际浏览器会话中采集。发布性能数据时应同时记录模型、硬件、音频输入、文本块大小以及冷启动/热启动状态，不能用 `/models` 的整段文件识别或完整合成耗时冒充首响应延迟。

## 特点

- **Provider 配置面与实时会话面一体化**：模型配置、加密凭据、默认 Provider、连接测试、模型响应测试和 LiveKit 会话使用同一套 Provider 记录。
- **边缘设备优先**：可以组合本地 CPU/ONNX 流式 ASR、Ollama LLM 和本地 TTS，语音模型适配器独立版本化。
- **单一会话执行器**：直接使用 LiveKit `AgentSession` 管理轮次、打断、历史和播放，框架不叠加另一套对话状态机。
- **可验证的客户端契约**：partial/final transcript、助手文本、播放、打断、错误和指标使用版本化 EvatarFramework 事件。
- **从配置到会话的诊断链路**：`/providers`、`/models`、`/audio`、`/session` 和 `/api/voice/health` 覆盖模型连接、单模块响应、音频设备和完整会话。
- **业务接口保持稳定**：业务应用面向 EvatarFramework Provider 与会话 API，底层实时通信和模型实现可以替换。

## 对比

| 项目 | 主要定位 | EvatarFramework 的侧重点 |
| --- | --- | --- |
| [LiveKit Agents](https://github.com/livekit/agents) | 实时媒体与 Agent Runtime | 在其上提供 Provider 存储、加密配置、模型实验台、健康检查和 EvatarFramework 会话事件 |
| [Dify](https://github.com/langgenius/dify) | LLM 应用编排、工作流、知识库与运营平台 | 聚焦低延迟双向语音、浏览器 WebRTC、VAD、唤醒、打断和音频播放生命周期 |
| [xiaozhi-esp32-server](https://github.com/xinnan-tech/xiaozhi-esp32-server) | ESP32/IoT 语音设备服务端 | 聚焦浏览器与数字人客户端、LiveKit room 隔离和可替换 Provider 契约 |
| [Qwen Audio Agent](https://github.com/QwenAudio/qwen-audio-agent) | Qwen 音频模型与音频 Agent 范式 | 当前采用可审计、可独立替换的 ASR → LLM → TTS 级联链路 |
| [Hugging Face speech-to-speech](https://github.com/huggingface/speech-to-speech) | 开源实时语音对话参考实现 | 增加持久 Provider 管理、凭据保护、控制台诊断和版本化业务事件 |

EvatarFramework 适合需要自托管模型、浏览器实时语音、Provider 可替换性和统一诊断界面的项目。只需固定模型完成单个原型时，直接使用 LiveKit Agents 会更轻量；需要工作流、知识库和大量 SaaS 集成时，Dify 的产品范围更完整。

## 语音链路

```text
浏览器麦克风 -> LiveKit WebRTC -> Agent Worker -> AgentSession
           -> 唤醒门控 / Silero VAD / 轮次处理
           -> 流式 ASR -> 流式 LLM -> 句子级 TTS
           -> LiveKit 音频轨 -> 浏览器播放
```

`AgentSession` 是唯一会话执行器，框架事件只观察该会话。

## 项目边界

EvatarFramework 负责 Provider 合同、配置加密、会话编排、浏览器连接、诊断和事件投影。模型服务、模型权重、GPU/CUDA/PyTorch 环境和第三方服务进程由部署环境提供。

## 项目结构

```text
src/evatar_framework/              Python 框架与运行时
examples/browser-voice-client/     React/Vite 浏览器控制台
deploy/livekit/                    LiveKit 与 Compose 配置
docs/                              架构与使用文档
native/audio_gateway/              可选 Windows 音频网关
```

## 环境要求

- Python 3.11 或更高版本
- Node.js 18 或更高版本
- Docker Desktop（使用内置 LiveKit 部署时）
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
# 终端 1：LiveKit Server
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

## 文档

- [文档首页](docs/README.md)
- [架构说明](docs/architecture.md)
- [快速开始](docs/getting-started.md)
- [Provider 接入](docs/provider-integration.md)
- [LiveKit 会话](docs/livekit-session.md)
- [插件集成](docs/plugins-integration.md)
- [开发指南](docs/development.md)
- [迁移指南](docs/migration-to-framework.md)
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
