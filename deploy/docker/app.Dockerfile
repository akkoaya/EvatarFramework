FROM node:22.17.0-bookworm-slim AS web-build
WORKDIR /build/examples/browser-voice-client
COPY examples/browser-voice-client/package.json examples/browser-voice-client/package-lock.json ./
RUN npm ci
COPY examples/browser-voice-client/ ./
RUN npm run build

FROM python:3.11.13-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml ./
COPY src/ ./src/
COPY --from=plugins . /tmp/evatar-framework-plugins/
RUN python -m pip install --no-cache-dir ".[runtime]" /tmp/evatar-framework-plugins
COPY --from=web-build /build/examples/browser-voice-client/dist ./examples/browser-voice-client/dist
