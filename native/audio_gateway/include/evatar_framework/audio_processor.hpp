#pragma once

#include "evatar_framework/protocol.hpp"

#include <memory>
#include <string>

namespace evatar_framework::audio {
class AudioProcessor {
 public:
  AudioProcessor();
  ~AudioProcessor();
  AudioProcessor(AudioProcessor&&) noexcept;
  AudioProcessor& operator=(AudioProcessor&&) noexcept;
  AudioProcessor(const AudioProcessor&) = delete;
  AudioProcessor& operator=(const AudioProcessor&) = delete;

  [[nodiscard]] bool ready() const;
  [[nodiscard]] std::string error() const;
  bool process_reverse(Frame& render);
  bool process_capture(Frame& capture, int stream_delay_ms);

 private:
  class Impl;
  std::unique_ptr<Impl> impl_;
};
}  // namespace evatar_framework::audio
