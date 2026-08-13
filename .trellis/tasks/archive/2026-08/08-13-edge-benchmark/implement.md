# Edge performance benchmark engineering - Implement

## Checklist

1. 骨架：`benchmark/` 包、`stats.py`、`hardware.py`、`fixtures.py`、`budgets.py`、`report.py`。
2. Providers 重构：`resolve_livekit_stt/llm/tts` 单能力构造，`resolve_livekit_providers` 组合；跑 `test_provider_resolution.py`。
3. Stage runner：ASR/LLM/TTS 流式采集 + 质量校验 + 样本写出。
4. Session runner：token/room/音频轨/事件采集/超时；`collect_session_metrics` 纯函数。
5. CLI：init/run/compare/report/tuning，退出码与 JSON 输出。
6. Settings + agent 接入 endpointing/打断配置字段。
7. REST router + web.py 挂载；前端 api.ts/Benchmarks.tsx/App.tsx/styles。
8. 文档：docs/benchmark.md + README。
9. 测试：stats/budgets/fixtures/report/stage/session/API/前端 + 全量回归。
10. 验证：pytest、ruff、mypy（记录环境性失败）、前端 typecheck/build；CLI 冒烟（无真实模型时用假适配器路径）。

## Validation commands

```powershell
python -m pytest -q
python -m ruff check src tests
python -m mypy src
npm --prefix examples/browser-voice-client run typecheck
npm --prefix examples/browser-voice-client test
npm --prefix examples/browser-voice-client run build
python -m evatar_framework.benchmark --help
```

## Rollback points

- Step 2 若 Provider 测试失败：恢复 `providers.py` 原实现。
- Session runner 若在真实环境不可用：保留纯函数与测试，CLI 报清晰错误，不阻塞其他交付。
- 前端若构建失败：先修 TS 类型，必要时回退页面为只读列表。

## Notes

- 所有数值输出只标注为“本次运行实测”，禁止写死预算假值；`init` 生成的预算模板 target 为 null，由 `compare --write-budget` 填充。
- 不在 `AgentSession` 与事件 schema 上做任何行为变更。
