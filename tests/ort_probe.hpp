#pragma once

#include <onnxruntime_cxx_api.h>

#include <chrono>
#include <cstdint>
#include <stdexcept>

#if defined(_WIN64) && defined(_M_X64)
#include <windows.h>

#include <psapi.h>
#elif defined(__ANDROID__) && defined(__aarch64__)
#include <sys/resource.h>
#else
#error "This probe requires Windows x64 or Android ARM64"
#endif

namespace probe {
using Clock = std::chrono::steady_clock;
#ifdef _WIN64
constexpr auto target = "windows-x64";
inline uint64_t peak_bytes() {
    PROCESS_MEMORY_COUNTERS counters{};
    if (!GetProcessMemoryInfo(GetCurrentProcess(), &counters, sizeof(counters))) {
        throw std::runtime_error("working set unavailable");
    }
    return counters.PeakWorkingSetSize;
}
#else
constexpr auto target = "android-arm64";
inline uint64_t peak_bytes() {
    rusage usage{};
    if (getrusage(RUSAGE_SELF, &usage) != 0 || usage.ru_maxrss <= 0) {
        throw std::runtime_error("peak RSS unavailable");
    }
    return static_cast<uint64_t>(usage.ru_maxrss) * 1024;
}
#endif

inline int64_t elapsed(Clock::time_point start) {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start).count();
}

template <typename Action> void expect_error(Action action, OrtErrorCode code, const char *test) {
    try {
        action();
    } catch (const Ort::Exception &error) {
        if (error.GetOrtErrorCode() == code) {
            return;
        }
        throw;
    }
    throw std::runtime_error(test);
}
} // namespace probe
