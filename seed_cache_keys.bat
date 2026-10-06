@echo off
REM Seed prepare.py cache keys. Must run from a Native Tools prompt: prepare.py
REM hashes the MSVC environment into the key, and refuses to run without it.
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul
REM No `set QT=` here on purpose: prepare.py imports qt_version, whose resolve()
REM prints "Choosing Qt 5." and OVERWRITES os.environ['QT'] from sys.argv --
REM only the literal argument "qt6" selects 6.11.2.  The tool puts that in
REM sys.argv itself before loading prepare.py.
cd /d E:\xuogram\tdesktop\Telegram\build\prepare
python E:\xuogram\xuogram\tools\seed_prepare_cache_key.py %*
echo SEED_EXITCODE=%ERRORLEVEL%