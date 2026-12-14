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
void ShowOverlay(const QString &id, const QJsonObject &props);

// Уничтожить ВСЕ оверлеи плагинов (выключение/удаление плагина —
// созданные виджеты не должны переживать своего хозяина).
void DestroyOverlays();

} // namespace Gram::Ui
