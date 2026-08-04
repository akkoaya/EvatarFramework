from __future__ import annotations

import base64
import json
import os
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from evatar_framework.core.errors import AudioContractError
from evatar_framework.providers.adapters import OpenAICompatibleClient, ProviderRequestError
from evatar_framework.providers.adapters.streaming_asr import decode_event, encode_command
from evatar_framework.providers.contracts import (
    HIDDEN_SECRET,
    Capability,
    ProviderContractError,
    ProviderInstance,
    ProviderWrite,
)
from evatar_framework.providers.secrets import AESGCMSecretStore, load_master_key
from evatar_framework.providers.service import ProviderService
from evatar_framework.providers.store import ProviderStore


def _service(tmp_path: Path, *, ttl: float = 60) -> ProviderService:
    return ProviderService(
        ProviderStore(tmp_path / "providers.sqlite3"),
        AESGCMSecretStore(bytes(range(32)), ttl_seconds=ttl, max_entries=2),
    )


def _write(
    capability: Capability = Capability.LLM, *, name: str = "Primary", default: bool = True
) -> ProviderWrite:
    adapter = {
        Capability.ASR: "openai-transcription",
        Capability.LLM: "openai-chat",
        Capability.TTS: "openai-speech",
    }[capability]
    settings_by_capability: dict[Capability, dict[str, Any]] = {
        Capability.ASR: {},
        Capability.LLM: {"temperature": 0.2},
        Capability.TTS: {"voice": "alloy"},
    }
    settings = settings_by_capability[capability]
    return ProviderWrite(
        capability,
        adapter,
        name,
        "http://127.0.0.1:9999/v1",
        "test-model",
        settings,
        {"api_key": "top-secret"},
        True,
        default,
    )


def test_master_key_create_load_and_invalid_existing(tmp_path: Path) -> None:
    path = tmp_path / "secrets" / "master.key"
    key = load_master_key(path, environment_value="")
    assert len(key) == 32
    assert load_master_key(path, environment_value="") == key
    path.write_text("invalid")
    with pytest.raises(ProviderContractError, match="stored secret key"):
        load_master_key(path, environment_value="")
    assert path.read_text() == "invalid"


def test_environment_master_key_validation(tmp_path: Path) -> None:
    encoded = base64.urlsafe_b64encode(bytes(range(32))).decode()
    assert load_master_key(tmp_path / "unused", encoded) == bytes(range(32))
    with pytest.raises(ProviderContractError, match="32 bytes"):
        load_master_key(tmp_path / "unused", base64.urlsafe_b64encode(b"short").decode())


def test_master_key_creation_race_loads_existing_winner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "secrets" / "master.key"
    winner = bytes(reversed(range(32)))
    original_open = os.open

    def raced_open(target: Path, flags: int, mode: int) -> int:
        path.write_bytes(base64.urlsafe_b64encode(winner))
        raise FileExistsError

    monkeypatch.setattr(os, "open", raced_open)
    assert load_master_key(path, environment_value="") == winner
    monkeypatch.setattr(os, "open", original_open)


def test_aes_gcm_tamper_wrong_key_binding_and_cache_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    secrets = AESGCMSecretStore(bytes(range(32)), ttl_seconds=1, max_entries=1)
    envelope = secrets.encrypt("p1", {"api_key": "secret"})
    assert envelope and "secret" not in envelope
    assert secrets.decrypt("p1", envelope) == {"api_key": "secret"}
    clock[0] += 2
    assert secrets.decrypt("p1", envelope) == {"api_key": "secret"}
    with pytest.raises(ProviderContractError, match="could not be decrypted"):
        secrets.decrypt("p2", envelope)
    value = json.loads(envelope)
    value["ciphertext"] = value["ciphertext"][:-2] + "AA"
    with pytest.raises(ProviderContractError, match="could not be decrypted"):
        secrets.decrypt("p1", json.dumps(value))
    wrong = AESGCMSecretStore(os.urandom(32))
    with pytest.raises(ProviderContractError, match="could not be decrypted"):
        wrong.decrypt("p1", envelope)


def test_crud_masking_hidden_sentinel_and_default_invariants(tmp_path: Path) -> None:
    service = _service(tmp_path)
    first = service.create(_write(name="One"))
    second = service.create(_write(name="Two"))
    stored_first = service.store.get(first.id)
    default_llm = service.store.get_default(Capability.LLM)
    assert stored_first is not None and stored_first.is_default is False
    assert default_llm is not None and default_llm.id == second.id
    public = service.public(second)
    assert public["secrets"] == {"api_key": {"configured": True, "masked": "********"}}
    assert "top-secret" not in json.dumps(public)

    updated = service.update(
        second.id, replace(_write(name="Renamed"), credentials={"api_key": HIDDEN_SECRET})
    )
    assert service.secrets.decrypt(updated.id, updated.secret_envelope) == {"api_key": "top-secret"}
    disabled = service.update(
        second.id, replace(_write(name="Renamed"), credentials={"api_key": ""}, enabled=False)
    )
    assert disabled.is_default is False
    assert service.store.get_default(Capability.LLM) is None
    assert service.secrets.decrypt(disabled.id, disabled.secret_envelope) == {}
    with pytest.raises(ProviderContractError, match="disabled"):
        service.set_default(disabled.id)
    assert service.store.delete(disabled.id)
    assert service.store.get_default(Capability.LLM) is None


