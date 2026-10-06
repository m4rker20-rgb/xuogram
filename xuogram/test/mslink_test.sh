#!/bin/sh
# Standalone check of the mslink argument translation, mimicking exactly
# what ffmpeg's configure logged as failing.
MSYS2=/e/xuogram/ThirdParty/msys64
MSVCROOT="/c/Program Files/Microsoft Visual Studio/2022/Community/VC/Tools/MSVC"
for d in "$MSVCROOT"/*/bin/Hostx64/x64; do MSVC="$d"; done
for d in "$MSVCROOT"/*/include; do MSVCINC="$d"; done
for d in "$MSVCROOT"/*/lib/x64; do MSVCLIB="$d"; done

export PATH="$MSVC:$MSYS2/usr/bin:$PATH"

# MSVC needs INCLUDE/LIB; vcvars64 would set them, derive them directly.
SDKROOT="/c/Program Files (x86)/Windows Kits/10"
for d in "$SDKROOT/Include"/*; do SDKVER="$d"; done
for d in "$SDKROOT/Lib"/*; do SDKLIB="$d"; done
INCLUDE="$(cygpath -w "$MSVCINC");$(cygpath -w "$SDKVER/ucrt");$(cygpath -w "$SDKVER/um");$(cygpath -w "$SDKVER/shared")"
LIB="$(cygpath -w "$MSVCLIB");$(cygpath -w "$SDKLIB/ucrt/x64");$(cygpath -w "$SDKLIB/um/x64")"
export INCLUDE LIB

WORK=/e/xuogram/_mslinktest
rm -rf "$WORK"; mkdir -p "$WORK"
cd "$WORK" || exit 1
cp /e/xuogram/Libraries/win64/ffmpeg/compat/windows/mslink ./mslink
chmod +x mslink

# A copy that only prints the argument list, so the translation itself can
# be asserted without going through link.exe.
sed -e 's#^if \[ -x "\$LINK_EXE_PATH" \]; then#if false; then#' \
    -e 's#^    "\$LINK_EXE_PATH" "\$@"#    printf "[%s]\\n" "$@"#' \
    -e 's#^    link.exe "\$@"#    printf "[%s]\\n" "$@"#' \
    mslink > mslink_echo

LOCAL=E:/xuogram/Libraries/win64/local
LOCALP=/e/xuogram/Libraries/win64/local

echo "=== 1) translated argument list"
sh ./mslink_echo \
    -Wl,--as-needed -Wl,-z,noexecstack \
    "-I$LOCAL/include" "-L$LOCAL/lib" \
    -o ./test.exe ./test.o -ldav1d
echo

echo "=== 2) real compile + link"
cat > test.c <<'EOF'
#include <dav1d/dav1d.h>
#include <stdint.h>
long check_dav1d_version(void) { return (long) dav1d_version; }
int main(void) { int r = 0; r |= ((intptr_t)check_dav1d_version) & 0xFFFF; return r; }
EOF
cl.exe -nologo -I"$LOCAL/include" -c -Fotest.o test.c || { echo "CC_FAIL"; exit 1; }

sh ./mslink \
    -Wl,--as-needed -Wl,-z,noexecstack \
    "-I$LOCAL/include" "-L$LOCAL/lib" \
    -o ./test.exe ./test.o -ldav1d
echo "LINK_RC=$?"

if [ -s ./test.exe ]; then
    echo "TEST_EXE_OK"
else
    echo "TEST_EXE_MISSING"
    exit 1
fi

echo
echo "=== 3) same, with a CRLF copy of mslink (core.autocrlf checkout)"
rm -f ./test.exe
sed 's/$/\r/' mslink > mslink_crlf
printf 'CR bytes in mslink_crlf: %s\n' "$(tr -dc '\r' < mslink_crlf | wc -c)"
# PATH order matters: prepare.py puts msys64/usr\bin first, which is where
# GNU coreutils' link.exe lives.
export PATH="$MSYS2/usr/bin:$MSVC:$PATH"
sh ./mslink_crlf \
    -Wl,--as-needed -Wl,-z,noexecstack \
    "-I$LOCAL/include" "-L$LOCAL/lib" \
    -o ./test.exe ./test.o -ldav1d
echo "LINK_RC_CRLF=$?"
if [ -s ./test.exe ]; then
    echo "TEST_EXE_OK_CRLF"
else
    echo "TEST_EXE_MISSING_CRLF"
    exit 1
fi