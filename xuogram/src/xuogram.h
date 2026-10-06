/*
This file is part of xuogram, Telegram Desktop fork with a plugin system.
This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
*/
#pragma once

// Точка входа в плагин-систему xuogram.
//
// Запускается автоматически при создании QCoreApplication (макрос Qt
// Q_COREAPP_STARTUP_FUNCTION), то есть ДО появления главного окна и ДО
// авторизации. Никакие файлы tdesktop при этом не меняются: единственная
// точка контакта — target_sources(Telegram ...) в xuogram/CMakeLists.txt.

namespace Xuogram {

inline namespace v1 {

// Одноразовая инициализация. Идемпотентна: может быть вызвана несколько
// раз (регистрация через Qt-макрос дублируется в каждом нашем TU).
// Объявление обязано дословно совпадать с одноимённым в
// xuogram/inject/xuogram_force.h — этот заголовок подставляется через /FI
// во все единицы трансляции цели Telegram, и любое расхождение даст две
// разные функции с одним именем.
void Startup();

} // namespace v1
} // namespace Xuogram
