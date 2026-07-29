#include "evatar_framework/audio_processor.hpp"
#include "evatar_framework/bounded_queue.hpp"
#include "evatar_framework/lifecycle.hpp"
#include "evatar_framework/pipe_server.hpp"
#include "evatar_framework/protocol.hpp"
#include "evatar_framework/wasapi.hpp"

#include <atomic>
#include <chrono>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <thread>

namespace {
using namespace std::chrono_literals;
using evatar_framework::audio::BoundedQueue;
using evatar_framework::audio::Frame;

void print_contract() {
  std::cout << "evatar-framework-audio-gateway protocol=" << evatar_framework::audio::kProtocolVersion
            << " sample_rate=" << evatar_framework::audio::kSampleRate
            << " channels=" << evatar_framework::audio::kChannels
            << " frame_bytes=" << evatar_framework::audio::kFrameBytes << '\n';
}

std::string event_json(std::string_view kind, std::uint64_t epoch,
                       std::string_view payload = "{}") {
  return "{\"version\":3,\"kind\":\"" + std::string(kind) +
         "\",\"stream_epoch\":" + std::to_string(epoch) +
         ",\"payload\":" + std::string(payload) + "}";
}

bool has_control_kind(std::string_view body, std::string_view kind) {
  const std::string compact = "\"kind\":\"" + std::string(kind) + "\"";
  const std::string spaced = "\"kind\": \"" + std::string(kind) + "\"";
  return body.find(compact) != std::string_view::npos ||
         body.find(spaced) != std::string_view::npos;
}

bool has_control_version(std::string_view body) {
  return body.find("\"version\":3") != std::string_view::npos ||
         body.find("\"version\": 3") != std::string_view::npos;
}

std::size_t parse_size(const wchar_t* value, std::size_t minimum, std::size_t maximum,
                       const char* name) {
  try {
    const auto parsed = std::stoull(value);
    if (parsed < minimum || parsed > maximum) throw std::out_of_range(name);
    return static_cast<std::size_t>(parsed);
  } catch (const std::exception&) {
    throw std::invalid_argument(std::string(name) + " is outside the supported range");
  }
}
}  // namespace

