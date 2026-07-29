# EvatarFramework Audio Gateway Protocol v3

All audio uses exactly 480 signed PCM16 mono samples at 48 kHz. The 48-byte
little-endian header is followed by 960 PCM bytes:

`magic[4], version:u16, header_bytes:u16, payload_bytes:u32, source:u16, flags:u16,
sample_rate:u32, channels:u16, samples:u16, stream_epoch:u64, sequence:u64,
monotonic_timestamp_ns:u64`.

Sources are microphone `1`, render reference `2`, and TTS playback `3`.
Capture, render, and duplex control use separate current-user named pipes:
`evatar.framework.audio.capture`, `evatar.framework.audio.render`, and
`evatar.framework.audio.control`.
Control records are a little-endian `u32` size followed by UTF-8 JSON with
`version`, `kind`, `stream_epoch`, and `payload` fields.

Defined control kinds are `hello`, `ready`, `device_lost`, `device_restored`,
`stats`, `playback_started`, `playback_stopped`, `playback_cancel`, `shutdown`,
and `error`. Invalid versions disconnect the client. A render overflow or three
consecutive playback underruns clears the current playback and emits
`playback_cancel`; new render frames are accepted only after
`playback_started`.

Any mismatch disconnects that client. A newer epoch clears queued audio and
frames from older epochs are discarded. The gateway never runs media without
the pinned official WebRTC AudioProcessing library and both immutable endpoint
IDs; passthrough and default-device fallback are forbidden.
