cmake_minimum_required(VERSION 3.25...3.31)

# xuogram — обёртка над чистым tdesktop.
# Ключевое свойство: tdesktop/ добавляется как обычная поддиректория и НИКОГДА
# не патчится. `git -C tdesktop pull` не может дать конфликт, потому что
# рабочее дерево апстрима остаётся нетронутым.
#
# Порядок важен: сначала tdesktop (создаёт цель Telegram), затем xuogram
# (подключает свой код к этой цели через /FI и доп. цели).

project(xuogram
    LANGUAGES C CXX
    DESCRIPTION "xuogram — Telegram Desktop с плагин-системой (Android .plugin runtime)"
)

set(XUOGRAM_ROOT ${CMAKE_CURRENT_SOURCE_DIR})
set(MOEDESKTOP_ROOT ${CMAKE_CURRENT_SOURCE_DIR}/tdesktop)

if (NOT EXISTS ${MOEDESKTOP_ROOT}/CMakeLists.txt)
    message(FATAL_ERROR
        "Не найден клон tdesktop в ${MOEDESKTOP_ROOT}.\n"
        "Склонируйте: git clone --recursive https://github.com/telegramdesktop/tdesktop.git ${MOEDESKTOP_ROOT}")
endif()

add_subdirectory(tdesktop tdesktop-build)
add_subdirectory(xuogram xuogram-build)