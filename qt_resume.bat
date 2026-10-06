@echo off
REM Continue the RelWithDebInfo half of the Qt build that prepare.py abandoned.
REM -j 4 because the default Ninja parallelism (12+2 on this box) is what the
REM machine could not sustain: the failing commands were the PCH and moc ones,
REM the heaviest, and they died with no diagnostics at all.
REM -k 0 keeps going after a failure so every broken target is reported at once.
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
cd /d E:\xuogram\Libraries\win64\qt_6.11.2
cmake --build . --config RelWithDebInfo -- -j 4 -k 0
echo BUILD_EXITCODE=%ERRORLEVEL%