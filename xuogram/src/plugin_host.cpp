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
#include <QtCore/QTextStream>
#include <QtCore/QThread>
#include <QtCore/QMetaObject>

#include <functional>

#ifdef Q_OS_WIN
#include <Windows.h>
#include <cwchar>
#endif

namespace Xuogram {
namespace {

QMutex g_logMutex;
QString g_logPath;

constexpr auto kTag = "[xuogram] ";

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
		return QMetaObject::invokeMethod(app, [task] { task(); },
										Qt::BlockingQueuedConnection);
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
	loadEverything();
	_ready = true;
}

void Host::stop() noexcept {
	if (!_ready) {
		return;
	}
	Python::unloadAll();
	closeBridgeWindows();
	_ready = false;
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
