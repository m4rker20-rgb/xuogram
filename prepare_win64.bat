@echo off
REM xuogram: build the tdesktop dependencies from source (see Telegram/build/prepare).
REM Run from an x64 Native Tools command prompt. This file is ASCII-only on purpose:
REM cmd.exe reads .bat in the OEM codepage and mangles non-ASCII comments.

call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
if errorlevel 1 (
  echo VCVARS_FAILED
  exit /b 1
)

REM xuogram patches for tdesktop's pinned dependencies. Must run before
REM prepare.py: it appends the FFmpeg MSVC fixes (localized cl.exe banner
REM probe, and unix-to-link.exe flag translation in compat/windows/mslink)
REM to the patch file prepare.py applies, and rewrites CRLF shell scripts
REM as LF. Without it the ffmpeg stage dies with "C compiler test failed",
REM then with "dav1d >= 1.0.0 not found using pkg-config", and a later stage
REM dies on a broken line continuation.
python E:\xuogram\xuogram\tools\apply_prepare_overrides.py
if errorlevel 1 (
  echo OVERRIDES_FAILED
  exit /b 1
)

cd /d E:\xuogram\tdesktop\Telegram\build\prepare

REM -u : unbuffered stdout, so the log file updates live instead of in 8K blocks.
REM silent : never stop at the interactive "(r)ebuild, rebuild (a)ll..." prompt.
REM          Without it a killed previous run leaves cache keys missing and every
REM          remaining stage blocks forever waiting for a keypress on a pipe.
set PYTHONUNBUFFERED=1
python -u prepare.py qt6 silent
set "PREPARE_RC=%errorlevel%"
echo PREPARE_EXITCODE=%PREPARE_RC%
exit /b %PREPARE_RC%
