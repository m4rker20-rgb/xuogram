/*
 * Мост xuogram к tdesktop.
 *
 * Файл, который знает и про Qt, и про внутренности Telegram Desktop.
 * Всё остальное общается с приложением через
 * Xuogram::Python::HostCallbacks — поэтому сам CPython-мост собирается и
 * тестируется без Qt вообще. Второй такой файл — burger_menu.cpp, он
 * добавляет пункт xuogram в бургер-меню.
 *
 * Включается только в сборку Telegram: его .cpp добавлен в ту же цель,
 * поэтому видит Telegram/SourceFiles и все публичные include-каталоги
 * lib_base, lib_ui и остальных библиотек (см. cmake/init_target.cmake).
 */

#pragma once

#include "python/python_bridge.h"

#include <functional>

namespace Xuogram {

// Заполняет callbacks реальными реализациями. Вызывается один раз из
// PluginHost, уже в GUI-потоке.
void installTDesktopCallbacks(Python::HostCallbacks &callbacks);

// Кто обрабатывает нажатие пункта меню и открытие настроек. Ставится
// PluginHost: только он умеет возвращаться в Python.
void setBridgeMenuAction(std::function<void(quint32 handle)> action);
void setBridgeSettingsOpener(std::function<void(quint32 pluginId)> opener);

// Закрывает окно меню плагинов, если оно открыто. Вызывается при выгрузке.
void closeBridgeWindows() noexcept;

// Показывает окно с пунктами меню, которые плагины зарегистрировали через
// addMenuItem. Зовётся из Python (callbacks.showMenu) и из пункта
// бургер-меню Telegram (burger_menu.cpp).
void showPluginMenuWindow();

} // namespace Xuogram
