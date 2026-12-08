# CareerGuard AI — Pipecat Gemini Live Voice Service

Dedicated deployment directory for the CareerGuard AI real-time voice assistant (`bot-gemini.py`).

## Security & Authentication
- Every operational endpoint (`/status`, `/start`, `/api/offer`, `/sessions/{id}/api/offer`, `/client`, `/files/...`, `/ws`, `/ws-client`) requires the `X-Voice-Service-Token` header matching `VOICE_SERVICE_AUTH_TOKEN` (sent exclusively by the FastAPI backend via `PIPECAT_AUTH_TOKEN`).
- Startup is **fail-closed**: both `GOOGLE_API_KEY` and `VOICE_SERVICE_AUTH_TOKEN` must be set unless `ENVIRONMENT=development` and `VOICE_ALLOW_UNAUTHENTICATED=true`.
- Only `GET /health` is unauthenticated for Render health checks.

## Request & WebRTC Signaling Flow
1. Browser (`VoiceAssistant.jsx`) sends `POST ${API_BASE_URL}/voice/start` with Supabase user JWT.
2. FastAPI (`voice.py`) validates the Supabase JWT and forwards `POST /start` + `X-Voice-Service-Token` to this service (never forwarding the user's `Authorization` header).
3. Browser (`SmallWebRTCTransport`) sends SDP offer (`POST`) and ICE candidates (`PATCH`) to FastAPI `/api/v1/voice/sessions/{session_id}/api/offer`, which verifies session ownership and proxies upstream with `X-Voice-Service-Token`.
4. WebRTC media (`RTCPeerConnection` audio/data) flows directly between the browser and the Pipecat `aiortc` peer (or through configured TURN servers).

## TURN & Render Networking Limitations
- **Render Private Networking alone does NOT solve browser WebRTC media connectivity**: Private networking only carries HTTP signaling between FastAPI (`careerguard-api`) and this service (`careerguard-voice`).
- **Why TURN is required**: Render Web Services expose HTTP/HTTPS/WebSockets on a single TCP `$PORT` and do **not** expose arbitrary inbound UDP media ports for direct P2P `SmallWebRTC` (`aiortc`). STUN-only works on permissive local/home NATs, not behind cloud reverse proxies or symmetric corporate/campus firewalls.
- **Required Production Configuration**: Provision a TURN relay supporting TCP/TLS (e.g., port `443` / `5349` `turns:...`) and configure `PIPECAT_ICE_SERVERS` on this service as a JSON array of STUN + TURN server entries so both the bot and browser receive relay ICE candidates via `/start`.

## Attribution
Derived from Pipecat's `simple-chatbot` example (`BSD 2-Clause License`, see `LICENSE`).
