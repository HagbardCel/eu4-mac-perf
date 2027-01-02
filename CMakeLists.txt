cmake_minimum_required(VERSION 3.25)
project(eu4_scientific_workbench LANGUAGES C CXX OBJCXX)

set(CMAKE_C_STANDARD 17)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_OBJCXX_STANDARD 20)

if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "" FORCE)
endif()

if(NOT DEFINED EU4_SHADER_DEPS_PREFIX OR EU4_SHADER_DEPS_PREFIX STREQUAL "")
  if(DEFINED ENV{EU4_SHADER_DEPS_PREFIX} AND NOT "$ENV{EU4_SHADER_DEPS_PREFIX}" STREQUAL "")
    set(EU4_SHADER_DEPS_PREFIX "$ENV{EU4_SHADER_DEPS_PREFIX}" CACHE PATH "Universal static glslang/SPIRV-Cross prefix")
  elseif(EXISTS "$ENV{HOME}/.local/share/eu4-shader-deps/include")
    set(EU4_SHADER_DEPS_PREFIX "$ENV{HOME}/.local/share/eu4-shader-deps" CACHE PATH "Universal static glslang/SPIRV-Cross prefix")
  endif()
endif()
if(EU4_SHADER_DEPS_PREFIX AND EXISTS "${EU4_SHADER_DEPS_PREFIX}/include")
  list(PREPEND CMAKE_PREFIX_PATH "${EU4_SHADER_DEPS_PREFIX}")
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
  renderer/adapter_gl.mm renderer/gl/drawable.mm $<TARGET_OBJECTS:eu4-gl-observed>
  $<TARGET_OBJECTS:eu4-gl-observer>)
