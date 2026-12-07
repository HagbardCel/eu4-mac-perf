cmake_minimum_required(VERSION 3.25)
project(eu4_scientific_workbench LANGUAGES C CXX OBJCXX)

set(CMAKE_C_STANDARD 17)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_OBJCXX_STANDARD 20)

if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "" FORCE)
endif()

# The OpenGL backend as qualification executes it: every draw entry point is
# renamed so the trusted observer sees the submission.
add_library(eu4-gl-observed OBJECT renderer/gl/backend.c)
target_include_directories(eu4-gl-observed PUBLIC renderer)
target_compile_definitions(eu4-gl-observed PRIVATE
  glDrawArrays=eu4_observed_draw_arrays
  glDrawElements=eu4_observed_draw_elements)
target_compile_options(eu4-gl-observed PRIVATE -Wno-deprecated-declarations)

add_library(eu4-gl-observer OBJECT validation/gl_observer.mm
  tools/capture/gl_observation.c tools/capture/gl_serialize.mm)
target_include_directories(eu4-gl-observer PRIVATE renderer tools)
target_compile_options(eu4-gl-observer PRIVATE -Wno-deprecated-declarations
  $<$<COMPILE_LANGUAGE:OBJCXX>:-fobjc-arc>)

# Native original-process interception. It compiles the same observation source
# and the workload-validity authority; only the control adapter differs.
add_library(eu4-gl-capture SHARED tools/capture/gl_observation.c
  tools/capture/gl_serialize.mm tools/capture/gl_interpose.mm
  renderer/workload.mm)
target_include_directories(eu4-gl-capture PRIVATE renderer tools)
target_compile_options(eu4-gl-capture PRIVATE -Wno-deprecated-declarations
  -Wall $<$<COMPILE_LANGUAGE:OBJCXX>:-fobjc-arc>)
target_link_libraries(eu4-gl-capture PRIVATE "-framework OpenGL"
  "-framework AppKit" "-framework Foundation")

# One execution path: the development hosts are the trusted hosts, linked with
# the same observer and adapters the independent qualifier compiles.
add_executable(eu4-gl-host validation/host.mm renderer/workload.mm
  renderer/adapter_gl.mm $<TARGET_OBJECTS:eu4-gl-observed>
  $<TARGET_OBJECTS:eu4-gl-observer>)
target_compile_definitions(eu4-gl-host PRIVATE EU4_HOST_GL)
add_executable(eu4-metal-host validation/host.mm renderer/workload.mm
  renderer/adapter_metal.mm renderer/metal/backend.mm
  renderer/engine/gfx_set_constant_buffer.cpp
  renderer/engine/gfx_draw.cpp)
target_compile_definitions(eu4-metal-host PRIVATE EU4_HOST_METAL)
foreach(target eu4-gl-host eu4-metal-host)
  target_include_directories(${target} PRIVATE renderer)
  target_compile_options(${target} PRIVATE
    $<$<COMPILE_LANGUAGE:OBJCXX>:-fobjc-arc>
    -Wno-deprecated-declarations -Wall)
  target_link_libraries(${target} PRIVATE "-framework Foundation")
endforeach()
target_link_libraries(eu4-gl-host PRIVATE "-framework OpenGL")
target_link_libraries(eu4-metal-host PRIVATE "-framework Metal")

# Native control that builds the typed workload without the serialized loader.
add_executable(eu4-window-probe tools/window_probe.mm)
target_link_libraries(eu4-window-probe PRIVATE "-framework AppKit" "-framework CoreGraphics" "-framework Foundation")

add_executable(eu4-direct-workload tests/direct_workload.mm renderer/workload.mm
  renderer/adapter_gl.mm renderer/adapter_metal.mm renderer/gl/backend.c
  renderer/metal/backend.mm renderer/engine/gfx_set_constant_buffer.cpp
  renderer/engine/gfx_draw.cpp $<TARGET_OBJECTS:eu4-gl-observer>)
target_include_directories(eu4-direct-workload PRIVATE renderer)
target_compile_options(eu4-direct-workload PRIVATE
  -fobjc-arc -Wno-deprecated-declarations -Wall)
target_link_libraries(eu4-direct-workload PRIVATE "-framework AppKit" "-framework OpenGL" "-framework Metal" "-framework Foundation")

# Trusted host for one reconstructed engine function.
add_executable(eu4-function-host
  validation/function_host.cpp
  renderer/engine/function_adapters.cpp
  renderer/engine/gfx_set_constant_buffer.cpp
  renderer/engine/gfx_force_wireframe.cpp)
target_include_directories(eu4-function-host PRIVATE renderer)
target_compile_options(eu4-function-host PRIVATE
  -Wall -Wextra -Werror -fsanitize=undefined -fno-sanitize-recover=all)
target_link_options(eu4-function-host PRIVATE
  -fsanitize=undefined -fno-sanitize-recover=all)

# Bounded exclusive-Metal live dylib (E.3a): injected x86-64 code for the
# pinned executable under Rosetta. One backend owner per live session: the
# shim, the live adapter and the pure-C++ init seam over the incremental
# Metal backend and the workload contract.
add_library(eu4-metal-live SHARED
  renderer/live/eu4_metal_live.mm
  renderer/live/metal_live_adapter.mm
  renderer/engine/gfx_init_metal.cpp
  renderer/metal/backend.mm
  renderer/workload.mm)
target_include_directories(eu4-metal-live PRIVATE renderer)
target_compile_options(eu4-metal-live PRIVATE
  $<$<COMPILE_LANGUAGE:OBJCXX>:-fobjc-arc> -Wno-deprecated-declarations -Wall)
set_target_properties(eu4-metal-live PROPERTIES OSX_ARCHITECTURES x86_64)
target_link_libraries(eu4-metal-live PRIVATE
  "-framework AppKit" "-framework Metal" "-framework QuartzCore"
  "-framework OpenGL" "-framework Foundation")

# E.3a host controls: the same shim, adapter and init seam compiled for the
# host architecture. tests/test_live.py drives it; the live dylib target
# above is the only x86-64 artifact.
add_executable(eu4-live-host validation/live_host.mm
  renderer/live/eu4_metal_live.mm
  renderer/live/metal_live_adapter.mm
  renderer/engine/gfx_init_metal.cpp
  renderer/metal/backend.mm
  renderer/workload.mm)
target_include_directories(eu4-live-host PRIVATE renderer)
target_compile_options(eu4-live-host PRIVATE
  $<$<COMPILE_LANGUAGE:OBJCXX>:-fobjc-arc> -Wno-deprecated-declarations -Wall)
target_link_libraries(eu4-live-host PRIVATE
  "-framework AppKit" "-framework Metal" "-framework QuartzCore"
  "-framework OpenGL" "-framework Foundation")
