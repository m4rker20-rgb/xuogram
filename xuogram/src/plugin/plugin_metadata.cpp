/*
This file is part of xuogram, Telegram Desktop fork with a plugin system.
This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
*/
#include "plugin/plugin_metadata.h"

#include <QtCore/QRegularExpression>
#include <QtCore/QVersionNumber>

namespace Xuogram {
namespace {

// Поддерживаемые литералы Python: "..." '...' """...""" '''...'''
// и склейка соседних строковых литералов ("a" "b").
[[nodiscard]] QString ExtractField(const QByteArray &data, const char *name) {
	const auto escaped = QRegularExpression::escape(QString::fromLatin1(name));
	static const auto re = QRegularExpression(
		QString::fromLatin1(
			"^\\s*__%1__\\s*[:=]\\s*"
			"(?:\"\"\"(.*?)\"\"\"|'''(.*?)'''|\"([^\"\\\\]|\\\\.)*\"|'([^'\\\\]|\\\\.)*')\\s*(?:#.*)?$"
		).arg(escaped),
		QRegularExpression::MultilineOption);

	const auto match = re.match(QString::fromUtf8(data));
	if (!match.hasMatch()) {
		return QString();
	}

	// Группы: 1 = triple-double, 2 = triple-single, 3 = double, 4 = single.
	auto value = match.captured(1).isNull()
		? (match.captured(2).isNull()
			? (match.captured(3).isNull() ? match.captured(4) : match.captured(3))
			: match.captured(2))
		: match.captured(1);
	value = value.trimmed();
	// Склейка литералов: "foo" "bar" -> "foobar".
	if (value.contains(u' ') && value.startsWith(u'"') && value.endsWith(u'"')) {
		value = value.mid(1, value.size() - 2);
	}
	return value;
}

[[nodiscard]] QStringList ExtractRequirements(const QByteArray &data) {
	const auto raw = ExtractField(data, "requirements");
	if (raw.isEmpty()) {
		return {};
	}
	auto list = raw.split(u',', Qt::SkipEmptyParts);
	for (auto &item : list) {
		item = item.trimmed();
	}
	list.removeAll(QString());
	return list;
}

} // namespace

bool PluginMetadata::LooksValid() const {
	static const auto re = QRegularExpression(
		QStringLiteral("^[a-zA-Z][a-zA-Z0-9_-]{1,31}$"));
	return !id.isEmpty()
		&& !name.isEmpty()
		&& re.match(id).hasMatch();
}

namespace {

// QVersionNumber в Qt не имеет isValid(): fromString() молча возвращает
// пустую версию для мусора. Поэтому проверяем формат сами — так мы
// отличаем «не разобрали» от настоящей версии 0.
[[nodiscard]] bool IsPlainVersion(const QString &text) {
	static const auto re = QRegularExpression(
		QStringLiteral("^\\d+(\\.\\d+)*$"));
	return re.match(text).hasMatch();
}

} // namespace

bool PluginMetadata::SatisfiesAppVersion(const QString &appVersion) const {
	const auto trimmed = minVersion.trimmed();
	const auto mineText = appVersion.trimmed();
	if (trimmed.isEmpty() || mineText.isEmpty()) {
		return true;
	}
	auto op = QString();
	auto rest = trimmed;
	static const auto ops = QStringList{
		QStringLiteral(">="),
		QStringLiteral("<="),
		QStringLiteral("=="),
		QStringLiteral(">"),
		QStringLiteral("<"),
	};
	for (const auto &candidate : ops) {
		if (trimmed.startsWith(candidate)) {
			op = candidate;
			rest = trimmed.mid(candidate.size()).trimmed();
			break;
		}
	}
	if (!IsPlainVersion(mineText) || !IsPlainVersion(rest)) {
		return true; // Не мешаем плагину из-за неразобранной версии.
	}
	const auto mine = QVersionNumber::fromString(mineText);
	const auto needed = QVersionNumber::fromString(rest);
	if (mine.isNull() || needed.isNull()) {
		return true;
	}
	if (op.isEmpty() || op == QStringLiteral("==")) {
		return mine == needed;
	} else if (op == QStringLiteral(">=")) {
		return mine >= needed;
	} else if (op == QStringLiteral(">")) {
		return mine > needed;
	} else if (op == QStringLiteral("<=")) {
		return mine <= needed;
	}
	return mine < needed;
}

PluginMetadata ParsePluginMetadata(const QByteArray &data) {
	if (data.isEmpty()) {
		return {};
	}
	// .plugin-файлы небольшие; защищаемся от «zip-bomb» и мусора.
	constexpr auto kMaxSize = 4 * 1024 * 1024;
	if (data.size() > kMaxSize) {
		return {};
	}

	PluginMetadata result;
	result.id = ExtractField(data, "id").left(32);
	result.name = ExtractField(data, "name").left(100);
	result.description = ExtractField(data, "description").left(8000);
	result.author = ExtractField(data, "author").left(200);
	result.version = ExtractField(data, "version").left(32);
	if (result.version.isEmpty()) {
		result.version = QStringLiteral("1.0");
	}
	result.icon = ExtractField(data, "icon").left(128);
	result.minVersion = ExtractField(data, "min_version").left(64);
	result.requirements = ExtractRequirements(data);

	return result;
}

} // namespace Xuogram
