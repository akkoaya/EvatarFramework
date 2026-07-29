cmake_minimum_required(VERSION 3.22)
project(evatar_framework_audio_gateway LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
option(EVATAR_FRAMEWORK_WITH_WEBRTC "Link the pinned official WebRTC AudioProcessing build" OFF)

add_library(evatar_framework_audio_contract STATIC
  src/apm_c_api.cpp
  src/audio_processor.cpp
  src/pipe_server.cpp
  src/protocol.cpp
  src/wasapi.cpp
)
target_include_directories(evatar_framework_audio_contract PUBLIC include)

add_executable(evatar_framework_audio_gateway main.cpp)
target_link_libraries(evatar_framework_audio_gateway PRIVATE evatar_framework_audio_contract)
target_compile_definitions(evatar_framework_audio_gateway PRIVATE UNICODE _UNICODE)

add_executable(evatar_framework_apm_fixture tests/apm_fixture.cpp)
target_link_libraries(evatar_framework_apm_fixture PRIVATE evatar_framework_audio_contract)

if(WIN32)
  target_link_libraries(evatar_framework_audio_contract PUBLIC advapi32 avrt mmdevapi ole32)
endif()

if(EVATAR_FRAMEWORK_WITH_WEBRTC)
  if(NOT DEFINED WEBRTC_APM_INCLUDE_DIR OR NOT DEFINED WEBRTC_APM_LIBRARY)
    message(FATAL_ERROR "Set WEBRTC_APM_INCLUDE_DIR and WEBRTC_APM_LIBRARY from bootstrap-webrtc.ps1")
  endif()
  if(NOT EXISTS "${WEBRTC_APM_LIBRARY}")
    message(FATAL_ERROR "Pinned WebRTC APM library does not exist: ${WEBRTC_APM_LIBRARY}")
  endif()
  add_library(evatar_framework_webrtc_apm STATIC IMPORTED GLOBAL)
  set_target_properties(evatar_framework_webrtc_apm PROPERTIES IMPORTED_LOCATION "${WEBRTC_APM_LIBRARY}")
  target_include_directories(evatar_framework_webrtc_apm INTERFACE "${WEBRTC_APM_INCLUDE_DIR}")
  target_compile_definitions(evatar_framework_audio_contract PRIVATE EVATAR_FRAMEWORK_WITH_WEBRTC=1)
  target_compile_definitions(evatar_framework_audio_gateway PRIVATE EVATAR_FRAMEWORK_WITH_WEBRTC=1)
  target_link_libraries(evatar_framework_audio_contract PRIVATE evatar_framework_webrtc_apm)
endif()

include(CTest)
if(BUILD_TESTING)
  add_executable(evatar_framework_audio_contract_test tests/protocol_test.cpp)
  target_link_libraries(evatar_framework_audio_contract_test PRIVATE evatar_framework_audio_contract)
  add_test(NAME evatar_framework_audio_contract COMMAND evatar_framework_audio_contract_test)
  if(WIN32)
    add_executable(evatar_framework_audio_pipe_test tests/pipe_test.cpp)
    target_link_libraries(evatar_framework_audio_pipe_test PRIVATE evatar_framework_audio_contract)
    add_test(NAME evatar_framework_audio_pipe COMMAND evatar_framework_audio_pipe_test)
  endif()
  add_test(NAME evatar_framework_audio_gateway_fail_closed COMMAND evatar_framework_audio_gateway --contract)
  set_tests_properties(evatar_framework_audio_gateway_fail_closed PROPERTIES PASS_REGULAR_EXPRESSION "protocol=3")
  if(NOT EVATAR_FRAMEWORK_WITH_WEBRTC)
    add_test(NAME evatar_framework_audio_gateway_rejects_missing_apm COMMAND evatar_framework_audio_gateway)
    set_tests_properties(evatar_framework_audio_gateway_rejects_missing_apm PROPERTIES WILL_FAIL TRUE)
    add_test(NAME evatar_framework_apm_fixture_rejects_missing_apm COMMAND evatar_framework_apm_fixture --probe-apm)
    set_tests_properties(evatar_framework_apm_fixture_rejects_missing_apm PROPERTIES WILL_FAIL TRUE)
  endif()
endif()
