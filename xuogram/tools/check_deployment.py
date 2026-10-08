# -*- coding: utf-8 -*-
"""Проверка готовности каталога развёртывания Telegram.exe.

Проблема, ради которой скрипт написан: python313.lib — обычная библиотека
импорта, поэтому Windows ищет python313.dll ПРИ СТАРТЕ ПРОЦЕССА, ещё до
main(), и только рядом с exe и в PATH. Подкаталог xuogram-python загрузчик не
смотрит. Если DLL не на месте, загрузчик показывает служебный диалог и
подвешивает процесс: снаружи это выглядит как «Telegram.exe просто не
запускается» — 3 МБ памяти, ноль окон, главный поток в состоянии LpcReply.
Диагностировать это без знания о зависимостях практически невозможно,
поэтому проверяем их сами.

Скрипт разбирает таблицу импортов PE сам (без внешних зависимостей) и для
каждой записи, которую не найдено рядом с exe и в System32, печатает
предупреждение. Возвращает ненулевой код, если чего-то не хватает.

Запуск:  python check_deployment.py [путь-к-Telegram.exe]
"""

import os
import struct
import sys

SYSTEM32 = os.path.join(
    os.environ.get("SystemRoot", r"C:\Windows"), "System32")

# Имена, которые Windows всегда резолвит сам (API sets, KnownDLLs, драйверные
# клиентские обёртки). Их отсутствие рядом с exe — не проблема.
ALWAYS_OK = {
    "api-ms-win-", "ext-ms-win-",
}

# Не DLL, а обычные системные модули: тоже ищем, но мягко.
# Рабочий корень на диске остался E:\moeGram: переименование сломало бы
# абсолютные пути в кэше CMake и Qt. Имя проекта — xuogram, папка — E:\moeGram.
DEFAULT_EXE = r"E:\moeGram\out\RelWithDebInfo\Telegram.exe"


def out(text):
    sys.stdout.buffer.write(text.encode("utf-8", "replace"))
    sys.stdout.buffer.flush()


def _sections_and_dirs(data):
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe_off:pe_off + 4] != b"PE\0\0":
        raise ValueError("битая сигнатура PE")
    coff = pe_off + 4
    sections_count, = struct.unpack_from("<H", data, coff + 2)
    opt_size, = struct.unpack_from("<H", data, coff + 16)
    opt = coff + 20
    magic, = struct.unpack_from("<H", data, opt)
    if magic == 0x20B:  # PE32+
        dd = opt + 112
    elif magic == 0x10B:  # PE32
        dd = opt + 96
    else:
        raise ValueError("неизвестная разрядность PE: 0x%X" % magic)
    sec_table = opt + opt_size
    sections = []
    for i in range(sections_count):
        base = sec_table + i * 40
        vsize, vaddr, psize, praw = struct.unpack_from("<IIII", data, base + 8)
        sections.append((vaddr, vsize, praw, psize))
    return dd, sections


def _to_offset(sections, rva):
    for vaddr, vsize, praw, psize in sections:
        if vaddr <= rva < vaddr + max(vsize, psize):
            return praw + (rva - vaddr)
    return None


def _cstr(data, off):
    return data[off:data.index(b"\0", off)].decode("ascii", "replace")


