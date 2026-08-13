# 快速开始

## 1. 获取代码

```bash
git clone https://github.com/akkoaya/EvatarFramework.git
cd EvatarFramework
python -m pip install -e ".[dev,runtime]"
npm --prefix examples/browser-voice-client ci
```

需要本地 sherpa-onnx 语音适配器时，另行安装插件仓库：

```bash
git clone https://github.com/akkoaya/EvatarFramework-plugins.git
python -m pip install -e EvatarFramework-plugins
```

## 2. 准备 LLM

EvatarFramework 使用 OpenAI-compatible Chat Completions。以 Ollama 为例：

```bash
ollama serve
ollama pull qwen2.5:1.5b-instruct-q4_K_M
```

ASR 和 TTS 可以使用外部 HTTP Provider，也可以使用插件提供的进程内本地适配器。

## 3. 启动运行时

在三个终端分别运行：

```bash
# LiveKit
docker compose -f deploy/livekit/docker-compose.yml up livekit
```

```bash
# Agent Worker
python -m evatar_framework.runtime.agent dev
```

```bash
# Web API 与控制台
python -m uvicorn evatar_framework.runtime.web_app:app --host 127.0.0.1 --port 8000
```

构建控制台：

```bash
npm --prefix examples/browser-voice-client run build
```

打开 <http://127.0.0.1:8000>。

## 4. 创建 Provider

进入 `/providers`，分别创建 ASR、LLM、TTS Provider，勾选启用并设置为默认。先执行连接测试，再进入 `/models` 运行模型响应测试。

## 5. 测试会话

进入 `/session`，选择唤醒模式：

- `disabled`：无需唤醒词，音频直接进入 VAD。
- `continuous`：持续监听唤醒词。
- `wake_each_turn`：每轮对话开始前要求唤醒词。

浏览器授权麦克风后，页面会自动加入独立房间并等待 Agent Worker 就绪。

## 常用环境变量

```text
EVATAR_FRAMEWORK_DATA_DIR       本地 SQLite、密钥和运行数据目录
EVATAR_FRAMEWORK_SECRET_KEY     base64 编码的 32 字节 AES-GCM 密钥
EVATAR_FRAMEWORK_WAKE_MODE      disabled / continuous / wake_each_turn
EVATAR_FRAMEWORK_LOG_LEVEL      日志级别
```

