/*
This file is part of xuogram, Telegram Desktop fork with a plugin system.
This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
*/
#pragma once

#include <QtCore/QByteArray>
#include <QtCore/QString>
#include <QtCore/QStringList>

namespace Xuogram {

// Метаданные .plugin-файла.
//
// Формат совместим с тем, что уже умеет разбирать AyuGram Desktop
// (Telegram/SourceFiles/ayu/ui/boxes/plugin_info_box.cpp) и с Android-экосистемой
// AyuGram/exteraGram: это обычный Python-исходник, в котором на верхнем уровне
// заданы «магические» переменные.
//
//   __id__          = "hook_inspector"
//   __name__        = "Hook Inspector"
//   __description__ = """Многострочное описание"""
//   __author__      = "Author"
//   __version__     = "12.0.0"
//   __icon__        = "Konataizumi0_by_fStikBot/6"
//   __min_version__ = ">=12.5.1"
//   __requirements__ = "requests, pillow"
struct PluginMetadata {
	// Идентификатор: ^[a-zA-Z][a-zA-Z0-9_-]{1,31}$
	QString id;
	QString name;
	QString description;
	QString author;
	QString version = u"1.0"_q;
	// Короткое имя набора и индекс стикера в нём (формат "set_name/index").
	QString icon;
	QString minVersion;
	// pip-зависимости (для отображения и для проверки наличия).
	QStringList requirements;

	// true, если файл вообще похож на плагин (есть хотя бы id и имя).
	[[nodiscard]] bool LooksValid() const;
	// Проверка минимальной версии приложения против "__app_version__".
	// Поддерживается префикс-оператор: >=, >, <=, <, == и пустое (любая).
	[[nodiscard]] bool SatisfiesAppVersion(const QString &appVersion) const;
};

// Разбирает содержимое .plugin-файла. Никогда не бросает исключений:
// при любой ошибке возвращает частично заполненную структуру.
[[nodiscard]] PluginMetadata ParsePluginMetadata(const QByteArray &data);

} // namespace Xuogram
