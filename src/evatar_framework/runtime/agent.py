"""LiveKit AgentSession entrypoint and event projection boundary."""
import asyncio
import json
import logging
import os
import threading
import time
from collections.abc import AsyncIterable, AsyncIterator
from dataclasses import replace
from typing import Any, cast
from uuid import uuid4

from ..core.config import DEFAULT_TURN_HANDLING, WAKE_MODES, Settings, get_settings
from ..core.errors import AudioContractError, EventContractError
from ..core.events import (
    AgentSessionEventProjector,
    SessionEvent,
    encode_session_event,
)
from ..core.logging import configure_logging, log_fields
from ..core.session_control import decode_session_control
from ..integrations.livekit.speech_text import filter_spoken_text
from ..integrations.livekit.wake import WakeGateProcessor
from ..integrations.native_audio.signals import (
    NativeSignal,
    NativeSignalKind,
    decode_native_signal,
    encode_native_signal,
)
from ..providers.wakeword.openwakeword import OpenWakeWordDetector
from .telemetry import SessionTelemetry

logger = logging.getLogger(__name__)


def build_turn_handling_options(settings: Settings | None = None) -> dict[str, object]:
    """Build the LiveKit 1.6 turn contract without importing its runtime types."""
    config = settings or get_settings()
    return {
        "turn_detection": DEFAULT_TURN_HANDLING.turn_detection,
        "endpointing": {
            "mode": "dynamic",
            "min_delay": config.endpointing_min_delay,
            "max_delay": config.endpointing_max_delay,
            "alpha": config.endpointing_alpha,
        },
        "interruption": {
            "enabled": DEFAULT_TURN_HANDLING.allow_interruptions,
            "mode": DEFAULT_TURN_HANDLING.turn_detection,
            "min_duration": config.interruption_min_duration,
            "min_words": DEFAULT_TURN_HANDLING.min_interruption_words,
            "resume_false_interruption": DEFAULT_TURN_HANDLING.resume_false_interruption,
            "false_interruption_timeout": DEFAULT_TURN_HANDLING.false_interruption_timeout,
        },
        "preemptive_generation": {
            "enabled": DEFAULT_TURN_HANDLING.preemptive_generation,
            "preemptive_tts": DEFAULT_TURN_HANDLING.preemptive_tts,
        },
    }


def classify_job_outcome(
    reason: object,
    error: object | None,
    participant_disconnect_reason: object | None = None,
) -> str:
    # LiveKit exposes CloseReason as a string enum.  Use its value when
    # available so classification is stable across SDK versions.
    normalized = str(getattr(reason, "value", reason)).lower()
    error_text = "" if error is None else f" {type(error).__name__} {error}".lower()
    disconnect_text = "" if participant_disconnect_reason is None else str(
        getattr(participant_disconnect_reason, "value", participant_disconnect_reason)
    ).lower()
    if "participant_disconnected" in normalized:
        if any(
            value in disconnect_text
            for value in ("timeout", "signal_close", "media_failure", "unavailable")
        ):
            return "network_disconnect"
        return "normal_leave"
    if any(value in f"{normalized}{error_text}" for value in ("disconnect", "network", "transport")):
        return "network_disconnect"
    if any(
        value in normalized
        for value in ("client_initiated", "user_initiated", "room_closed", "task_completed")
    ):
        return "normal_leave"
    if error is not None:
        return "worker_failure"
    return "completed"


def _milliseconds(value: object) -> float | None:
    if not isinstance(value, int | float) or value < 0:
        return None
    return round(float(value) * 1000, 2)


