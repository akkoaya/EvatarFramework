#pragma once

#include "evatar_framework/protocol.hpp"

#include <memory>
#include <optional>
#include <string>
#include <string_view>

namespace evatar_framework::audio {
class PipeServer {
 public:
  explicit PipeServer(std::wstring prefix = L"evatar.framework.audio");
  ~PipeServer();
  PipeServer(const PipeServer&) = delete;
  PipeServer& operator=(const PipeServer&) = delete;

  bool connect();
  void close();
  bool write_capture(const Frame& frame);
  std::optional<Frame> read_render();
  std::optional<std::string> read_control();
  bool write_control(std::string_view json);
  [[nodiscard]] std::string error() const;

 private:
  class Impl;
  std::unique_ptr<Impl> impl_;
};
}  // namespace evatar_framework::audio
