#
# Copyright (c) 2024–2025, Daily
#
# SPDX-License-Identifier: BSD 2-Clause License
#

"""CareerGuard AI — Pipecat Gemini Live Voice Agent."""

import asyncio
import os
from pathlib import Path
import sys
import time

from dotenv import load_dotenv
from loguru import logger
from PIL import Image
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    ErrorFrame,
    Frame,
    InputAudioRawFrame,
    InterruptionFrame,
    LLMContextFrame,
    LLMRunFrame,
    OutputAudioRawFrame,
    OutputImageRawFrame,
    SpriteFrame,
    TTSAudioRawFrame,
    TTSStartedFrame,
    TTSStoppedFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.runner.types import RunnerArguments
from pipecat.runner.utils import create_transport
from pipecat.services.google.gemini_live.llm import (
    EndSensitivity,
    GeminiLiveLLMService,
    GeminiVADParams,
    StartSensitivity,
)
from pipecat.transports.base_transport import BaseTransport, TransportParams
from pipecat.transports.daily.transport import DailyParams
from pipecat.turns.user_turn_strategies import ExternalUserTurnStrategies
from pipecat.workers.runner import WorkerRunner

from auth import configure_runner_security, resolve_voice_ice_servers, validate_voice_startup_env

LOCAL_ENV_PATH = Path(__file__).resolve().with_name(".env")
load_dotenv(dotenv_path=LOCAL_ENV_PATH, override=False)

def _is_webrtc_video_out_enabled() -> bool:
    """Keep CPU-heavy 1024x576 WebRTC video disabled unless explicitly enabled."""
    return os.getenv("VOICE_VIDEO_OUT_ENABLED", "false").strip().lower() == "true"


# We use lambdas to defer transport parameter creation until the transport
# type is selected at runtime.
transport_params = {
    "daily": lambda: DailyParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
        video_out_enabled=True,
        video_out_width=1024,
        video_out_height=576,
    ),
    "webrtc": lambda: TransportParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
        audio_out_10ms_chunks=4,
        video_out_enabled=_is_webrtc_video_out_enabled(),
        video_out_width=1024,
        video_out_height=576,
    ),
}

sprites = []
script_dir = os.path.dirname(__file__)

# Load sequential animation frames
for i in range(1, 26):
    full_path = os.path.join(script_dir, f"assets/robot0{i}.png")
    with Image.open(full_path) as img:
        sprites.append(OutputImageRawFrame(image=img.tobytes(), size=img.size, format=img.format))

# Create a smooth animation by adding reversed frames
flipped = sprites[::-1]
sprites.extend(flipped)

# Define static and animated states
quiet_frame = sprites[0]
talking_frame = SpriteFrame(images=sprites)


class TalkingAnimation(FrameProcessor):
    """Manages the bot's visual animation states."""

    def __init__(self, enabled: bool = True):
        super().__init__()
        self._enabled = enabled
        self._is_talking = False

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if self._enabled:
            if isinstance(frame, BotStartedSpeakingFrame):
                if not self._is_talking:
                    await self.push_frame(talking_frame)
                    self._is_talking = True
            elif isinstance(frame, BotStoppedSpeakingFrame):
                await self.push_frame(quiet_frame)
                self._is_talking = False

        await self.push_frame(frame, direction)


