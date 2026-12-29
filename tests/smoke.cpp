#include <champions/build.hpp>
#include <gtest/gtest.h>

TEST(SdkBuild, LiveTargetIsPresent) { EXPECT_EQ(HAS_LIVE_TARGET, 1); }

TEST(SdkBuild, BatchMatchesTarget) { EXPECT_EQ(CHAMPIONS_BUILD_BATCH, HAS_BATCH_TARGET); }
