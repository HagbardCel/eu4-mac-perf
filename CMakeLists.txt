cmake_minimum_required(VERSION 3.25)
project(eu4_scientific_workbench LANGUAGES C CXX OBJCXX)

set(CMAKE_C_STANDARD 17)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_OBJCXX_STANDARD 20)

if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "" FORCE)
endif()

# Shared foundation of the maintained implementation.
set(EU4_RENDERER_SOURCES
  renderer/workload.mm
  renderer/adapter_gl.mm
  renderer/adapter_metal.mm
  renderer/gl/backend.c
  renderer/metal/backend.mm
)

add_executable(eu4-replay renderer/replay.mm ${EU4_RENDERER_SOURCES})
target_include_directories(eu4-replay PRIVATE renderer)
target_compile_options(eu4-replay PRIVATE
  $<$<COMPILE_LANGUAGE:OBJCXX>:-fobjc-arc>
  $<$<COMPILE_LANGUAGE:C,CXX,OBJCXX>:-Wno-deprecated-declarations>
  $<$<COMPILE_LANGUAGE:C,CXX,OBJCXX>:-Wall>
)
target_link_libraries(eu4-replay PRIVATE
  "-framework OpenGL" "-framework Metal" "-framework Foundation")

# Native control that builds the typed workload without the serialized loader.
add_executable(eu4-direct-workload
  tests/direct_workload.mm
  renderer/workload.mm
  renderer/adapter_gl.mm
  renderer/gl/backend.c)
target_include_directories(eu4-direct-workload PRIVATE renderer)
target_compile_options(eu4-direct-workload PRIVATE
  -fobjc-arc -Wno-deprecated-declarations -Wall)
target_link_libraries(eu4-direct-workload PRIVATE
  "-framework OpenGL" "-framework Foundation")

# Trusted host for one reconstructed engine function.
add_executable(eu4-function-host
  validation/function_host.cpp
  renderer/engine/gfx_set_constant_buffer.cpp)
target_include_directories(eu4-function-host PRIVATE renderer)
target_compile_options(eu4-function-host PRIVATE
  -Wall -Wextra -Werror -fsanitize=undefined -fno-sanitize-recover=all)
target_link_options(eu4-function-host PRIVATE
  -fsanitize=undefined -fno-sanitize-recover=all)
