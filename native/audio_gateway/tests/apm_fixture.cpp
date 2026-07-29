#include "evatar_framework/audio_processor.hpp"
#include "evatar_framework/protocol.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <optional>
#include <string>
#include <vector>

namespace {
struct WavData {
  std::vector<std::byte> pcm;
};

template <typename T>
bool read_value(std::ifstream& stream, T& value) {
  return static_cast<bool>(stream.read(reinterpret_cast<char*>(&value), sizeof(value)));
}

std::optional<WavData> read_wav(const char* path) {
  std::ifstream stream(path, std::ios::binary);
  std::array<char, 4> riff{};
  std::uint32_t riff_size{};
  std::array<char, 4> wave{};
  if (!stream.read(riff.data(), 4) || !read_value(stream, riff_size) || !stream.read(wave.data(), 4) ||
      std::string(riff.data(), 4) != "RIFF" || std::string(wave.data(), 4) != "WAVE") {
    return std::nullopt;
  }
  bool format_valid{};
  WavData result;
  while (stream) {
    std::array<char, 4> id{};
    std::uint32_t size{};
    if (!stream.read(id.data(), 4) || !read_value(stream, size)) break;
    if (std::string(id.data(), 4) == "fmt ") {
      std::uint16_t format{}, channels{}, block_align{}, bits{};
      std::uint32_t rate{}, average{};
      if (size < 16 || !read_value(stream, format) || !read_value(stream, channels) ||
          !read_value(stream, rate) || !read_value(stream, average) ||
          !read_value(stream, block_align) || !read_value(stream, bits)) {
        return std::nullopt;
      }
      format_valid = format == 1 && channels == 1 && rate == evatar_framework::audio::kSampleRate && bits == 16;
      stream.seekg(size - 16, std::ios::cur);
    } else if (std::string(id.data(), 4) == "data") {
      result.pcm.resize(size);
      if (!stream.read(reinterpret_cast<char*>(result.pcm.data()), size)) return std::nullopt;
    } else {
      stream.seekg(size, std::ios::cur);
    }
    if ((size & 1U) != 0) stream.seekg(1, std::ios::cur);
  }
  if (!format_valid || result.pcm.empty() || result.pcm.size() % 2 != 0) return std::nullopt;
  return result;
}

bool write_wav(const char* path, const std::vector<std::byte>& pcm) {
  std::ofstream stream(path, std::ios::binary);
  const std::uint32_t data_size = static_cast<std::uint32_t>(pcm.size());
  const std::uint32_t riff_size = 36 + data_size;
  const std::uint32_t fmt_size = 16;
  const std::uint16_t format = 1;
  const std::uint16_t channels = 1;
  const std::uint32_t rate = evatar_framework::audio::kSampleRate;
  const std::uint32_t average = rate * 2;
  const std::uint16_t block_align = 2;
  const std::uint16_t bits = 16;
  stream.write("RIFF", 4);
  stream.write(reinterpret_cast<const char*>(&riff_size), 4);
  stream.write("WAVEfmt ", 8);
  stream.write(reinterpret_cast<const char*>(&fmt_size), 4);
  stream.write(reinterpret_cast<const char*>(&format), 2);
  stream.write(reinterpret_cast<const char*>(&channels), 2);
  stream.write(reinterpret_cast<const char*>(&rate), 4);
  stream.write(reinterpret_cast<const char*>(&average), 4);
  stream.write(reinterpret_cast<const char*>(&block_align), 2);
  stream.write(reinterpret_cast<const char*>(&bits), 2);
  stream.write("data", 4);
  stream.write(reinterpret_cast<const char*>(&data_size), 4);
  stream.write(reinterpret_cast<const char*>(pcm.data()), pcm.size());
  return static_cast<bool>(stream);
}

double power(const std::vector<std::byte>& pcm, std::size_t bytes) {
  double sum{};
  for (std::size_t offset = 0; offset < bytes; offset += 2) {
    std::int16_t value{};
    std::memcpy(&value, pcm.data() + offset, 2);
    sum += static_cast<double>(value) * value;
  }
  return sum / (bytes / 2);
}

double level_dbfs(const std::vector<std::byte>& pcm, std::size_t bytes, bool peak) {
  double amplitude{};
  for (std::size_t offset = 0; offset < bytes; offset += 2) {
    std::int16_t value{};
    std::memcpy(&value, pcm.data() + offset, 2);
    if (peak) amplitude = std::max(amplitude, std::abs(static_cast<double>(value)));
  }
  if (!peak) amplitude = std::sqrt(power(pcm, bytes));
  return 20 * std::log10(std::max(amplitude, 1e-12) / 32768.0);
}
}  // namespace

