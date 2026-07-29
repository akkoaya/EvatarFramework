#include "evatar_framework/bounded_queue.hpp"
#include "evatar_framework/frame_assembler.hpp"
#include "evatar_framework/lifecycle.hpp"
#include "evatar_framework/protocol.hpp"

#include <cassert>
#include <chrono>
#include <vector>

int main() {
  using namespace evatar_framework::audio;
  static_assert(kProtocolVersion == 3);
  Frame input;
  input.stream_epoch = 4;
  input.flags = 5;
  input.sequence = 17;
  input.timestamp_ns = 123456789;
  const auto output = decode_frame(encode_frame(input));
  assert(output.stream_epoch == 4 && output.flags == 5 && output.sequence == 17 &&
         output.timestamp_ns == 123456789);

  BoundedQueue<int> queue(2);
  assert(!queue.push_drop_oldest(1));
  assert(!queue.push_drop_oldest(2));
  assert(queue.push_drop_oldest(3));
  assert(queue.pop().value() == 2);

  Lifecycle lifecycle;
  assert(lifecycle.next_retry() == std::chrono::milliseconds{250});
  for (int i = 0; i < 10; ++i) lifecycle.next_retry();
  assert(lifecycle.next_retry() == std::chrono::milliseconds{5000});
  lifecycle.recovered();
  assert(lifecycle.ready() && lifecycle.stream_epoch() == 1);

  FrameAssembler assembler;
  std::vector<std::byte> packet(kFrameBytes + 10, std::byte{0x2a});
  int emitted{};
  assembler.push(packet, false, 99, [&](Frame& frame) {
    ++emitted;
    assert(frame.timestamp_ns == 99 && frame.pcm.front() == std::byte{0x2a});
  });
  assert(emitted == 1 && assembler.pending_bytes() == 10);
  std::vector<std::byte> tail(kFrameBytes - 10, std::byte{0xff});
  assembler.push(tail, true, 100, [&](Frame& frame) {
    ++emitted;
    assert(frame.timestamp_ns == 100 && frame.pcm[10] == std::byte{});
  });
  assert(emitted == 2 && assembler.pending_bytes() == 0);
}
