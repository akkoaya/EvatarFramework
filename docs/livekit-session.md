# LiveKit 会话

## 会话组成

每个浏览器会话使用独立 LiveKit room，并由一个 Agent Worker 创建一个 `AgentSession`。`AgentSession` 统一负责：

- VAD 与 turn detection
- ASR、LLM、TTS 编排
- 对话历史
- 打断与播放取消
- 空闲超时和会话结束

框架事件是该会话的只读投影，不会创建第二条音频队列或第二个状态机。

## 浏览器链路

```text
浏览器麦克风 -> WebRTC -> LiveKit Room -> Agent Worker
                                         -> AgentSession
                                         -> LiveKit 音频轨
                                         -> 浏览器播放
```

浏览器采集启用 AEC、噪声抑制和自动增益。前端等待 `agent-*` participant 后再显示会话就绪。

## 唤醒模式

通过 `EVATAR_FRAMEWORK_WAKE_MODE` 或会话页面设置：

| 模式 | 行为 |
| --- | --- |
| `disabled` | 不使用唤醒词，直接进入 VAD |
| `continuous` | 持续检测唤醒词，唤醒后允许对话 |
| `wake_each_turn` | 每轮输入前重新检测唤醒词 |

唤醒词由配置的 wake-word Provider 提供，未配置唤醒词时应使用 `disabled`。

## 会话事件

事件包含版本号、会话 ID、房间 ID、时间戳和 correlation ID。主要事件包括：

- `transcript.partial` / `transcript.final`
- `assistant.text`
- `playback.started` / `playback.ended`
- `interruption`
- `stage.error`
- `pipeline.metric`

## 延迟指标

框架把首响应延迟与整段处理耗时分开记录：

| 指标 | 起点 | 终点 | 用途 |
| --- | --- | --- | --- |
| ASR 首字延迟 / `first_response_ms` | `speech_started` | 首个非空 interim 或 final transcript | 衡量用户开口后多久看到第一段转写 |
| ASR final / EOU | 用户停止讲话或 `speech_started` | final transcript 可用 | 衡量轮次定稿速度，不代替首字延迟 |
| LLM TTFT / `first_response_ms` | LLM 请求发出 | 首个可展示 token | 衡量助手文本开始流式显示的速度 |
| TTS TTFB / `first_response_ms` | 句子文本块提交 | 首个 PCM / audio frame | 衡量第一段声音生成速度 |
| 首播端到端延迟 | 用户停止讲话 | `playback.started` | 衡量用户实际感知的回复启动速度 |
| `duration_ms` | 阶段开始 | 阶段完成 | 整段阶段耗时，仅用于吞吐与诊断 |
| `audio_duration_ms` | 音频段开始 | 音频段结束 | 输入或输出音频时长，不是处理延迟 |

LiveKit `STTMetrics` 没有原生 ASR TTFB 字段，因此框架使用同一轮的 `speech_started` 与首次非空转写事件计算 ASR 首字延迟。interim transcript 只投影到前端，不进入对话历史；final transcript 才提交给 LLM。

LLM 使用 LiveKit `LLMMetrics.ttft`。TTS 使用 `TTSMetrics.ttfb`，这里更准确的中文名称是“首音频延迟”，而不是文本“首字延迟”。当前 MeloTTS VITS 为离线声学推理，实时边界来自 LLM 文本的句子分段：第一个句子块生成完成即可播放，不等待完整回答合成。

控制台 `/session` 的阶段卡片以 `first_response_ms` 为主要实时指标，详情可同时查看 `duration_ms`。`/models` 适合检查 Provider 能否工作及完整请求耗时，但完整 WAV 识别时间、整段合成时间不能当作真实会话首响应延迟。
