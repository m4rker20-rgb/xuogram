"""Собирает папку xuoGram_src: клиентские правки + plugin-host + zig-guard +
examples + docs. Запуск: python tools/bundle_src.py"""
import shutil
import os

SRC_TG = r'E:/TBuild/tdesktop/Telegram/SourceFiles'
SRC_PRJ = r'E:/Проекты/xuogram'
D = r'E:/Проекты/xuogram_src'


def cp(src: str, dst: str) -> None:
    shutil.copy2(src, dst)


def cpr(src: str, dst: str, ignore: list[str] | None = None) -> None:
    shutil.copytree(
        src, dst,
        ignore=shutil.ignore_patterns(*(ignore or [])))


def main() -> None:
    shutil.rmtree(D, ignore_errors=True)
    os.makedirs(D)

    # 1. Клиентские правки: весь gram/ + страница настроек плагинов.
    cpr(f'{SRC_TG}/gram', f'{D}/tdesktop-gram', ignore=['tests', 'api'])
    for f in [
        'settings/sections/settings_xuogram.cpp',
        'settings/sections/settings_xuogram.h',
    ]:
        cp(f'{SRC_TG}/{f}', f'{D}/tdesktop-gram/{os.path.basename(f)}')

    # 2. Хост плагинов (Rust) без build-артефактов.
    cpr(f'{SRC_PRJ}/plugin-host', f'{D}/plugin-host',
        ignore=['target', 'bridge-test', '.mimosa'])

    # 3. zig-guard без кэшей.
    cpr(f'{SRC_PRJ}/zig-guard', f'{D}/zig-guard',
        ignore=['.zig-cache', 'zig-out'])

    # 4. Примеры плагинов (без собранных .moi), docs, tools.
    cpr(f'{SRC_PRJ}/examples', f'{D}/examples')
    for root, _, files in os.walk(f'{D}/examples'):
        for f in files:
            if f.endswith('.moi'):
                os.remove(os.path.join(root, f))
    cpr(f'{SRC_PRJ}/docs', f'{D}/docs')
    cpr(f'{SRC_PRJ}/tools', f'{D}/tools')
    cp(f'{SRC_PRJ}/README.md', f'{D}/docs/README-plugin-host.md')

    n = sum(len(fs) for _, _, fs in os.walk(D))
    print('files:', n)


if __name__ == '__main__':
    main()