def test_adapter_url_and_settings_validation(tmp_path: Path) -> None:
    service = _service(tmp_path)
    with pytest.raises(ProviderContractError) as incompatible:
        service.create(replace(_write(), adapter_id="openai-speech"))
    assert incompatible.value.code == "incompatible_adapter"
    with pytest.raises(ProviderContractError) as credentials:
        service.create(replace(_write(), base_url="http://user:password@example.com/v1"))
    assert credentials.value.code == "invalid_endpoint"
    with pytest.raises(ProviderContractError) as settings:
        service.create(replace(_write(), settings={"unknown": True}))
    assert settings.value.code == "invalid_settings"


def test_vendor_adapter_settings_are_validated_before_persistence(tmp_path: Path) -> None:
    service = _service(tmp_path)
    sherpa = replace(
        _write(Capability.ASR),
        adapter_id="sherpa-onnx-streaming",
        base_url="local://sherpa-onnx",
        settings={
            "tokens_path": "models/tokens.txt",
            "encoder_path": "models/encoder.onnx",
            "decoder_path": "models/decoder.onnx",
            "joiner_path": "models/joiner.onnx",
        },
        credentials={},
    )
    created = service.create(sherpa)
    assert created.settings["num_threads"] == 2
    with pytest.raises(ProviderContractError, match="encoder_path"):
        service.create(replace(sherpa, settings={"tokens_path": "models/tokens.txt"}))

    piper = replace(
        _write(Capability.TTS),
        adapter_id="piper",
        base_url="local://piper",
        settings={},
        credentials={},
    )
    with pytest.raises(ProviderContractError, match="model_path"):
        service.create(piper)
    with pytest.raises(ProviderContractError, match="non-negative integer"):
        service.create(replace(piper, settings={"model_path": "voice.onnx", "speaker_id": "x"}))
    valid = service.create(
        replace(
            piper,
            settings={
                "model_path": "models/zh_CN-huayan-medium.onnx",
                "speaker_id": "0",
            },
        )
    )
    assert valid.settings["speed"] == 1.0
    assert valid.settings["speaker_id"] == "0"

    melo = replace(
        _write(Capability.TTS),
        adapter_id="sherpa-melo-tts",
        base_url="local://sherpa-melo-tts",
        settings={},
        credentials={},
    )
    with pytest.raises(ProviderContractError, match="model_path"):
        service.create(melo)
    melo_valid = service.create(
        replace(
            melo,
            settings={
                "model_path": "models/melo/model.onnx",
                "lexicon_path": "models/melo/lexicon.txt",
                "tokens_path": "models/melo/tokens.txt",
                "date_fst": "models/melo/date.fst",
                "number_fst": "models/melo/number.fst",
                "phone_fst": "models/melo/phone.fst",
            },
        )
    )
    assert melo_valid.settings["sid"] == 0
    assert melo_valid.settings["num_threads"] == 2


@pytest.mark.asyncio
async def test_openai_protocol_success_redirect_size_and_malformed() -> None:
    provider = _provider()

    async def success(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer key"
        return httpx.Response(200, json={"choices": [{"message": {"content": "hello"}}]})

    client = OpenAICompatibleClient(transport=httpx.MockTransport(success))
    assert await client.chat(provider, {"api_key": "key"}, [{"role": "user", "content": "hi"}]) == {
        "text": "hello"
    }

    for response, code in [
        (httpx.Response(307, headers={"location": "http://other"}), "redirect_rejected"),
        (httpx.Response(200, content=b"too large"), "response_too_large"),
        (httpx.Response(200, content=b"not-json"), "malformed_response"),
        (httpx.Response(503, content=b"failure"), "provider_error"),
    ]:
        bounded = OpenAICompatibleClient(
            max_response_bytes=4 if code == "response_too_large" else 1024,
            transport=httpx.MockTransport(lambda request, response=response: response),
        )
        with pytest.raises(ProviderRequestError) as caught:
            await bounded.chat(provider, {}, [{"role": "user", "content": "hi"}])
        assert caught.value.error.code == code


def _provider() -> ProviderInstance:
    return ProviderInstance(
        "p1", Capability.LLM, "openai-chat", "Test", "http://provider/v1", "model"
    )


def test_streaming_asr_wire_contract_is_versioned() -> None:
    assert json.loads(encode_command("start", model="m")) == {
        "version": 1,
        "command": "start",
        "model": "m",
    }
    event = decode_event('{"version":1,"type":"final","request_id":"r1","text":"hello"}')
    assert event.text == "hello"
    with pytest.raises(AudioContractError, match="version"):
        decode_event('{"version":2,"type":"final","request_id":"r1"}')
