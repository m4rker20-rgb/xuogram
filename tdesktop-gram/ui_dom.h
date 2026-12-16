/*
This file is part of Telegram Desktop,
the official desktop application for the Telegram messaging service.

For license and copyright information please follow this link:
https://github.com/telegramdesktop/tdesktop/blob/master/LEGAL
*/
#pragma once

// xuoGram UI-DOM: универсальный доступ плагинов к виджетам клиента.
// См. комментарий в gram/ui_dom.cpp.

class QString;

namespace Gram {

// Снять дерево виджетов и dispatch'нуть ui-хук ("ui.ready"/"ui.changed"),
// применив вернувшиеся правки плагинов. Вызывается после boot'а плагинов
// и при изменении набора плагинов.
void DispatchUiHook(const QString &hook);

// Очистить ui-правки и откатить изменения: pluginId непустой — только этого
// плагина; пустой — всех. Вызывается при выключении/удалении плагина.
void ClearUiEdits(const QString &pluginId = QString());

} // namespace Gram
