# Determinism check for the recovery study, run by ctest:
#   1. --quick with 1 thread and with all threads must write byte-identical files
#   2. two --range halves, joined end to end, must equal one full run
# Usage: cmake -DSTUDY=path/to/recovery_study -DWORK=scratch/dir -P check_determinism.cmake

file(REMOVE_RECURSE "${WORK}")

function(run_study out)
  execute_process(COMMAND "${STUDY}" --quick --per-run --out "${WORK}/${out}" ${ARGN}
                  RESULT_VARIABLE code OUTPUT_QUIET)
  if(NOT code EQUAL 0)
    message(FATAL_ERROR "recovery_study ${ARGN} failed with ${code}")
  endif()
endfunction()

run_study(one_thread --threads 1)
run_study(all_threads)
run_study(first_half --range 0 60)
run_study(second_half --range 60 100000)

file(GLOB names RELATIVE "${WORK}/one_thread" "${WORK}/one_thread/*.csv")
list(LENGTH names count)
if(count EQUAL 0)
  message(FATAL_ERROR "no output files")
endif()

foreach(name ${names})
  file(READ "${WORK}/one_thread/${name}" expected)
  file(READ "${WORK}/all_threads/${name}" parallel)
  if(NOT parallel STREQUAL expected)
    message(FATAL_ERROR "${name}: 1 thread and all threads differ")
  endif()
  set(joined "")
  foreach(half first_half second_half)
    if(EXISTS "${WORK}/${half}/${name}")
      file(READ "${WORK}/${half}/${name}" part)
      string(APPEND joined "${part}")
    endif()
  endforeach()
  if(NOT joined STREQUAL expected)
    message(FATAL_ERROR "${name}: the two --range halves don't add up to the full run")
  endif()
endforeach()
message(STATUS "determinism: ${count} files identical across thread counts and ranges")
