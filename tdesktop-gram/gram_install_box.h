/*
This file is part of Telegram Desktop,
the official desktop application for the Telegram messaging service.

For license and copyright information please follow this link:
https://github.com/telegramdesktop/tdesktop/blob/master/LEGAL
*/
#pragma once

// xuoGram: установка плагина по клику на файл *.moi в чате.
//
// Точка входа — перехват в Data::ResolveDocument (data_document_resolver.cpp):
// клик по документу с именем *.moi НЕ открывает/не сохраняет файл, а
// показывает КОМПАКТНУЮ ПАНЕЛЬ УСТАНОВКИ — Ui::RpWidget поверх окна чата,
// прижатую к низу (как Ui::Toast, но без авто-исчезновения). Панель
// закрывается кликом вне её, Esc, переключением чата; после установки —
// тост и закрытие. Если файл ещё не скачан — сначала штатная загрузка,
// панель открывается по её завершению.

#include "base/basic_types.h"

#include <QtCore/QString>

class DocumentData;
struct FullMsgId;

namespace Window {
class SessionController;
} // namespace Window

namespace Gram {

// Панель установки: если document уже скачан — открыть сразу с путём
// файла; иначе запустить штатную загрузку и открыть панель по её
// завершению.
void ShowMoiInstallCard(
	not_null<Window::SessionController*> controller,
	not_null<DocumentData*> document,
	FullMsgId itemId);

// Компактная панель установки по готовому .moi файлу (поверх окна чата).
void ShowInstallPanel(
	not_null<Window::SessionController*> controller,
	const QString &moiFilePath);

} // namespace Gram
