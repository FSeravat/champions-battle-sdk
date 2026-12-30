#include <champions/core/frame.hpp>
#include <gtest/gtest.h>

#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <type_traits>

namespace champions::core {
namespace {

static_assert(std::is_same_v<decltype(FramePlane::data), const std::byte *>);

TEST(Frame, EmptyHasNoPlanesOrImpliedTimeOrRotation) {
    const Frame frame;
    EXPECT_EQ(frame.width_pixels, 0u);
    EXPECT_EQ(frame.height_pixels, 0u);
    EXPECT_FALSE(frame.timestamp_ms.has_value());
    EXPECT_EQ(frame.orientation, Orientation::unknown);
    EXPECT_EQ(frame.plane_count, 0u);
    EXPECT_EQ(frame.plane(0), nullptr);
    EXPECT_EQ(frame.planes[0].data, nullptr);
    EXPECT_EQ(frame.planes[0].size_bytes, 0u);
}

TEST(Frame, CopyKeepsIndependentDescriptorsAndBorrowsTheSameStorage) {
    std::array<std::byte, 10> full{std::byte{1}};
    std::array<std::byte, 4> half{};
    {
        Frame source{.width_pixels = 4,
                     .height_pixels = 2,
                     .timestamp_ms = 0,
                     .orientation = Orientation::rotate_90,
                     .plane_count = 2};
        source.planes[0] = {full.data(), full.size(), 4, 2, 6, 1};
        source.planes[1] = {half.data(), half.size(), 2, 1, 4, 2};
        const Frame copy = source;
        source = {};

        EXPECT_EQ(copy.width_pixels, 4u);
        EXPECT_EQ(copy.height_pixels, 2u);
        EXPECT_EQ(copy.timestamp_ms, 0);
        EXPECT_EQ(copy.orientation, Orientation::rotate_90);
        ASSERT_NE(copy.plane(0), nullptr);
        EXPECT_EQ(copy.plane(0)->data, full.data());
        EXPECT_EQ(copy.plane(0)->size_bytes, 10u);
        EXPECT_EQ(copy.plane(0)->row_stride_bytes, 6u);
        ASSERT_NE(copy.plane(1), nullptr);
        EXPECT_EQ(copy.plane(1)->data, half.data());
        EXPECT_EQ(copy.plane(1)->width_samples, 2u);
        EXPECT_EQ(copy.plane(1)->height_samples, 1u);
        EXPECT_EQ(copy.plane(1)->pixel_stride_bytes, 2u);
        EXPECT_EQ(copy.plane(2), nullptr);
    }
    EXPECT_EQ(full[0], std::byte{1});
}

TEST(Frame, PlaneLookupRejectsOutOfRangeAndExcessCounts) {
    Frame frame{.plane_count = Frame::max_planes};
    EXPECT_EQ(frame.plane(Frame::max_planes - 1), &frame.planes.back());
    EXPECT_EQ(frame.plane(Frame::max_planes), nullptr);
    EXPECT_EQ(frame.plane(std::numeric_limits<std::size_t>::max()), nullptr);
    ++frame.plane_count;
    EXPECT_EQ(frame.plane(0), nullptr);
}

TEST(Frame, PreservesMalformedAndBoundaryMetadataWithoutPixelAccess) {
    constexpr auto largest = std::numeric_limits<std::size_t>::max();
    Frame frame{.width_pixels = std::numeric_limits<std::uint32_t>::max(),
                .timestamp_ms = -1,
                .plane_count = 1};
    frame.planes[0] = {nullptr, 1, 1, 2, largest, 1};
    EXPECT_EQ(frame.width_pixels, std::numeric_limits<std::uint32_t>::max());
    EXPECT_EQ(frame.height_pixels, 0u);
    ASSERT_NE(frame.plane(0), nullptr);
    EXPECT_EQ(frame.plane(0)->data, nullptr);
    EXPECT_EQ(frame.plane(0)->size_bytes, 1u);
    EXPECT_EQ(frame.plane(0)->row_stride_bytes, largest);
    EXPECT_EQ(frame.timestamp_ms, -1);
    frame.timestamp_ms = std::numeric_limits<std::int64_t>::max();
    EXPECT_EQ(frame.timestamp_ms, std::numeric_limits<std::int64_t>::max());
}

} // namespace
} // namespace champions::core
