#include <span>

static_assert(std::span<const int>{}.empty());
