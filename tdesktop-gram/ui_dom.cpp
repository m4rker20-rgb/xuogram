// xuoGram: UI-DOM — универсальный доступ плагинов к виджетам клиента.
//
// Модель: клиент снимает дерево QWidget (payload {"tree":...}) и зовёт
// хост-хуки ui.ready / ui.changed. Плагин ищет узлы (xuo.ui_find) и
// копит правки (xuo.ui_set / xuo.ui_invoke) — хост отдаёт их обратно
// в rewrite-канале как {"ui_edits":[...]}. Клиент применяет правки к
// реальным виджетам (поиск по objectName, затем по className).
//
// Переживание пересоздания виджетов: реестр правок хранит QPointer на
// цель; таймер reapply переустанавливает свойства только если цель
// жива (или ищет заново, если виджет пересоздан). Полного обхода дерева
// на каждый тик нет.
//
// Безопасность: снимок и правки требуют permissions ui_read / ui_write
// (проверяются в хосте); правки чисто локальные, сервер не участвует.

#include "gram/ui_dom.h"

#include "gram/plugins_bridge.h"
#include "gram/ui_overlay.h"

#include <algorithm>
#include <QtCore/QFile>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QMap>
#include <QtCore/QPointer>
#include <QtCore/QTimer>
#include <QtWidgets/QApplication>
#include <QtWidgets/QPushButton>
#include <QtWidgets/QWidget>