def project_pipeline_metric(
    projector: AgentSessionEventProjector,
    metrics: Any,
    *,
    correlation_id: str | None = None,
    asr_first_response_ms: float | None = None,
) -> SessionEvent | None:
    metric_type = getattr(metrics, "type", "")
    correlation_id = correlation_id or getattr(metrics, "speech_id", None) or getattr(
        metrics, "request_id", None
    )
    if metric_type == "stt_metrics":
        return projector.pipeline_metric(
            component="asr",
            duration_ms=_milliseconds(getattr(metrics, "duration", None)),
            first_response_ms=asr_first_response_ms,
            audio_duration_ms=_milliseconds(getattr(metrics, "audio_duration", None)),
            streamed=getattr(metrics, "streamed", None),
            correlation_id=correlation_id,
        )
    if metric_type == "llm_metrics":
        return projector.pipeline_metric(
            component="llm",
            duration_ms=_milliseconds(getattr(metrics, "duration", None)),
            first_response_ms=_milliseconds(getattr(metrics, "ttft", None)),
            tokens_per_second=getattr(metrics, "tokens_per_second", None),
            cancelled=getattr(metrics, "cancelled", None),
            correlation_id=correlation_id,
        )
    if metric_type == "tts_metrics":
        return projector.pipeline_metric(
            component="tts",
            duration_ms=_milliseconds(getattr(metrics, "duration", None)),
            first_response_ms=_milliseconds(getattr(metrics, "ttfb", None)),
            audio_duration_ms=_milliseconds(getattr(metrics, "audio_duration", None)),
            cancelled=getattr(metrics, "cancelled", None),
            streamed=getattr(metrics, "streamed", None),
            correlation_id=correlation_id,
        )
    if metric_type == "eou_metrics":
        return projector.pipeline_metric(
            component="eou",
            duration_ms=_milliseconds(
                getattr(metrics, "end_of_utterance_delay", None)
            ),
            transcription_ms=_milliseconds(
                getattr(metrics, "transcription_delay", None)
            ),
            correlation_id=correlation_id,
        )
    return None


def project_conversation_item(
    projector: AgentSessionEventProjector,
    item: Any,
    *,
    correlation_id: str | None = None,
) -> SessionEvent | None:
    """Project only assistant chat text; user text has its own STT event."""
    if getattr(item, "role", None) != "assistant":
        return None
    text = getattr(item, "text_content", None)
    if not isinstance(text, str) or not text.strip():
        return None
    return projector.transcript_final(
        text.strip(), correlation_id=correlation_id, role="assistant"
    )


def _llm_chunk_text(chunk: Any) -> str:
    """Extract displayable text without exposing tool-call metadata downstream."""
    if isinstance(chunk, str):
        return chunk
    delta = getattr(chunk, "delta", None)
    content = getattr(delta, "content", None)
    return content if isinstance(content, str) else ""


