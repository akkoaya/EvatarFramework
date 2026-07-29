param(
  [string]$DataDir = "data",
  [string]$GatewayExe = "native/audio_gateway/build-msvc/evatar_framework_audio_gateway.exe"
)
$ErrorActionPreference = "Stop"
docker compose -f (Join-Path $PSScriptRoot "..\livekit\docker-compose.yml") up -d
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
$env:EVATAR_FRAMEWORK_DATA_DIR = (Resolve-Path $DataDir).Path
$web = Start-Process python -ArgumentList '-m uvicorn evatar_framework.runtime.web_app:app --host 127.0.0.1 --port 8000' -WorkingDirectory (Resolve-Path (Join-Path $PSScriptRoot '..\..')) -WindowStyle Hidden -PassThru
$gateway = $null
$nativeClient = $null
if ($env:EVATAR_FRAMEWORK_NATIVE_AUDIO_ENABLED -eq "true") {
  if (-not $env:EVATAR_FRAMEWORK_NATIVE_CAPTURE_ENDPOINT_ID -or -not $env:EVATAR_FRAMEWORK_NATIVE_RENDER_ENDPOINT_ID) {
    throw "Native audio requires EVATAR_FRAMEWORK_NATIVE_CAPTURE_ENDPOINT_ID and EVATAR_FRAMEWORK_NATIVE_RENDER_ENDPOINT_ID"
  }
  $gatewayPath = (Resolve-Path -LiteralPath $GatewayExe).Path
  $pipePrefix = if ($env:EVATAR_FRAMEWORK_NATIVE_PIPE_PREFIX) { $env:EVATAR_FRAMEWORK_NATIVE_PIPE_PREFIX } else { "evatar.framework.audio" }
  $queueFrames = if ($env:EVATAR_FRAMEWORK_NATIVE_QUEUE_FRAMES) { $env:EVATAR_FRAMEWORK_NATIVE_QUEUE_FRAMES } else { "20" }
  $prebufferFrames = if ($env:EVATAR_FRAMEWORK_NATIVE_RENDER_PREBUFFER_FRAMES) { $env:EVATAR_FRAMEWORK_NATIVE_RENDER_PREBUFFER_FRAMES } else { "3" }
  $retryInitialMs = if ($env:EVATAR_FRAMEWORK_NATIVE_RECONNECT_INITIAL_SECONDS) { [int](1000 * [double]$env:EVATAR_FRAMEWORK_NATIVE_RECONNECT_INITIAL_SECONDS) } else { 250 }
  $retryMaximumMs = if ($env:EVATAR_FRAMEWORK_NATIVE_RECONNECT_MAX_SECONDS) { [int](1000 * [double]$env:EVATAR_FRAMEWORK_NATIVE_RECONNECT_MAX_SECONDS) } else { 5000 }
  $gateway = Start-Process $gatewayPath -ArgumentList @(
    $env:EVATAR_FRAMEWORK_NATIVE_CAPTURE_ENDPOINT_ID,
    $env:EVATAR_FRAMEWORK_NATIVE_RENDER_ENDPOINT_ID,
    $pipePrefix,
    $queueFrames,
    $prebufferFrames,
    $retryInitialMs,
    $retryMaximumMs
  ) -WindowStyle Hidden -PassThru
  Start-Sleep -Milliseconds 500
  if ($gateway.HasExited) {
    throw "audio_gateway.exe exited during startup; verify the pinned APM build and endpoint IDs"
  }
  $nativeClient = Start-Process python -ArgumentList '-m evatar_framework.integrations.native_audio.client' -WorkingDirectory (Resolve-Path (Join-Path $PSScriptRoot '..\..')) -WindowStyle Hidden -PassThru
}
try {
  python -m evatar_framework.runtime.agent dev
} finally {
  if ($nativeClient) { Stop-Process -Id $nativeClient.Id -ErrorAction SilentlyContinue }
  if ($gateway) { Stop-Process -Id $gateway.Id -ErrorAction SilentlyContinue }
  Stop-Process -Id $web.Id -ErrorAction SilentlyContinue
}
