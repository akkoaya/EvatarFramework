#include "evatar_framework/audio_processor.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <cstdint>
#include <cstring>
#include <mutex>

#ifdef EVATAR_FRAMEWORK_WITH_WEBRTC
#include "api/audio/builtin_audio_processing_builder.h"
#include "api/environment/environment_factory.h"
#include "api/scoped_refptr.h"
#include "modules/audio_processing/include/audio_processing.h"
#endif

namespace evatar_framework::audio {
class AudioProcessor::Impl {
 public:
#ifdef EVATAR_FRAMEWORK_WITH_WEBRTC
  Impl() {
    webrtc::AudioProcessing::Config config;
    config.echo_canceller.enabled = true;
    config.high_pass_filter.enabled = true;
    config.noise_suppression.enabled = true;
    config.noise_suppression.level = webrtc::AudioProcessing::Config::NoiseSuppression::kHigh;
    config.gain_controller1.enabled = false;
    config.gain_controller2.enabled = true;
    config.gain_controller2.input_volume_controller.enabled = false;
    config.gain_controller2.adaptive_digital.enabled = true;
    apm = webrtc::BuiltinAudioProcessingBuilder(config).Build(webrtc::CreateEnvironment());
    if (!apm) set_error("WebRTC BuiltinAudioProcessingBuilder returned null");
  }

  bool run(Frame& frame, bool reverse, int delay_ms) {
    if (!apm) return false;
    std::array<float, kSamplesPerFrame> samples{};
    for (std::size_t i = 0; i < samples.size(); ++i) {
      std::int16_t value{};
      std::memcpy(&value, frame.pcm.data() + i * sizeof(value), sizeof(value));
      samples[i] = static_cast<float>(value) / 32768.0F;
    }
    const float* input[] = {samples.data()};
    float* output[] = {samples.data()};
    const webrtc::StreamConfig config(kSampleRate, kChannels);
    int result{};
    if (reverse) {
      result = apm->ProcessReverseStream(input, config, config, output);
    } else {
      apm->set_stream_delay_ms(std::clamp(delay_ms, 0, 500));
      result = apm->ProcessStream(input, config, config, output);
    }
    if (result != webrtc::AudioProcessing::kNoError) {
      set_error("WebRTC AudioProcessing returned " + std::to_string(result));
      return false;
    }
    for (std::size_t i = 0; i < samples.size(); ++i) {
      const auto value = static_cast<std::int16_t>(
          std::clamp(samples[i], -1.0F, 0.999969F) * 32768.0F);
      std::memcpy(frame.pcm.data() + i * sizeof(value), &value, sizeof(value));
    }
    return true;
  }

  void set_error(std::string value) {
    std::lock_guard lock(error_mutex);
    error = std::move(value);
  }
  std::string get_error() const {
    std::lock_guard lock(error_mutex);
    return error;
  }

  webrtc::scoped_refptr<webrtc::AudioProcessing> apm;
  mutable std::mutex error_mutex;
  std::string error;
#else
  Impl() : error("official WebRTC AudioProcessing was not linked") {}
  bool run(Frame&, bool, int) { return false; }
  std::string get_error() const { return error; }
  std::string error;
#endif
};

AudioProcessor::AudioProcessor() : impl_(std::make_unique<Impl>()) {}
AudioProcessor::~AudioProcessor() = default;
AudioProcessor::AudioProcessor(AudioProcessor&&) noexcept = default;
AudioProcessor& AudioProcessor::operator=(AudioProcessor&&) noexcept = default;
bool AudioProcessor::ready() const {
#ifdef EVATAR_FRAMEWORK_WITH_WEBRTC
  return static_cast<bool>(impl_->apm);
#else
  return false;
#endif
}
std::string AudioProcessor::error() const { return impl_->get_error(); }
bool AudioProcessor::process_reverse(Frame& render) { return impl_->run(render, true, 0); }
bool AudioProcessor::process_capture(Frame& capture, int delay) { return impl_->run(capture, false, delay); }
}  // namespace evatar_framework::audio
