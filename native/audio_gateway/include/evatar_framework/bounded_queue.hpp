#pragma once

#include <cstddef>
#include <mutex>
#include <optional>
#include <stdexcept>
#include <vector>

namespace evatar_framework::audio {
template <typename T>
class BoundedQueue {
 public:
  explicit BoundedQueue(std::size_t capacity) : slots_(capacity) {
    if (capacity == 0) throw std::invalid_argument("queue capacity must be positive");
  }

  bool push_drop_oldest(T value) {
    std::lock_guard lock(mutex_);
    const bool dropped = size_ == slots_.size();
    if (dropped) {
      slots_[head_].reset();
      head_ = (head_ + 1) % slots_.size();
      --size_;
    }
    const auto tail = (head_ + size_) % slots_.size();
    slots_[tail].emplace(std::move(value));
    ++size_;
    return dropped;
  }
  std::optional<T> pop() {
    std::lock_guard lock(mutex_);
    if (size_ == 0) return std::nullopt;
    T value = std::move(*slots_[head_]);
    slots_[head_].reset();
    head_ = (head_ + 1) % slots_.size();
    --size_;
    return value;
  }
  void clear() {
    std::lock_guard lock(mutex_);
    for (auto& slot : slots_) slot.reset();
    head_ = 0;
    size_ = 0;
  }
  [[nodiscard]] std::size_t size() const {
    std::lock_guard lock(mutex_);
    return size_;
  }

 private:
  mutable std::mutex mutex_;
  std::vector<std::optional<T>> slots_;
  std::size_t head_{};
  std::size_t size_{};
};
}  // namespace evatar_framework::audio