def run_agent(settings: Settings | None = None) -> None:
    config = settings or get_settings()
    configure_logging(config.log_level, json_output=config.log_json)
    telemetry = SessionTelemetry(config.data_dir / "telemetry" / "voice-sessions.jsonl")
    heartbeat_path = config.data_dir / "agent-heartbeat.json"
    heartbeat_stop = threading.Event()

    def write_heartbeat() -> None:
        heartbeat_path.parent.mkdir(parents=True, exist_ok=True)
        while not heartbeat_stop.is_set():
            try:
                heartbeat_path.write_text(
                    json.dumps({"pid": os.getpid(), "updated_at": time.time()}),
                    encoding="utf-8",
                )
            except OSError:
                logger.debug("failed to write agent heartbeat", exc_info=True)
            heartbeat_stop.wait(2.0)

    heartbeat_thread = threading.Thread(
        target=write_heartbeat, name="voice-agent-heartbeat", daemon=True
    )
    try:
        from livekit import rtc
        from livekit.agents import (
            Agent,
            AgentSession,
            APIConnectOptions,
            JobContext,
            WorkerOptions,
            cli,
        )
        from livekit.agents.voice.agent_session import SessionConnectOptions
        from livekit.agents.voice.room_io import AudioInputOptions, RoomOptions
        from livekit.plugins import silero

        from ..integrations.livekit.providers import (
            LLMResolutionContext,
            preload_external_plugins,
            preload_livekit_plugins,
            resolve_livekit_providers,
        )
        from .provider_api import create_provider_service
    except ImportError as exc:
        raise RuntimeError("livekit-agents runtime extra is required") from exc

    # LiveKit plugins register themselves during import and require the worker's
    # main thread. Provider instances are still created inside each job.
    preload_livekit_plugins()
    preload_external_plugins()
    heartbeat_thread.start()

    async def entrypoint(ctx: JobContext) -> None:
        await ctx.connect()
        logger.info("agent connected to room %s", getattr(ctx.room, "name", "unknown"))
        participant = await ctx.wait_for_participant()
        requested_mode = participant.attributes.get("wake_mode", config.wake_mode)
        requested_wake_word = participant.attributes.get("wake_word", config.wake_word)
        client_kind = participant.attributes.get("client", "browser")
        wake_mode = requested_mode if requested_mode in WAKE_MODES else config.wake_mode
        wake_word = requested_wake_word.strip() or config.wake_word
        projector = AgentSessionEventProjector(getattr(ctx.room, "name", participant.identity))
        publish_lock = asyncio.Lock()

        async def publish_projected(event: SessionEvent) -> None:
            async with publish_lock:
                log_fields(
                    logger,
                    logging.INFO,
                    "agent session event",
                    event_id=event.event_id,
                    event_kind=event.kind,
                    event_name=event.name,
                )
                await ctx.room.local_participant.publish_data(
                    encode_session_event(event),
                    reliable=True,
                    topic=config.session_event_topic,
                )

        def emit_projected(*events: SessionEvent) -> None:
            for event in events:
                task = asyncio.create_task(
                    publish_projected(event), name=f"session-event:{event.name}"
                )

                def log_failure(completed: asyncio.Task[None]) -> None:
                    if not completed.cancelled() and completed.exception() is not None:
                        logger.warning(
                            "failed to publish session event %s: %s",
                            completed.get_name(),
                            completed.exception(),
                        )

                task.add_done_callback(log_failure)

        wake_detector = (
            None
            if wake_mode == "disabled"
            else OpenWakeWordDetector(wake_word, config.wake_threshold)
        )
        wake_gate = WakeGateProcessor(
            lambda pcm: wake_detector is not None and wake_detector.accept_pcm(pcm) is not None,
            mode=wake_mode,
            on_wake=lambda: emit_projected(projector.wake_detected(source="browser")),
        )
        vad = silero.VAD.load(force_cpu=True)
        selected = resolve_livekit_providers(
            create_provider_service(config),
            llm_context=LLMResolutionContext(
                session_id=getattr(ctx.room, "name", participant.identity),
                participant_identity=participant.identity,
                participant_attributes=dict(participant.attributes),
            ),
        )
        if participant.attributes.get("voiceprint") == "1":
            from ..integrations.livekit.voiceprint import VoiceprintSTT
            from ..providers.speaker.store import (
                EcapaTDNNProvider,
                SessionSpeakerTracker,
                SpeakerStore,
            )

            speakers = SpeakerStore(
                config.data_dir / "speakers", config.speaker_embedding_dim
            )

            def on_speaker_identified(speaker_id: str, score: float, source: str) -> None:
                emit_projected(
                    projector.speaker_identified(
                        speaker_id=speaker_id,
                        score=score,
                        source=source,
                        correlation_id=turn_correlation_id,
                    )
                )

            def on_speaker_error(exc: Exception) -> None:
                logger.warning("voiceprint identification failed: %s", exc)
                emit_projected(
                    projector.stage_failed(
                        stage="speaker",
                        error_code="speaker_embedding_failed",
                        retryable=True,
                        correlation_id=turn_correlation_id,
                        message=str(exc)[:240],
                    )
                )

            selected = replace(
                selected,
                stt=VoiceprintSTT(
                    stt=selected.stt,
                    embed_provider=EcapaTDNNProvider(),
                    store=speakers,
                    tracker=SessionSpeakerTracker(config.speaker_match_threshold),
                    threshold=config.speaker_match_threshold,
                    on_identified=on_speaker_identified,
                    on_error=on_speaker_error,
                ),
            )
        set_stt_speech_active = getattr(selected.stt, "set_speech_active", None)
        if callable(set_stt_speech_active):
            # Mark the VAD state as authoritative before the first audio frame.
            set_stt_speech_active(False)
        start_tts_prewarm = getattr(selected.tts, "start_prewarm", None)
        if callable(start_tts_prewarm):
            prewarm_task = start_tts_prewarm()
            if prewarm_task is not None:

                def log_prewarm_failure(completed: asyncio.Task[None]) -> None:
                    if not completed.cancelled() and completed.exception() is not None:
                        logger.warning("TTS prewarm failed: %s", completed.exception())

                prewarm_task.add_done_callback(log_prewarm_failure)
        session: AgentSession[None] = AgentSession(
            vad=vad,
            stt=selected.stt,
            llm=selected.llm,
            tts=selected.tts,
            tts_text_transforms=[filter_spoken_text],
            turn_handling=cast(Any, build_turn_handling_options()),
            conn_options=SessionConnectOptions(
                stt_conn_options=APIConnectOptions(
                    max_retry=1, retry_interval=0.1, timeout=config.provider_timeout_seconds
                ),
                llm_conn_options=APIConnectOptions(
                    max_retry=1, retry_interval=0.1, timeout=config.provider_timeout_seconds
                ),
                tts_conn_options=APIConnectOptions(
                    max_retry=1, retry_interval=0.1, timeout=config.provider_timeout_seconds
                ),
            ),
            user_away_timeout=config.continuous_idle_timeout_seconds,
        )
        native_epoch = 0
        agent_speaking = False
        turn_correlation_id: str | None = None
        speech_started_at: float | None = None
        asr_first_response_ms: float | None = None
        participant_disconnect_reason: object | None = None
        assistant_partial_text = ""
        assistant_partial_published = False

        def assistant_generation_started() -> None:
            nonlocal assistant_partial_published, assistant_partial_text
            assistant_partial_text = ""
            assistant_partial_published = False

        async def assistant_text_received(text: str) -> None:
            nonlocal assistant_partial_published, assistant_partial_text
            if not text:
                return
            assistant_partial_text += text
            event = projector.transcript_partial(
                assistant_partial_text,
                correlation_id=turn_correlation_id,
                role="assistant",
            )
            if not assistant_partial_published:
                try:
                    # Make the first visible answer reach LiveKit before the
                    # corresponding chunk is handed to the TTS pipeline.
                    await publish_projected(event)
                except Exception:
                    logger.warning("failed to publish first assistant partial", exc_info=True)
                    emit_projected(event)
                else:
                    assistant_partial_published = True
            else:
                emit_projected(event)

        class StreamingAgent(Agent):
            """Forward LLM deltas to the session event stream before playback."""

            def llm_node(
                self,
                chat_ctx: Any,
                tools: list[Any],
                model_settings: Any,
            ) -> AsyncIterable[Any]:
                return self._stream_llm(chat_ctx, tools, model_settings)

            async def _stream_llm(
                self,
                chat_ctx: Any,
                tools: list[Any],
                model_settings: Any,
            ) -> AsyncIterator[Any]:
                assistant_generation_started()
                result = Agent.default.llm_node(self, chat_ctx, tools, model_settings)
                if asyncio.iscoroutine(result):
                    result = await result
                if isinstance(result, str):
                    await assistant_text_received(result)
                    yield result
                    return
                if not isinstance(result, AsyncIterable):
                    if result is not None:
                        text = _llm_chunk_text(result)
                        if text:
                            await assistant_text_received(text)
                        yield result
                    return
                async for chunk in result:
                    text = _llm_chunk_text(chunk)
                    if text:
                        await assistant_text_received(text)
                    yield chunk

        agent = StreamingAgent(
            instructions=(
                "You are a concise local voice assistant. Respond primarily in Mandarin and "
                "handle English terms naturally. Never claim a user identity unless speaker "
                "identification supplied one."
            )
        )

        def on_room_participant_disconnected(remote_participant: Any) -> None:
            nonlocal participant_disconnect_reason
            if getattr(remote_participant, "identity", None) != participant.identity:
                return
            raw_reason = getattr(remote_participant, "disconnect_reason", None)
            if isinstance(raw_reason, int):
                participant_disconnect_reason = rtc.DisconnectReason.Name(cast(Any, raw_reason))
            else:
                participant_disconnect_reason = raw_reason

        ctx.room.on("participant_disconnected", on_room_participant_disconnected)

        async def publish_native_signal(kind: NativeSignalKind) -> None:
            if client_kind != "native":
                return
            await ctx.room.local_participant.publish_data(
                encode_native_signal(NativeSignal(kind, native_epoch)),
                reliable=True,
                destination_identities=[participant.identity],
                topic=config.native_control_topic,
            )

        def schedule_native_signal(kind: NativeSignalKind) -> None:
            task = asyncio.create_task(publish_native_signal(kind))

            def log_failure(completed: asyncio.Task[None]) -> None:
                if not completed.cancelled() and completed.exception() is not None:
                    logger.warning("failed to publish native audio signal %s: %s", kind, completed.exception())

            task.add_done_callback(log_failure)

        def on_data_received(packet: Any) -> None:
            nonlocal native_epoch, turn_correlation_id
            source_participant = getattr(packet, "participant", None)
            if source_participant is not None and source_participant.identity != participant.identity:
                return
            if client_kind == "browser" and packet.topic == config.session_control_topic:
                try:
                    control = decode_session_control(bytes(packet.data))
                except (AttributeError, TypeError, ValueError, EventContractError):
                    return
                if control.command == "interrupt":
                    session.interrupt(force=True)
                elif control.command == "text" and control.text:
                    turn_correlation_id = str(uuid4())
                    projector_text = projector.transcript_final(
                        control.text,
                        correlation_id=turn_correlation_id,
                        role="user",
                    )
                    emit_projected(projector_text)
                    session.generate_reply(user_input=control.text, input_modality="text")
                elif control.command == "end":
                    session.interrupt(force=True)
                return
            if client_kind != "native" or packet.topic != config.native_control_topic:
                return
            try:
                signal = decode_native_signal(bytes(packet.data))
            except (AttributeError, TypeError, AudioContractError):
                return
            native_epoch = signal.stream_epoch
            if signal.kind is NativeSignalKind.WAKE_DETECTED:
                emit_projected(projector.wake_detected(source="native"))
                schedule_native_signal(NativeSignalKind.SESSION_AWAKE)
            elif signal.kind is NativeSignalKind.PLAYBACK_CANCEL:
                session.interrupt(force=True)

        ctx.room.on("data_received", on_data_received)

        def on_user_state_changed(event: Any) -> None:
            nonlocal agent_speaking, turn_correlation_id, speech_started_at, asr_first_response_ms
            if callable(set_stt_speech_active):
                set_stt_speech_active(event.new_state == "speaking")
            if event.new_state == "speaking" and event.old_state != "speaking":
                turn_correlation_id = str(uuid4())
                speech_started_at = time.perf_counter()
                asr_first_response_ms = None
            emit_projected(
                *projector.user_state_changed(
                    event.old_state,
                    event.new_state,
                    agent_speaking=agent_speaking,
                    correlation_id=turn_correlation_id,
                )
            )
            if event.new_state == "speaking":
                if agent_speaking:
                    schedule_native_signal(NativeSignalKind.INTERRUPTED)
            elif event.new_state == "away":
                wake_gate.sleep()
                schedule_native_signal(NativeSignalKind.SESSION_SLEEP)

        def on_agent_state_changed(event: Any) -> None:
            nonlocal agent_speaking
            emit_projected(
                *projector.agent_state_changed(
                    event.old_state, event.new_state, correlation_id=turn_correlation_id
                )
            )
            if event.new_state == "speaking":
                agent_speaking = True
                schedule_native_signal(NativeSignalKind.PLAYBACK_STARTED)
            if event.old_state == "speaking" and event.new_state in {"listening", "idle"}:
                agent_speaking = False
                schedule_native_signal(NativeSignalKind.PLAYBACK_STOPPED)
                wake_gate.finish_turn()
                if wake_mode == "wake_each_turn":
                    schedule_native_signal(NativeSignalKind.SESSION_SLEEP)

        def on_speech_created(event: Any) -> None:
            emit_projected(
                projector.speech_created(
                    source=event.source,
                    user_initiated=event.user_initiated,
                    correlation_id=turn_correlation_id,
                )
            )

        def on_user_input_transcribed(event: Any) -> None:
            nonlocal turn_correlation_id, asr_first_response_ms
            text = getattr(event, "transcript", "")
            if not isinstance(text, str) or not text.strip():
                return
            correlation_id = getattr(event, "item_id", None) or turn_correlation_id
            if not isinstance(correlation_id, str):
                correlation_id = str(uuid4())
                turn_correlation_id = correlation_id
            if asr_first_response_ms is None and speech_started_at is not None:
                asr_first_response_ms = round(
                    max(0.0, (time.perf_counter() - speech_started_at) * 1000), 2
                )
            language = getattr(event, "language", None)
            language_value = str(language) if language is not None else None
            projected = (
                projector.transcript_final(text, correlation_id=correlation_id, language=language_value)
                if bool(getattr(event, "is_final", False))
                else projector.transcript_partial(text, correlation_id=correlation_id, language=language_value)
            )
            emit_projected(projected)

        def on_conversation_item_added(event: Any) -> None:
            projected = project_conversation_item(
                projector,
                getattr(event, "item", None),
                correlation_id=turn_correlation_id,
            )
            if projected is not None:
                emit_projected(projected)

        def on_error(event: Any) -> None:
            source = type(event.source).__name__
            provider_error = getattr(event.error, "error", event.error)
            error = type(provider_error).__name__
            retryable = bool(getattr(provider_error, "retryable", False))
            recoverable = bool(getattr(event.error, "recoverable", False)) or retryable
            emit_projected(
                projector.error(
                    source=source,
                    error=error,
                    recoverable=recoverable,
                )
            )
            telemetry.record(
                session_id=projector.session_id,
                stage=source.lower(),
                outcome="failed",
                correlation_id=turn_correlation_id,
                error_code=error.lower(),
            )
            emit_projected(
                projector.stage_failed(
                    stage=source.lower(),
                    error_code=error.lower(),
                    retryable=retryable,
                    correlation_id=turn_correlation_id,
                    message=str(provider_error)[:240],
                )
            )

        def on_close(event: Any) -> None:
            wake_gate.sleep()
            outcome = classify_job_outcome(
                event.reason, event.error, participant_disconnect_reason
            )
            emit_projected(
                projector.closed(
                    reason=str(event.reason),
                    error=type(event.error).__name__ if event.error is not None else None,
                    outcome=outcome,
                )
            )
            telemetry.record(
                session_id=projector.session_id, stage="job", outcome=outcome
            )

        def on_metrics_collected(event: Any) -> None:
            nonlocal asr_first_response_ms
            metrics = event.metrics
            log_fields(
                logger,
                logging.INFO,
                "agent pipeline metrics",
                metric_type=type(metrics).__name__,
                component=getattr(metrics, "label", "unknown"),
                duration=getattr(metrics, "duration", None),
                ttfb=getattr(metrics, "ttfb", None),
            )
            projected = project_pipeline_metric(
                projector,
                metrics,
                correlation_id=turn_correlation_id,
                asr_first_response_ms=asr_first_response_ms,
            )
            if projected is not None:
                emit_projected(projected)
                telemetry.record(
                    session_id=projector.session_id,
                    stage=str(projected.payload.get("component", "pipeline")),
                    outcome="cancelled" if projected.payload.get("cancelled") else "completed",
                    duration_ms=projected.payload.get("duration_ms"),
                    correlation_id=projected.payload.get("correlation_id"),
                    cancelled=projected.payload.get("cancelled"),
                )
                if projected.payload.get("component") == "asr":
                    asr_first_response_ms = None

        session.on("user_state_changed", on_user_state_changed)
        session.on("agent_state_changed", on_agent_state_changed)
        session.on("speech_created", on_speech_created)
        session.on("user_input_transcribed", on_user_input_transcribed)
        session.on("conversation_item_added", on_conversation_item_added)
        session.on("error", on_error)
        session.on("close", on_close)
        session.on("metrics_collected", on_metrics_collected)
        await session.start(
            agent,
            room=ctx.room,
            room_options=RoomOptions(
                participant_identity=participant.identity,
                audio_input=AudioInputOptions(
                    sample_rate=16000,
                    num_channels=1,
                    frame_size_ms=80,
                    noise_cancellation=wake_gate if client_kind == "browser" else None,
                    auto_gain_control=False,
                ),
            ),
        )

    try:
        cli.run_app(
            WorkerOptions(
                entrypoint_fnc=entrypoint,
                ws_url=config.livekit_url,
                api_key=config.livekit_api_key,
                api_secret=config.livekit_api_secret,
            )
        )
    finally:
        heartbeat_stop.set()
        heartbeat_thread.join(timeout=2.5)
        telemetry.close()


if __name__ == "__main__":
    run_agent()
