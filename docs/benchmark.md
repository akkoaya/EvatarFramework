# 性能基准

EvatarFramework 内置可复现的边缘性能基准：固定夹具、真实 Provider 契约、JSONL 样本、p50/p95 摘要和延迟预算门槛。目标是让“低延迟”可以被测量、被回归、被优化，而不是只靠宣传。

## 延迟口径

基准只把首响应指标当作实时指标：

| 阶段 | 指标 | 起点 | 终点 |
| --- | --- | --- | --- |
| ASR | 首字延迟 | 流开始（会话 track 为 `speech_started`） | 首个非空 interim/final transcript |
| LLM | 首 token（TTFT） | 请求发出 | 首个文本 chunk |
| TTS | 首音频（TTFB） | 首个句子块提交 | 首个 audio frame |
| 端到端 | 首播延迟 | `speech_ended` | `playback_started` |

`duration_ms` 是整段阶段耗时，只用于吞吐与诊断，绝不作为首响应指标。

## 初始化

```powershell
python -m evatar_framework.benchmark init
```

生成：

- `data/benchmark/fixtures.json`：ASR WAV 路径与期望转写、LLM prompt、TTS 句子。
- `data/benchmark/budgets.json`：预算模板，target 初始为 `null`，由真实基线填充。

ASR 夹具必须是 16 kHz 单声道 PCM16 WAV。`--with-sine-fixtures` 可生成占位音频用于链路冒烟，但正式基线请放置真实语音文件并核对 `expected` 转写。

## 运行

阶段基准（不启动 LiveKit，直接驱动生产同款 STT/LLM/TTS 适配器）：

```powershell
python -m evatar_framework.benchmark run --track stage --repeat 5
python -m evatar_framework.benchmark run --track stage --capabilities asr,tts --tuning tuning.json
```

脚本化会话基准（Python 参与者向唯一 LiveKit room 发布固定 WAV，采集完整链路）：

```powershell
python -m evatar_framework.benchmark run --track session --repeat 3 --timeout 30
```

每次运行写入 `data/benchmark/runs/<run_id>/run.json` 与 `samples.jsonl`。`run` 摘要中的数值只代表本次运行所在机器与配置，发布时必须同时标注硬件、模型组合、重复次数与冷/热启动状态。

## 实测基线（2026-08-13）

`run 20260813-065339-431bdb16`（`--track stage --repeat 5`，2 条中文夹具）：

| 阶段 | p50 | p95 | 均值 |
| --- | --- | --- | --- |
| ASR 首字 | 59.35 ms | 79.75 ms | 61.21 ms |
| LLM TTFT | 130.91 ms | 596.95 ms | 180.51 ms |
| TTS TTFB | 192.93 ms | 472.95 ms | 326.39 ms |

测量环境：Windows 11（26100）、Intel i5-12600KF（16 线程）、32 GB 内存、NVIDIA RTX 3070 Ti、Python 3.12；sherpa-onnx `streaming-zipformer-zh-xlarge-int8-2025-06-30`（CPU）+ Ollama `qwen2.5:1.5b-instruct-q4_K_M`（GPU）+ sherpa-onnx `vits-melo-tts-zh_en`（CPU）。夹具由本地 MeloTTS 合成、16 kHz 单声道 PCM16、峰值归一化 0.6。

## 预算门槛

先跑基线，再固化预算：

```powershell
python -m evatar_framework.benchmark run --track stage --repeat 5
python -m evatar_framework.benchmark run --track session --repeat 3
python -m evatar_framework.benchmark compare --base <baseline-run> --current <same-run> --write-budget
```

之后任何代码或配置改动，用同一基线校验：

```powershell
python -m evatar_framework.benchmark compare --base <baseline-run> --current <new-run>
```

判定规则：每个阶段观察值超过预算 `target * (1 + margin)`，或相对基线 p95 劣化超过同一 margin，即失败并返回非零退出码。`--budget budgets.json` 可显式指定预算文件，`--margin` 可调整宽松余量。

## 优化闭环

```powershell
python -m evatar_framework.benchmark tuning
```

优先尝试：TTS `max_chunk_chars` 降低首音频等待、`num_threads` 提升推理吞吐、endpointing min/max/alpha 缩短轮次、ASR/TTS 预热、Ollama `keep_alive=-1`。每项只改一个变量，重跑双轨基准，只有 `compare` 通过且 p95 下降、质量通过率不下降才保留。

阶段 track 可用 `--tuning <json>` 直接应用 `tts_max_chunk_chars`、`tts_num_threads`、`asr_num_threads` 等参数；会话 track 的 tuning 需要应用到运行中的 Agent Worker 配置后重跑。

## 只读 API 与控制台

- `GET /api/benchmarks`：运行列表摘要。
- `GET /api/benchmarks/{run_id}`：完整 run 文档（硬件画像、阶段摘要、fixtures、tuning）。
- 控制台 `http://127.0.0.1:8000/benchmarks`：运行列表、硬件画像、阶段 p50/p95 与延迟表。
