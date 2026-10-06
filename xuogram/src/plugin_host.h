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

// Оркестратор: поднимает CPython, отдаёт мосту host-колбэки и просит
// Python-менеджер загрузить все .plugin из папки плагинов. Никаких
// зависимостей от внутренностей tdesktop — этот файл обязан компилироваться
// и работать, даже если сборка клиента не удалась.
class Host {
public:
	static Host &instance();

	// Полный цикл: пути -> CPython -> plugin_manager -> загрузка плагинов.
	// Идемпотентен; при повторном вызове ничего не делает.
	void start();

	// Выгружает все плагины. Вызывается при выходе из приложения.
	void stop() noexcept;

	[[nodiscard]] bool ready() const noexcept { return _ready; }
	[[nodiscard]] QString lastError() const { return _error; }

	// Куда пишут плагины через self.log(). Дублируется в %data%/xuogram.log.
	void writeLog(const QString &line);

	// Перезагрузить один плагин (id из PluginInfo.plugin_id).
	bool reload(const QString &pluginId);

private:
	Host() = default;
	~Host() = default;
	Host(const Host &) = delete;
	Host &operator=(const Host &) = delete;

	bool bringUpInterpreter();
	void loadEverything();

	bool _ready = false;
	QString _error;
	int _nextPluginId = 1;
};

} // namespace Xuogram
