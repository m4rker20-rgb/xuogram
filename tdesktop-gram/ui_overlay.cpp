// xuoGram UI-DOM: плавающий оверлей плагина.
//
// Плагин заказывает виджет правкой {"node":"xuo-overlay-<id>","create":{...}}
// через xuo.ui_create (ui-канал, gram/ui_dom.cpp). Клиент создаёт дочерний
// виджет ГЛАВНОГО окна с raise() — он поверх всех панелей, но внутри
// приложения. Скругление, полупрозрачная «стеклянная» подложка (grab области
// под виджетом -> downscale/upscale = дешёвое размытие, кэш), рамка, текст.
// Перетаскивание мышью встроено (LMB press + move).
//
// Повторный ShowOverlay с тем же id — обновление существующего (позиция,
// размер, текст, blur). hide() через ui_invoke "hide" прячет; show()
// возвращает. Реестр хранит QPointer — закрытие окна чистит само.

#include "gram/ui_overlay.h"

#include "base/basic_types.h"
#include "ui/rp_widget.h"

#include <QtCore/QMap>
#include <QtCore/QPointer>
#include <QtGui/QPainter>
#include <QtGui/QPainterPath>
#include <QtGui/QPixmap>
#include <QtWidgets/QApplication>

namespace Gram::Ui {
namespace {

constexpr auto kDefaultWidth = 240;
constexpr auto kDefaultHeight = 140;
constexpr auto kDefaultRadius = 16;

// Скруглённая плашка: drag мышью + blur-подложка + текст.
class OverlayWidget final : public ::Ui::RpWidget {
public:
	OverlayWidget(not_null<::Ui::RpWidget*> parent)
	: ::Ui::RpWidget(parent) {
		setWindowFlag(Qt::Window, false);
		setAttribute(Qt::WA_TranslucentBackground, true);
		setMouseTracking(false);
		setCursor(style::cur_sizeall);
		show();
		raise();
	}

	void applyProps(const QJsonObject &props) {
		auto rect = geometry();
		rect.moveTo(
			props.value(u"x"_q).toInt(60),
			props.value(u"y"_q).toInt(60));
		rect.setWidth(props.value(u"w"_q).toInt(kDefaultWidth));
		rect.setHeight(props.value(u"h"_q).toInt(kDefaultHeight));
		setGeometry(rect);
		_radius = props.value(u"radius"_q).toInt(kDefaultRadius);
		_blur = props.value(u"blur"_q).toBool(true);
		_text = props.value(u"text"_q).toString();
		if (!_text.isEmpty() && props.value(u"text"_q).isString()) {
			// Плагин передаёт JSON-строкой — срезаем кавычки для показа.
			const auto raw = _text;
			if (raw.size() >= 2 && raw.startsWith(u'"') && raw.endsWith(u'"')) {
				_text = raw.mid(1, raw.size() - 2);
			}
		}
		update();
		raise();
	}

protected:
	void paintEvent(QPaintEvent *event) override {
		QPainter p(this);
		p.setRenderHint(QPainter::Antialiasing, true);
		const auto path = RoundedPath(rect(), _radius);
		// Тонировочная «стеклянная» плёнка. РАНЬШЕ здесь был grab() родителя
		// с downscale/upscale («настоящий» blur) — на GL/RHI-окне Telegram
		// захват внутри paintEvent вызывает краш (рекурсия рендера), поэтому
		// стекло эмулируем безопасно: вертикальный световой блик поверх
		// полупрозрачной тонировки.
		p.fillPath(path, QColor(18, 20, 26, 170));
		if (_blur) {
			auto gloss = QLinearGradient(
				QPointF(0, 0),
				QPointF(0, height() * 0.55));
			gloss.setColorAt(0.0, QColor(255, 255, 255, 42));
			gloss.setColorAt(1.0, QColor(255, 255, 255, 0));
			p.fillPath(path, gloss);
		}
		p.setPen(QPen(QColor(255, 255, 255, 70), 1.2));
		p.drawPath(path);
		if (!_text.isEmpty()) {
			p.setPen(QColor(240, 242, 248, 230));
			p.setFont(font());
			p.drawText(rect().adjusted(12, 12, -12, -12), 0, _text);
		}
	}

	void mousePressEvent(QMouseEvent *event) override {
		if (event->button() == Qt::LeftButton) {
			_dragOffset = event->position().toPoint();
			_dragging = true;
			grabMouse();
		}
	}

	void mouseMoveEvent(QMouseEvent *event) override {
		if (_dragging) {
			const auto pos = mapToParent(event->position().toPoint())
				- _dragOffset;
			move(pos);
			update();
		}
	}

	void mouseReleaseEvent(QMouseEvent *event) override {
		if (event->button() == Qt::LeftButton && _dragging) {
			_dragging = false;
			releaseMouse();
		}
	}

private:
	[[nodiscard]] QPainterPath RoundedPath(const QRect &r, int radius) const {
		auto path = QPainterPath();
		path.addRoundedRect(r, radius, radius);
		return path;
	}

	bool _blur = true;
	int _radius = kDefaultRadius;
	bool _dragging = false;
	QPoint _dragOffset;
	QString _text;
};

struct OverlayEntry {
	QPointer<OverlayWidget> widget;
	QString owner;
};

QMap<QString, OverlayEntry> &Overlays() {
	static QMap<QString, OverlayEntry> map;
	return map;
}

not_null<::Ui::RpWidget*> MainWindowOrFirst() {
	const auto windows = QApplication::topLevelWidgets();
	for (const auto window : windows) {
		if (window && window->objectName() == u"MainWindow") {
			return static_cast<::Ui::RpWidget*>(window);
		}
	}
	for (const auto window : windows) {
		if (window && window->isVisible()) {
			return static_cast<::Ui::RpWidget*>(window);
		}
	}
	return static_cast<::Ui::RpWidget*>(windows.first());
}


} // namespace

void ShowOverlay(
		const QString &id,
		const QJsonObject &props,
		const QString &owner) {
	auto &map = Overlays();
	auto it = map.find(id);
	if (it == map.end() || !it.value().widget) {
		const auto widget = new OverlayWidget(MainWindowOrFirst());
		widget->setObjectName(u"xuo-overlay-"_q + id);
		it = map.insert(id, OverlayEntry{ widget, owner });
	} else if (!owner.isEmpty()) {
		it.value().owner = owner;
	}
	it.value().widget->applyProps(props);
}

void DestroyOverlays(const QString &owner) {
	auto &map = Overlays();
	for (auto it = map.begin(); it != map.end(); ) {
		if (!owner.isEmpty() && it.value().owner != owner) {
			++it;
			continue;
		}
		// deleteLater: если вызов из кода UI-события — безопасное удаление.
		if (auto widget = it.value().widget) {
			widget->deleteLater();
		}
		it = map.erase(it);
	}
}

} // namespace Gram::Ui
