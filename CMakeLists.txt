cmake_minimum_required(VERSION 3.23)

# vcpkg reads manifest features when project() loads the toolchain.
option(CHAMPIONS_BUILD_TESTS "Build native SDK smoke tests" OFF)
if(NOT CHAMPIONS_BUILD_TESTS MATCHES "^(ON|OFF)$")
    message(FATAL_ERROR "CHAMPIONS_BUILD_TESTS must be ON or OFF")
endif()
if(CHAMPIONS_BUILD_TESTS)
    list(APPEND VCPKG_MANIFEST_FEATURES tests)
endif()

project(ChampionsBattleSDK LANGUAGES CXX)

include(GNUInstallDirs)
set(CMAKE_CXX_EXTENSIONS OFF)
if(NOT "cxx_std_20" IN_LIST CMAKE_CXX_COMPILE_FEATURES)
    message(FATAL_ERROR "Champions Battle SDK requires a C++20 compiler")
endif()

option(CHAMPIONS_BUILD_BATCH "Include the Batch module" OFF)
if(NOT CHAMPIONS_BUILD_BATCH MATCHES "^(ON|OFF)$")
    message(FATAL_ERROR "CHAMPIONS_BUILD_BATCH must be ON or OFF")
endif()

add_library(champions-sdk STATIC cmake/check.cpp)
add_library(Champions::sdk ALIAS champions-sdk)
set_target_properties(champions-sdk PROPERTIES EXPORT_NAME sdk)
target_compile_features(champions-sdk PUBLIC cxx_std_20)
target_include_directories(champions-sdk PRIVATE modules/champions-sdk/src)
configure_file(cmake/build.hpp.in generated/champions/build.hpp)
set(CHAMPIONS_ANDROID_API "${CMAKE_SYSTEM_VERSION}")
if(ANDROID AND CMAKE_SYSTEM_VERSION STREQUAL "1" AND DEFINED ANDROID_PLATFORM_LEVEL)
    set(CHAMPIONS_ANDROID_API "${ANDROID_PLATFORM_LEVEL}")
endif()
configure_file(cmake/native-build-info.txt.in generated/native-build-info.txt @ONLY)
target_sources(champions-sdk PUBLIC FILE_SET HEADERS
    BASE_DIRS "${CMAKE_CURRENT_BINARY_DIR}/generated"
    FILES "${CMAKE_CURRENT_BINARY_DIR}/generated/champions/build.hpp")

# Compile each empty module until it has its own translation units.
function(champions_module name)
    set(target champions-${name})
    add_library(${target} OBJECT cmake/check.cpp)
    target_compile_features(${target} PRIVATE cxx_std_20)
    target_include_directories(${target}
        PUBLIC modules/${target}/include
        PRIVATE modules/${target}/src)
    foreach(dep IN LISTS ARGN)
        target_link_libraries(${target} PRIVATE champions-${dep})
    endforeach()
    target_sources(champions-sdk PRIVATE $<TARGET_OBJECTS:${target}>)
endfunction()

champions_module(core)
target_sources(champions-core PRIVATE modules/champions-core/src/frame.cpp)
champions_module(domain core)
champions_module(vision core)
champions_module(layouts core vision)
champions_module(ocr core vision)
champions_module(extractors domain layouts vision ocr)
champions_module(parser domain)
champions_module(exporters domain)
champions_module(live core extractors parser)
set(sdk_dependencies core domain live exporters)
if(CHAMPIONS_BUILD_BATCH)
    champions_module(batch core extractors parser)
    list(APPEND sdk_dependencies batch)
endif()
foreach(dep IN LISTS sdk_dependencies)
    target_include_directories(champions-sdk PRIVATE
        "$<TARGET_PROPERTY:champions-${dep},INTERFACE_INCLUDE_DIRECTORIES>")
endforeach()

install(TARGETS champions-sdk EXPORT ChampionsTargets
    ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR}
    FILE_SET HEADERS DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})
install(EXPORT ChampionsTargets NAMESPACE Champions::
    FILE ChampionsBattleSDKConfig.cmake
    DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/ChampionsBattleSDK)

if(CHAMPIONS_BUILD_TESTS)
    if(CMAKE_CROSSCOMPILING)
        message(FATAL_ERROR "CHAMPIONS_BUILD_TESTS requires a native build")
    endif()
    enable_testing()
    add_subdirectory(tests)
endif()
