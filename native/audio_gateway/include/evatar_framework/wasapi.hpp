#pragma once

#include "evatar_framework/protocol.hpp"

#include <functional>
#include <memory>
#include <string>
#include <vector>

namespace evatar_framework::audio {
struct EndpointInfo {
  std::wstring id;
  bool capture{};
};

std::vector<EndpointInfo> list_active_endpoints();

class WasapiPair {
 public:
  using CaptureCallback = std::function<bool(Frame&)>;
  using RenderCallback = std::function<bool(Frame&)>;

  WasapiPair(std::wstring capture_id, std::wstring render_id);
  ~WasapiPair();
  WasapiPair(const WasapiPair&) = delete;
  WasapiPair& operator=(const WasapiPair&) = delete;
  [[nodiscard]] bool start(CaptureCallback capture, RenderCallback render);
  void stop();
  [[nodiscard]] bool device_lost() const;
  [[nodiscard]] bool stopped() const;
  [[nodiscard]] int stream_delay_ms() const;
  [[nodiscard]] std::string error() const;

 private:
  class Impl;
  std::unique_ptr<Impl> impl_;
};
}  // namespace evatar_framework::audio
