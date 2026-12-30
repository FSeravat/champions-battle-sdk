#include <champions/core/frame.hpp>

#include <type_traits>

namespace champions::core {

static_assert(std::is_trivially_copyable_v<Frame>);
static_assert(std::is_nothrow_default_constructible_v<Frame>);
static_assert(Frame{}.plane(0) == nullptr);

} // namespace champions::core
