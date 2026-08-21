# Application Provider Adapter Extension

Version 0.2 adds an explicit registration boundary for applications that own an external model or
agent harness.

```python
from evatar_framework.integrations.livekit.providers import (
    LLMResolutionContext,
    register_livekit_llm_adapter,
)
from evatar_framework.providers.registry import register_adapter

register_adapter(AdapterDefinition("my-harness", Capability.LLM, "My Harness", fields))

def factory(provider, secrets, livekit_openai, context: LLMResolutionContext):
    return livekit_openai.LLM(
        model=provider.model,
        base_url=provider.base_url,
        api_key=secrets["api_key"],
        extra_headers={"x-session-id": context.session_id},
        max_retries=0,
    )

register_livekit_llm_adapter("my-harness", factory)
```

The registry is process-local and explicit. Database configuration cannot import arbitrary Python
modules. A registered factory must receive context when it is resolved; missing context is a
contract error. Existing adapters and `openai-chat` behavior are unchanged.