class AudioPipelineDiagnostics(FrameProcessor):
    """Logs non-sensitive frame counts, turn timing, and jitter diagnostics."""

    def __init__(self, stage: str):
        super().__init__()
        self._stage = stage
        self.audio_frames = 0
        self.audio_bytes = 0
        self.interruptions = 0
        self._turn_chunks = 0
        self._turn_bytes = 0
        self._turn_started_at: float | None = None
        self._last_chunk_at: float | None = None
        self._max_chunk_gap_ms = 0.0

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if self._stage == "inbound" and isinstance(frame, InputAudioRawFrame):
            self.audio_frames += 1
            self.audio_bytes += len(frame.audio)
            if self.audio_frames == 1 or self.audio_frames % 150 == 0:
                logger.info(
                    "[VoiceDiag:inbound] mic frames={} total_bytes={} rate={}Hz ch={}",
                    self.audio_frames,
                    self.audio_bytes,
                    frame.sample_rate,
                    frame.num_channels,
                )
        elif self._stage == "outbound" and isinstance(frame, (TTSAudioRawFrame, OutputAudioRawFrame)):
            now = time.monotonic()
            if self._last_chunk_at is not None and self._turn_chunks > 0:
                gap_ms = (now - self._last_chunk_at) * 1000.0
                if gap_ms > self._max_chunk_gap_ms:
                    self._max_chunk_gap_ms = gap_ms
            self._last_chunk_at = now
            self.audio_frames += 1
            self.audio_bytes += len(frame.audio)
            self._turn_chunks += 1
            self._turn_bytes += len(frame.audio)
            if self._turn_chunks == 1:
                ttfa_ms = (
                    (now - self._turn_started_at) * 1000.0
                    if self._turn_started_at is not None
                    else 0.0
                )
                logger.info(
                    "[VoiceDiag:outbound] first assistant audio chunk (ttfa_ms={:.0f} bytes={} rate={}Hz)",
                    ttfa_ms,
                    len(frame.audio),
                    frame.sample_rate,
                )
        elif self._stage == "outbound" and isinstance(frame, TTSStartedFrame):
            self._turn_chunks = 0
            self._turn_bytes = 0
            self._turn_started_at = time.monotonic()
            self._last_chunk_at = None
            self._max_chunk_gap_ms = 0.0
            logger.info("[VoiceDiag:outbound] Gemini started emitting TTS audio")
        elif self._stage == "outbound" and isinstance(frame, TTSStoppedFrame):
            logger.info(
                "[VoiceDiag:outbound] Gemini finished TTS audio (turn_chunks={} turn_bytes={} max_gap_ms={:.1f})",
                self._turn_chunks,
                self._turn_bytes,
                self._max_chunk_gap_ms,
            )
            self._turn_started_at = None
            self._last_chunk_at = None
        elif isinstance(frame, InterruptionFrame):
            self.interruptions += 1
            if self._stage == "outbound":
                logger.info("[VoiceDiag:outbound] interruption #{}", self.interruptions)
        elif isinstance(frame, (BotStartedSpeakingFrame, BotStoppedSpeakingFrame)):
            logger.info("[VoiceDiag:{}] {}", self._stage, type(frame).__name__)
        elif self._stage == "inbound" and isinstance(frame, LLMContextFrame):
            logger.info("[VoiceDiag:inbound] LLMContextFrame forwarded to Gemini")
        elif isinstance(frame, ErrorFrame):
            logger.error("[VoiceDiag:{}] pipeline ErrorFrame: {}", self._stage, frame.error)

        await self.push_frame(frame, direction)


