"""LiveKit AgentSession entrypoint and event projection boundary."""
import asyncio
import logging
from typing import Any

from ..core.config import WAKE_MODES, Settings, get_settings
from ..core.errors import AudioContractError
from ..core.events import (
    AgentSessionEventProjector,
    SessionEvent,
    encode_session_event,
)
from ..core.logging import configure_logging, log_fields
from ..integrations.livekit.wake import WakeGateProcessor
from ..integrations.native_audio.signals import (
    NativeSignal,
    NativeSignalKind,
    decode_native_signal,
    encode_native_signal,
)
from ..providers.wakeword.openwakeword import OpenWakeWordDetector

logger = logging.getLogger(__name__)


def _milliseconds(value: object) -> float | None:
    if not isinstance(value, int | float) or value < 0:
        return None
    return round(float(value) * 1000, 2)


def project_pipeline_metric(
    projector: AgentSessionEventProjector, metrics: Any
) -> SessionEvent | None:
    metric_type = getattr(metrics, "type", "")
    correlation_id = getattr(metrics, "speech_id", None) or getattr(
        metrics, "request_id", None
    )
    if metric_type == "stt_metrics":
        return projector.pipeline_metric(
            component="asr",
            duration_ms=_milliseconds(getattr(metrics, "duration", None)),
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


def run_agent(settings: Settings | None = None) -> None:
    config = settings or get_settings()
    configure_logging(config.log_level, json_output=config.log_json)
    try:
        from livekit.agents import (
            Agent,
            AgentSession,
            JobContext,
            TurnHandlingOptions,
            WorkerOptions,
            cli,
        )
        from livekit.agents.voice.room_io import AudioInputOptions, RoomOptions
        from livekit.plugins import silero

        from ..integrations.livekit.providers import (
            preload_livekit_plugins,
            resolve_livekit_providers,
        )
        from .provider_api import create_provider_service
    except ImportError as exc:
        raise RuntimeError("livekit-agents runtime extra is required") from exc

    # LiveKit plugins register themselves during import and require the worker's
    # main thread. Provider instances are still created inside each job.
    preload_livekit_plugins()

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

        async def publish_projected(event: SessionEvent) -> None:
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
        selected = resolve_livekit_providers(create_provider_service(config))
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
            turn_handling=TurnHandlingOptions(interruption={"enabled": True}),
            user_away_timeout=config.continuous_idle_timeout_seconds,
        )
        agent = Agent(
            instructions=(
                "You are a concise local voice assistant. Respond primarily in Mandarin and "
                "handle English terms naturally. Never claim a user identity unless speaker "
                "identification supplied one."
            )
        )
        native_epoch = 0
        agent_speaking = False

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
            nonlocal native_epoch
            if client_kind != "native" or packet.topic != config.native_control_topic:
                return
            source_participant = getattr(packet, "participant", None)
            if source_participant is not None and source_participant.identity != participant.identity:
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
            nonlocal agent_speaking
            emit_projected(
                *projector.user_state_changed(
                    event.old_state, event.new_state, agent_speaking=agent_speaking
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
            emit_projected(*projector.agent_state_changed(event.old_state, event.new_state))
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
                    source=event.source, user_initiated=event.user_initiated
                )
            )

        def on_error(event: Any) -> None:
            emit_projected(
                projector.error(
                    source=type(event.source).__name__,
                    error=type(event.error).__name__,
                    recoverable=bool(getattr(event.error, "recoverable", False)),
                )
            )

        def on_close(event: Any) -> None:
            wake_gate.sleep()
            emit_projected(
                projector.closed(
                    reason=str(event.reason),
                    error=type(event.error).__name__ if event.error is not None else None,
                )
            )

        def on_metrics_collected(event: Any) -> None:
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
            projected = project_pipeline_metric(projector, metrics)
            if projected is not None:
                emit_projected(projected)

        session.on("user_state_changed", on_user_state_changed)
        session.on("agent_state_changed", on_agent_state_changed)
        session.on("speech_created", on_speech_created)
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

    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            ws_url=config.livekit_url,
            api_key=config.livekit_api_key,
            api_secret=config.livekit_api_secret,
        )
    )


if __name__ == "__main__":
    run_agent()
