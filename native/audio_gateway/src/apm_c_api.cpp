#include "evatar_framework/apm_c_api.h"

#include "evatar_framework/audio_processor.hpp"

#include <cstring>
#include <memory>
#include <string>

namespace {
using evatar_framework::audio::AudioProcessor;
using evatar_framework::audio::Frame;

thread_local std::string create_error;

AudioProcessor* processor(evatar_framework_apm_handle handle) {
  return static_cast<AudioProcessor*>(handle);
}
}  // namespace

extern "C" evatar_framework_apm_handle evatar_framework_apm_create(void) {
  auto value = std::make_unique<AudioProcessor>();
  if (!value->ready()) {
    create_error = value->error();
    return nullptr;
  }
  create_error.clear();
  return value.release();
}

extern "C" void evatar_framework_apm_destroy(evatar_framework_apm_handle handle) { delete processor(handle); }

extern "C" int evatar_framework_apm_process_reverse(evatar_framework_apm_handle handle, const int16_t* samples) {
  if (!handle || !samples) return 0;
  Frame frame;
  std::memcpy(frame.pcm.data(), samples, frame.pcm.size());
  return processor(handle)->process_reverse(frame) ? 1 : 0;
}

extern "C" int evatar_framework_apm_process_capture(evatar_framework_apm_handle handle, int16_t* samples,
                                            int stream_delay_ms) {
  if (!handle || !samples) return 0;
  Frame frame;
  std::memcpy(frame.pcm.data(), samples, frame.pcm.size());
  if (!processor(handle)->process_capture(frame, stream_delay_ms)) return 0;
  std::memcpy(samples, frame.pcm.data(), frame.pcm.size());
  return 1;
}

extern "C" const char* evatar_framework_apm_error(evatar_framework_apm_handle handle) {
  thread_local std::string value;
  value = handle ? processor(handle)->error() : "invalid APM handle";
  return value.c_str();
}

extern "C" const char* evatar_framework_apm_create_error(void) { return create_error.c_str(); }
