/*
This file is part of xuogram, Telegram Desktop fork with a plugin system.
This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
*/
#pragma once

#include <QString>

#include <atomic>
#include <memory>
#include <thread>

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
	void waitForAccount();
	void startLoader();

	bool _ready = false;
	QString _error;
	int _nextPluginId = 1;

	// Сколько секунд ждём входа в аккаунт перед загрузкой плагинов.
	// Потолок нужен, чтобы клиент, которому так и не залогинились, всё равно
	// получил плагины: без аккаунта они бесполезны, но меню и настройки
	// работают.
	int _waitedSeconds = 0;

	// Признаки жизни потока загрузки.
	//
	// Сам объект QThread хранить нельзя: QThread::create() сам удаляет его по
	// сигналу finished, и указатель на него стал бы висячим ровно тогда, когда
	// он ещё нужен. Поэтому состояние храним сами, а поток живёт ровно до
	// конца loadEverything().
	std::atomic<bool> _loading = { false };
	std::atomic<bool> _loadDone = { true };
	std::unique_ptr<std::thread> _loader;
};

} // namespace Xuogram