target_compile_definitions(eu4-gl-host PRIVATE EU4_HOST_GL)
add_executable(eu4-metal-host validation/host.mm renderer/workload.mm
  renderer/adapter_metal.mm renderer/adapter_metal_common.mm renderer/metal/backend.mm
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
target_link_libraries(eu4-gl-host PRIVATE "-framework AppKit" "-framework OpenGL")
target_link_libraries(eu4-metal-host PRIVATE "-framework Metal")

# Native control that builds the typed workload without the serialized loader.
add_executable(eu4-window-probe tools/window_probe.mm)
target_link_libraries(eu4-window-probe PRIVATE "-framework AppKit" "-framework CoreGraphics" "-framework Foundation")

add_executable(eu4-direct-workload tests/direct_workload.mm renderer/workload.mm
  renderer/adapter_gl.mm renderer/gl/drawable.mm renderer/adapter_metal.mm renderer/adapter_metal_common.mm renderer/gl/backend.c
  renderer/metal/backend.mm renderer/engine/gfx_set_constant_buffer.cpp
  renderer/engine/gfx_draw.cpp renderer/engine/gfx_set_vertex_buffers.cpp
  $<TARGET_OBJECTS:eu4-gl-observer>)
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

# Bounded exclusive-Metal live dylib (E.3a) and its host-control suite share
# one maintained source and framework list while keeping x86_64 isolated.
set(EU4_LIVE_SOURCES
  renderer/live/eu4_metal_live.mm
  renderer/live/live_patch.cpp
  renderer/live/metal_live_adapter.mm
  renderer/metal/shader_translate.mm
  renderer/adapter_metal_common.mm
  renderer/engine/gfx_init_metal.cpp
  renderer/engine/gfx_state.cpp
  renderer/engine/gfx_clear.cpp
  renderer/engine/gfx_draw.cpp
  renderer/engine/gfx_set_depth_state.cpp
  renderer/engine/gfx_set_shader.cpp
  renderer/engine/gfx_set_textures.cpp
  renderer/engine/gfx_set_vertex_buffers.cpp
  renderer/metal/backend.mm
  renderer/workload.mm)

add_library(eu4-metal-live SHARED ${EU4_LIVE_SOURCES})
set_target_properties(eu4-metal-live PROPERTIES OSX_ARCHITECTURES x86_64)
target_link_options(eu4-metal-live PRIVATE
  -Wl,-map,${CMAKE_CURRENT_BINARY_DIR}/eu4-metal-live.map)

add_executable(eu4-live-host validation/live_host.mm validation/shadow_controls.mm ${EU4_LIVE_SOURCES}
  renderer/live/eu4_gl_live.cpp renderer/live/gl_live_install.cpp
  renderer/live/eu4_gl_shadow.cpp renderer/live/gl_shadow_sites.cpp
  renderer/live/gl_shadow_candidate.cpp renderer/live/shadow_core.cpp
  renderer/gl/drawable.mm
  tools/capture/gl_observation.c tools/capture/gl_serialize.mm
  validation/recorder_probes.mm)
target_compile_definitions(eu4-live-host PRIVATE EU4_LIVE_TESTING)
target_compile_options(eu4-live-host PRIVATE -fvisibility=hidden)
target_link_options(eu4-live-host PRIVATE
  "-Wl,-unexported_symbol,_eu4_gl_live_present"
  "-Wl,-unexported_symbol,_eu4_gl_live_resolve")

# Native LLDB observer control: a host whose stub entry is patched by an
# inserted fixture, exercised by the maintained trace script x86-64 only.
set(EU4_TRACE_CONTROL_SOURCES validation/trace_host.cpp)
foreach(variant "" "-debug")
  add_executable(eu4-trace-host${variant} ${EU4_TRACE_CONTROL_SOURCES})
  target_compile_definitions(eu4-trace-host${variant} PRIVATE EU4_TRACE_HOST_RVA)
  if(variant)
    target_compile_options(eu4-trace-host${variant} PRIVATE -O0 -g)
  endif()
  target_link_options(eu4-trace-host${variant} PRIVATE -Wl,-export_dynamic)
  set_target_properties(eu4-trace-host${variant} PROPERTIES OSX_ARCHITECTURES x86_64)
  add_library(eu4-trace-fixture${variant} SHARED validation/trace_fixture.cpp
    renderer/live/live_patch.cpp)
  target_include_directories(eu4-trace-fixture${variant} PRIVATE renderer tools)
  if(variant)
    target_compile_options(eu4-trace-fixture${variant} PRIVATE -O0 -g)
  endif()
  set_target_properties(eu4-trace-fixture${variant} PROPERTIES OSX_ARCHITECTURES x86_64)
endforeach()
add_library(eu4-trace-display SHARED validation/trace_display.cpp)
set_target_properties(eu4-trace-display PROPERTIES OSX_ARCHITECTURES x86_64)

# The shadow that runs a candidate beside the original; the candidate is G or M.
set(EU4_SHADOW_SOURCES
  renderer/live/gl_live_install.cpp renderer/live/eu4_gl_shadow.cpp
  renderer/live/gl_shadow_sites.cpp renderer/live/shadow_core.cpp)

# Live reconstructed OpenGL entries, the shared patcher and state helpers.
set(EU4_GL_LIVE_SOURCES
  renderer/live/eu4_gl_live.cpp renderer/live/gl_shadow_candidate.cpp ${EU4_SHADOW_SOURCES}
  renderer/live/live_patch.cpp
  renderer/engine/gfx_state.cpp
  renderer/engine/gfx_set_depth_state.cpp
  renderer/engine/gfx_set_shader.cpp
  renderer/engine/gfx_set_textures.cpp
  renderer/engine/gfx_set_vertex_buffers.cpp
  renderer/gl/drawable.mm)
add_library(eu4-gl-live SHARED ${EU4_GL_LIVE_SOURCES})
# The replay control decides itself which body the candidate has for one function.
add_library(eu4-gl-live-control SHARED ${EU4_GL_LIVE_SOURCES}
  validation/scenario_bodies.cpp)
foreach(target eu4-gl-live eu4-gl-live-control)
  set_target_properties(${target} PROPERTIES OSX_ARCHITECTURES x86_64)
  target_include_directories(${target} PRIVATE renderer tools)
  target_compile_options(${target} PRIVATE
    $<$<COMPILE_LANGUAGE:OBJCXX>:-fobjc-arc> -Wall -Wno-deprecated-declarations)
  target_link_libraries(${target} PRIVATE
    "-framework AppKit" "-framework OpenGL" "-framework Foundation")
endforeach()
target_link_options(eu4-gl-live PRIVATE
  -Wl,-map,${CMAKE_CURRENT_BINARY_DIR}/eu4-gl-live.map)

# The same shadow with the Metal bodies as its candidate.
add_library(eu4-metal-shadow SHARED ${EU4_LIVE_SOURCES} ${EU4_SHADOW_SOURCES}
  renderer/live/metal_shadow_candidate.mm)
set_target_properties(eu4-metal-shadow PROPERTIES OSX_ARCHITECTURES x86_64)
target_compile_definitions(eu4-metal-shadow PRIVATE EU4_METAL_SHADOW)

# Offline replay of a recorded shadow scenario. Without ASLR its reserve covers
# the recorded executable's fixed addresses.
add_executable(eu4-scenario-host validation/scenario_host.mm renderer/gl/drawable.mm)
set_target_properties(eu4-scenario-host PROPERTIES OSX_ARCHITECTURES x86_64
  ENABLE_EXPORTS ON)
target_include_directories(eu4-scenario-host PRIVATE renderer tools)
target_compile_options(eu4-scenario-host PRIVATE
  $<$<COMPILE_LANGUAGE:OBJCXX>:-fobjc-arc> -Wall -Wno-deprecated-declarations)
target_link_options(eu4-scenario-host PRIVATE -Wl,-no_pie)
target_link_libraries(eu4-scenario-host PRIVATE
  "-framework AppKit" "-framework OpenGL" "-framework Foundation")

foreach(target eu4-metal-live eu4-metal-shadow eu4-live-host)
  target_include_directories(${target} PRIVATE renderer tools)
  target_compile_options(${target} PRIVATE
    $<$<COMPILE_LANGUAGE:OBJCXX>:-fobjc-arc> -Wno-deprecated-declarations -Wall)
  target_link_libraries(${target} PRIVATE
    "-framework AppKit" "-framework Metal" "-framework QuartzCore"
    "-framework OpenGL" "-framework Foundation")
  if(NOT EXISTS "${EU4_SHADER_DEPS_PREFIX}/lib/libglslang.a")
    message(FATAL_ERROR
      "EU4_SHADER_DEPS_PREFIX (${EU4_SHADER_DEPS_PREFIX}) is missing static "
      "glslang/SPIRV-Cross libraries required for ${target}")
  endif()
  target_include_directories(${target} PRIVATE
    "${EU4_SHADER_DEPS_PREFIX}/include")
  target_link_libraries(${target} PRIVATE
    "${EU4_SHADER_DEPS_PREFIX}/lib/libspirv-cross-msl.a"
    "${EU4_SHADER_DEPS_PREFIX}/lib/libspirv-cross-glsl.a"
    "${EU4_SHADER_DEPS_PREFIX}/lib/libspirv-cross-core.a"
    "${EU4_SHADER_DEPS_PREFIX}/lib/libspirv-cross-reflect.a"
    "${EU4_SHADER_DEPS_PREFIX}/lib/libspirv-cross-util.a"
    "${EU4_SHADER_DEPS_PREFIX}/lib/libglslang.a"
    "${EU4_SHADER_DEPS_PREFIX}/lib/libSPIRV.a"
    "${EU4_SHADER_DEPS_PREFIX}/lib/libMachineIndependent.a"
    "${EU4_SHADER_DEPS_PREFIX}/lib/libOSDependent.a"
    "${EU4_SHADER_DEPS_PREFIX}/lib/libGenericCodeGen.a"
    "${EU4_SHADER_DEPS_PREFIX}/lib/libglslang-default-resource-limits.a")
endforeach()
