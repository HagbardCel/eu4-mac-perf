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
  renderer/gl/backend.c
  renderer/gl/context.c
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

# Trusted host for one reconstructed engine function.
add_executable(eu4-function-host validation/function_host.cpp)
target_link_libraries(eu4-function-host PRIVATE "-framework Security")
