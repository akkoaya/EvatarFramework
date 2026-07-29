#include "evatar_framework/wasapi.hpp"
#include "evatar_framework/frame_assembler.hpp"

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <audioclient.h>
#include <avrt.h>
#include <mmdeviceapi.h>
#include <wrl/client.h>
#include <windows.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cstring>
#include <mutex>
#include <thread>

using Microsoft::WRL::ComPtr;
#endif

namespace evatar_framework::audio {
#ifdef _WIN32
std::vector<EndpointInfo> list_active_endpoints() {
  std::vector<EndpointInfo> result;
  const HRESULT apartment = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
  {
    ComPtr<IMMDeviceEnumerator> enumerator;
    if (SUCCEEDED(CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL,
                                   IID_PPV_ARGS(enumerator.GetAddressOf())))) {
      for (const auto [flow, capture] : {std::pair{eCapture, true}, std::pair{eRender, false}}) {
        ComPtr<IMMDeviceCollection> collection;
        if (FAILED(enumerator->EnumAudioEndpoints(flow, DEVICE_STATE_ACTIVE,
                                                  collection.GetAddressOf()))) {
          continue;
        }
        UINT count{};
        collection->GetCount(&count);
        for (UINT index = 0; index < count; ++index) {
          ComPtr<IMMDevice> device;
          LPWSTR id{};
          if (SUCCEEDED(collection->Item(index, device.GetAddressOf())) &&
              SUCCEEDED(device->GetId(&id))) {
            result.push_back({id, capture});
            CoTaskMemFree(id);
          }
        }
      }
    }
  }
  if (SUCCEEDED(apartment)) CoUninitialize();
  return result;
}
#else
std::vector<EndpointInfo> list_active_endpoints() { return {}; }
#endif

class WasapiPair::Impl {
 public:
  Impl(std::wstring capture, std::wstring render)
      : capture_id(std::move(capture)), render_id(std::move(render)) {}

#ifdef _WIN32
  ~Impl() { stop(); }

