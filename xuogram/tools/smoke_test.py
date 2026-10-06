# -*- coding: utf-8 -*-
"""smoke_test.py -- проверка того, что собранный клиент вообще оживает.

Запуск вживую: клиент открывает настоящее окно и подключается к Telegram,
поэтому тест всегда запускается на ОТДЕЛЬНОМ профиле (свой -workdir) и с
каталогом состояния xuogram в отдельной папке. Никаких правок в папке
пользователя не происходит.

    python xuogram\\tools\\smoke_test.py
    python xuogram\\tools\\smoke_test.py --seconds 45 --keep-open

Что делает:
  1. проверяет раскладку рядом с exe (check_deployment.py);
  2. раскладывает .plugin в <state>\\.plugins_xuogram;
  3. запускает Telegram.exe и ждёт появления xuogram.log;
  4. печатает лог и сводку: загрузилось плагинов / с ошибками.

Код возврата: 0 -- клиент стартовал и лог есть, 1 -- не дождались лога,
2 -- нечего проверять (exe не собран).
"""
from __future__ import print_function

import argparse
import io
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

DEFAULT_EXE = os.path.join(ROOT, "out", "RelWithDebInfo", "Telegram.exe")
DEFAULT_STATE = os.path.join(ROOT, "out", "smoke")
DEFAULT_TDATA = os.path.join(ROOT, "out", "smoke-tdata")
DEFAULT_PLUGINS = os.path.join(
    ROOT, "xuogram", "test", "files", "plugins")

# Каталог с примерами плагинов пользователя; если xuogram/test/files/plugins
# пуст, берём отсюда.
FALLBACK_PLUGIN_DIRS = [
    r"C:\Users\user2\Desktop\Новая папка (10)\примеры",
]


def out(text):
    # Консоль Windows по умолчанию cp1251/cp866, а лог плагинов заведомо UTF-8,
    # поэтому пишем байтами и никогда не падаем на непечатном символе.
    try:
        sys.stdout.buffer.write(text.encode("utf-8", "replace"))
        sys.stdout.buffer.flush()
    except (AttributeError, ValueError):
        sys.stdout.write(text)
        sys.stdout.flush()


def find_plugins():
    for candidate in [DEFAULT_PLUGINS] + FALLBACK_PLUGIN_DIRS:
        if not os.path.isdir(candidate):
            continue
        found = [f for f in os.listdir(candidate) if f.endswith(".plugin")]
        if found:
            return candidate, found
    return None, []


def stage_plugins(state_dir):
    plugins_dir = os.path.join(state_dir, ".plugins_xuogram")
    source, found = find_plugins()
    if not found:
        return plugins_dir, 0
    if not os.path.isdir(plugins_dir):
        os.makedirs(plugins_dir)
    for name in found:
        shutil.copyfile(os.path.join(source, name),
                        os.path.join(plugins_dir, name))
    return plugins_dir, len(found)


def kill_tree(pid):
    """Мягко закрываем клиент и всех его потомков."""
    for args in (["taskkill", "/PID", str(pid), "/T", "/F"],
                 ["taskkill", "/IM", "Telegram.exe", "/T", "/F"]):
        try:
            subprocess.call(args, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)
        except OSError:
            pass


def summarize(log_path):
    """Считает по логу загруженные плагины и ошибки загрузки."""
    loaded, failed, notes = [], [], []
    try:
        with io.open(log_path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except IOError:
        return None
    for line in lines:
        low = line.lower()
        if "load" in low and "fail" in low or "error" in low and "plugin" in low:
            failed.append(line.strip())
        elif "plugin" in low and "load" in low:
            loaded.append(line.strip())
        elif "xuogram" in low or "python" in low:
            notes.append(line.strip())
    return {"lines": lines, "loaded": loaded, "failed": failed,
            "notes": notes}


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", default=DEFAULT_EXE)
    parser.add_argument("--state", default=DEFAULT_STATE)
    parser.add_argument("--tdata", default=DEFAULT_TDATA)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--keep-open", action="store_true",
                        help="не закрывать клиент после проверки")
    args = parser.parse_args(argv[1:])

    exe = os.path.abspath(args.exe)
    if not os.path.isfile(exe):
        out("НЕТ ФАЙЛА: %s\n" % exe)
        out("Сначала соберите клиент: xuogram.bat build\n")
        return 2

    out("=== 1. раскладка ===\n")
    checker = os.path.join(HERE, "check_deployment.py")
    if os.path.isfile(checker):
        proc = subprocess.Popen([sys.executable, checker, exe],
                                stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
        out(proc.communicate()[0].decode("utf-8", "replace"))
        if proc.returncode != 0:
            out("--- раскладка неполна, но продолжаем ---\n")

    state = os.path.abspath(args.state)
    tdata = os.path.abspath(args.tdata)
    for path in (state, tdata):
        if not os.path.isdir(path):
            os.makedirs(path)
    plugins_dir, count = stage_plugins(state)
    log_path = os.path.join(state, "xuogram.log")
    if os.path.isfile(log_path):
        os.remove(log_path)

    out("=== 2. запуск ===\n")
    out("exe   : %s\n" % exe)
    out("state : %s\n" % state)
    out("tdata : %s\n" % tdata)
    out("плагинов разложено: %d -> %s\n\n" % (count, plugins_dir))

    env = dict(os.environ)
    env["XUOGRAM_DATA_DIR"] = state
    env.pop("XUOGRAM_PYTHON_HOME", None)
    env.pop("XUOGRAM_RUNTIME_DIR", None)

    process = subprocess.Popen([exe, "-workdir", tdata], env=env, cwd=os.path.dirname(exe))
    out("pid = %d, ждём до %d с...\n" % (process.pid, args.seconds))

    deadline = time.time() + args.seconds
    seen = None
    while time.time() < deadline:
        if os.path.isfile(log_path):
            # лог мог ещё дописываться — подождём пару секунд
            time.sleep(3)
            seen = summarize(log_path)
            break
        if process.poll() is not None:
            out("!! процесс завершился сам, код %s\n" % process.returncode)
            break
        time.sleep(1)

    if not args.keep_open:
        kill_tree(process.pid)
        try:
            process.wait(timeout=20)
        except Exception:  # noqa: BLE001
            pass

    out("\n=== 3. результат ===\n")
    if seen is None:
        out("Лог не появился за %d с.\n" % args.seconds)
        out("Проверьте вручную: %s\n" % log_path)
        return 1

    out("xuogram.log: %d строк\n" % len(seen["lines"]))
    out("строк об успешной загрузке плагинов: %d\n" % len(seen["loaded"]))
    for line in seen["loaded"][:40]:
        out("  + %s\n" % line)
    if seen["failed"]:
        out("\nошибок: %d\n" % len(seen["failed"]))
        for line in seen["failed"][:40]:
            out("  ! %s\n" % line)
    out("\n--- хвост лога ---\n")
    for line in seen["lines"][-30:]:
        out("  %s\n" % line)
    if args.keep_open:
        out("\nклиент оставлен запущенным (pid %d)\n" % process.pid)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
