import os
import subprocess
import sys
import unittest

from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import pipecat.runner.run as runner_module
from auth import (
    VoiceServiceAuthMiddleware,
    configure_runner_security,
    normalize_ice_url,
    parse_and_normalize_ice_servers,
    register_health_route,
    resolve_voice_ice_servers,
    validate_voice_startup_env,
)


class VoiceServiceSecurityTests(unittest.TestCase):
    def test_validate_voice_startup_env_fails_closed(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "GOOGLE_API_KEY"):
            validate_voice_startup_env({})

        with self.assertRaisesRegex(RuntimeError, "VOICE_SERVICE_AUTH_TOKEN"):
            validate_voice_startup_env({"GOOGLE_API_KEY": "test-key", "ENVIRONMENT": "production"})

        with self.assertRaisesRegex(RuntimeError, "VOICE_SERVICE_AUTH_TOKEN"):
            validate_voice_startup_env(
                {
                    "GOOGLE_API_KEY": "test-key",
                    "ENVIRONMENT": "production",
                    "VOICE_ALLOW_UNAUTHENTICATED": "true",
                }
            )

        self.assertIsNone(
            validate_voice_startup_env(
                {
                    "GOOGLE_API_KEY": "test-key",
                    "ENVIRONMENT": "development",
                    "VOICE_ALLOW_UNAUTHENTICATED": "true",
                }
            )
        )

        self.assertEqual(
            validate_voice_startup_env(
                {
                    "GOOGLE_API_KEY": "test-key",
                    "VOICE_SERVICE_AUTH_TOKEN": "shared-secret-token",
                }
            ),
            "shared-secret-token",
        )

    def test_voice_auth_middleware_protects_http_and_websocket_except_health(self) -> None:
        test_app = FastAPI()
        register_health_route(test_app)

        @test_app.post("/start")
        async def start() -> dict[str, str]:
            return {"sessionId": "s-1"}

        @test_app.websocket("/ws-client")
        async def ws_client(websocket: WebSocket) -> None:
            await websocket.accept()
            await websocket.send_text("ok")
            await websocket.close()

        test_app.add_middleware(VoiceServiceAuthMiddleware, auth_token="secret-xyz")

        with TestClient(test_app) as client:
            health_res = client.get("/health")
            self.assertEqual(health_res.status_code, 200)
            self.assertEqual(health_res.json()["status"], "ok")

            self.assertEqual(client.post("/start", json={}).status_code, 401)
            self.assertEqual(
                client.post(
                    "/start",
                    json={},
                    headers={"X-Voice-Service-Token": "wrong"},
                ).status_code,
                401,
            )

            ok_res = client.post(
                "/start",
                json={},
                headers={"X-Voice-Service-Token": "secret-xyz"},
            )
            self.assertEqual(ok_res.status_code, 200)
            self.assertEqual(ok_res.json()["sessionId"], "s-1")

            with self.assertRaises(WebSocketDisconnect) as exc_ctx:
                with client.websocket_connect("/ws-client"):
                    pass
            self.assertEqual(exc_ctx.exception.code, 4003)

            with client.websocket_connect(
                "/ws-client", headers={"X-Voice-Service-Token": "secret-xyz"}
            ) as ws:
                self.assertEqual(ws.receive_text(), "ok")

    def test_configure_runner_security_registers_health_and_middleware(self) -> None:
        configure_runner_security(runner_module, "runner-secret")
        paths = {getattr(route, "path", None) for route in runner_module.app.routes}
        self.assertIn("/health", paths)

    def test_secured_runner_routes_start_offer_and_patch_on_same_session(self) -> None:
        import argparse
        from unittest.mock import AsyncMock, patch
        from fastapi import FastAPI
        import pipecat.runner.run as fresh_runner

        original_app = fresh_runner.app
        original_configure = fresh_runner._configure_server_app
        try:
            fresh_runner.app = FastAPI()
            configure_runner_security(fresh_runner, "runner-secret")
            args = argparse.Namespace(
                allowed_origins=["*"],
                transport="webrtc",
                ice_servers=[],
                esp32=False,
                host="0.0.0.0",
                port=7860,
                downloads_folder=None,
                uploads_folder=None,
                whatsapp=False,
                dialin=False,
                ws_auth="none",
            )
            fresh_runner._configure_server_app(args)

            with (
                patch(
                    "pipecat.transports.smallwebrtc.request_handler.SmallWebRTCRequestHandler.handle_web_request",
                    new=AsyncMock(return_value={"sdp": "ans", "type": "answer", "pc_id": "pc-1"}),
                ),
                patch(
                    "pipecat.transports.smallwebrtc.request_handler.SmallWebRTCRequestHandler.handle_patch_request",
                    new=AsyncMock(return_value=None),
                ),
            ):
                with TestClient(fresh_runner.app) as client:
                    start_res = client.post(
                        "/start",
                        json={"transport": "webrtc", "enableDefaultIceServers": True},
                        headers={"X-Voice-Service-Token": "runner-secret"},
                    )
                    self.assertEqual(start_res.status_code, 200)
                    sid = start_res.json()["sessionId"]

                    offer_res = client.post(
                        f"/sessions/{sid}/api/offer",
                        json={"sdp": "v=0", "type": "offer"},
                        headers={"X-Voice-Service-Token": "runner-secret"},
                    )
                    self.assertEqual(offer_res.status_code, 200)
                    self.assertEqual(offer_res.json()["pc_id"], "pc-1")

                    patch_res = client.patch(
                        f"/sessions/{sid}/api/offer",
                        json={"pc_id": "pc-1", "candidates": []},
                        headers={"X-Voice-Service-Token": "runner-secret"},
                    )
                    self.assertEqual(patch_res.status_code, 200)
        finally:
            fresh_runner.app = original_app
            fresh_runner._configure_server_app = original_configure

    def test_bot_gemini_cli_exits_nonzero_without_required_env(self) -> None:
        env = dict(os.environ)
        env["ENVIRONMENT"] = "production"
        env["GOOGLE_API_KEY"] = ""
        env["VOICE_SERVICE_AUTH_TOKEN"] = ""
        env["VOICE_ALLOW_UNAUTHENTICATED"] = "false"
        proc = subprocess.run(
            [sys.executable, "bot-gemini.py"],
            cwd=os.path.dirname(__file__),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("GOOGLE_API_KEY", proc.stdout + proc.stderr)

    def test_bot_gemini_resolves_local_dotenv_next_to_script(self) -> None:
        from pathlib import Path
        import importlib.util

        bot_path = Path(__file__).resolve().with_name("bot-gemini.py")
        spec = importlib.util.spec_from_file_location("bot_gemini_env_check", bot_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.LOCAL_ENV_PATH, bot_path.with_name(".env"))
        self.assertTrue(callable(module.bot))
        self.assertFalse(module.transport_params["webrtc"]().video_out_enabled)

    def test_audio_pipeline_diagnostics_counts_inbound_and_outbound_audio(self) -> None:
        import asyncio
        import importlib.util
        from pathlib import Path
        from pipecat.clocks.system_clock import SystemClock
        from pipecat.frames.frames import (
            InputAudioRawFrame,
            InterruptionFrame,
            TTSAudioRawFrame,
            TTSStartedFrame,
            TTSStoppedFrame,
        )
        from pipecat.processors.frame_processor import FrameDirection, FrameProcessorSetup
        from pipecat.transports.smallwebrtc.transport import RawAudioTrack
        from pipecat.utils.asyncio.task_manager import TaskManager

        bot_path = Path(__file__).resolve().with_name("bot-gemini.py")
        spec = importlib.util.spec_from_file_location("bot_gemini_diag_check", bot_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        inbound = module.AudioPipelineDiagnostics("inbound")
        outbound = module.AudioPipelineDiagnostics("outbound")

        async def _noop_push(frame, direction=FrameDirection.DOWNSTREAM):
            return None

        inbound.push_frame = _noop_push
        outbound.push_frame = _noop_push

        async def _run():
            tm = TaskManager(loop=asyncio.get_running_loop())
            setup = FrameProcessorSetup(clock=SystemClock(), task_manager=tm, pipeline_worker=None)
            await inbound.setup(setup)
            await outbound.setup(setup)

            sample_in = InputAudioRawFrame(audio=b"\x01\x00" * 160, sample_rate=16000, num_channels=1)
            await inbound.process_frame(sample_in, FrameDirection.DOWNSTREAM)
            await outbound.process_frame(sample_in, FrameDirection.DOWNSTREAM)
            await outbound.process_frame(TTSStartedFrame(), FrameDirection.DOWNSTREAM)
            await outbound.process_frame(
                TTSAudioRawFrame(audio=b"\x02\x00" * 240, sample_rate=24000, num_channels=1),
                FrameDirection.DOWNSTREAM,
            )
            await outbound.process_frame(TTSStoppedFrame(), FrameDirection.DOWNSTREAM)
            await outbound.process_frame(InterruptionFrame(), FrameDirection.DOWNSTREAM)

            track = RawAudioTrack(sample_rate=24000, auto_silence=True)
            fut = track.add_audio_bytes(b"\x05\x00" * 480)
            frame1 = await track.recv()
            frame2 = await track.recv()
            self.assertTrue(fut.done())
            self.assertGreater(int(frame1.to_ndarray().sum()), 0)
            self.assertGreater(int(frame2.to_ndarray().sum()), 0)

            await inbound.cleanup()
            await outbound.cleanup()

        asyncio.run(_run())
        self.assertEqual(inbound.audio_frames, 1)
        self.assertEqual(inbound.audio_bytes, 320)
        self.assertEqual(outbound.audio_frames, 1)
        self.assertEqual(outbound.audio_bytes, 480)
        self.assertEqual(outbound.interruptions, 1)

    def test_ice_server_url_normalization_and_quoted_json_recovery(self) -> None:
        self.assertEqual(
            normalize_ice_url("turns://global.relay.metered.ca:443/?transport=tcp"),
            "turns:global.relay.metered.ca:443?transport=tcp",
        )
        self.assertEqual(
            normalize_ice_url("turn:global.relay.metered.ca:80&transport=TCP"),
            "turn:global.relay.metered.ca:80?transport=tcp",
        )
        self.assertEqual(
            normalize_ice_url("stun:stun.relay.metered.ca:80/?transport=udp"),
            "stun:stun.relay.metered.ca:80",
        )
        self.assertIsNone(normalize_ice_url("turn:global.relay.metered.ca:port"))
        self.assertIsNone(normalize_ice_url("turn:global.relay.metered.ca:70000"))

        quoted_json = (
            '\'[{"urls":"stun:stun.relay.metered.ca:80"},'
            '{"urls":"turns://global.relay.metered.ca:443/?transport=tcp","username":"u1","credential":"c1"},'
            '{"urls":"turn:bad.example.com:invalid_port","username":"u1","credential":"c1"},]\''
        )
        normalized = parse_and_normalize_ice_servers(quoted_json)
        self.assertEqual(
            normalized,
            [
                {"urls": "stun:stun.relay.metered.ca:80"},
                {
                    "urls": "turns:global.relay.metered.ca:443?transport=tcp",
                    "username": "u1",
                    "credential": "c1",
                },
            ],
        )
        # Verify Pipecat runner's own parser accepts the normalized JSON cleanly
        runner_parsed = runner_module._parse_ice_servers(
            __import__("json").dumps(normalized, separators=(",", ":"))
        )
        self.assertEqual(runner_parsed, normalized)

    def test_resolve_voice_ice_servers_from_metered_env_vars(self) -> None:
        resolved = resolve_voice_ice_servers(
            {
                "METERED_TURN_URLS": "stun:stun.relay.metered.ca:80,turns://global.relay.metered.ca:443/?transport=tcp",
                "METERED_TURN_USERNAME": "metered-user",
                "METERED_TURN_CREDENTIAL": "metered-cred",
            }
        )
        self.assertEqual(
            resolved,
            [
                {"urls": "stun:stun.relay.metered.ca:80"},
                {
                    "urls": "turns:global.relay.metered.ca:443?transport=tcp",
                    "username": "metered-user",
                    "credential": "metered-cred",
                },
            ],
        )


if __name__ == "__main__":
    unittest.main()
