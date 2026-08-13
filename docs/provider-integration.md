# Provider 接入

EvatarFramework 通过 Provider 记录描述模型能力。业务侧只需要配置能力、适配器、地址、模型和参数；运行时负责校验、解析和调用。

## Provider 字段

| 字段 | 说明 |
| --- | --- |
| `capability` | `asr`、`llm` 或 `tts` |
| `adapter` | 已注册的协议适配器标识 |
| `name` | 控制台显示名称 |
| `base_url` | 外部服务地址或本地适配器 URI |
| `model` | 模型或声音标识 |
| `settings` | 能力专属 JSON 参数 |
| `secrets` | API Key 等敏感字段，存储时加密 |
| `enabled` | 是否允许运行时使用 |
| `is_default` | 是否作为该能力的默认 Provider |

每种能力最多一个默认 Provider。会话启动前，ASR、LLM、TTS 都必须有有效的启用默认项。

## OpenAI-compatible LLM

```json
{
  "capability": "llm",
  "adapter": "openai-chat",
  "name": "Ollama",
  "base_url": "http://127.0.0.1:11434/v1",
  "model": "qwen2.5:1.5b-instruct-q4_K_M",
  "secrets": {"api_key": "local"},
  "settings": {"temperature": 0.7}
}
```

## 外部 ASR/TTS

外部服务只需提供框架支持的 HTTP 合同。Provider 诊断页面会显示连接、响应状态和耗时；业务代码无需导入第三方 SDK。

## 本地适配器

本地适配器使用 `local://` URI，并在 `settings` 中填写模型文件绝对路径。具体字段见[插件集成](plugins-integration.md)。

## 诊断接口

- `/api/providers`：Provider 列表和管理。
- `/api/providers/{id}/test`：单项连接测试。
- `/api/voice/health`：LiveKit、Worker、ASR、LLM、TTS 就绪状态。

敏感字段不会通过 REST 响应返回，日志中也会进行掩码处理。

