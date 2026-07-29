import importlib.util
import json
import subprocess
import sys

import evatar_framework


def test_public_surface_is_deliberate() -> None:
    assert evatar_framework.__all__ == [
        "DEFAULT_SESSION_EVENT_TOPIC",
        "SESSION_EVENT_SCHEMA_VERSION",
        "AgentSessionEventProjector",
        "AudioContractError",
        "AudioFrame",
        "AudioSource",
        "ConfigurationError",
        "DependencyUnavailable",
        "EventContractError",
        "EventKind",
        "FrameworkError",
        "PersistenceError",
        "SessionEvent",
        "Settings",
        "__version__",
        "decode_session_event",
        "encode_session_event",
    ]


def test_framework_import_does_not_load_optional_runtime_dependencies() -> None:
    command = [
        sys.executable,
        "-c",
        (
            "import json,sys; import evatar_framework; "
            "print(json.dumps(sorted(sys.modules)))"
        ),
    ]
    loaded = set(json.loads(subprocess.check_output(command, text=True)))
    forbidden_roots = {
        "faiss",
        "fastapi",
        "livekit",
        "numpy",
        "openwakeword",
        "sherpa_onnx",
        "speechbrain",
        "torch",
        "evatar_framework_plugins",
    }
    assert forbidden_roots.isdisjoint({name.partition(".")[0] for name in loaded})


def test_old_package_namespace_is_removed() -> None:
    assert importlib.util.find_spec("evatar") is None
