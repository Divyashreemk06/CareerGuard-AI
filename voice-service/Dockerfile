FROM dailyco/pipecat-base:latest

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    ENVIRONMENT=production \
    PORT=7860

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

COPY ./LICENSE ./LICENSE
COPY ./assets ./assets
COPY ./auth.py ./auth.py
COPY ./bot-gemini.py ./bot-gemini.py

EXPOSE 7860

CMD ["sh", "-c", "uv run --no-sync python bot-gemini.py --host 0.0.0.0 --port ${PORT:-7860} -t webrtc"]
