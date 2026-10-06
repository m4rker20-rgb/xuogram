# xuogram — всё, что принадлежит нам. Дерево tdesktop/ не изменяется ни на байт.
cmake_minimum_required(VERSION 3.25...3.31)

set(xuogram_dir ${CMAKE_CURRENT_SOURCE_DIR})
set(xuogram_prelude ${xuogram_dir}/inject/xuogram_force.h)

# ---------------------------------------------------------------------------
# 1. Инициализация без единой правки в tdesktop.
#    /FI действует на уровне компилятора, поэтому срабатывает во всех
#    translation units цели Telegram независимо от того, какие файлы она
#    перечисляет в nice_target_sources (там явный список, GLOB не используется).
# ---------------------------------------------------------------------------
if (MSVC)
    target_compile_options(Telegram PRIVATE
        "$<$<COMPILE_LANGUAGE:CXX,OBJCXX>:/FI${xuogram_prelude}>")
else()
    target_compile_options(Telegram PRIVATE
        "$<$<COMPILE_LANGUAGE:CXX,OBJCXX>:-include${xuogram_prelude}>")
endif()

# ---------------------------------------------------------------------------
# 2. Наши исходники добавляются прямо в цель Telegram.
#    Отдельная статическая библиотека создавала бы циклическую зависимость
#    (Telegram -> xuogram_core -> Telegram), поэтому используем target_sources.
# ---------------------------------------------------------------------------
# В target_sources попадают ТОЛЬКО .cpp. Заголовки с Q_OBJECT/Q_GADGET
# заставили бы AUTOMOC сгенерировать moc_*.cpp, а /FI из шага 1 применился бы
# и к ним — лишний риск без единой выгоды.
file(GLOB_RECURSE xuogram_srcs CONFIGURE_DEPENDS ${xuogram_dir}/src/*.cpp)
file(GLOB_RECURSE xuogram_hdrs CONFIGURE_DEPENDS ${xuogram_dir}/src/*.h)
list(SORT xuogram_srcs)
list(LENGTH xuogram_srcs xuogram_src_count)
if (NOT xuogram_srcs)
    message(FATAL_ERROR "xuogram: не найдено исходников в ${xuogram_dir}/src")
endif()
message(STATUS "xuogram: подключаем ${xuogram_src_count} .cpp в цель Telegram")

target_sources(Telegram PRIVATE ${xuogram_srcs})
target_include_directories(Telegram PRIVATE ${xuogram_dir}/src)
target_compile_definitions(Telegram PRIVATE XUOGRAM_ENABLED=1)

# ---------------------------------------------------------------------------
# 3. Встраиваемый CPython.
#    Development.Embed нужен только нам; обычная линковка Telegram его не тянет.
#
#    Python3_EXECUTABLE приходится задавать здесь, а не полагаться на
#    tdesktop/CMakeLists.txt:43.  Там это обычная переменная области каталога
#    tdesktop, а мы — соседний подкаталог (add_subdirectory(tdesktop) и
#    add_subdirectory(xuogram) — оба дети корня), и в нашу область она не
#    попадает.  Без неё FindPython3 находит в реестре системный CPython
#    3.13.3 и намертво виснет на своём зонде LIBPL: get_config_var('LIBPL')
#    там возвращает None, sys.stdout.write(None) кидает TypeError, CMake
#    уходит в ветку `from distutils import sysconfig`, а она на этой машине
#    (setuptools 80.9.0 + _distutils_hack в python313.org-сборке) зависает
#    навсегда.  В ThirdParty\python LIBPL — пустая строка, ветка не
#    выполняется, и это ровно тот интерпретатор, которым пользуется tdesktop.
# ---------------------------------------------------------------------------
# ВАЖНО, и именно здесь, а не только в configure_xuogram.bat: ninja при
# изменении этого файла САМ перезапускает cmake --build, и такая
# автономная реконфигурация идёт уже без переменных, заданных в bat-файле.
# Без SETUPTOOLS_USE_DISTUTILS зонд LIBPL уходит в `from distutils import
# sysconfig`, а на этой машине он зависает НАВСЕГДА (setuptools 80.9.0,
# distutils-precedence.pth + _distutils_hack) — конфигурация встаёт намертво
# и без единого сообщения об ошибке.
set(ENV{SETUPTOOLS_USE_DISTUTILS} "stdlib")

if (NOT DEFINED Python3_EXECUTABLE AND EXISTS "${XUOGRAM_ROOT}/ThirdParty/python/Scripts/python.exe")
    set(Python3_EXECUTABLE "${XUOGRAM_ROOT}/ThirdParty/python/Scripts/python.exe")
    # Без явного ROOT_DIR/INCLUDE_DIR FindPython3 на Windows лезет в реестр
    # и подставляет заголовки СИСТЕМНОГО python313.org (C:/Users/.../Include),
    # а библиотеку берёт из нашего venv. Версии совпадают, но смешивать
    # include и .lib из разных деревьев неправильно.
    set(Python3_ROOT_DIR "${XUOGRAM_ROOT}/ThirdParty/python")
    set(Python3_INCLUDE_DIR "${XUOGRAM_ROOT}/ThirdParty/python/include")
endif()
find_package(Python3 QUIET COMPONENTS Development.Embed Interpreter)
if (Python3_Development.Embed_FOUND)
    # CMake 4.4 при запрошенном ТОЛЬКО Development.Embed переменные
    # Python3_LIBRARIES/Python3_INCLUDE_DIRS заполняет, но импортированную цель
    # Python::Python не создаёт (её создаёт полный компонент Development).
    # Поэтому сначала пробуем цель, а если её нет -- линкуем библиотеку путем.
    if (TARGET Python::Python)
        target_link_libraries(Telegram PRIVATE Python::Python)
    elseif (Python3_LIBRARIES)
        target_link_libraries(Telegram PRIVATE ${Python3_LIBRARIES})
    else()
        message(WARNING
            "xuogram: Development.Embed найден, но Python3_LIBRARIES пуст -- "
            "плагин-рантайм собран не будет.")
    endif()
    if (Python3_INCLUDE_DIRS)
        target_include_directories(Telegram PRIVATE ${Python3_INCLUDE_DIRS})
    endif()

    # -----------------------------------------------------------------------
    # python313.dll подключается ОТЛОЖЕННО (/DELAYLOAD).
    #
    # Обычная библиотека импорта требует, чтобы загрузчик Windows нашёл
    # python313.dll в каталоге приложения ДО входа в main(). У Telegram.exe
    # такой поиск не срабатывает: процесс падает со STATUS_DLL_NOT_FOUND
    # (0xC0000135), не доходя до первой строки main(). Проверено перебором
    # импортов -- подмена записи #1 на version.dll/winmm.dll (System32)
    # доходит до сверки символов и даёт 0xC0000139, а любая библиотека,
    # лежащая рядом с exe, не находится вообще: ни в каталоге приложения,
    # ни через PATH.
    #
    # При отложенной загрузке библиотеку ищет delayimp.lib обычным
    # LoadLibraryExA(имя, NULL, 0) в момент ПЕРВОГО обращения к CPython,
    # а это происходит уже после того, как Host::addPythonDirectories()
    # добавил каталог exe через AddDllDirectory/SetDllDirectory.
    # Ни один вызов Py_* править не нужно -- компилятор сам ставит на их
    # месте заглушки, зовущие delayimp.
    # -----------------------------------------------------------------------
    if (WIN32)
        set(xuogram_pydll "python${Python3_VERSION_MAJOR}${Python3_VERSION_MINOR}.dll")
        target_link_options(Telegram PRIVATE "/DELAYLOAD:${xuogram_pydll}")
        target_link_libraries(Telegram PRIVATE delayimp)
        message(STATUS "xuogram: ${xuogram_pydll} подключена отложенно (/DELAYLOAD)")
    endif()
    target_compile_definitions(Telegram PRIVATE
        XUOGRAM_HAVE_CPYTHON=1
        # ОБЯЗАТЕЛЬНО. Иначе PC/pyconfig.h при _DEBUG подставляет
        # #pragma comment(lib, "python3xx_d.lib"), которого нет ни в одном
        # релизном дистрибутиве, и Debug-сборка не линкуется. Сам CMake
        # подставляет правильный .lib через импортную библиотеку.
        Py_NO_LINK_LIB
    )
    # Обычная переменная, а не определение препроцессора: ниже на неё
    # ссылается if(), и определение цели туда не попадает.
    set(XUOGRAM_HAVE_CPYTHON 1)
    message(STATUS "xuogram: встраиваемый CPython найден (${Python3_VERSION})")

    # Каталог с ПОЛНЫМ CPython для раскладки рядом с exe. Python3_EXECUTABLE
    # в venv указывает на <home>/Scripts/python.exe, поэтому поднимаемся на два
    # уровня. Проверяем наличие libs/python313.lib, а не на имя каталога:
    # путь может быть переопределён через -DPython3_ROOT_DIR.
    get_filename_component(xuogram_python_home "${Python3_EXECUTABLE}" DIRECTORY)
    if (EXISTS "${xuogram_python_home}/../libs")
        get_filename_component(xuogram_python_home
            "${xuogram_python_home}/.." ABSOLUTE)
    endif()
    if (NOT EXISTS "${xuogram_python_home}/python313.dll")
        get_filename_component(xuogram_python_home "${Python3_EXECUTABLE}" DIRECTORY)
    endif()
    if (EXISTS "${xuogram_python_home}/python313.dll"
        AND EXISTS "${xuogram_python_home}/Lib")
        message(STATUS
            "xuogram: CPython для раскладки -- ${xuogram_python_home}")
    else()
        set(xuogram_python_home "")
        message(WARNING
            "xuogram: полный CPython (python313.dll + Lib/) не найден — "
            "папка xuogram-python рядом с exe создана не будет, задайте "
            "XUOGRAM_PYTHON_HOME в окружении при запуске.")
    endif()
    if (WIN32)
        find_program(xuogram_robocopy robocopy)
        if (NOT xuogram_robocopy)
            message(WARNING
                "xuogram: robocopy не найден; из xuogram-python/Lib "
                "попадёт в том числе site-packages (на работу не влияет, "
                "интерпретатор поднимается изолированно и site-packages в "
                "sys.path не добавляется).")
        endif()
    endif()
else()
    message(WARNING
        "xuogram: Python3 Development.Embed не найден — плагин-рантайм будет "
        "собран, но без возможности исполнять .plugin файлы. "
        "Укажите -DPython3_ROOT_DIR=<каталог установки Python>")
endif()

# ---------------------------------------------------------------------------
# 4. Файлы данных плагинов копируются рядом с exe.
# ---------------------------------------------------------------------------
file(GLOB xuogram_runtime_files CONFIGURE_DEPENDS ${xuogram_dir}/runtime/*)
if (xuogram_runtime_files)
    add_custom_target(xuogram_runtime ALL
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            ${xuogram_dir}/runtime $<TARGET_FILE_DIR:Telegram>/xuogram-runtime
        COMMENT "xuogram: копирование runtime-модулей плагинов"
        VERBATIM
    )
endif()

# ---------------------------------------------------------------------------
# 5. Рядом с exe раскладывается сам CPython.
#
# ЗАЧЕМ. xuogram_paths.cpp ищет каталог интерпретатора по списку кандидатов
# (XUOGRAM_PYTHON_HOME, <exe>/xuogram-python, <exe>/../xuogram-python,
# <exe>/../ThirdParty/python, cwd/ThirdParty/python). При сборке в out/ ни один
# из них не указывает на E:\xuogram\ThirdParty\python — расстояние до корня
# репозитория не фиксировано и жёстко его прописывать нельзя. Поэтому мы
# копируем интерпретатор прямо рядом с exe под именем xuogram-python: это
# первый же кандидат в списке, и папка Telegram.exe становится
# самодостаточной (её можно скопировать в другое место и запустить).
#
# ПОЧЕМУ НЕ add_custom_command(TARGET Telegram POST_BUILD). Ключевое слово
# TARGET требует, чтобы цель была создана В ТЕКУЩЕМ каталоге. Telegram
# создаётся в tdesktop-build/, а мы — соседний подкаталог, и CMake отвечает
# отказом «TARGET 'Telegram' was not created in this directory». Обычная
# цель + add_dependencies работает между каталогами и даёт ровно нужный
# порядок: сначала линковка, потом копирование.
#
# Копирование вынесено в cmake/copy_python.cmake, потому что там же нужна
# проверка «уже актуально» (сверка пяти маркерных файлов по mtime) и
# обработка кода возврата robocopy: robocopy возвращает 1 даже при успешном
# копировании, а CMake трактует любой ненулевой код как провал.
#
# site-packages и __pycache__ исключены намеренно: site-packages весит сотни
# мегабайт, а интерпретатор поднимается с PyConfig_InitIsolatedConfig и
# site_import = 0, то есть site-packages в sys.path всё равно не попадает.
# ---------------------------------------------------------------------------
if (XUOGRAM_HAVE_CPYTHON AND WIN32 AND EXISTS "${xuogram_python_home}")
    add_custom_target(xuogram_python ALL
        COMMAND ${CMAKE_COMMAND}
            -DSRC=${xuogram_python_home}
            -DDST=$<TARGET_FILE_DIR:Telegram>/xuogram-python
            -DROBOCOPY=${xuogram_robocopy}
            -P ${xuogram_dir}/cmake/copy_python.cmake
        # python313.dll обязана лежать РЯДОМ с exe, а не в подкаталоге.
        # python313.lib — обычная (не delay-load) библиотека импорта, поэтому
        # загрузчик Windows ищет python313.dll при СТАРТЕ процесса, до всякого
        # нашего кода, и только в каталоге exe и в PATH. Подкаталог
        # xuogram-python он не смотрит. Без этого Telegram.exe не стартует:
        # загрузчик показывает свой служебный диалог и process hangs в
        # LdrpShowFailureDialog — снаружи это выглядит как процесс без единого
        # окна, с 3 МБ памяти и главным потоком в состоянии LpcReply.
        COMMAND ${CMAKE_COMMAND} -E copy
            "${xuogram_python_home}/python313.dll"
            "${xuogram_python_home}/python3.dll"
            "$<TARGET_FILE_DIR:Telegram>/"
        COMMENT "xuogram: раскладка встраиваемого CPython рядом с exe"
        VERBATIM
    )
    # Порядок: линковка Telegram.exe обязана завершиться ДО копирования,
    # иначе появится папка xuogram-python, которой ещё не существует.
    add_dependencies(xuogram_python Telegram)
endif()