async def run_bot(transport: BaseTransport, runner_args: RunnerArguments):
    """Set up and run the CareerGuard Gemini Live pipeline."""
    api_key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GOOGLE_API_KEY is missing for GeminiLiveLLMService.")

    llm = GeminiLiveLLMService(
        api_key=api_key,
        settings=GeminiLiveLLMService.Settings(
            system_instruction=(
                "You are the CareerGuard AI Voice Assistant helping students and graduates spot fake job "
                "and internship postings. Give concise, practical guidance about common red flags like "
                "upfront registration fees, requests for Aadhaar, PAN, OTPs, or bank details, instant offers "
                "without interviews, and unofficial messaging-only recruiters. Your output is spoken audio, "
                "so speak naturally without markdown or special characters and keep answers brief."
            ),
            voice="Charon",
            vad=GeminiVADParams(
                start_sensitivity=StartSensitivity.START_SENSITIVITY_HIGH,
                end_sensitivity=EndSensitivity.END_SENSITIVITY_HIGH,
                prefix_padding_ms=120,
                silence_duration_ms=550,
            ),
        ),
    )

    context = LLMContext()
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        realtime_service_mode=True,
        user_params=LLMUserAggregatorParams(
            user_turn_strategies=ExternalUserTurnStrategies(enable_interruptions=False),
        ),
    )

    video_out_enabled = bool(getattr(getattr(transport, "_params", None), "video_out_enabled", False))
    ta = TalkingAnimation(enabled=video_out_enabled)
    inbound_diag = AudioPipelineDiagnostics("inbound")
    outbound_diag = AudioPipelineDiagnostics("outbound")

    pipeline = Pipeline(
        [
            transport.input(),
            inbound_diag,
            user_aggregator,
            llm,
            outbound_diag,
            ta,
            transport.output(),
            assistant_aggregator,
        ]
    )

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(
            enable_metrics=True,
            enable_usage_metrics=True,
        ),
        idle_timeout_secs=runner_args.pipeline_idle_timeout_secs,
    )

    if video_out_enabled:
        await worker.queue_frame(quiet_frame)

    runner = WorkerRunner(handle_sigint=runner_args.handle_sigint)
    await runner.add_workers(worker)

    greeting_triggered = False
    watchdog_task: asyncio.Task[None] | None = None

    @worker.rtvi.event_handler("on_client_ready")
    async def on_client_ready(rtvi):
        nonlocal greeting_triggered
        if greeting_triggered:
            return
        greeting_triggered = True
        logger.info("[VoiceDiag:greeting] RTVI on_client_ready received; queuing initial greeting LLMRunFrame")
        context.add_message(
            {
                "role": "developer",
                "content": (
                    "Briefly introduce yourself as the CareerGuard AI Voice Assistant and offer help "
                    "checking job or internship postings."
                ),
            },
        )
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        nonlocal watchdog_task
        logger.info(
            "Voice client connected (video_out_enabled={}, audio_in_enabled=True, audio_out_enabled=True)",
            video_out_enabled,
        )

        async def _check_inbound_audio():
            await asyncio.sleep(5.0)
            if inbound_diag.audio_frames == 0:
                logger.warning(
                    "[VoiceDiag:inbound] No incoming microphone audio frames received within 5s of connection."
                )
            if outbound_diag.audio_frames == 0:
                logger.warning(
                    "[VoiceDiag:outbound] No outgoing Gemini audio chunks generated within 5s of connection (greeting_triggered={}).",
                    greeting_triggered,
                )

        watchdog_task = asyncio.create_task(_check_inbound_audio())

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        if watchdog_task and not watchdog_task.done():
            watchdog_task.cancel()
        logger.info(
            "Voice client disconnected (inbound_frames={}, outbound_chunks={})",
            inbound_diag.audio_frames,
            outbound_diag.audio_frames,
        )
        await runner.cancel()

    try:
        await runner.run()
    except Exception as exc:
        logger.error("Gemini Live voice pipeline error: {}", type(exc).__name__)
        raise


async def bot(runner_args: RunnerArguments):
    """Main bot entry point for Pipecat runner."""
    transport = await create_transport(runner_args, transport_params)
    await run_bot(transport, runner_args)


if __name__ == "__main__":
    import json as _json

    try:
        auth_token = validate_voice_startup_env()
    except RuntimeError as exc:
        logger.error("Voice service startup configuration error: {}", exc)
        sys.exit(1)

    normalized_ice = resolve_voice_ice_servers()
    if normalized_ice:
        os.environ["PIPECAT_ICE_SERVERS"] = _json.dumps(normalized_ice, separators=(",", ":"))
    elif os.environ.get("PIPECAT_ICE_SERVERS", "").strip():
        logger.warning(
            "PIPECAT_ICE_SERVERS contained no valid STUN/TURN entries; falling back to runner defaults."
        )
        os.environ.pop("PIPECAT_ICE_SERVERS", None)

    import pipecat.runner.run as runner_module

    configure_runner_security(runner_module, auth_token)
    runner_module.main()
