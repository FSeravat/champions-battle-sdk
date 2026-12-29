#include <champions/build.hpp>
#include <span>

static_assert(CHAMPIONS_BUILD_BATCH == EXPECT_BATCH);
static_assert(std::span<int>{}.empty());
