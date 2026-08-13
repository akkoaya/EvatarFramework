# Edge performance benchmark engineering - Design

## Architecture

新增独立包 `src/evatar_framework/benchmark/`，核心模块不导入 FastAPI/LiveKit（LiveKit 类型只在 runner 内部函数里按需导入），保持 core import 隔离约定。

```text
src/evatar_framework/benchmark/
  __init__.py        公开函数
  cli.py             argparse：init|run|compare|report|tuning
  hardware.py        硬件画像采集（platform/cpu/mem/gpu/python/provider combo）
  fixtures.py        夹具清单与 WAV 校验/生成
  stats.py           percentile p50/p95、summarize
  budgets.py         预算文件模型与 compare 判定
  report.py          run 元数据、samples.jsonl、摘要读写
  tuning.py          TuningProfile、apply、render_guide
  runners/
    __init__.py
    stage.py         阶段 track（ASR/LLM/TTS）
    session.py       脚本化 LiveKit 会话 track
runtime/benchmark_api.py  只读 REST router
```

## Data contracts

`benchmark/<run_id>/run.json`：

```json
{
  "schema_version": 1,
  "run_id": "...",
  "created_at": "ISO8601",
  "track": "stage|session",
  "repeat": 3,
  "status": "completed|failed",
  "hardware": {"platform": "...", "cpu": "...", "cores": 8, "memory_gb": 32,
                "gpu": "...", "python": "...", "framework": "...",
                "providers": {"asr": "...", "llm": "...", "tts": "..."}},
  "tuning": {...},
  "stages": {
    "asr":  {"count": 3, "first_response_ms": {"p50": .., "p95": .., "mean": .., "min": .., "max": ..},
             "duration_ms": {...}, "ok": 3, "failed": 0},
    "llm":  {...},
    "tts":  {...},
    "end_to_end": {...}
  },
  "fixtures": {"asr": ["zh_hello.wav", "en_hello.wav"], "llm": [...], "tts": [...]}
}
```

`samples.jsonl` 每行一条 `{run_id, stage, fixture, repeat, first_response_ms, duration_ms, ok, error, ts, extra}`。

预算文件 `benchmark/budgets.json`：

```json
{
  "schema_version": 1,
  "hardware": "dev-machine-2026",
  "margin": 0.15,
  "stages": {
    "asr": {"metric": "first_response_ms", "target_p50": null, "target_p95": null},
    "llm": {"metric": "first_response_ms", "target_p50": null, "target_p95": null},
    "tts": {"metric": "first_response_ms", "target_p50": null, "target_p95": null},
    "end_to_end": {"metric": "duration_ms", "target_p50": null, "target_p95": null}
  }
}
```

`compare` 判定：对每个 stage，若目标存在，观察值超过 `target * (1 + margin)` 则失败；若提供 `--base`，还要求相对基线的 p95 劣化不超过同一 margin（取两者中更严者）。任一失败即退出码 1。

## Runner behavior

### Stage track

- ASR：读 PCM16 mono WAV，按 80ms 帧 `push_frame` 到 `SherpaOnnxSTT.stream()`（或注入的假适配器），采集首个非空 INTERIM/FINAL transcript 时间作为 `first_response_ms`；`end_input` 后取最终 transcript 做质量校验（非空，且配置的 `expected` 若存在则归一化后包含关键 token）。
- LLM：`llm.chat(chat_ctx=[{user: prompt}], instructions=...)` 流式，首个 chunk 时间为 TTFT，完整文本非空为质量通过。
- TTS：`tts.synthesize(text)` 流式，首个 AudioFrame 时间为 TTFB，音频字节数非空为质量通过。
- 构造适配器复用 `resolve_livekit_*` 单能力构造器；测试通过注入 fake adapter factory 覆盖。

### Session track

- 每次 repeat 创建唯一 room（`create_room_token`，identity=`benchmark-*`，wake_mode=`disabled`，client=`browser`），`rtc.Room` 连接并发布 WAV 音频轨，订阅 Agent 音频轨与 `data_received`。
- 事件解析复用 `decode_session_event`；指标优先取 `pipeline_metric` 的 `first_response_ms`；端到端取 `speech_ended` 到 `playback_started` 的时间差。
- 超时（默认 30s）或 Agent 缺失 → 该次 sample 失败并继续；房间每次用后断开，防止孤儿 Job。
- 测试：`collect_session_metrics(events)` 纯函数用合成事件覆盖；LiveKit 连接层通过 driver protocol 注入 mock。

## Optimization loop (R6)

- `tuning.py` 定义可调参数：endpointing min/max/alpha、min_interruption_duration、TTS `max_chunk_chars`/`num_threads`、ASR `num_threads`、TTF prewarm、Ollama keep-alive（文档说明）。
- `Settings` 增加 endpointing/打断配置字段（默认取 `DEFAULT_TURN_HANDLING`），`build_turn_handling_options(settings)` 读取。
- stage track 接受 `--tuning <json>` 应用到构造参数；session track 的 tuning 通过 worker 配置生效，CLI 拒绝在同一命令里对 session 隐式应用。
- 循环：baseline → `compare --write-budget` 固化 → 调参 → 重跑双轨 → `compare --base baseline`；p95 下降且质量 ok 率 100% 才保留。

## REST + console

- `runtime/benchmark_api.py`：`GET /api/benchmarks`（列表摘要）、`GET /api/benchmarks/{run_id}`（完整 run）；只读，不存在返回 404。
- 前端新增 `Benchmarks.tsx`、`api.ts` 类型与函数、App 导航/路由；页面展示列表、选中 run 的硬件画像、阶段 p50/p95、waterfall 表与 budget 状态。

## Compatibility

- 不改 session event v1、不碰 `AgentSession` 执行链、不改变 Provider 存储 schema。
- `resolve_livekit_providers` 重构为单能力构造器组合，保持现有测试断言（构造参数与解密 secrets 行为不变）。
- core 顶层导入保持无 FastAPI/LiveKit 依赖。
