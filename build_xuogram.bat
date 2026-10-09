@echo off
rem ---------------------------------------------------------------------------
rem xuogram build.  ASCII only on purpose: the UI locale on this machine is
rem Russian and cmd.exe mis-parses UTF-8 in .bat files.
rem
rem -j 4 because the box has 6 physical cores and 15.8 GB of RAM.  Ninja's
rem default (logical cores + 2) overshot badly here: it killed the heaviest
rem compilation units of the Qt build instead of failing them, which produced
rem blocks of "FAILED:" with no error code at all.  -k 0 keeps going so one
rem broken file does not hide the rest.
rem ---------------------------------------------------------------------------
setlocal

if not exist "%~dp0configure_xuogram.bat" (
    echo run configure_xuogram.bat first
    exit /b 1
)

set "BUILD_CONFIG=RelWithDebInfo"
if not "%~1"=="" set "BUILD_CONFIG=%~1"

rem See xuogram/CMakeLists.txt: without this a CMake auto-reconfigure hangs
rem forever in the LIBPL probe (from distutils import sysconfig + setuptools).
set "SETUPTOOLS_USE_DISTUTILS=stdlib"

call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul

rem %~dp0, never a hardcoded E:\xuogram: the working root is E:\moeGram and
rem a stale literal here made every build die with "run configure first".
cd /d "%~dp0"
cmake --build "%~dp0out" --config %BUILD_CONFIG% -- -j 6 -k 0

echo BUILD_EXITCODE=%ERRORLEVEL%