def _walk(data, dd, sections, index, entry_size):
    rva, size = struct.unpack_from("<II", data, dd + index * 8)
    if not rva or not size:
        return []
    base = _to_offset(sections, rva)
    if base is None:
        raise ValueError("каталог %d не попадает ни в одну секцию" % index)
    names = []
    off = base
    while off + entry_size <= len(data):
        fields = struct.unpack_from("<%dI" % (entry_size // 4), data, off)
        if not any(fields):
            break
        name_rva = fields[3] if entry_size == 20 else fields[1]
        name_off = _to_offset(sections, name_rva)
        if name_off is not None:
            names.append(_cstr(data, name_off))
        off += entry_size
    return names


def _delay_imports(data, dd, sections, image_base):
    """Delay-load дескриптор — 32 байта:
       grAttrs, rvaDLLName, rvaHmod, rvaIAT, rvaINT, rvaBoundIAT,
       rvaUnloadIAT, dwTimeStamp.
       grAttrs&1 == 1 означает, что поля адресовые значения являются RVA;
       при 0 — полными VA, и тогда из них надо вычесть ImageBase. MSVC всегда
       пишет RVA-форму, но проверить дешевле, чем получить мусор в выводе.
    """
    rva, size = struct.unpack_from("<II", data, dd + 13 * 8)
    if not rva or not size:
        return []
    base = _to_offset(sections, rva)
    if base is None:
        return []
    names = []
    off = base
    while off + 32 <= len(data):
        fields = struct.unpack_from("<8I", data, off)
        if not any(fields):
            break
        attrs, name_field = fields[0], fields[1]
        if not (attrs & 1):
            name_field -= image_base
        name_off = _to_offset(sections, name_field)
        if name_off is not None:
            names.append(_cstr(data, name_off))
        off += 32
    return names


def imports_of(exe_path):
    """Возвращает (обычные, delay-load) импортируемые модули."""
    with open(exe_path, "rb") as f:
        data = f.read()
    if data[:2] != b"MZ":
        raise ValueError("не PE-файл: %s" % exe_path)
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe_off:pe_off + 4] != b"PE\0\0":
        raise ValueError("битая сигнатура PE")
    coff = pe_off + 4
    opt_size, = struct.unpack_from("<H", data, coff + 16)
    opt = coff + 20
    magic, = struct.unpack_from("<H", data, opt)
    dd, image_base = ((opt + 112, struct.unpack_from("<Q", data, opt + 24)[0])
                      if magic == 0x20B
                      else (opt + 96, struct.unpack_from("<I", data, opt + 28)[0]))
    sections_count, = struct.unpack_from("<H", data, coff + 2)
    sec_table = opt + opt_size
    sections = []
    for i in range(sections_count):
        b = sec_table + i * 40
        vsize, vaddr, psize, praw = struct.unpack_from("<IIII", data, b + 8)
        sections.append((vaddr, vsize, praw, psize))
    normal = _walk(data, dd, sections, 1, 20)
    delayed = _delay_imports(data, dd, sections, image_base)
    return sorted(set(normal)), sorted(set(delayed))


def main(argv):
    exe = argv[1] if len(argv) > 1 else DEFAULT_EXE
    if not os.path.isfile(exe):
        out("НЕТ ФАЙЛА: %s\n" % exe)
        return 2

    app_dir = os.path.dirname(os.path.abspath(exe))
    out("exe        : %s\n" % exe)
    out("каталог    : %s\n" % app_dir)
    out("размер     : %.1f МБ\n\n" % (os.path.getsize(exe) / 1048576.0))

    try:
        modules, delayed = imports_of(exe)
    except ValueError as error:
        out("ОШИБКА РАЗБОРА PE: %s\n" % error)
        return 2

    out("статических импортов: %d\n" % len(modules))
    missing = []
    for name in modules:
        lowered = name.lower()
        if any(lowered.startswith(p) for p in ALWAYS_OK):
            state = "api-set"
        elif os.path.isfile(os.path.join(app_dir, name)):
            state = "рядом с exe"
        elif os.path.isfile(os.path.join(SYSTEM32, name)):
            state = "System32"
        else:
            state = "НЕ НАЙДЕН"
            missing.append(name)
        out("  %-40s %s\n" % (name, state))

    out("\ndelay-load импортов: %d\n" % len(delayed))
    if delayed:
        for name in delayed:
            lowered = name.lower()
            if any(lowered.startswith(p) for p in ALWAYS_OK):
                state = "api-set"
            elif os.path.isfile(os.path.join(app_dir, name)):
                state = "рядом с exe"
            elif os.path.isfile(os.path.join(SYSTEM32, name)):
                state = "System32"
            else:
                state = "НЕ НАЙДЕН (проверьте только если клиент падает)"
            out("  %-40s %s\n" % (name, state))

    # Что обязано лежать рядом с exe по нашей схеме развёртывания.
    out("\nкаталоги xuogram:\n")
    for sub in ("xuogram-python", "xuogram-runtime"):
        path = os.path.join(app_dir, sub)
        if os.path.isdir(path):
            count = sum(len(files) for _, _, files in os.walk(path))
            out("  %-18s есть, файлов %d\n" % (sub, count))
        else:
            out("  %-18s НЕТ\n" % sub)
            missing.append(sub)

    out("\n")
    if missing:
        out("НЕ ХВАТАЕТ: %s\n" % ", ".join(missing))
        return 1
    out("все зависимости на месте\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))