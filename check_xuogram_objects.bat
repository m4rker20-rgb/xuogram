@echo off
rem Compile only the xuogram translation units, so we get the error list in
rem minutes instead of after the whole of tdesktop.
rem
rem vcvars64 matters: cl.exe finds the CRT and the standard library through the
rem INCLUDE environment variable, and without it every file dies with
rem "fatal error C1083: ... cstdint: No such file or directory" -- a missing
rem environment, not a missing header.
setlocal
set "NINJA=C:\Program Files\Microsoft Visual Studio\2022\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe"
set "D=tdesktop-build/Telegram/CMakeFiles/Telegram.dir/RelWithDebInfo/__/__/xuogram/src/"

call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul

"%NINJA%" -C E:\xuogram\out -f build-RelWithDebInfo.ninja -j 4 -k 0 ^
  %D%hooks/hook_registry.cpp.obj ^
  %D%xuogram.cpp.obj ^
  %D%xuogram_paths.cpp.obj ^
  %D%plugin/plugin_metadata.cpp.obj ^
  %D%plugin_host.cpp.obj ^
  %D%python/python_bridge.cpp.obj ^
  %D%settings_window.cpp.obj ^
  %D%tdesktop_bridge.cpp.obj

echo XUOGRAM_OBJ_EXITCODE=%ERRORLEVEL%