  bool initialize_client(const std::wstring& endpoint_id, bool capture) {
    ComPtr<IMMDevice> device;
    HRESULT hr = enumerator->GetDevice(endpoint_id.c_str(), &device);
    if (FAILED(hr)) return fail("configured endpoint is unavailable", hr);
    ComPtr<IAudioClient> client;
    hr = device->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr,
                          reinterpret_cast<void**>(client.GetAddressOf()));
    if (FAILED(hr)) return fail("IAudioClient activation failed", hr);
    WAVEFORMATEX format{};
    format.wFormatTag = WAVE_FORMAT_PCM;
    format.nChannels = kChannels;
    format.nSamplesPerSec = kSampleRate;
    format.wBitsPerSample = 16;
    format.nBlockAlign = format.nChannels * format.wBitsPerSample / 8;
    format.nAvgBytesPerSec = format.nSamplesPerSec * format.nBlockAlign;
    const DWORD flags = AUDCLNT_STREAMFLAGS_EVENTCALLBACK | AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM |
                        AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY;
    hr = client->Initialize(AUDCLNT_SHAREMODE_SHARED, flags, 0, 0, &format, nullptr);
    if (FAILED(hr)) return fail("shared event-driven WASAPI initialization failed", hr);
    HANDLE event = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    if (!event) return fail("WASAPI event creation failed", HRESULT_FROM_WIN32(GetLastError()));
    hr = client->SetEventHandle(event);
    if (FAILED(hr)) {
      CloseHandle(event);
      return fail("WASAPI SetEventHandle failed", hr);
    }
    REFERENCE_TIME period{};
    client->GetDevicePeriod(&period, nullptr);
    device_period_ms = std::max(device_period_ms, static_cast<int>(period / 10000));
    if (capture) {
      capture_client = std::move(client);
      capture_event = event;
      hr = capture_client->GetService(__uuidof(IAudioCaptureClient),
                                      reinterpret_cast<void**>(capture_service.GetAddressOf()));
    } else {
      render_client = std::move(client);
      render_event = event;
      hr = render_client->GetService(__uuidof(IAudioRenderClient),
                                     reinterpret_cast<void**>(render_service.GetAddressOf()));
      render_client->GetBufferSize(&render_buffer_frames);
    }
    return SUCCEEDED(hr) || fail("WASAPI service acquisition failed", hr);
  }

  bool start(CaptureCallback capture, RenderCallback render) {
    capture_callback = std::move(capture);
    render_callback = std::move(render);
    stop_requested = false;
    lost = false;
    const HRESULT apartment = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    if (FAILED(apartment) && apartment != RPC_E_CHANGED_MODE) return fail("COM initialization failed", apartment);
    com_initialized = SUCCEEDED(apartment);
    const HRESULT hr = CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL,
                                        IID_PPV_ARGS(&enumerator));
    if (FAILED(hr)) return fail("MMDeviceEnumerator creation failed", hr);
    if (!initialize_client(capture_id, true) || !initialize_client(render_id, false)) return false;
    if (FAILED(render_client->Start()) || FAILED(capture_client->Start())) {
      return fail("WASAPI stream start failed", E_FAIL);
    }
    capture_thread = std::thread([this] { capture_loop(); });
    render_thread = std::thread([this] { render_loop(); });
    return true;
  }

  void stop() {
    stop_requested = true;
    if (capture_event) SetEvent(capture_event);
    if (render_event) SetEvent(render_event);
    if (capture_thread.joinable()) capture_thread.join();
    if (render_thread.joinable()) render_thread.join();
    if (capture_client) capture_client->Stop();
    if (render_client) render_client->Stop();
    capture_service.Reset();
    render_service.Reset();
    capture_client.Reset();
    render_client.Reset();
    enumerator.Reset();
    if (capture_event) CloseHandle(capture_event);
    if (render_event) CloseHandle(render_event);
    capture_event = render_event = nullptr;
    if (com_initialized) {
      CoUninitialize();
      com_initialized = false;
    }
  }

  void capture_loop() {
    const HRESULT apartment = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    DWORD task_index{};
    HANDLE mmcss = AvSetMmThreadCharacteristicsW(L"Audio", &task_index);
    FrameAssembler assembler;
    while (!stop_requested) {
      const DWORD wait = WaitForSingleObject(capture_event, 2000);
      if (wait != WAIT_OBJECT_0) {
        UINT32 padding{};
        const HRESULT health = capture_client->GetCurrentPadding(&padding);
        if (wait == WAIT_FAILED || health == AUDCLNT_E_DEVICE_INVALIDATED ||
            health == AUDCLNT_E_SERVICE_NOT_RUNNING) {
          lost = true;
        }
        continue;
      }
      UINT32 packet_frames{};
      HRESULT hr = capture_service->GetNextPacketSize(&packet_frames);
      while (SUCCEEDED(hr) && packet_frames > 0) {
        BYTE* data{};
        DWORD flags{};
        UINT64 device_position{};
        hr = capture_service->GetBuffer(&data, &packet_frames, &flags, &device_position, nullptr);
        if (FAILED(hr)) break;
        const auto packet_bytes = static_cast<std::size_t>(packet_frames) * 2;
        const bool silent = (flags & AUDCLNT_BUFFERFLAGS_SILENT) != 0;
        const auto timestamp_ns = static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::nanoseconds>(
                std::chrono::steady_clock::now().time_since_epoch()).count());
        const auto* packet = reinterpret_cast<const std::byte*>(data);
        auto emit = [&](Frame& frame) {
          if (!capture_callback(frame)) stop_requested = true;
        };
        if (silent) {
          std::array<std::byte, kFrameBytes> zeros{};
          std::size_t remaining = packet_bytes;
          while (remaining > 0) {
            const auto count = std::min(remaining, zeros.size());
            assembler.push(std::span<const std::byte>(zeros.data(), count), true, timestamp_ns, emit);
            remaining -= count;
          }
        } else {
          assembler.push(std::span<const std::byte>(packet, packet_bytes), false, timestamp_ns, emit);
        }
        capture_service->ReleaseBuffer(packet_frames);
        hr = capture_service->GetNextPacketSize(&packet_frames);
      }
      if (hr == AUDCLNT_E_DEVICE_INVALIDATED || hr == AUDCLNT_E_SERVICE_NOT_RUNNING) lost = true;
    }
    if (mmcss) AvRevertMmThreadCharacteristics(mmcss);
    if (SUCCEEDED(apartment)) CoUninitialize();
  }

  void render_loop() {
    const HRESULT apartment = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    DWORD task_index{};
    HANDLE mmcss = AvSetMmThreadCharacteristicsW(L"Pro Audio", &task_index);
    while (!stop_requested) {
      const DWORD wait = WaitForSingleObject(render_event, 2000);
      if (wait != WAIT_OBJECT_0) {
        UINT32 padding{};
        const HRESULT health = render_client->GetCurrentPadding(&padding);
        if (wait == WAIT_FAILED || health == AUDCLNT_E_DEVICE_INVALIDATED ||
            health == AUDCLNT_E_SERVICE_NOT_RUNNING) {
          lost = true;
        }
        continue;
      }
      UINT32 padding{};
      HRESULT hr = render_client->GetCurrentPadding(&padding);
      if (FAILED(hr)) {
        if (hr == AUDCLNT_E_DEVICE_INVALIDATED || hr == AUDCLNT_E_SERVICE_NOT_RUNNING) lost = true;
        continue;
      }
      current_padding = padding;
      UINT32 available = render_buffer_frames - padding;
      while (available >= kSamplesPerFrame && !stop_requested) {
        BYTE* destination{};
        hr = render_service->GetBuffer(kSamplesPerFrame, &destination);
        if (FAILED(hr)) {
          if (hr == AUDCLNT_E_DEVICE_INVALIDATED || hr == AUDCLNT_E_SERVICE_NOT_RUNNING) lost = true;
          break;
        }
        Frame frame;
        frame.source = Source::tts_playback;
        const bool supplied = render_callback(frame);
        if (supplied) {
          std::memcpy(destination, frame.pcm.data(), kFrameBytes);
          render_service->ReleaseBuffer(kSamplesPerFrame, 0);
        } else {
          render_service->ReleaseBuffer(kSamplesPerFrame, AUDCLNT_BUFFERFLAGS_SILENT);
        }
        available -= kSamplesPerFrame;
      }
    }
    if (mmcss) AvRevertMmThreadCharacteristics(mmcss);
    if (SUCCEEDED(apartment)) CoUninitialize();
  }

  bool fail(const char* message, HRESULT hr) {
    std::lock_guard lock(error_mutex);
    last_error = std::string(message) + " (HRESULT=" + std::to_string(static_cast<long>(hr)) + ")";
    return false;
  }

  std::wstring capture_id;
  std::wstring render_id;
  CaptureCallback capture_callback;
  RenderCallback render_callback;
  ComPtr<IMMDeviceEnumerator> enumerator;
  ComPtr<IAudioClient> capture_client;
  ComPtr<IAudioClient> render_client;
  ComPtr<IAudioCaptureClient> capture_service;
  ComPtr<IAudioRenderClient> render_service;
  HANDLE capture_event{};
  HANDLE render_event{};
  UINT32 render_buffer_frames{};
  std::atomic<UINT32> current_padding{};
  int device_period_ms{};
  std::thread capture_thread;
  std::thread render_thread;
  std::atomic_bool stop_requested{};
  std::atomic_bool lost{};
  bool com_initialized{};
  mutable std::mutex error_mutex;
  std::string last_error;
#else
  bool start(CaptureCallback, RenderCallback) { last_error = "WASAPI requires Windows"; return false; }
  void stop() {}
  std::wstring capture_id;
  std::wstring render_id;
  bool lost{true};
  bool stop_requested{true};
  int device_period_ms{};
  unsigned current_padding{};
  std::string last_error;
#endif
};

WasapiPair::WasapiPair(std::wstring capture, std::wstring render)
    : impl_(std::make_unique<Impl>(std::move(capture), std::move(render))) {}
WasapiPair::~WasapiPair() = default;
bool WasapiPair::start(CaptureCallback capture, RenderCallback render) {
  return impl_->start(std::move(capture), std::move(render));
}
void WasapiPair::stop() { impl_->stop(); }
bool WasapiPair::device_lost() const { return impl_->lost; }
bool WasapiPair::stopped() const { return impl_->stop_requested; }
int WasapiPair::stream_delay_ms() const {
  return impl_->device_period_ms + static_cast<int>(impl_->current_padding) * 1000 / kSampleRate;
}
std::string WasapiPair::error() const { return impl_->last_error; }
}  // namespace evatar_framework::audio