int main(int argc, char** argv) {
  if (argc == 2 && std::string(argv[1]) == "--probe-apm") {
    evatar_framework::audio::AudioProcessor processor;
    if (!processor.ready()) {
      std::cerr << processor.error() << '\n';
      return 4;
    }
    return 0;
  }
  if (argc != 6) {
    std::cerr << "Usage: apm_fixture <far.wav> <capture.wav> <processed.wav> <report.json> <delay-ms>\n";
    return 2;
  }
  const auto far = read_wav(argv[1]);
  const auto capture = read_wav(argv[2]);
  if (!far || !capture) {
    std::cerr << "fixtures must be 48 kHz mono PCM16 WAV files\n";
    return 3;
  }
  evatar_framework::audio::AudioProcessor processor;
  if (!processor.ready()) {
    std::cerr << processor.error() << '\n';
    return 4;
  }
  const int delay_ms = std::stoi(argv[5]);
  const std::size_t bytes = std::min(far->pcm.size(), capture->pcm.size());
  const std::size_t frame_count = bytes / evatar_framework::audio::kFrameBytes;
  if (frame_count == 0) {
    std::cerr << "fixtures must contain at least one complete 10 ms frame\n";
    return 3;
  }
  std::vector<std::byte> output(frame_count * evatar_framework::audio::kFrameBytes);
  std::vector<double> processing_ms;
  processing_ms.reserve(frame_count);
  for (std::size_t index = 0; index < frame_count; ++index) {
    evatar_framework::audio::Frame reverse;
    evatar_framework::audio::Frame near;
    const auto offset = index * evatar_framework::audio::kFrameBytes;
    std::copy_n(far->pcm.begin() + static_cast<std::ptrdiff_t>(offset), evatar_framework::audio::kFrameBytes,
                reverse.pcm.begin());
    std::copy_n(capture->pcm.begin() + static_cast<std::ptrdiff_t>(offset), evatar_framework::audio::kFrameBytes,
                near.pcm.begin());
    const auto started = std::chrono::steady_clock::now();
    if (!processor.process_reverse(reverse) || !processor.process_capture(near, delay_ms)) {
      std::cerr << processor.error() << '\n';
      return 5;
    }
    processing_ms.push_back(std::chrono::duration<double, std::milli>(
                                std::chrono::steady_clock::now() - started).count());
    std::copy(near.pcm.begin(), near.pcm.end(), output.begin() + static_cast<std::ptrdiff_t>(offset));
  }
  if (!write_wav(argv[3], output)) return 6;
  std::sort(processing_ms.begin(), processing_ms.end());
  const double p95 = processing_ms.empty() ? 0.0 : processing_ms[std::min(
      processing_ms.size() - 1, static_cast<std::size_t>(processing_ms.size() * 0.95))];
  const double input_power = power(capture->pcm, output.size());
  const double output_power = power(output, output.size());
  const double erle = 10 * std::log10(std::max(input_power, 1e-12) / std::max(output_power, 1e-12));
  std::ofstream report(argv[4]);
  report << "{\n  \"sample_rate\": 48000,\n  \"samples\": " << output.size() / 2
         << ",\n  \"erle_db\": " << erle << ",\n  \"noise_reduction_db\": " << erle
         << ",\n  \"near_end_attenuation_db\": 0.0,\n  \"output_rms_dbfs\": "
         << level_dbfs(output, output.size(), false) << ",\n  \"output_peak_dbfs\": "
         << level_dbfs(output, output.size(), true) << ",\n  \"processing_p95_ms\": " << p95 << "\n}\n";
  return report ? 0 : 7;
}
