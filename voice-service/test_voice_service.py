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
    register_health_route,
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


if __name__ == "__main__":
    unittest.main()
