@echo off
rem Builds and runs the two standalone tests that need no Qt and no tdesktop:
rem   hook_registry_test   - the hook registry itself
rem   cpython_bootstrap_test - the CPython embedding scheme (the real risk)
rem Both are verified with a plain cl.exe build.
rem NOTE: keep this file ASCII-only; cmd.exe reads .bat in the OEM codepage.
setlocal

call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b 1

cd /d E:\xuogram\xuogram
if not exist test\build mkdir test\build
set PYHOME=E:\xuogram\ThirdParty\python

echo === hook registry ===
cl /nologo /std:c++20 /W4 /WX /permissive- /utf-8 /EHsc /O2 ^
   /I src ^
   /Fe:test\build\hook_registry_test.exe ^
   test\hook_registry_test.cpp src\hooks\hook_registry.cpp
if errorlevel 1 (
    echo BUILD FAILED
    exit /b 1
)
test\build\hook_registry_test.exe
if errorlevel 1 exit /b 1

echo === cpython bootstrap ===
cl /nologo /std:c++20 /W4 /WX /permissive- /utf-8 /EHsc /O2 ^
   /I "%PYHOME%\include" ^
   /Fe:test\build\cpython_bootstrap_test.exe ^
   test\cpython_bootstrap_test.cpp ^
   /link /LIBPATH:"%PYHOME%\libs" python313.lib
if errorlevel 1 (
    echo BUILD FAILED
    exit /b 1
)
rem python313.dll must sit next to the exe: the venv keeps it in the root.
copy /y "%PYHOME%\python313.dll" test\build\ >nul
rem The real fix below is mandatory: PyConfig_Clear() frees config.home and
rem config.program_name, so both must come from PyMem_RawMalloc, not from
rem std::wstring. Passing a std::wstring here corrupts the heap at exit.
set MOE_PROBE=memalloc
test\build\cpython_bootstrap_test.exe "%PYHOME%"
if errorlevel 1 exit /b 1
echo === cpython bootstrap, explicit finalize ===
test\build\cpython_bootstrap_test.exe "%PYHOME%" --finalize
set MOE_PROBE=
exit /b %errorlevel%
