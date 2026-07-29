param(
  [string]$SourceRoot,
  [string]$CacheRoot,
  [string]$DepotToolsRoot,
  [string]$OutputRoot = (Join-Path $PSScriptRoot "webrtc-build")
)
$ErrorActionPreference = "Stop"
$lock = Get-Content -Raw (Join-Path $PSScriptRoot "webrtc-apm.lock.json") | ConvertFrom-Json

if ($DepotToolsRoot) {
  $env:PATH = (Resolve-Path -LiteralPath $DepotToolsRoot).Path + ";" + $env:PATH
}
if (-not (Get-Command gn -ErrorAction SilentlyContinue) -or -not (Get-Command autoninja -ErrorAction SilentlyContinue) -or -not (Get-Command gclient -ErrorAction SilentlyContinue)) {
  throw "Chromium depot_tools (gn, autoninja, and gclient) must be on PATH or supplied with -DepotToolsRoot."
}

if (-not $SourceRoot) {
  if (-not $CacheRoot) { throw "Provide -SourceRoot for an offline checkout or -CacheRoot for pinned acquisition." }
  New-Item -ItemType Directory -Force -Path $CacheRoot | Out-Null
  $resolvedCache = (Resolve-Path -LiteralPath $CacheRoot).Path
  $SourceRoot = Join-Path $resolvedCache "src"
  if (-not (Test-Path -LiteralPath (Join-Path $SourceRoot ".git"))) {
    Push-Location $resolvedCache
    try {
      & fetch --nohooks webrtc
      if ($LASTEXITCODE -ne 0) { throw "official WebRTC fetch failed" }
    } finally {
      Pop-Location
    }
  }
  & git -C $SourceRoot fetch origin $lock.revision --depth=1
  if ($LASTEXITCODE -ne 0) { throw "failed to fetch pinned WebRTC revision $($lock.revision)" }
  & git -C $SourceRoot checkout --detach $lock.revision
  if ($LASTEXITCODE -ne 0) { throw "failed to check out pinned WebRTC revision" }
  Push-Location $resolvedCache
  try {
    & gclient sync --nohooks --delete_unversioned_trees --force --reset --revision "src@$($lock.revision)"
    if ($LASTEXITCODE -ne 0) { throw "gclient sync failed for pinned WebRTC revision" }
    & gclient runhooks
    if ($LASTEXITCODE -ne 0) { throw "WebRTC hooks failed" }
  } finally {
    Pop-Location
  }
}
$resolvedSource = (Resolve-Path -LiteralPath $SourceRoot).Path
$head = (& git -C $resolvedSource rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $head -ne $lock.revision) {
  throw "WebRTC checkout must be exactly revision $($lock.revision); found $head"
}
$overlaySource = Join-Path $PSScriptRoot $lock.overlay
$overlayHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $overlaySource).Hash.ToLowerInvariant()
if ($overlayHash -ne $lock.overlay_sha256) {
  throw "WebRTC overlay checksum mismatch; expected $($lock.overlay_sha256), found $overlayHash"
}
$overlayRoot = Join-Path $resolvedSource "evatar_framework_apm"
New-Item -ItemType Directory -Force -Path $overlayRoot | Out-Null
Copy-Item -LiteralPath $overlaySource -Destination (Join-Path $overlayRoot "BUILD.gn") -Force
New-Item -ItemType Directory -Force -Path $OutputRoot | Out-Null
$resolvedOutput = (Resolve-Path -LiteralPath $OutputRoot).Path
$gnArgs = 'is_debug=false rtc_include_tests=false is_component_build=false target_cpu="x64"'
$env:DEPOT_TOOLS_WIN_TOOLCHAIN = "0"
& gn gen $resolvedOutput "--args=$gnArgs"
if ($LASTEXITCODE -ne 0) { throw "gn gen failed" }
& autoninja -C $resolvedOutput $lock.gn_target
if ($LASTEXITCODE -ne 0) { throw "WebRTC AudioProcessing build failed" }
$library = Join-Path $resolvedOutput $lock.library
if (-not (Test-Path -LiteralPath $library)) { throw "Expected APM library was not produced: $library" }
$manifest = @{
  repository = $lock.repository
  revision = $lock.revision
  gn_target = $lock.gn_target
  gn_args = $gnArgs
  overlay_sha256 = $overlayHash
  library = $library
  library_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $library).Hash.ToLowerInvariant()
}
$manifest | ConvertTo-Json | Set-Content -Encoding utf8 (Join-Path $resolvedOutput "evatar-framework-apm-build.json")
Copy-Item -LiteralPath (Join-Path $resolvedSource "LICENSE") -Destination (Join-Path $resolvedOutput "WEBRTC-LICENSE") -Force
Write-Output "WEBRTC_APM_INCLUDE_DIR=$resolvedSource"
Write-Output "WEBRTC_APM_LIBRARY=$library"
