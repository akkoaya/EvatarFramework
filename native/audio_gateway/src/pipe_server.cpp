#include "evatar_framework/pipe_server.hpp"

#ifdef _WIN32
#include <windows.h>
#include <sddl.h>
#endif

#include <array>
#include <atomic>
#include <cstring>
#include <mutex>
#include <vector>

namespace evatar_framework::audio {
class PipeServer::Impl {
 public:
  explicit Impl(std::wstring value) : prefix(std::move(value)) {}

#ifdef _WIN32
  ~Impl() { close(); }

  HANDLE create_pipe(const wchar_t* suffix, DWORD access) {
    PSECURITY_DESCRIPTOR descriptor{};
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(
            L"D:P(A;;GA;;;SY)(A;;GA;;;OW)", SDDL_REVISION_1, &descriptor, nullptr)) {
      set_error("named-pipe security descriptor creation failed");
      return INVALID_HANDLE_VALUE;
    }
    SECURITY_ATTRIBUTES attributes{sizeof(SECURITY_ATTRIBUTES), descriptor, FALSE};
    const std::wstring path = L"\\\\.\\pipe\\" + prefix + suffix;
    const HANDLE pipe = CreateNamedPipeW(
        path.c_str(), access | FILE_FLAG_FIRST_PIPE_INSTANCE,
        PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS, 1,
        kFrameBytes * 20, kFrameBytes * 20, 0, &attributes);
    LocalFree(descriptor);
    if (pipe == INVALID_HANDLE_VALUE) set_error("named-pipe creation failed");
    return pipe;
  }

  bool connect_one(HANDLE pipe) {
    if (pipe == INVALID_HANDLE_VALUE) return false;
    if (ConnectNamedPipe(pipe, nullptr)) return true;
    if (GetLastError() == ERROR_PIPE_CONNECTED) return true;
    set_error("named-pipe client connection failed");
    return false;
  }

  bool connect() {
    close();
    capture.store(create_pipe(L".capture", PIPE_ACCESS_OUTBOUND));
    render.store(create_pipe(L".render", PIPE_ACCESS_INBOUND));
    control.store(create_pipe(L".control", PIPE_ACCESS_DUPLEX));
    if (capture.load() == INVALID_HANDLE_VALUE || render.load() == INVALID_HANDLE_VALUE ||
        control.load() == INVALID_HANDLE_VALUE) {
      close();
      return false;
    }
    return connect_one(capture.load()) && connect_one(render.load()) && connect_one(control.load());
  }

  void close_handle(std::atomic<HANDLE>& slot) {
    const HANDLE handle = slot.exchange(INVALID_HANDLE_VALUE);
    if (handle == INVALID_HANDLE_VALUE) return;
    CancelIoEx(handle, nullptr);
    DisconnectNamedPipe(handle);
    CloseHandle(handle);
  }

  void close() {
    close_handle(capture);
    close_handle(render);
    close_handle(control);
  }

  bool read_all(HANDLE handle, void* buffer, std::size_t bytes) {
    auto* cursor = static_cast<std::byte*>(buffer);
    while (bytes > 0) {
      DWORD read{};
      if (!ReadFile(handle, cursor, static_cast<DWORD>(bytes), &read, nullptr) || read == 0) {
        set_error("named-pipe read failed");
        return false;
      }
      cursor += read;
      bytes -= read;
    }
    return true;
  }

  bool write_all(HANDLE handle, const void* buffer, std::size_t bytes) {
    const auto* cursor = static_cast<const std::byte*>(buffer);
    while (bytes > 0) {
      DWORD written{};
      if (!WriteFile(handle, cursor, static_cast<DWORD>(bytes), &written, nullptr) || written == 0) {
        set_error("named-pipe write failed");
        return false;
      }
      cursor += written;
      bytes -= written;
    }
    return true;
  }

  bool write_capture(const Frame& frame) {
    const auto wire = encode_frame(frame);
    return write_all(capture.load(), wire.data(), wire.size());
  }

  std::optional<Frame> read_render() {
    std::array<std::byte, kHeaderBytes> header{};
    if (!read_all(render.load(), header.data(), header.size())) return std::nullopt;
    std::array<std::byte, kHeaderBytes + kFrameBytes> wire{};
    std::copy(header.begin(), header.end(), wire.begin());
    if (!read_all(render.load(), wire.data() + kHeaderBytes, kFrameBytes)) return std::nullopt;
    try {
      return decode_frame(wire);
    } catch (const ProtocolError& exception) {
      set_error(exception.what());
      return std::nullopt;
    }
  }

  std::optional<std::string> read_control() {
    std::uint32_t size{};
    if (!read_all(control.load(), &size, sizeof(size))) return std::nullopt;
    if (size == 0 || size > 64 * 1024) {
      set_error("invalid control record length");
      return std::nullopt;
    }
    std::string body(size, '\0');
    if (!read_all(control.load(), body.data(), body.size())) return std::nullopt;
    return body;
  }

  bool write_control(std::string_view json) {
    if (json.empty() || json.size() > 64 * 1024) return false;
    const auto size = static_cast<std::uint32_t>(json.size());
    std::lock_guard lock(control_write_mutex);
    const HANDLE handle = control.load();
    return write_all(handle, &size, sizeof(size)) && write_all(handle, json.data(), json.size());
  }

  void set_error(std::string value) {
    std::lock_guard lock(error_mutex);
    last_error = std::move(value) + " (win32=" + std::to_string(GetLastError()) + ")";
  }

  std::string get_error() const {
    std::lock_guard lock(error_mutex);
    return last_error;
  }

  std::wstring prefix;
  std::atomic<HANDLE> capture{INVALID_HANDLE_VALUE};
  std::atomic<HANDLE> render{INVALID_HANDLE_VALUE};
  std::atomic<HANDLE> control{INVALID_HANDLE_VALUE};
  std::mutex control_write_mutex;
  mutable std::mutex error_mutex;
  std::string last_error;
#else
  bool connect() { last_error = "named pipes require Windows"; return false; }
  void close() {}
  bool write_capture(const Frame&) { return false; }
  std::optional<Frame> read_render() { return std::nullopt; }
  std::optional<std::string> read_control() { return std::nullopt; }
  bool write_control(std::string_view) { return false; }
  std::string get_error() const { return last_error; }
  std::wstring prefix;
  std::string last_error;
#endif
};

PipeServer::PipeServer(std::wstring prefix) : impl_(std::make_unique<Impl>(std::move(prefix))) {}
PipeServer::~PipeServer() = default;
bool PipeServer::connect() { return impl_->connect(); }
void PipeServer::close() { impl_->close(); }
bool PipeServer::write_capture(const Frame& frame) { return impl_->write_capture(frame); }
std::optional<Frame> PipeServer::read_render() { return impl_->read_render(); }
std::optional<std::string> PipeServer::read_control() { return impl_->read_control(); }
bool PipeServer::write_control(std::string_view json) { return impl_->write_control(json); }
std::string PipeServer::error() const { return impl_->get_error(); }
}  // namespace evatar_framework::audio
