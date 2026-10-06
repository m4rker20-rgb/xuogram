/*
This file is part of xuogram, Telegram Desktop fork with a plugin system.
This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
*/
#include "xuogram_paths.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QDir>
#include <QtCore/QFileInfo>
#include <QtCore/QProcessEnvironment>

namespace Xuogram {
namespace {

Paths g_paths;
bool g_resolved = false;

QString env(const char *name) {
	return QProcessEnvironment::systemEnvironment().value(
		QString::fromLatin1(name));
}

// Ищем каталог с полным CPython: там обязательно есть include/ и libs/ —
// без них python_bridge.h не скомпилируется, а проверка даёт в лог внятную
// ошибку вместо падения на первом же импорте.
QString findPythonHome(const QString &appDir) {
	const QStringList candidates{
		env("XUOGRAM_PYTHON_HOME"),
		appDir + QStringLiteral("/xuogram-python"),
		appDir + QStringLiteral("/../xuogram-python"),
		appDir + QStringLiteral("/../ThirdParty/python"),
		QDir::currentPath() + QStringLiteral("/ThirdParty/python"),
	};
	for (const auto &candidate : candidates) {
		if (candidate.isEmpty()) {
			continue;
		}
		const QDir dir(candidate);
		if (dir.exists(QStringLiteral("libs"))
			&& dir.exists(QStringLiteral("Lib"))) {
			return dir.absolutePath();
		}
	}
	return {};
}

QString findRuntimeDir(const QString &appDir) {
	const QStringList candidates{
		env("XUOGRAM_RUNTIME_DIR"),
		appDir + QStringLiteral("/xuogram-runtime"),
		appDir + QStringLiteral("/../xuogram/runtime"),
	};
	for (const auto &candidate : candidates) {
		if (candidate.isEmpty()) {
			continue;
		}
		if (QFileInfo::exists(candidate
							 + QStringLiteral("/base_plugin.py"))) {
			return QDir(candidate).absolutePath();
		}
	}
	return {};
}

} // namespace

void resolvePaths() {
	if (g_resolved) {
		return;
	}
	g_resolved = true;

	g_paths.appDir = QDir(QCoreApplication::applicationDirPath())
						 .absolutePath();

	// Каталог с данными. Пользователь может переопределить его переменной
	// окружения — этим пользуются тесты и портативная сборка.
	auto dataRoot = env("XUOGRAM_DATA_DIR");
	if (dataRoot.isEmpty()) {
		dataRoot = QDir::homePath() + QStringLiteral("/.xuogram");
	}
	g_paths.stateDir = QDir(dataRoot).absolutePath();
	g_paths.pluginsDir = g_paths.stateDir
		+ QStringLiteral("/.plugins_xuogram");
	g_paths.pythonHome = findPythonHome(g_paths.appDir);
	g_paths.runtimeDir = findRuntimeDir(g_paths.appDir);

	QDir().mkpath(g_paths.pluginsDir);
	QDir().mkpath(g_paths.stateDir);
}

void setDataPathForTesting(const QString &path) {
	g_resolved = true;
	g_paths.appDir = QDir(QCoreApplication::applicationDirPath())
						 .absolutePath();
	g_paths.stateDir = QDir(path).absolutePath();
	g_paths.pluginsDir = g_paths.stateDir
		+ QStringLiteral("/.plugins_xuogram");
	g_paths.pythonHome = findPythonHome(g_paths.appDir);
	g_paths.runtimeDir = findRuntimeDir(g_paths.appDir);
	QDir().mkpath(g_paths.pluginsDir);
	QDir().mkpath(g_paths.stateDir);
}

const Paths &paths() noexcept {
	resolvePaths();
	return g_paths;
}

} // namespace Xuogram
