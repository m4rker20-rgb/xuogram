"""Собирает папку xuoGram_src: клиентские правки + plugin-host + zig-guard +
examples + docs. Запуск: python tools/bundle_src.py"""
import shutil
import os
import tempfile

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
    # Сохраняем файлы/папки, которые живут только в бандле (README, LICENSE,
    # .gitignore, .github) — иначе rmtree их потеряет. Копируем во временный
    # каталог вне D и возвращаем обратно.
    backup = tempfile.mkdtemp(prefix='xuo-bundle-')
    keep = ['README.md', 'LICENSE', '.gitignore']
    for name in keep:
        src_path = os.path.join(D, name)
        if os.path.isfile(src_path):
            shutil.copy2(src_path, os.path.join(backup, name))
    github_src = os.path.join(D, '.github')
    if os.path.isdir(github_src):
        shutil.copytree(github_src, os.path.join(backup, '.github'))

    shutil.rmtree(D, ignore_errors=True)
    os.makedirs(D, exist_ok=True)
    for name in os.listdir(backup):
        src_path = os.path.join(backup, name)
        dst_path = os.path.join(D, name)
        if os.path.isdir(src_path):
            shutil.copytree(src_path, dst_path)
        else:
            shutil.copy2(src_path, dst_path)
    shutil.rmtree(backup, ignore_errors=True)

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
