#pragma once

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <fstream>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <set>
#include <string>
#include <thread>
#include <utility>

#include "json.hpp"

namespace atlas {

// Reads process start time (field 22 of /proc/<pid>/stat) to distinguish PID reuse.
inline uint64_t proc_start_time(int pid) {
  std::ifstream f("/proc/" + std::to_string(pid) + "/stat");
  if (!f) return 0;
  std::string line;
  std::getline(f, line);
  size_t rparen = line.rfind(')');
  if (rparen == std::string::npos || rparen + 2 >= line.size()) return 0;
  size_t pos = rparen + 2;
  // Field 3 starts right after ") ". Field 22 is index 19 (0-based from field 3).
  int field = 3;
  while (pos < line.size() && field < 22) {
    if (line[pos] == ' ') ++field;
    ++pos;
  }
  if (field != 22 || pos >= line.size()) return 0;
  uint64_t val = 0;
  while (pos < line.size() && line[pos] >= '0' && line[pos] <= '9') {
    val = val * 10 + static_cast<uint64_t>(line[pos] - '0');
    ++pos;
  }
  return val;
}

struct RequestBudget {
  std::chrono::steady_clock::time_point started = std::chrono::steady_clock::now();
  std::chrono::steady_clock::time_point deadline = started;
  std::shared_ptr<std::atomic<bool>> cancelled = std::make_shared<std::atomic<bool>>(false);

  static RequestBudget for_duration(
      std::chrono::milliseconds duration,
      std::shared_ptr<std::atomic<bool>> cancel = std::make_shared<std::atomic<bool>>(false)) {
    auto now = std::chrono::steady_clock::now();
    return RequestBudget{now, now + duration,
                         cancel ? std::move(cancel) : std::make_shared<std::atomic<bool>>(false)};
  }

  bool expired() const {
    return (cancelled && cancelled->load(std::memory_order_acquire)) ||
           std::chrono::steady_clock::now() >= deadline;
  }

  int remaining_ms() const {
    if (cancelled && cancelled->load(std::memory_order_acquire)) return 0;
    auto now = std::chrono::steady_clock::now();
    if (now >= deadline) return 0;
    return static_cast<int>(
        std::chrono::duration_cast<std::chrono::milliseconds>(deadline - now).count());
  }
};

struct WorkerOutcome {
  Json reply;
  // Optional state commit run on the caller thread ONLY when the request completed in time.
  std::function<void()> commit;
};

// Per-(pid, start_time) request gate matching contract.md:
// - 3.0 s internal request budget + 0.25 s grace before answering `automation_failed`
// - Immediate `app_not_responding` while a hung worker holds that process's slot
// - Timed-out workers never commit state changes and never block other PIDs.
class PidWorkerPool {
 public:
  explicit PidWorkerPool(std::chrono::milliseconds budget = std::chrono::milliseconds(3000),
                         std::chrono::milliseconds grace = std::chrono::milliseconds(250))
      : budget_(budget), grace_(grace) {}

  Json run(int pid, uint64_t start_time, std::function<WorkerOutcome(const RequestBudget&)> work) {
    using Key = std::pair<int, uint64_t>;
    Key key{pid, start_time};

    {
      std::lock_guard<std::mutex> lock(mu_);
      if (busy_.count(key)) {
        return error_reply("app_not_responding");
      }
      busy_.insert(key);
    }

    struct Shared {
      std::mutex m;
      std::condition_variable cv;
      bool done = false;
      WorkerOutcome outcome;
    };
    auto shared = std::make_shared<Shared>();
    auto cancelled = std::make_shared<std::atomic<bool>>(false);
    auto now = std::chrono::steady_clock::now();
    RequestBudget rb{now, now + budget_, cancelled};

    std::thread([this, key, shared, rb, work = std::move(work)]() mutable {
      WorkerOutcome res;
      try {
        res = work(rb);
      } catch (...) {
        res.reply = error_reply("automation_failed");
      }
      {
        std::lock_guard<std::mutex> lk(shared->m);
        shared->outcome = std::move(res);
        shared->done = true;
      }
      shared->cv.notify_one();
      {
        std::lock_guard<std::mutex> lock(mu_);
        busy_.erase(key);
      }
    }).detach();

    std::unique_lock<std::mutex> lk(shared->m);
    bool finished = shared->cv.wait_until(lk, now + budget_ + grace_, [&] { return shared->done; });
    if (!finished) {
      cancelled->store(true, std::memory_order_release);
      return error_reply("automation_failed");
    }
    if (shared->outcome.commit) {
      shared->outcome.commit();
    }
    return shared->outcome.reply;
  }

  bool is_busy(int pid, uint64_t start_time) {
    std::lock_guard<std::mutex> lock(mu_);
    return busy_.count({pid, start_time}) > 0;
  }

 private:
  std::chrono::milliseconds budget_;
  std::chrono::milliseconds grace_;
  std::mutex mu_;
  std::set<std::pair<int, uint64_t>> busy_;
};

}  // namespace atlas
