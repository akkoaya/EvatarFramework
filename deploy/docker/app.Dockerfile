FROM node:22.17.0-bookworm-slim AS web-build
WORKDIR /build/examples/browser-voice-client
COPY examples/browser-voice-client/package.json examples/browser-voice-client/package-lock.json ./
RUN npm ci
COPY examples/browser-voice-client/ ./
RUN npm run build

FROM python:3.11.13-slim-bookworm AS model-check
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml ./
COPY src/ ./src/
COPY models/manifest.json ./models/manifest.json
RUN python -m pip install --no-cache-dir .

FROM model-check AS runtime
RUN python -m pip install --no-cache-dir ".[runtime]"
COPY --from=web-build /build/examples/browser-voice-client/dist ./examples/browser-voice-client/dist