int wmain(int argc, wchar_t** argv) {
  if (argc > 1 && std::wstring(argv[1]) == L"--contract") {
    print_contract();
    return 0;
  }
  if (argc > 1 && std::wstring(argv[1]) == L"--list-devices") {
    for (const auto& endpoint : evatar_framework::audio::list_active_endpoints()) {
      std::wcout << (endpoint.capture ? L"capture" : L"render") << L'\t' << endpoint.id << L'\n';
    }
    return 0;
  }
#ifndef EVATAR_FRAMEWORK_WITH_WEBRTC
  std::cerr << "Pinned official WebRTC AudioProcessing is unavailable; refusing passthrough audio. "
               "Run bootstrap-webrtc.ps1 and configure EVATAR_FRAMEWORK_WITH_WEBRTC=ON.\n";
  return 2;
#elif !defined(_WIN32)
  std::cerr << "The native gateway requires Windows WASAPI.\n";
  return 3;
#else
  if (argc < 3 || argc > 8 || std::wstring(argv[1]).empty() || std::wstring(argv[2]).empty()) {
    std::cerr << "Usage: audio_gateway.exe <immutable-capture-endpoint-id> "
                 "<immutable-render-endpoint-id> [pipe-prefix] [queue-frames] "
                 "[prebuffer-frames] [retry-initial-ms] [retry-maximum-ms]\n";
    return 4;
  }
  std::size_t queue_frames{};
  std::size_t prebuffer_frames{};
  std::size_t retry_initial_ms{};
  std::size_t retry_maximum_ms{};
  try {
    queue_frames = argc >= 5 ? parse_size(argv[4], 3, 200, "queue-frames") : 20;
    prebuffer_frames = argc >= 6 ? parse_size(argv[5], 1, queue_frames, "prebuffer-frames") : 3;
    retry_initial_ms = argc >= 7 ? parse_size(argv[6], 1, 5000, "retry-initial-ms") : 250;
    retry_maximum_ms = argc >= 8 ? parse_size(argv[7], retry_initial_ms, 60000, "retry-maximum-ms") : 5000;
  } catch (const std::invalid_argument& exception) {
    std::cerr << exception.what() << '\n';
    return 4;
  }

  evatar_framework::audio::AudioProcessor readiness_probe;
  if (!readiness_probe.ready()) {
    std::cerr << readiness_probe.error() << '\n';
    return 5;
  }
  print_contract();

  evatar_framework::audio::Lifecycle lifecycle(std::chrono::milliseconds{retry_initial_ms},
                                     std::chrono::milliseconds{retry_maximum_ms});
  std::atomic_bool shutdown{};
  while (!shutdown) {
    evatar_framework::audio::PipeServer pipes(argc == 4 ? argv[3] : L"evatar.framework.audio");
    std::cout << "state=waiting_ipc\n";
    if (!pipes.connect()) {
      std::cerr << pipes.error() << '\n';
      std::this_thread::sleep_for(1s);
      continue;
    }

    std::atomic_bool connected{true};
    std::atomic_uint64_t active_epoch{lifecycle.stream_epoch()};
    BoundedQueue<Frame> capture_queue(queue_frames);
    BoundedQueue<Frame> render_queue(queue_frames);
    std::atomic_uint64_t capture_drops{};
    std::atomic_uint64_t render_drops{};
    std::atomic_uint64_t underruns{};
    std::atomic_bool render_accepting{true};
    std::atomic_bool playback_fault{};

    std::thread capture_writer([&] {
      while (connected && !shutdown) {
        auto frame = capture_queue.pop();
        if (!frame) {
          std::this_thread::sleep_for(1ms);
          continue;
        }
        if (!pipes.write_capture(*frame)) connected = false;
      }
    });
    std::thread render_reader([&] {
      while (connected && !shutdown) {
        auto frame = pipes.read_render();
        if (!frame) {
          connected = false;
          break;
        }
        if (!render_accepting || frame->source != evatar_framework::audio::Source::tts_playback ||
            frame->stream_epoch < active_epoch.load()) {
          continue;
        }
        if (render_queue.push_drop_oldest(std::move(*frame))) {
          ++render_drops;
          render_queue.clear();
          render_accepting = false;
          playback_fault = true;
        }
      }
    });
    std::thread control_reader([&] {
      while (connected && !shutdown) {
        auto message = pipes.read_control();
        if (!message) {
          connected = false;
          break;
        }
        if (!has_control_version(*message)) {
          connected = false;
          break;
        }
        if (has_control_kind(*message, "playback_started")) {
          render_queue.clear();
          render_accepting = true;
        } else if (has_control_kind(*message, "playback_cancel") ||
                   has_control_kind(*message, "playback_stopped")) {
          render_queue.clear();
          render_accepting = false;
        }
        if (has_control_kind(*message, "shutdown")) shutdown = true;
      }
    });

    pipes.write_control(event_json("hello", lifecycle.stream_epoch(),
                                   "{\"gateway\":\"windows-wasapi\"}"));
    while (connected && !shutdown) {
      std::cout << "state=opening_devices\n";
      auto processor = std::make_unique<evatar_framework::audio::AudioProcessor>();
      if (!processor->ready()) {
        std::cerr << processor->error() << '\n';
        shutdown = true;
        break;
      }
      evatar_framework::audio::WasapiPair wasapi(argv[1], argv[2]);
      const auto next_epoch = lifecycle.stream_epoch() + 1;
      std::atomic_uint64_t capture_sequence{};
      std::atomic_bool processing_failed{};
      std::atomic_uint32_t consecutive_underruns{};
      bool render_started = false;
      const bool started = wasapi.start(
          [&](Frame& frame) {
            frame.source = evatar_framework::audio::Source::microphone;
            frame.stream_epoch = next_epoch;
            frame.sequence = capture_sequence++;
            if (!processor->process_capture(frame, wasapi.stream_delay_ms())) {
              processing_failed = true;
              return false;
            }
            if (capture_queue.push_drop_oldest(frame)) ++capture_drops;
            return connected.load() && !shutdown.load();
          },
          [&](Frame& frame) {
            if (!render_started && render_queue.size() < prebuffer_frames) {
              return false;
            }
            render_started = true;
            auto queued = render_queue.pop();
            if (!queued) {
              render_started = false;
              ++underruns;
              if (++consecutive_underruns >= 3) {
                render_accepting = false;
                playback_fault = true;
              }
              return false;
            }
            consecutive_underruns = 0;
            frame = std::move(*queued);
            Frame reference = frame;
            reference.source = evatar_framework::audio::Source::render_reference;
            if (!processor->process_reverse(reference)) {
              processing_failed = true;
              return false;
            }
            return true;
          });
      if (!started) {
        lifecycle.device_lost();
        pipes.write_control(event_json("device_lost", lifecycle.stream_epoch(),
                                       "{\"reason\":\"endpoint_open_failed\"}"));
        std::cerr << wasapi.error() << '\n';
        std::this_thread::sleep_for(lifecycle.next_retry());
        continue;
      }

      lifecycle.recovered();
      active_epoch = lifecycle.stream_epoch();
      capture_queue.clear();
      render_queue.clear();
      pipes.write_control(event_json("device_restored", lifecycle.stream_epoch()));
      pipes.write_control(event_json("ready", lifecycle.stream_epoch()));
      std::cout << "state=running epoch=" << lifecycle.stream_epoch() << '\n';
      auto last_stats = std::chrono::steady_clock::now();
      while (connected && !shutdown && !wasapi.device_lost() && !wasapi.stopped() &&
             !processing_failed) {
        std::this_thread::sleep_for(20ms);
        if (playback_fault.exchange(false)) {
          pipes.write_control(event_json("playback_cancel", lifecycle.stream_epoch(),
                                         "{\"reason\":\"render_backpressure\"}"));
        }
        if (std::chrono::steady_clock::now() - last_stats >= 1s) {
          const std::string payload = "{\"capture_drops\":" + std::to_string(capture_drops.load()) +
                                      ",\"render_drops\":" + std::to_string(render_drops.load()) +
                                      ",\"underruns\":" + std::to_string(underruns.load()) + "}";
          if (!pipes.write_control(event_json("stats", lifecycle.stream_epoch(), payload))) {
            connected = false;
          }
          last_stats = std::chrono::steady_clock::now();
        }
      }
      wasapi.stop();
      capture_queue.clear();
      render_queue.clear();
      if (wasapi.device_lost() && connected && !shutdown) {
        lifecycle.device_lost();
        pipes.write_control(event_json("device_lost", lifecycle.stream_epoch(),
                                       "{\"reason\":\"endpoint_invalidated\"}"));
        std::this_thread::sleep_for(lifecycle.next_retry());
      } else if ((wasapi.stopped() || processing_failed) && connected && !shutdown) {
        pipes.write_control(event_json("error", lifecycle.stream_epoch(),
                                       "{\"code\":\"apm_processing_failed\"}"));
        std::cerr << processor->error() << '\n';
        shutdown = true;
      }
    }

    connected = false;
    pipes.close();
    if (capture_writer.joinable()) capture_writer.join();
    if (render_reader.joinable()) render_reader.join();
    if (control_reader.joinable()) control_reader.join();
  }
  std::cout << "state=stopping\n";
  return 0;
#endif
}
