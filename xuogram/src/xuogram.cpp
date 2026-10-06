/*
This file is part of xuogram, Telegram Desktop fork with a plugin system.
This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
*/
#include "xuogram.h"

// Подставляется через /FI во все единицы трансляции цели Telegram.
// Явный include нужен для читаемости и на случай, если принудительное
// включение однажды отключат: иначе EarlyBootstrapDo/kEarlyBootstrap были бы
// не объявлены. Файл идемпотентен (#pragma once + XUOGRAM_FORCE_INCLUDED).
#include "../inject/xuogram_force.h"

#include "xuogram_paths.h"
#include "plugin_host.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QDebug>
#include <QtCore/QElapsedTimer>
#include <QtCore/QTimer>

#ifdef Q_OS_WIN
#include <Windows.h>
#endif

namespace Xuogram {

namespace detail {

// Вызывается ДО main() — из принудительно включаемого заголовка (/FI).
// Qt здесь ещё нет, глобальных объектов с неопределённым порядком
// инициализации тоже. Единственное, что здесь нужно, — ограничить поиск
// загружаемых DLL: иначе встроенный CPython подхватит чужую python3xx.dll
// из PATH, и клиент упадёт при первом же импорте.
//
// Раньше это был конструктор структуры EarlyBootstrap, но объявленный
// конструктор без определения делает тип не-literal, и `inline constexpr`
// на переменной этого типа не собирался (C2131, см. xuogram_force.h).
void EarlyBootstrapDo() noexcept {
#ifdef Q_OS_WIN
	SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS
		| LOAD_LIBRARY_SEARCH_USER_DIRS
		| LOAD_LIBRARY_SEARCH_APPLICATION_DIR);
	AddDllDirectory(L"");
#endif
}

} // namespace detail

// Определение обязано лежать в той же inline namespace v1, что и объявления
// в xuogram.h и xuogram_force.h. Иначе это будет ДРУГАЯ функция с тем же
// коротким именем, и Q_COREAPP_STARTUP_FUNCTION ниже укажет на пустоту.
inline namespace v1 {

void Startup() {
	static const auto done = [] {
		QElapsedTimer timer;
		timer.start();

		// Ранний старт мог и не сработать — это единственная проверка того,
		// что принудительное включение вообще применилось к сборке.
		detail::EarlyBootstrapDo();
		if (detail::kEarlyBootstrap.tag != detail::EarlyBootstrap::kTag) {
			qWarning() << "[xuogram] ВНИМАНИЕ: принудительное включение"
				" заголовка не сработало, значение метки"
				<< detail::kEarlyBootstrap.tag << "ожидалось"
				<< detail::EarlyBootstrap::kTag;
		}

		const auto &p = paths();
		qInfo().noquote() << "[xuogram] Qt" << qVersion()
						  << "версия приложения"
						  << QCoreApplication::applicationVersion();
		qInfo().noquote() << "[xuogram] каталог приложения:" << p.appDir;
		qInfo().noquote() << "[xuogram] папка плагинов:" << p.pluginsDir;
		qInfo().noquote() << "[xuogram] Python:" << p.pythonHome;
		qInfo().noquote() << "[xuogram] runtime:" << p.runtimeDir;

		// Плагины грузим не сейчас: на этом этапе ещё нет ни главного
		// окна, ни авторизации, а плагины почти все лезут в аккаунт.
		// Откладываем на первую же итерацию цикла событий Qt — к этому
		// моменту приложение уже живо, а методы tdesktop ещё можно
		// разбудить через QTimer.
		QTimer::singleShot(0, [] {
			Host::instance().start();
		});

		qInfo().noquote() << "[xuogram] инициализация заняла"
						  << timer.elapsed() << "мс";
		return true;
	}();
	(void)done;
}

} // namespace v1
} // namespace Xuogram

// Регистрация через макрос Qt срабатывает сразу после создания
// QCoreApplication, то есть до появления главного окна. Макрос безопасен:
//Startup идемпотентна.
// ВАЖНО: макрос склеивает имя через ##, поэтому ему нельзя передавать
// квалифицированное `Xuogram::Startup` -- получится обращение к члену
// `Xuogram::Startup_ctor_function`, которого не существует. Сюда попадает
// безымянная функция с простым именем во внешнем scope.
namespace {
void XuogramPostStartup() {
	Xuogram::v1::Startup();
}
} // namespace

Q_COREAPP_STARTUP_FUNCTION(XuogramPostStartup)
