cmake_minimum_required(VERSION 3.23)
project(ChampionsOpenCVProbe LANGUAGES CXX)

find_package(OpenCV 4.11.0 EXACT REQUIRED CONFIG COMPONENTS core imgproc
    PATHS "${OpenCV_DIR}" NO_DEFAULT_PATH)

if(ANDROID)
    if(NOT ANDROID_ABI STREQUAL "arm64-v8a" OR NOT ANDROID_PLATFORM_LEVEL EQUAL 24)
        message(FATAL_ERROR "Expected arm64-v8a at API 24")
    endif()
    if((OpenCV_SHARED AND NOT ANDROID_STL STREQUAL "c++_shared") OR
       (NOT OpenCV_SHARED AND NOT ANDROID_STL STREQUAL "c++_static"))
        message(FATAL_ERROR "Android libc++ must match the OpenCV linkage in this probe")
    endif()
elseif(NOT (WIN32 AND MSVC AND CMAKE_SIZEOF_VOID_P EQUAL 8))
    message(FATAL_ERROR "Expected MSVC x64 or Android ARM64")
endif()

add_executable(probe probe.cpp)
target_compile_features(probe PRIVATE cxx_std_20)
target_link_libraries(probe PRIVATE opencv_imgproc opencv_core)
install(TARGETS probe RUNTIME DESTINATION .)
if(OpenCV_SHARED)
    install(FILES "$<TARGET_FILE:opencv_core>" "$<TARGET_FILE:opencv_imgproc>" DESTINATION .)
    if(ANDROID)
        install(FILES "${CMAKE_SYSROOT}/usr/lib/aarch64-linux-android/libc++_shared.so"
                DESTINATION .)
    endif()
endif()
