@echo off
REM Build only the tdesktop dependency stages that are still missing:
REM   tg_owt  (OpenWebRTC fork used for voice/video calls)
REM   ada     (Ada language runtime, required by lib_webrtc)
REM   tde2e   (end-to-end encryption helpers)
REM   tlottie (Lottie animation player used by animated stickers/emoji)
REM
REM The Qt stage is deliberately NOT listed: it was already completed by hand
REM (Debug + RelWithDebInfo built, both installed into
REM Libraries\win64\Qt-6.11.2) and prepare.py would rmdir + rebuild it from
REM scratch -- about six hours of work thrown away.
REM
REM ASCII only on purpose: cmd.exe reads .bat in the OEM codepage.
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
if errorlevel 1 (
  echo VCVARS_FAILED
  exit /b 1
)

python E:\xuogram\xuogram\tools\apply_prepare_overrides.py
if errorlevel 1 (
  echo OVERRIDES_FAILED
  exit /b 1
)

cd /d E:\xuogram\tdesktop\Telegram\build\prepare

REM -u : unbuffered stdout, so the log file updates live instead of in 8K blocks.
REM silent : never stop at the interactive "(r)ebuild, rebuild (a)ll..." prompt.
set PYTHONUNBUFFERED=1
python -u prepare.py tg_owt ada tde2e tlottie silent
set "PREPARE_RC=%errorlevel%"
echo PREPARE_EXITCODE=%PREPARE_RC%
exit /b %PREPARE_RC%