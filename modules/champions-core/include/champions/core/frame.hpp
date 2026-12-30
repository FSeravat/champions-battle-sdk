#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>

namespace champions::core {

// Clockwise rotation from stored pixels to upright display.
enum class Orientation : std::uint8_t { unknown, upright, rotate_90, rotate_180, rotate_270 };

// A read-only borrow starting at the first sample. Keep the declared extent separate
// from the pointer so even a malformed input can be described before validation.
struct FramePlane {
    const std::byte *data{};
    std::size_t size_bytes{};
    std::uint32_t width_samples{};
    std::uint32_t height_samples{};
    std::size_t row_stride_bytes{};
    std::size_t pixel_stride_bytes{};
};

// Unvalidated metadata in stored orientation. Copies borrow the same pixels.
struct Frame {
    static constexpr std::size_t max_planes = 4;

    std::uint32_t width_pixels{};
    std::uint32_t height_pixels{};
    std::optional<std::int64_t> timestamp_ms{}; // Elapsed media time, zero is present.
    Orientation orientation{Orientation::unknown};
    std::size_t plane_count{};
    std::array<FramePlane, max_planes> planes{};

    // Never expose a truncated layout when the declared count exceeds capacity.
    [[nodiscard]] constexpr const FramePlane *plane(std::size_t index) const noexcept {
        return plane_count <= planes.size() && index < plane_count ? &planes[index] : nullptr;
    }
};

} // namespace champions::core
