#pragma once

#include <algorithm>
#include <chrono>
#include <cstdint>

namespace evatar_framework::audio {
class Lifecycle {
 public:
  explicit Lifecycle(std::chrono::milliseconds retry_initial = std::chrono::milliseconds{250},
                     std::chrono::milliseconds retry_maximum = std::chrono::milliseconds{5000})
      : retry_initial_(retry_initial), retry_maximum_(retry_maximum) {}
  void device_lost() { ready_ = false; }
  void recovered() {
    ++stream_epoch_;
    ready_ = true;
    retry_count_ = 0;
  }
  std::chrono::milliseconds next_retry() {
    const auto shift = std::min(retry_count_++, 5U);
    return std::min(retry_initial_ * (1U << shift), retry_maximum_);
  }
  [[nodiscard]] bool ready() const { return ready_; }
  [[nodiscard]] std::uint64_t stream_epoch() const { return stream_epoch_; }

 private:
  bool ready_{false};
  unsigned retry_count_{};
  std::uint64_t stream_epoch_{};
  std::chrono::milliseconds retry_initial_;
  std::chrono::milliseconds retry_maximum_;
};
}  // namespace evatar_framework::audio
