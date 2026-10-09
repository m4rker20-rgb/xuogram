/*
This file is part of xuogram, Telegram Desktop fork with a plugin system.
This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
*/
#include "plugin_host.h"

#include "xuogram_paths.h"
#include "python/python_bridge.h"
#include "tdesktop_bridge.h"
#include "burger_menu.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QDateTime>
#include <QtCore/QDebug>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QMutex>
#include <QtCore/QMutexLocker>
#include <QtCore/QSemaphore>
#include <QtCore/QTextStream>
#include <QtCore/QThread>
#include <QtCore/QTimer>
#include <QtCore/QMetaObject>

#include <functional>
#include <memory>
#include <thread>

#ifdef Q_OS_WIN
#include <Windows.h>
#include <cwchar>
#endif

namespace Xuogram {
namespace {

QMutex g_logMutex;
QString g_logPath;

constexpr auto kTag = "[xuogram] ";

// Сколько ждём GUI-поток, прежде чем признать задачу потерянной.
//
// Потолок, а не запас прочности: без него один зависший GUI-поток намертво
// замораживает загрузку плагинов и приложение выглядит сломанным. С
// потолком худшее — задача вернётся false, плагин это увидит и продолжит.
constexpr int kUiWaitMs = 5000;

// Ранний bootstrap намеренно ограничивает поиск DLL (см. xuogram_force.h):
// без этого встроенный CPython подхватил бы чужую python3xx.dll из PATH.
// Плата — AddDllDirectory(L"") теперь указывает только на каталог Telegram.exe,
// а python313.dll лежит рядом с Scripts/python.exe в ThirdParty/python.
// Поэтому каталоги интерпретатора добавляем вручную — ДО первого
// Py_Initialize, иначе загрузчик DLL его не найдёт и мы упадём с
// «Не удалось найти библиотеку python313.dll».
void addPythonDirectories(const QString &pythonHome) {
#ifdef Q_OS_WIN
	// python313.dll кладётся рядом с Telegram.exe (см.
	// xuogram/CMakeLists.txt, цель xuogram_python), а не в папку
	// Scripts/python.exe внутри ThirdParty/python. Импорт python313.dll
	// подключён отложенно (/DELAYLOAD, см. CMakeLists.txt), и его
	// загрузчик зовёт обычный LoadLibraryExA(имя, NULL, 0) -- а
	// каталог приложения у exe такого размера в этот поиск не попадает,
	// и процесс падает с 0xC0000135. Поэтому добавляем каталог exe
	// в поиск DLL явно и ДО первого обращения к CPython.
	wchar_t selfPath[MAX_PATH] = {};
	const DWORD selfLength = GetModuleFileNameW(nullptr, selfPath, MAX_PATH);
	if (selfLength > 0 && selfLength < MAX_PATH) {
		wchar_t *lastSlash = wcsrchr(selfPath, L'\\');
		if (lastSlash) {
			*lastSlash = L'\0';
			// SetDllDirectory работает и для обычного поиска при LoadLibrary,
			// AddDllDirectory -- для вызовов с явным флагом
			// LOAD_LIBRARY_SEARCH_* (в частности из Python::initialize).
			if (!AddDllDirectory(selfPath)) {
				Host::instance().writeLog(QStringLiteral(
					"AddDllDirectory для каталога exe не сработал: 0x%1")
					.arg(QString::number(GetLastError(), 16)));
			}
			SetDllDirectoryW(selfPath);
		}
	}
	const auto home = QDir::toNativeSeparators(pythonHome);
	if (!AddDllDirectory(reinterpret_cast<LPCWSTR>(home.utf16()))) {
		Host::instance().writeLog(QStringLiteral(
			"AddDllDirectory для %1 не сработал: 0x%2")
			.arg(home)
			.arg(QString::number(GetLastError(), 16)));
	}
	const auto dlls = QDir::toNativeSeparators(pythonHome + QStringLiteral("/DLLs"));
	if (QDir(dlls).exists()) {
		AddDllDirectory(reinterpret_cast<LPCWSTR>(dlls.utf16()));
	}
#else
	(void)pythonHome;
#endif
}

QTextStream &logStream() {
	static QFile file;
	if (!file.isOpen()) {
		file.setFileName(g_logPath);
		file.open(QIODevice::WriteOnly | QIODevice::Append
				  | QIODevice::Text);
	}
	static QTextStream stream(&file);
	return stream;
}

} // namespace

Host &Host::instance() {
	static Host host;
	return host;
}

void Host::writeLog(const QString &line) {
	const QMutexLocker lock(&g_logMutex);
	auto &stream = logStream();
	stream << QDateTime::currentDateTime().toString(Qt::ISODateWithMs)
		   << " " << line << Qt::endl;
	if (g_logPath.isEmpty()) {
		// Если файла открыть не дали (нет прав) — не молчим, а пишем в stderr.
		qInfo().noquote() << kTag << line;
	}
}

bool Host::bringUpInterpreter() {
	const auto &p = paths();

	if (p.pythonHome.isEmpty()) {
		_error = QStringLiteral(
			"встраиваемый Python не найден (ожидался каталог с Lib/ и libs/)");
		qWarning().noquote() << kTag << _error;
		return false;
	}
	if (p.runtimeDir.isEmpty()) {
		_error = QStringLiteral(
			"каталог runtime не найден (ожидался base_plugin.py рядом с exe)");
		qWarning().noquote() << kTag << _error;
		return false;
	}

	Python::setRuntimePath(p.runtimeDir);
	Python::setPluginsPath(p.pluginsDir);

	Python::HostCallbacks callbacks;
	callbacks.log = [this](const QString &line) { writeLog(line); };
	callbacks.runOnUiThread = [](const std::function<void()> &task) {
		auto *app = QCoreApplication::instance();
		if (!app) {
			return false;
		}
		// BlockingQueuedConnection из самого GUI-потока — гарантированный
		// дедлок, поэтому там исполняем сразу.
		if (QThread::currentThread() == app->thread()) {
			task();
			return true;
		}

		// Очередь вместо блокировки Qt: Qt-версия ждёт внутри
		// invokeMethod, а нам нужно ещё и отпустить GIL на этом ожидании
		// (см. GilScope). Поэтому ждём сами, на семафоре.
		//
		// Семафор в shared_ptr, а не на стеке: если GUI-поток не выполнит
		// задачу и мы уйдём по таймауту, задача останется в его очереди и
		// позже обратится к уже разрушенному стековому объекту.
		auto done = std::make_shared<QSemaphore>(0);
		const auto posted = QMetaObject::invokeMethod(
			app,
			[task, done] {
				task();
				done->release();
			},
			Qt::QueuedConnection);
		if (!posted) {
			return false;
		}
		{
			// GIL отпускаем на всё время ожидания: иначе GUI-поток не сможет
			// войти в Python и выполнить task, а мы не сможем дождаться его.
			// Именно так выглядел баг с auto_otvet, который грузился вечно.
			Python::GilScope unlock(true);
			if (!done->tryAcquire(1, kUiWaitMs)) {
				qWarning().noquote()
					<< kTag
					<< "GUI-поток не ответил за"
					<< kUiWaitMs << "мс — задача осталась в очереди";
				return false;
			}
		}
		return true;
	};
	// Профиль, отправка, тосты, диалоги, меню и окна — всё это знает
	// внутренности tdesktop и потому живёт в tdesktop_bridge.cpp.
	installTDesktopCallbacks(callbacks);
	// Пункт в бургер-меню ставится сразу, до загрузки плагинов: он ловит
	// создание Window::MainMenu событием QEvent::ChildAdded, поэтому важно
	// быть подписанным раньше, чем откроется главное окно.
	installBurgerMenu();
	// А нажатие пункта меню и открытие настроек возвращаются в Python,
	// где живут callable плагина: их нельзя хранить на стороне C++.
	setBridgeMenuAction([](quint32 handle) { Python::fireMenuItem(handle); });
	setBridgeSettingsOpener(
		[](quint32 pluginId) { Python::openPluginSettings(pluginId); });

	Python::setHostCallbacks(std::move(callbacks));

	// Каталоги DLL интерпретатора — до первого обращения к CPython.
	addPythonDirectories(p.pythonHome);

	if (!Python::initialize(p.pythonHome)) {
		_error = Python::lastError();
		if (_error.isEmpty()) {
			_error = QStringLiteral("Py_InitializeFromConfig не удался");
		}
		qWarning().noquote() << kTag << "Python не поднялся:" << _error;
		return false;
	}
	return true;
}

void Host::loadEverything() {
	QString report;
	const bool ok = Python::loadAll(&report);
	const auto summary = Python::summary();

	qInfo().noquote() << kTag << (ok ? "плагины обработаны" : "загрузка с ошибкой");
	if (!summary.isEmpty()) {
		writeLog(summary);
		qInfo().noquote() << summary;
	}

	// Подпись пункта в бургер-меню: «xuogram · 16 (5)».
	const auto counts = Python::pluginCounts();
	updateBurgerMenuLabel(counts.total, counts.enabled);
	writeLog(QStringLiteral("[xuogram] плагинов: %1, включено: %2")
		.arg(counts.total)
		.arg(counts.enabled));
}

void Host::start() {
	if (_ready) {
		return;
	}
	g_logPath = paths().stateDir + QStringLiteral("/xuogram.log");
	if (!bringUpInterpreter()) {
		return;
	}
	_ready = true;

	// Загрузка плагинов — в отдельном потоке, и это не оптимизация, а
	// требование корректности.
	//
	// Плагины общаются с хостом из своих собственных потоков. Такой запрос
	// уходит в GUI-поток очередью и ждёт ответа, потому что ответ — это,
	// например, заголовок активного окна, а его взять можно только в
	// GUI-потоке.
	//
	// Пока плагины грузятся в GUI-потоке, ответа не будет: тот занят
	// загрузкой. Это не гипотеза, это воспроизводится на chatlist_customizer:
	//   GUI-поток:  load_all -> on_plugin_loaded -> Thread.start() -> ждёт поток
	//   поток:      Thread.run -> client_utils.get_last_fragment()
	//                           -> _native.active_window()
	//                           -> запрос в GUI-поток
	// Оба ждут друг друга, и приложение живёт, но лог замирает на шестом
	// плагине из шестнадцати.
	//
	// Отдельный поток загрузки снимает эту взаимоблокировку: GUI-поток
	// свободен и отвечает на запросы плагинов сразу. Обратная сторона —
	// плагины грузятся уже после старта клиента, поэтому подпись пункта меню
	// «xuogram · N (M)» появляется через секунду-две. Это видно и полезно.
	//
	// Вторую взаимоблокировку снимает GilScope в runOnUiThread: там ждёт уже
	// не Qt, а мы сами, и GIL на это время отпускается.
	//
	// Сам запуск отложен на первый виток цикла событий: когда QTimer
	// сработает, GUI-поток уже внутри exec() и точно может обслужить
	// запрос. Раньше он был бы ещё в Startup().
	//
	// Host — не QObject, поэтому перегрузки singleShot с контекстом нет:
	// таймер одноразовый, так что ловить отмену нечего.
	// Не сразу: ждём входа в аккаунт. Плагины на load подписываются на
	// org.telegram.messenger.NotificationCenter и зовут
	// get_account_instance(); пока сессии нет, все 16 падают одинаково и
	// одинаково молчат (в живом логе это был my_id=0).
	waitForAccount();
}

void Host::waitForAccount() {
	// Ждём не «приложение запустилось», а «аккаунт есть». Причина в
	// plugin_manager: плагины на load подписываются на
	// org.telegram.messenger.NotificationCenter и зовут
	// get_account_instance(). Пока сессии нет, все 16 падают одинаково и
	// одинаково молчат — в живом логе это был my_id=0. Ждать полезно и
	// безопасно: вход занимает секунды, а потолок нужен, чтобы клиент,
	// которому так и не залогинились, всё равно получил плагины (без
	// аккаунта они бесполезны, но меню и настройки работают).
	auto poller = new QTimer();
	poller->setInterval(1000);
	QObject::connect(poller, &QTimer::timeout, poller, [this, poller] {
		if (accountReady()) {
			poller->stop();
			startLoader();
			return;
		}
		++_waitedSeconds;
		if (_waitedSeconds < 180) {
			return;
		}
		// Не залогинились за три минуты — грузим как есть, но говорим об
		// этом в лог, иначе потом нечем объяснить «плагины молчат».
		poller->stop();
		writeLog(QStringLiteral(
			"[xuogram] аккаунт не появился за 180 с — грузим плагины без него"));
		startLoader();
	});
	poller->start();
	writeLog(QStringLiteral("[xuogram] ждём аккаунт перед загрузкой плагинов"));
}

void Host::startLoader() {
	if (_loading.exchange(true)) {
		return;
	}
	_loadDone.store(false);
	writeLog(QStringLiteral("[xuogram] загрузка: создаём поток"));

	// Именно std::thread, а не QThread::create().
	//
	// QThread::create() выглядит подходящим, но не работает: он заворачивает
	// функцию в QueuedConnection-событие, которое должно отработать в цикле
	// событий нового потока. В нашем клиенте этого цикла не случается —
	// функция не начинает выполняться вообще (проверено маркерами: «вошли в
	// поток» в логе так и не появляется). Свой поток без цикла событий ничего
	// лишнего не тащит, а плагины всё равно общаются с GUI через
	// callbacks.runOnUiThread, а не через наш поток.
	_loader = std::make_unique<std::thread>([this] {
		writeLog(QStringLiteral("[xuogram] загрузка: вошли в поток"));
		loadEverything();
		writeLog(QStringLiteral("[xuogram] загрузка: поток закончил"));
		_loadDone.store(true);
	});
	writeLog(QStringLiteral("[xuogram] загрузка: поток создан"));
}

void Host::stop() noexcept {
	if (!_ready) {
		return;
	}
	_ready = false;

	// Выгружать Python, пока его ещё трогает поток загрузки, нельзя.
	if (_loader && _loader->joinable()) {
		if (!_loadDone.load()) {
			// Ждём, но не вечно: приложение всё равно выходит.
			for (int i = 0; i < 300 && !_loadDone.load(); ++i) {
				QThread::msleep(50);
			}
		}
		if (!_loadDone.load()) {
			qWarning().noquote()
				<< kTag
				<< "поток загрузки не завершился — выгрузка плагинов пропущена";
			// join() не вызываем: std::thread в состоянии terminate это
			// аварийное завершение процесса, что хуже пропущенной выгрузки.
			return;
		}
		_loader->join();
	}
	_loader.reset();

	Python::unloadAll();
	closeBridgeWindows();
}

bool Host::reload(const QString &pluginId) {
	if (!_ready) {
		return false;
	}
	QString report;
	const bool ok = Python::reloadPlugin(pluginId, &report);
	if (!ok && !report.isEmpty()) {
		writeLog(QStringLiteral("reload %1: %2").arg(pluginId, report));
	}
	const auto counts = Python::pluginCounts();
	updateBurgerMenuLabel(counts.total, counts.enabled);
	return ok;
}

} // namespace Xuogram
