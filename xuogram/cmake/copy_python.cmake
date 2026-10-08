# Раскладка полного CPython рядом с Telegram.exe.
#
#   cmake -DSRC=<home> -DDST=<каталог> -DROBOCOPY=<exe|none> -P copy_python.cmake
#
# ЗАЧЕМ ОТДЕЛЬНЫЙ СКРИПТ, А НЕ add_custom_command(TARGET Telegram POST_BUILD).
# add_custom_command с ключевым словом TARGET требует, чтобы цель была
# создана В ТЕКУЩЕМ каталоге: xuogram/ — соседний подкаталог к tdesktop-build/,
# и CMake отвечает отказом
#     TARGET 'Telegram' was not created in this directory.
# Обойти это можно было бы через ALIAS-цель, но add_dependencies для обычной
# цели работает везде и даёт ровно нужный порядок: сначала линковка, потом
# копирование.
#
# ЗАЧЕМ ПРОВЕРКА «АКТУАЛЬНОСТИ». Копировать ~200 МБ интерпретатора при каждой
# пересборке незачем. Скрипт сверяет пять маркерных файлов по времени
# модификации и, если всё свежее, выходит немедленно.

cmake_minimum_required(VERSION 3.25)

if (NOT DEFINED SRC OR NOT DEFINED DST)
    message(FATAL_ERROR
        "copy_python.cmake: нужны -DSRC=<каталог CPython> и -DDST=<куда>")
endif()

# python.exe в списке маркеров не для красоты: без него у встроенного
# интерпретатора sys.executable указывает на Telegram.exe, и любой вызов
# subprocess из плагина (`pip install`, `python -m ...`) запускает клиент
# заново как интерпретатор. Именно так kangel_plugins_manager ставил себя
# через `Telegram.exe -m pip ...` и второй экземпляр писал в тот же лог.
set(_markers
    "python313.dll"
    "python.exe"
    "Lib/os.py"
    "Lib/encodings/__init__.py"
    "include/Python.h"
    "libs/python313.lib")

set(_fresh TRUE)
foreach (_m IN LISTS _markers)
    if (NOT EXISTS "${DST}/${_m}")
        set(_fresh FALSE)
        break()
    endif()
    file(TIMESTAMP "${SRC}/${_m}" _src_ts "%Y%m%d%H%M%S" UTC)
    file(TIMESTAMP "${DST}/${_m}" _dst_ts "%Y%m%d%H%M%S" UTC)
    # Строки отсортированы лексикографически и всегда одной длины (14 знаков),
    # поэтому строковое LESS эквивалентно хронологическому.
    if (_dst_ts LESS _src_ts)
        set(_fresh FALSE)
        break()
    endif()
endforeach ()

if (_fresh)
    list(LENGTH _markers _n)
    message(STATUS
        "xuogram-python уже актуален (${_n} маркеров) — копирование пропущено")
    return()
endif()

file(MAKE_DIRECTORY
    "${DST}/DLLs" "${DST}/include" "${DST}/libs" "${DST}/Lib")

# DLLs/include/libs — без исключений, там ничего лишнего нет.
foreach (_sub DLLs include libs)
    if (IS_DIRECTORY "${SRC}/${_sub}")
        execute_process(
            COMMAND "${CMAKE_COMMAND}" -E copy_directory
                "${SRC}/${_sub}" "${DST}/${_sub}"
            RESULT_VARIABLE _rc
            OUTPUT_QUIET ERROR_VARIABLE _err)
        if (NOT _rc EQUAL 0)
            message(FATAL_ERROR "копирование ${_sub} не удалось: ${_err}")
        endif()
    endif()
endforeach ()

# Сама DLL лежит в КОРНЕ python313 (не в DLLs) — проверено на этой машине.
set(_dlls_to_copy "")
foreach (_dll python313.dll python3.dll python.exe)
    if (EXISTS "${SRC}/${_dll}")
        list(APPEND _dlls_to_copy "${SRC}/${_dll}")
    endif()
endforeach ()
if (_dlls_to_copy)
    execute_process(
        COMMAND "${CMAKE_COMMAND}" -E copy ${_dlls_to_copy} "${DST}/"
        RESULT_VARIABLE _rc
        OUTPUT_QUIET ERROR_VARIABLE _err)
    if (NOT _rc EQUAL 0)
        message(FATAL_ERROR "копирование DLL не удалось: ${_err}")
    endif()
endif()

# Lib — со stdlib, но БЕЗ site-packages: интерпретатор поднимается с
# PyConfig_InitIsolatedConfig и site_import = 0, то есть site-packages в
# sys.path всё равно не попадает, а весит сотни мегабайт.
# robocopy умеет исключать каталоги, copy_directory — нет.
if (ROBOCOPY AND EXISTS "${ROBOCOPY}")
    execute_process(
        COMMAND "${ROBOCOPY}"
            "${SRC}/Lib" "${DST}/Lib"
            /E /XD site-packages __pycache__
            /NFL /NDL /NJH /NJS /NP /R:1 /W:1
        RESULT_VARIABLE _rc
        OUTPUT_QUIET ERROR_VARIABLE _err)
    # robocopy: 0-7 — успех (в т.ч. «файлы скопированы»), 8+ — ошибка.
    # Отдавать наружу его исходный код нельзя: код 1 означает успех, а CMake
    # трактует любой ненулевой код как провал и роняет сборку.
    if (_rc GREATER_EQUAL 8)
        message(FATAL_ERROR
            "robocopy вернул ${_rc}: ${_err}")
    endif()
else()
    message(WARNING
        "robocopy не найден — в xuogram-python/Lib попадёт в том числе "
        "site-packages. На работу не влияет: интерпретатор изолирован и "
        "site-packages в sys.path не добавляется.")
    execute_process(
        COMMAND "${CMAKE_COMMAND}" -E copy_directory
            "${SRC}/Lib" "${DST}/Lib"
        RESULT_VARIABLE _rc
        OUTPUT_QUIET ERROR_VARIABLE _err)
    if (NOT _rc EQUAL 0)
        message(FATAL_ERROR "копирование Lib не удалось: ${_err}")
    endif()
endif ()

message(STATUS "xuogram-python обновлён из ${SRC}")