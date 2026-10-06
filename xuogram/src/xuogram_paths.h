/*
This file is part of xuogram, Telegram Desktop fork with a plugin system.
This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
*/
#pragma once

#include <QString>

namespace Xuogram {

// Все пути, которые нужны плагин-системе, вычисляются ровно один раз при
// старте. Никаких глобальных переменных: значение кэшируется внутри
// статической функции, и переопределить его можно переменной окружения —
// это то, чем пользуются тесты и портативная сборка.

struct Paths {
	// Куда всё это распаковано: <data>/.plugins_xuogram
	QString pluginsDir;
	// Корень распакованного Python: <exe>/xuogram-python
	QString pythonHome;
	// Наши .py-шимки: <exe>/xuogram-runtime
	QString runtimeDir;
	// Каталог, доступный для записи (для логов и состояния).
	QString stateDir;
	// Откуда запущен Telegram.exe.
	QString appDir;
};

const Paths &paths() noexcept;

// Заполняет Paths. Вызывается один раз из Xuogram::Startup(); отдельный
// вызов из тестов просто пересчитывает значения.
void resolvePaths();

// Принудительно задаёт корень с данными (используется тестами).
void setDataPathForTesting(const QString &path);

} // namespace Xuogram
