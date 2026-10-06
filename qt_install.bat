@echo off
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul
cd /d E:\xuogram\Libraries\win64\qt_6.11.2
cmake --install . --config RelWithDebInfo
echo INSTALL_EXITCODE=%ERRORLEVEL%
