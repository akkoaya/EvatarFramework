#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <span>
#include <stdexcept>
#include <vector>

namespace evatar_framework::audio {

inline constexpr std::uint16_t kProtocolVersion = 3;
inline constexpr std::uint32_t kSampleRate = 48000;
inline constexpr std::uint16_t kChannels = 1;
inline constexpr std::uint16_t kSamplesPerFrame = 480;
inline constexpr std::uint32_t kFrameBytes = 960;
inline constexpr std::size_t kHeaderBytes = 48;

enum class Source : std::uint16_t { microphone = 1, render_reference = 2, tts_playback = 3 };

struct Frame {
  std::array<std::byte, kFrameBytes> pcm{};
  Source source{Source::microphone};
  std::uint16_t flags{};
  std::uint64_t stream_epoch{};
  std::uint64_t sequence{};
  std::uint64_t timestamp_ns{};
};

class ProtocolError final : public std::runtime_error {
 public:
  using std::runtime_error::runtime_error;
};

std::vector<std::byte> encode_frame(const Frame& frame);
Frame decode_frame(std::span<const std::byte> wire);

}  // namespace evatar_framework::audio
