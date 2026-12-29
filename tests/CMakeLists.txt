find_package(GTest 1.17.0 EXACT CONFIG REQUIRED)
include(GoogleTest)

add_executable(champions-smoke smoke.cpp)
target_link_libraries(champions-smoke PRIVATE Champions::sdk GTest::gtest_main)
target_compile_definitions(champions-smoke PRIVATE
    HAS_LIVE_TARGET=$<TARGET_EXISTS:champions-live>
    HAS_BATCH_TARGET=$<TARGET_EXISTS:champions-batch>)
gtest_discover_tests(champions-smoke DISCOVERY_MODE PRE_TEST PROPERTIES TIMEOUT 10)
