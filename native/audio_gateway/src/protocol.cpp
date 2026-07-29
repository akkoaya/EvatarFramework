#include "evatar_framework/protocol.hpp"

#include <algorithm>
#include <bit>
#include <cstring>
#include <type_traits>

namespace evatar_framework::audio {
namespace {
constexpr std::array<std::byte, 4> kMagic{std::byte{'E'}, std::byte{'V'}, std::byte{'A'}, std::byte{'F'}};

template <typename T>
void append_le(std::vector<std::byte>& output, T value) {
  static_assert(std::is_unsigned_v<T>);
  for (std::size_t shift = 0; shift < sizeof(T); ++shift) {
    output.push_back(static_cast<std::byte>((value >> (shift * 8U)) & 0xffU));
  }
}

template <typename T>
T read_le(std::span<const std::byte> wire, std::size_t& offset) {
  static_assert(std::is_unsigned_v<T>);
  if (offset + sizeof(T) > wire.size()) throw ProtocolError("truncated frame header");
  T value{};
  for (std::size_t shift = 0; shift < sizeof(T); ++shift) {
    value |= static_cast<T>(std::to_integer<unsigned char>(wire[offset++])) << (shift * 8U);
  }
  return value;
}
}  // namespace

std::vector<std::byte> encode_frame(const Frame& frame) {
  std::vector<std::byte> output;
  output.reserve(kHeaderBytes + kFrameBytes);
  output.insert(output.end(), kMagic.begin(), kMagic.end());
  append_le(output, kProtocolVersion);
  append_le(output, static_cast<std::uint16_t>(kHeaderBytes));
  append_le(output, kFrameBytes);
  append_le(output, static_cast<std::uint16_t>(frame.source));
  append_le(output, frame.flags);
  append_le(output, kSampleRate);
  append_le(output, kChannels);
  append_le(output, kSamplesPerFrame);
  append_le(output, frame.stream_epoch);
  append_le(output, frame.sequence);
  append_le(output, frame.timestamp_ns);
  output.insert(output.end(), frame.pcm.begin(), frame.pcm.end());
  return output;
}

Frame decode_frame(std::span<const std::byte> wire) {
  if (wire.size() != kHeaderBytes + kFrameBytes || !std::equal(kMagic.begin(), kMagic.end(), wire.begin())) {
    throw ProtocolError("invalid frame size or magic");
  }
  std::size_t offset = kMagic.size();
  const auto version = read_le<std::uint16_t>(wire, offset);
  const auto header_bytes = read_le<std::uint16_t>(wire, offset);
  const auto payload_bytes = read_le<std::uint32_t>(wire, offset);
  const auto source_value = read_le<std::uint16_t>(wire, offset);
  const auto flags = read_le<std::uint16_t>(wire, offset);
  const auto sample_rate = read_le<std::uint32_t>(wire, offset);
  const auto channels = read_le<std::uint16_t>(wire, offset);
  const auto samples = read_le<std::uint16_t>(wire, offset);
  if (version != kProtocolVersion || header_bytes != kHeaderBytes || payload_bytes != kFrameBytes ||
      sample_rate != kSampleRate || channels != kChannels || samples != kSamplesPerFrame ||
      source_value < 1 || source_value > 3) {
    throw ProtocolError("protocol v3 contract mismatch");
  }
  Frame frame;
  frame.source = static_cast<Source>(source_value);
  frame.flags = flags;
  frame.stream_epoch = read_le<std::uint64_t>(wire, offset);
  frame.sequence = read_le<std::uint64_t>(wire, offset);
  frame.timestamp_ns = read_le<std::uint64_t>(wire, offset);
  std::copy_n(wire.begin() + static_cast<std::ptrdiff_t>(offset), kFrameBytes, frame.pcm.begin());
  return frame;
}
}  // namespace evatar_framework::audio
