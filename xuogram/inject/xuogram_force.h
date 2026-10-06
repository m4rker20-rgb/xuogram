#pragma once
// xuogram — принудительно включаемый заголовок (/FI).
//
// Этот файл подставляется в КАЖДУЮ единицу трансляции цели Telegram
// (около 1500 .cpp/.c файлов), в том числе:
//   * в .c-файлы, если фильтр $<$<COMPILE_LANGUAGE:CXX,OBJCXX>> будет снят;
//   * в сгенерированные AUTOMOC файлы moc_*.cpp;
//   * в единицу, порождающую PCH (cmake_pch.cxx).
//
// Правила, которые этот файл ОБЯЗАН соблюдать, иначе сборка tdesktop ломается:
//  1. Никаких Qt, base/, scheme.h, stdafx.h — здесь разбирается ДО восстановления
//     PCH, и файл попадает в цели со своим PCH (td_iv/iv_pch.h и др.).
//  2. Никаких Q_OBJECT/Q_GADGET — AUTOMOC генерирует moc_*.cpp ВНУТРИ цели
//     Telegram, и /FI применится к ним.
//  3. Никаких C-файлов — CMake ограничивает флаг генераторным выражением
//     $<$<COMPILE_LANGUAGE:CXX,OBJCXX>:/FI...>.
//  4. Чисто при /W4 /WX (/permissive- /Zc:__cplusplus /utf-8).
//  5. Идемпотентность и отсутствие ODR-нарушений при многократном включении.
//
// Дополнительно (ужесточено после первой неудачной сборки):
//  6. Никаких объявленных, но не определённых конструкторов у типов, которые
//     инстанцируются как constexpr. Тип с таким конструктором не является
//     literal type, и MSVC на строке `inline constexpr T x{};` выдаёт
//     C2131 «перевыражение определяется как функция» (проверено: сборка встала
//     на [403/1425]).

#ifndef XUOGRAM_FORCE_INCLUDED
#define XUOGRAM_FORCE_INCLUDED

#include <cstdint>

namespace Xuogram {
namespace detail {

// Агрегат, у которого НЕТ объявленного конструктора (см. правило 6 выше).
// Задача — быть носителем опознавательного значения, а не чем-то работающим.
struct EarlyBootstrap {
	// 'MoeG' в little-endian. Печатается в лог при старте: если значения нет,
	// значит принудительное включение не сработало.
	static constexpr std::uint32_t kTag = 0x4765'6F4Du;
	std::uint32_t tag = kTag;
};

// Инстанция ровно одна на весь процесс. Constexpr ⇒ нет динамической
// инициализации, нет кода в .CRTINIT, нет зависимости от порядка запуска
// статиков. Проверяемость: Xuogram::detail::kEarlyBootstrap.tag == kTag.
inline constexpr EarlyBootstrap kEarlyBootstrap{};

// Ранний старт: вызывается до main(), когда CRT уже готова, а Qt ещё нет.
// Определение — в обычном .cpp внутри цели Telegram (xuogram.cpp).
// Единственное, что здесь нужно, — ограничить поиск загружаемых DLL:
// иначе встроенный CPython подхватит чужую python3xx.dll из PATH, и клиент
// упадёт при первом же импорте.
void EarlyBootstrapDo() noexcept;

} // namespace detail

inline namespace v1 {

// Точка входа Qt. К этому моменту Qt уже может существовать.
// Объявление обязано дословно совпадать с одноимённым в xuogram.h, иначе
// получится две разные функции с одним коротким именем.
void Startup();

} // namespace v1
} // namespace Xuogram

#endif // XUOGRAM_FORCE_INCLUDED
