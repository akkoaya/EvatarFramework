#pragma once

#include "evatar_framework/protocol.hpp"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <span>

namespace evatar_framework::audio {
class FrameAssembler {
 public:
  template <typename Emit>
  void push(std::span<const std::byte> input, bool silent, std::uint64_t timestamp_ns, Emit&& emit) {
    std::size_t offset{};
    while (offset < input.size()) {
      const auto count = std::min(input.size() - offset, kFrameBytes - pending_bytes_);
      auto destination = pending_.pcm.begin() + static_cast<std::ptrdiff_t>(pending_bytes_);
      if (silent) {
        std::fill_n(destination, count, std::byte{});
      } else {
        std::copy_n(input.begin() + static_cast<std::ptrdiff_t>(offset), count, destination);
      }
      pending_bytes_ += count;
      offset += count;
      if (pending_bytes_ == kFrameBytes) {
        pending_.timestamp_ns = timestamp_ns;
        emit(pending_);
        pending_ = Frame{};
        pending_bytes_ = 0;
      }
    }
  }

  void reset() {
    pending_ = Frame{};
    pending_bytes_ = 0;
  }
  [[nodiscard]] std::size_t pending_bytes() const { return pending_bytes_; }

 private:
  Frame pending_{};
  std::size_t pending_bytes_{};
};
}  // namespace evatar_framework::audio
