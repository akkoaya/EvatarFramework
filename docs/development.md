# 开发指南

## 环境

```bash
python -m pip install -e ".[dev,runtime]"
npm --prefix examples/browser-voice-client ci
```

## 后端检查

```bash
python -m ruff check src tests
python -m mypy src
python -m pytest -q
python -m compileall src tests
```

## 前端检查

```bash
npm --prefix examples/browser-voice-client run typecheck
npm --prefix examples/browser-voice-client test
npm --prefix examples/browser-voice-client run build
```

## 代码边界

- Provider 契约、REST DTO 和配置文件不依赖 LiveKit 类型。
- LiveKit 导入集中在 runtime/integration 层。
- 适配器通过注册表解析，不从配置动态导入任意 Python 模块。
- 外部请求使用超时、响应大小限制、结构化错误和安全日志。
- 新增 Provider 时补充配置校验、诊断测试和运行时测试。

## 提交变更

提交前运行完整检查，说明变更范围、配置影响和兼容性。涉及会话事件或 Provider 合同的改动需要补充文档和测试。

