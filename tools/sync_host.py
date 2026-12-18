"""Синхронизирует все крейты plugin-host в клиентский build-каталог.

Копирует host/manifest/bridge/router/moi (все члены workspace) в
E:/TBuild/Libraries/win64/xuogram-host/crates и обновляет mtime, чтобы
cargo пересобрал изменённое. Запуск: python tools/sync_host.py
"""
import shutil
import os

SRC = r'E:/Проекты/xuogram/plugin-host/crates'
DST = r'E:/TBuild/Libraries/win64/xuogram-host/crates'
CRATES = ['host', 'manifest', 'bridge', 'router', 'moi']


def main() -> None:
    for c in CRATES:
        s = os.path.join(SRC, c)
        d = os.path.join(DST, c)
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(s, d, ignore=shutil.ignore_patterns('target'))
        for root, _, fs in os.walk(d):
            for f in fs:
                os.utime(os.path.join(root, f), None)
        print('synced', c)


if __name__ == '__main__':
    main()
