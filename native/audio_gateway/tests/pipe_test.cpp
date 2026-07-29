#include "evatar_framework/pipe_server.hpp"
#include "evatar_framework/protocol.hpp"

#include <windows.h>

#include <array>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <string>
#include <thread>
#include <vector>

namespace {
bool read_all(HANDLE handle, void* data, std::size_t size) {
  auto* cursor = static_cast<std::byte*>(data);
  while (size > 0) {
    DWORD read{};
    if (!ReadFile(handle, cursor, static_cast<DWORD>(size), &read, nullptr) || read == 0) return false;
    cursor += read;
    size -= read;
  }
  return true;
}

bool write_all(HANDLE handle, const void* data, std::size_t size) {
  const auto* cursor = static_cast<const std::byte*>(data);
  while (size > 0) {
    DWORD written{};
    if (!WriteFile(handle, cursor, static_cast<DWORD>(size), &written, nullptr) || written == 0) return false;
    cursor += written;
    size -= written;
  }
  return true;
}
}  // namespace

int main() {
  using namespace evatar_framework::audio;
  const std::wstring prefix = L"evatar.framework.audio.test." + std::to_wstring(GetCurrentProcessId());
  PipeServer server(prefix);
  bool connected{};
  std::thread accept([&] { connected = server.connect(); });
  std::this_thread::sleep_for(std::chrono::milliseconds{20});
  const std::wstring base = L"\\\\.\\pipe\\" + prefix;
  HANDLE capture = CreateFileW((base + L".capture").c_str(), GENERIC_READ, 0, nullptr, OPEN_EXISTING, 0, nullptr);
  HANDLE render = CreateFileW((base + L".render").c_str(), GENERIC_WRITE, 0, nullptr, OPEN_EXISTING, 0, nullptr);
  HANDLE control = CreateFileW((base + L".control").c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr,
                               OPEN_EXISTING, 0, nullptr);
  accept.join();
  assert(connected && capture != INVALID_HANDLE_VALUE && render != INVALID_HANDLE_VALUE &&
         control != INVALID_HANDLE_VALUE);

  Frame frame;
  frame.stream_epoch = 2;
  frame.sequence = 3;
  frame.timestamp_ns = 4;
  assert(server.write_capture(frame));
  std::array<std::byte, kHeaderBytes + kFrameBytes> capture_wire{};
  assert(read_all(capture, capture_wire.data(), capture_wire.size()));
  assert(decode_frame(capture_wire).sequence == 3);

  frame.source = Source::tts_playback;
  const std::vector<std::byte> render_wire = encode_frame(frame);
  assert(write_all(render, render_wire.data(), render_wire.size()));
  assert(server.read_render().value().source == Source::tts_playback);

  const std::string outbound = "{\"version\":3,\"kind\":\"ready\",\"stream_epoch\":2,\"payload\":{}}";
  assert(server.write_control(outbound));
  std::uint32_t length{};
  assert(read_all(control, &length, sizeof(length)) && length == outbound.size());
  std::string body(length, '\0');
  assert(read_all(control, body.data(), body.size()) && body == outbound);

  const std::string inbound = "{\"version\":3,\"kind\":\"shutdown\",\"stream_epoch\":2,\"payload\":{}}";
  length = static_cast<std::uint32_t>(inbound.size());
  assert(write_all(control, &length, sizeof(length)) && write_all(control, inbound.data(), inbound.size()));
  assert(server.read_control().value() == inbound);

  CloseHandle(capture);
  CloseHandle(render);
  CloseHandle(control);
  server.close();
}