namespace Gram {
namespace {

constexpr auto kSnapshotDepth = 5;
constexpr auto kSnapshotMaxNodes = 3000;
constexpr auto kReapplyIntervalMs = 2000;

// Одна правка: свойства + закэшированная цель (QPointer обнулится сам,
// если виджет уничтожен — тогда ищем заново) + владелец (id плагина)
// и исходные свойства виджета до правки (для отката при выключении).
struct UiEdit {
	QJsonObject props;
	QPointer<QWidget> target;
	QString owner;
	QJsonObject original;
};

QMap<QString, UiEdit> &UiEdits() {
	static QMap<QString, UiEdit> edits;
	return edits;
}

// Снимок исходных свойств виджета до правки плагина (для отката).
QJsonObject CaptureOriginal(QWidget *widget) {
	auto original = QJsonObject();
	if (!widget) {
		return original;
	}
	original.insert(u"visible"_q, !widget->isHidden());
	original.insert(u"enabled"_q, widget->isEnabled());
	original.insert(u"x"_q, widget->x());
	original.insert(u"y"_q, widget->y());
	original.insert(u"width"_q, widget->width());
	original.insert(u"height"_q, widget->height());
	original.insert(u"tooltip"_q, widget->toolTip());
	original.insert(u"style_sheet"_q, widget->styleSheet());
	const auto text = widget->property("text");
	if (text.isValid()) {
		original.insert(u"text"_q, text.toString());
	}
	return original;
}

// Обойти виджет и его детей, строя JSON-узел снимка.
void AppendNode(
		const QObject *object,
		int depth,
		int &budget,
		QJsonObject &out) {
	if (!object || budget <= 0) {
		return;
	}
	--budget;
	const auto widget = qobject_cast<const QWidget*>(object);
	auto node = QJsonObject{
		{ u"name"_q, object->objectName() },
		{ u"class"_q, QLatin1String(object->metaObject()->className()) },
		{ u"visible"_q, widget ? widget->isVisible() : false },
	};
	if (widget) {
		const auto geo = widget->geometry();
		node.insert(u"geo"_q, QJsonArray{
			geo.x(), geo.y(), geo.width(), geo.height() });
		node.insert(u"enabled"_q, widget->isEnabled());
		const auto text = object->property("text");
		if (text.isValid()) {
			node.insert(u"text"_q, text.toString());
		}
		const auto tooltip = widget->toolTip();
		if (!tooltip.isEmpty()) {
			node.insert(u"tooltip"_q, tooltip);
		}
	}
	if (depth < kSnapshotDepth) {
		auto children = QJsonArray();
		for (const auto child : object->children()) {
			if (!qobject_cast<const QWidget*>(child)) {
				continue;
			}
			auto sub = QJsonObject();
			AppendNode(child, depth + 1, budget, sub);
			if (!sub.isEmpty()) {
				children.append(sub);
			}
		}
		node.insert(u"children"_q, children);
	}
	out = node;
}

// Снимок всех верхнеуровневых окон под общим корнем.
// Главное окно — первым (плагины чаще всего правят его subtree,
// а бюджет узлов ограничен: не даём служебным окнам съесть его).
QJsonObject BuildTreeSnapshot() {
	auto budget = kSnapshotMaxNodes;
	auto children = QJsonArray();
	auto windows = QApplication::topLevelWidgets();
	std::stable_partition(
		windows.begin(),
		windows.end(),
		[](const QWidget *w) { return w && w->objectName() == u"MainWindow"; });
	for (const auto window : windows) {
		if (!window || budget <= 0) {
			continue;
		}
		auto node = QJsonObject();
		AppendNode(window, 0, budget, node);
		if (!node.isEmpty()) {
			children.append(node);
		}
	}
	return QJsonObject{
		{ u"name"_q, u"root"_q },
		{ u"class"_q, u"Application"_q },
		{ u"children"_q, children },
	};
}

// Совпадение ключа с именем класса: точное ИЛИ по хвосту после последнего
// "::" (классы tdesktop живут в namespace — Window::MainWindow и т.п.,
// а плагину естественно писать просто "MainWindow").
[[nodiscard]] bool ClassMatches(const QObject *object, const QString &key) {
	const auto cls = QLatin1String(object->metaObject()->className());
	if (cls == key) {
		return true;
	}
	const auto tail = cls.right(cls.size() - cls.lastIndexOf(u"::"_q) - 2);
	// lastIndexOf вернул -1 при отсутствии "::" — tail станет мусором,
	// отсекаем: хвост совпадает только если "::" вообще был.
	return (cls.contains(u"::"_q) && tail == key);
}

// Найти виджет по ключу: сначала точное objectName, затем имя класса.
QWidget *FindWidget(const QString &key) {
	if (key.isEmpty()) {
		return nullptr;
	}
	const auto windows = QApplication::topLevelWidgets();
	for (const auto widget : windows) {
		if (widget && widget->objectName() == key) {
			return widget;
		}
	}
	for (const auto widget : windows) {
		if (widget && ClassMatches(widget, key)) {
			return widget;
		}
	}
	// Обход в глубину по всем окнам (дороже, но ключ может быть глубоким).
	for (const auto window : windows) {
		if (!window) {
			continue;
		}
		const auto children = window->findChildren<QWidget*>();
		for (const auto widget : children) {
			if (widget->objectName() == key || ClassMatches(widget, key)) {
				return widget;
			}
		}
	}
	return nullptr;
}

// Применить свойства одной правки к виджету.
void ApplyProps(QWidget *widget, const QJsonObject &props) {
	if (!widget) {
		return;
	}
	if (props.contains(u"visible"_q)) {
		widget->setVisible(props.value(u"visible"_q).toBool());
	}
	if (props.contains(u"enabled"_q)) {
		widget->setEnabled(props.value(u"enabled"_q).toBool());
	}
	if (props.contains(u"opacity"_q) && widget->isWindow()) {
		// Прозрачность работает только у окон; для дочерних виджетов
		// это задача слоя темы (PaintBubble/ChatStyle), не UI-DOM.
		widget->setWindowOpacity(props.value(u"opacity"_q).toDouble());
	}
	if (props.contains(u"text"_q)) {
		widget->setProperty("text", props.value(u"text"_q).toString());
	}
	if (props.contains(u"tooltip"_q)) {
		widget->setToolTip(props.value(u"tooltip"_q).toString());
	}
	if (props.contains(u"style_sheet"_q)) {
		widget->setStyleSheet(props.value(u"style_sheet"_q).toString());
	}
	const auto geo = widget->geometry();
	auto rect = geo;
	if (props.contains(u"x"_q)) {
		rect.moveLeft(props.value(u"x"_q).toInt());
	}
	if (props.contains(u"y"_q)) {
		rect.moveTop(props.value(u"y"_q).toInt());
	}
	if (props.contains(u"width"_q)) {
		rect.setWidth(props.value(u"width"_q).toInt());
	}
	if (props.contains(u"height"_q)) {
		rect.setHeight(props.value(u"height"_q).toInt());
	}
	if (rect != geo) {
		widget->setGeometry(rect);
	}
	widget->update();
}

// Переapply-ить реестр: цель жива — просто переустановить свойства;
// виджет пересоздан (QPointer обнулился) — найти заново.
void ReapplyEdits() {
	auto &edits = UiEdits();
	if (edits.isEmpty()) {
		return;
	}
	for (auto it = edits.begin(); it != edits.end(); ++it) {
		auto &edit = it.value();
		if (!edit.target) {
			edit.target = FindWidget(it.key());
		}
		ApplyProps(edit.target, edit.props);
	}
}

// Таймер reapply: запускается при первой правке, живёт до конца процесса.
// При пустом реестре выходит сразу (дёшево).
void EnsureReapplyTimer() {
	static QTimer *timer = [] {
		auto t = new QTimer();
		t->setInterval(kReapplyIntervalMs);
		QObject::connect(t, &QTimer::timeout, ReapplyEdits);
		t->start();
		return t;
	}();
	Q_UNUSED(timer);
}

} // namespace

void DispatchUiHook(const QString &hook) {
#if defined Q_OS_WIN
	const auto tree = BuildTreeSnapshot();
	if (tree.value(u"children"_q).toArray().isEmpty()) {
		return; // окон ещё нет (ранний старт)
	}
	const auto payloadDoc = QJsonDocument(
		QJsonObject{ { u"tree"_q, tree } });
	const auto payload = QString::fromUtf8(payloadDoc.toJson(QJsonDocument::Compact));
	const auto raw = DispatchRawEvent(hook, payload);
	if (raw.isEmpty()) {
		LogLine(u"UI-DOM hook=%1: правок нет (payload %2 байт)"_q
			.arg(hook)
			.arg(payload.size()));
		// Диагностика: снимок дерева, ушедший плагину, в файл рядом с логом.
		QFile dump(PluginsPath() + u"/xuogram-tree.json"_q);
		if (dump.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
			dump.write(payload.toUtf8());
		}
		return;
	}
	LogLine(u"UI-DOM hook=%1: ответ=%2"_q
		.arg(hook)
		.arg(raw.left(60)));
	const auto doc = QJsonDocument::fromJson(raw).object();
	const auto docPluginId = doc.value(u"plugin"_q).toString();
	const auto edits = doc.value(u"ui_edits"_q).toArray();
	auto applied = 0;
	for (const auto editValue : edits) {
		const auto edit = editValue.toObject();
		// Владелец правки: поле owner (склейка нескольких плагинов) или
		// верхнеуровневое plugin (одиночный ответ старого формата).
		const auto ownerField = edit.value(u"owner"_q).toString();
		const auto pluginId = ownerField.isEmpty()
			? docPluginId
			: ownerField;
		const auto node = edit.value(u"node"_q).toString();
		if (node.isEmpty()) {
			continue;
		}
		// Создание НОВОГО виджета — до FindWidget (виджета ещё нет).
		// Сейчас — только оверлей: скруглённая плашка с blur и drag
		// мышью (gram/ui_overlay.cpp).
		const auto create = edit.value(u"create"_q).toObject();
		if (!create.isEmpty()) {
			Gram::Ui::ShowOverlay(node, create, pluginId);
			++applied;
			continue;
		}
		const auto widget = FindWidget(node);
		if (!widget) {
			LogLine(u"UI-DOM узел не найден: %1"_q.arg(node));
			continue;
		}
		const auto invoke = edit.value(u"invoke"_q);
		if (invoke.isString()) {
			// Действия одноразовые — в реестр не кладём.
			const auto action = invoke.toString();
			if (action == u"hide"_q) {
				widget->hide();
			} else if (action == u"show"_q) {
				widget->show();
			} else if (action == u"enable"_q) {
				widget->setEnabled(true);
			} else if (action == u"disable"_q) {
				widget->setEnabled(false);
			} else if (action == u"click"_q) {
				if (auto button = qobject_cast<QPushButton*>(widget)) {
					button->click();
				}
			}
			++applied;
			continue;
		}
		const auto props = edit.value(u"set"_q).toObject();
		if (!props.isEmpty()) {
			auto &map = UiEdits();
			const auto it = map.find(node);
			if (it == map.end()) {
				// Первая правка узла: запоминаем исходные свойства.
				map.insert(node, UiEdit{
					props,
					widget,
					pluginId,
					CaptureOriginal(widget),
				});
			} else {
				it->props = props;
				it->target = widget;
				if (!pluginId.isEmpty()) {
					it->owner = pluginId;
				}
			}
			ApplyProps(widget, props);
			++applied;
		}
	}
	LogLine(u"UI-DOM hook=%1: правок=%2 применено=%3"_q
		.arg(hook)
		.arg(edits.size())
		.arg(applied));
	if (applied > 0) {
		EnsureReapplyTimer();
	}
#endif // Q_OS_WIN
}

void ClearUiEdits(const QString &pluginId) {
	auto &map = UiEdits();
	if (map.isEmpty()) {
		return;
	}
	for (auto it = map.begin(); it != map.end(); ) {
		if (!pluginId.isEmpty() && it.value().owner != pluginId) {
			++it;
			continue;
		}
		// Откат: возвращаем виджету исходные свойства до правки плагина.
		if (auto widget = it.value().target) {
			ApplyProps(widget, it.value().original);
		}
		it = map.erase(it);
	}
}

} // namespace Gram
