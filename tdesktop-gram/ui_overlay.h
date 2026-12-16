/*
This file is part of Telegram Desktop,
the official desktop application for the Telegram messaging service.

For license and copyright information please follow this link:
https://github.com/telegramdesktop/tdesktop/blob/master/LEGAL
*/
#pragma once

// xuoGram UI-DOM: плавающий оверлей плагина — скруглённая плашка с
// blur-подложкой поверх всех панелей ТГ (внутри главного окна),
// перетаскивается мышью. Создаётся по правке {"create":{...}} из плагина
// (xuo.ui_create, см. gram/ui_dom.cpp). См. gram/ui_overlay.cpp.

class QJsonObject;
class QString;

namespace Gram::Ui {

// Создать или обновить оверлей с id (objectName "xuo-overlay-<id>").
// props: x,y,w,h (px), radius (px), blur (bool), text (string).
// owner — id плагина-владельца (для точечного удаления при его выключении).
void ShowOverlay(
	const QString &id,
	const QJsonObject &props,
	const QString &owner);

// Уничтожить оверлеи: owner непустой — только этого плагина; пустой — все.
void DestroyOverlays(const QString &owner = QString());

} // namespace Gram::Ui
