@echo off
rem ===========================================================================
rem  xuogram.bat -- the single entry point.
rem
rem  This is the "one file that joins the core".  Everything xuogram does to
rem  Telegram Desktop goes through it, so an upstream update is never a merge
rem  conflict and never a re-patch:
rem
rem      xuogram.bat update     pull tdesktop (and its submodules)
rem      xuogram.bat prepare    fetch/build whatever tdesktop libraries are
rem                               missing (cached stages are skipped)
rem      xuogram.bat configure  generate the build system
rem      xuogram.bat build      compile Telegram.exe with the plugin host
rem      xuogram.bat test       run the offline plugin/hook test suite
rem      xuogram.bat all        update + prepare + configure + build
rem
rem  ASCII only on purpose: this machine's UI locale is Russian and cmd.exe
rem  mis-parses UTF-8 in .bat files.
rem ===========================================================================
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "ACTION=%~1"
if "%ACTION%"=="" set "ACTION=help"
rem Arguments after the action itself. %* starts with %1, so without this
rem "xuogram.bat smoke --keep-open" passed the literal word "smoke" on to
rem smoke_test.py, which answered "unrecognized arguments: smoke".
set "REST="
if not "%~2"=="" set "REST=%*"
if defined REST set "REST=%REST:*%~1 =%"

set "NINJA=C:\Program Files\Microsoft Visual Studio\2022\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe"
set "VCVARS=C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
set "BUILD_CONFIG=RelWithDebInfo"

call :ensure_vcvars
if errorlevel 1 exit /b 1

if /i "%ACTION%"=="help"        goto :usage
if /i "%ACTION%"=="update"      goto :update
if /i "%ACTION%"=="prepare"     goto :prepare
if /i "%ACTION%"=="configure"   goto :configure
if /i "%ACTION%"=="build"       goto :build
if /i "%ACTION%"=="test"        goto :test
if /i "%ACTION%"=="smoke"       goto :smoke
if /i "%ACTION%"=="all"         goto :all
goto :usage

rem ---------------------------------------------------------------------------
:usage
echo.
echo   xuogram.bat ^<update^|prepare^|configure^|build^|test^|smoke^|all^>
echo.
echo     update     git pull inside tdesktop; the working tree is never
echo                patched, so upstream cannot conflict
echo     prepare    build tdesktop's own libraries (ffmpeg, Qt, openal, ...)
echo                -- finished stages are skipped via their cache key
echo     configure  CMake generate step
echo     build      compile Telegram.exe (-j 4; see build_xuogram.bat)
echo     test       offline plugin + hook suite, no Qt required
echo     smoke      launch the built client on a scratch profile and
echo                wait for xuogram.log (use: smoke --keep-open)
echo     all        update, prepare, configure, build
echo.
goto :eof

rem ---------------------------------------------------------------------------
:update
if not exist "%ROOT%\tdesktop\.git" (
    echo tdesktop clone not found at %ROOT%\tdesktop
    echo run:  git clone --recursive https://github.com/telegramdesktop/tdesktop.git "%ROOT%\tdesktop"
    exit /b 1
)
rem A dirty tree is fine -- CMake writes only into %ROOT%out -- but a
rem conflicting one is not, and xuogram never creates files under tdesktop\.
git -C "%ROOT%\tdesktop" pull --ff-only
if errorlevel 1 exit /b 1
git -C "%ROOT%\tdesktop" submodule update --init --recursive
if errorlevel 1 exit /b 1
echo.
echo tdesktop is now at:
git -C "%ROOT%\tdesktop" log -1 --format=%%h %%s
goto :eof

rem ---------------------------------------------------------------------------
:prepare
rem Deliberately NOT "silent": tdesktop's prepare.py deletes and rebuilds a
rem stage whose cache key went stale, and rebuilding the Qt stage costs about
rem six hours.  Without "silent" a stale stage asks first.
cd /d "%ROOT%\tdesktop\Telegram\build\prepare"
python -u prepare.py qt6
set "RC=%ERRORLEVEL%"
cd /d "%ROOT%"
if not "%RC%"=="0" exit /b %RC%
echo.
echo All tdesktop libraries are up to date.
goto :eof

rem ---------------------------------------------------------------------------
:configure
cd /d "%ROOT%"
call "%ROOT%\configure_xuogram.bat"
exit /b %ERRORLEVEL%

rem ---------------------------------------------------------------------------
:build
cd /d "%ROOT%"
call "%ROOT%\build_xuogram.bat" %BUILD_CONFIG%
exit /b %ERRORLEVEL%

rem ---------------------------------------------------------------------------
:test
echo --- deployment ---
if exist "%ROOT%\out\RelWithDebInfo\Telegram.exe" (
  python "%ROOT%\xuogram\tools\check_deployment.py" "%ROOT%\out\RelWithDebInfo\Telegram.exe"
  if errorlevel 1 exit /b 1
) else (
  echo    Telegram.exe not built yet, deployment check skipped
)
echo --- runtime compiles ---
python -m compileall -q "%ROOT%\xuogram\runtime"
if errorlevel 1 exit /b 1
echo --- plugins load ---
python "%ROOT%\xuogram\test\test_plugins_offline.py"
if errorlevel 1 exit /b 1
echo --- settings pages ---
python "%ROOT%\xuogram\test\probe_settings.py"
if errorlevel 1 exit /b 1
echo --- settings model unit tests ---
python "%ROOT%\xuogram\test\test_settings_model.py"
if errorlevel 1 exit /b 1
echo.
echo all offline tests passed
exit /b 0

rem ---------------------------------------------------------------------------
:smoke
rem Live check: launches the built client on a separate profile and
rem waits for xuogram.log. Never touches your real Telegram profile.
python "%ROOT%\xuogram\tools\smoke_test.py" %REST%
exit /b %ERRORLEVEL%

rem ---------------------------------------------------------------------------
:all
call :do_update
if errorlevel 1 exit /b 1
call :do_prepare
if errorlevel 1 exit /b 1
call :do_configure
if errorlevel 1 exit /b 1
call :do_build
exit /b %ERRORLEVEL%

:do_update
call "%ROOT%\xuogram.bat" update
exit /b %ERRORLEVEL%

:do_prepare
call "%ROOT%\xuogram.bat" prepare
exit /b %ERRORLEVEL%

:do_configure
call "%ROOT%\xuogram.bat" configure
exit /b %ERRORLEVEL%

:do_build
call "%ROOT%\xuogram.bat" build
exit /b %ERRORLEVEL%

rem ---------------------------------------------------------------------------
rem  cl.exe finds the CRT and the standard library through the INCLUDE
rem  environment variable.  Without vcvars64 every translation unit dies with
rem  "fatal error C1083: ... cstdint: No such file or directory" -- that is a
rem  missing environment, not a missing header.
:ensure_vcvars
if defined VSCMD_ARG_TGT_ARCH exit /b 0
call "%VCVARS%" >nul || exit /b 1
if not defined INCLUDE (
    echo Failed to initialise the MSVC environment.
    exit /b 1
)
exit /b 0
