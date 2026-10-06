@echo off
rem ---------------------------------------------------------------------------
rem xuogram CMake configure.
rem ASCII only on purpose: this machine has a Russian UI locale and cmd.exe
rem chokes on UTF-8 comments in .bat files.
rem
rem Why Ninja Multi-Config and not a Visual Studio generator: the tdesktop
rem 'dev' branch expects a newer toolset than the installed VS 2022 offers,
rem so we never open Telegram.slnx.  We configure with Ninja and drive every
rem build through `cmake --build --config ...`.
rem
rem -DNUGET_EXE is required because our wrapper moves CMAKE_SOURCE_DIR up one
rem level: tdesktop/cmake/nuget.cmake looks for nuget in
rem "${CMAKE_SOURCE_DIR}/../ThirdParty/NuGet", which upstream resolves to
rem <repo>/ThirdParty/NuGet but resolves to E:\ThirdParty\NuGet for us.
rem Passing the cache variable short-circuits that find_program().
rem
rem No -DPython3_* on purpose.  tdesktop/CMakeLists.txt:43 already points
rem Python3_EXECUTABLE at ../ThirdParty/python/Scripts/python, and that full
rem CPython tree does carry include/Python.h and libs/python313.lib, so
rem xuogram/CMakeLists.txt finds Development.Embed from the very same
rem interpreter tdesktop itself uses.  Pointing it at the system CPython
rem instead made CMake's LIBPL probe hang on this machine (a python.exe that
rem burned 0.05 s of CPU and never returned).
rem ---------------------------------------------------------------------------
setlocal

set "QT=6.11.2"

rem FindPython3 probes the interpreter with
rem   `import sysconfig; sys.stdout.write(sysconfig.get_config_var('LIBPL'))
rem    except Exception: from distutils import sysconfig; ...`
rem On both interpreters here (the python.org 3.13.3 and the ThirdParty venv)
rem that fallback HANGS FOREVER: site-packages carries distutils-precedence.pth
rem + _distutils_hack from setuptools 80.9.0, and `import distutils` deadlocks
rem on this machine.  SETUPTOOLS_USE_DISTUTILS=stdlib disables the shim, so the
rem fallback raises ModuleNotFoundError immediately and the probe finishes.
rem LIBPL itself is an empty string on Windows, so the fallback is not even
rem needed.
set "SETUPTOOLS_USE_DISTUTILS=stdlib"

call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul

cd /d E:\xuogram

cmake -S E:\xuogram -B E:\xuogram\out ^
  -G "Ninja Multi-Config" ^
  -DCMAKE_MAKE_PROGRAM="C:\Program Files\Microsoft Visual Studio\2022\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe" ^
  -DTDESKTOP_API_ID=611335 ^
  -DTDESKTOP_API_HASH=d524b414d21f4d37f08684c1df41ac9c ^
  -DDESKTOP_APP_DISABLE_CRASH_REPORTS=ON ^
  -DDESKTOP_APP_DISABLE_AUTOUPDATE=ON ^
  -DNUGET_EXE=E:/xuogram/ThirdParty/NuGet/nuget.exe

echo CONFIGURE_EXITCODE=%ERRORLEVEL%