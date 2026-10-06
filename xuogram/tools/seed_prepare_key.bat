@echo off
REM xuogram: seed prepare.py cache keys for stages that cannot be downloaded.
REM prepare.py refuses to run outside a Native Tools prompt, so vcvars64 first.
REM ASCII-only on purpose: cmd.exe reads .bat in the OEM codepage.

call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
if errorlevel 1 (
  echo VCVARS_FAILED
  exit /b 1
)

python -u "%~dp0seed_prepare_key.py" %*
exit /b %errorlevel%
