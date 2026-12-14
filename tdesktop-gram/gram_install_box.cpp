/*
This file is part of Telegram Desktop,
the official desktop application for the Telegram messaging service.

For license and copyright information please follow this link:
https://github.com/telegramdesktop/tdesktop/blob/master/LEGAL
*/
#include "gram/gram_install_box.h"

// _q-литералы прилетают из "base/basic_types.h" (включён в заголовке).
#include "base/weak_qptr.h"
#include "core/file_utilities.h"
#include "data/data_document.h"
#include "data/data_file_click_handler.h"
#include "data/data_msg_id.h"
#include "data/data_session.h"
#include "gram/plugins_bridge.h"
#include "gram/ui_dom.h"
#include "history/view/history_view_chat_section.h"
#include "main/main_session.h"
#include "ui/effects/animation_value.h"
#include "ui/effects/animations.h"
#include "ui/painter.h"
#include "ui/rp_widget.h"
#include "ui/text/text.h"
#include "ui/ui_utility.h"
#include "window/main_window.h"
#include "window/window_controller.h"
#include "window/window_session_controller.h"

#include <rpl/rpl.h>
#include <styles/style_basic.h>
#include <styles/style_chat.h>
#include <styles/style_layers.h>

#include <algorithm>

#include <QtCore/QCoreApplication>
#include <QtCore/QFileInfo>
#include <QtGui/QPainterPath>
#include <QtGui/QtEvents>

namespace Gram {
namespace {

// Компактная панель установки (родной вид tdesktop, стилевые константы):
//   * Ui::RpWidget-оверлей в области чата (справа от сайдбара): родитель —
//     HistoryView::ChatWidget (fallback — body widget, как у Ui::Toast),
//     прижата к нижней кромке области чата, ширина = ширина области - 16px
//     боковых отступов;
//   * скруглены ТОЛЬКО верхние углы (st::bubbleRadiusLarge), нижние
//     прилегают к низу впритык (рисуем скруглённый прямоугольник на
//     radius выше виджета — низ обрезается по границе);
//   * вход/выход: слайд снизу + fade, 250ms, anim::easeOutCubic
//     (Ui::Animations::Simple); панель держится, пока не закроют:
//     клик вне панели, Esc, смена чата; после установки — тост + закрытие;
//   * данные manifest.toml — через Gram::InspectPlugin (xuo_inspect):
//     имя/версия/автор/описание/ID реальные; иконка (строка-стикер-id)
//     пока НЕ рендерится.
//
// Стилевые константы (см. lib_ui colors.palette / layers.style / basic.style
// и Telegram ui/chat/chat.style):
//   фон панели          st::boxBg
//   имя                 st::boxTextFg      st::boxTitleFont (16px semibold)
//   версия / ID / desc  st::windowSubTextFg st::normalFont (13) / st::boxTextFont (14)
//   @author             st::windowActiveTextFg
//   иконка              st::windowBgActive + st::activeButtonFg
//   кнопка «Установить» st::activeButtonBg / st::activeButtonBgOver /
//                       st::activeButtonFg + st::boxButtonFont (14px semibold)
//   кнопка «Открыть»    st::boxDividerBg / st::menuBgOver /
//                       st::windowActiveTextFg
constexpr auto kSideMargin = 16;
constexpr auto kTopMargin = 14;
constexpr auto kButtonRadius = 10.;
constexpr auto kButtonHeight = 40;
constexpr auto kButtonGap = 12;

constexpr auto kIconSize = 48;
constexpr auto kIconRadius = 14.;
constexpr auto kIconGlyph = "{ }";
constexpr auto kIconFontSize = 20;

// Верх строки описания: отступ + иконка + зазор.
constexpr auto kDescTop = kTopMargin + kIconSize + 6;

constexpr auto kNameGap = 12;	// иконка -> колонка текста
constexpr auto kVersionGap = 8;	// имя -> версия
constexpr auto kIdGap = 10;		// "ID" -> значение
constexpr auto kMaxDescLines = 3;
constexpr auto kDescToId = 2;
constexpr auto kIdToButtons = 8;
constexpr auto kBottomMargin = 14;

constexpr auto kSlideDuration = 250;

class CardButton final : public Ui::RpWidget {
public:
	CardButton(
		QWidget *parent,
		const QString &text,
		double radius,
		const style::color &base,
		const style::color &hover,
		const style::color &textColor,
		const style::font &font,
		Fn<float64()> opacity,
		Fn<void()> clicked)
	: Ui::RpWidget(parent)
	, _text(text)
	, _radius(radius)
	, _base(base)
	, _hover(hover)
	, _textColor(textColor)
	, _font(font)
	, _opacity(std::move(opacity))
	, _clicked(std::move(clicked)) {
		setCursor(Qt::PointingHandCursor);
	}

protected:
	void paintEvent(QPaintEvent *event) override {
		auto p = Painter(this);
		p.setOpacity(_opacity());
		p.setRenderHint(QPainter::Antialiasing);
		auto path = QPainterPath();
		path.addRoundedRect(QRectF(rect()), _radius, _radius);
		p.fillPath(path, _hovered ? _hover : _base);
		p.setPen(_textColor);
		p.setFont(_font);
		p.drawText(rect(), Qt::AlignCenter, _text);
	}

	void enterEventHook(QEnterEvent *event) override {
		_hovered = true;
		update();
		Ui::RpWidget::enterEventHook(event);
	}

	void leaveEventHook(QEvent *event) override {
		_hovered = false;
		update();
		Ui::RpWidget::leaveEventHook(event);
	}

	void mousePressEvent(QMouseEvent *event) override {
		if (event->button() == Qt::LeftButton && _clicked) {
			_clicked();
		}
	}

private:
	QString _text;
	double _radius = 0.;
	const style::color &_base;
	const style::color &_hover;
	const style::color &_textColor;
	const style::font &_font;
	Fn<float64()> _opacity;
	Fn<void()> _clicked;
	bool _hovered = false;

};

class InstallPanel final : public Ui::RpWidget {
public:
	InstallPanel(
		QWidget *parent,
		not_null<Window::SessionController*> controller,
		const QString &moiFilePath);

	// Анимированное закрытие (слайд вниз + fade). Панель удаляет себя
	// по завершению анимации.
	void closeAnimated();

protected:
	void paintEvent(QPaintEvent *event) override;
	bool eventFilter(QObject *watched, QEvent *event) override;

private:
	void setupTexts();
	void reposition();
	void applyProgress();
	void slideIn();
	void closeNow();
	void drawHeader(Painter &p) const;
	void drawIdRow(Painter &p) const;

	not_null<Window::SessionController*> _controller;
	QString _moiFilePath;

	QString _name;
	QString _version;
	QString _author;
	QString _id;
	QString _icon;
	QString _descriptionText;
	// Планин с этим id уже установлен — кнопка «Обновить».
	bool _installed = false;

	std::unique_ptr<style::TextStyle> _descriptionStyle;
	Ui::Text::String _description;

	CardButton *_open = nullptr;
	CardButton *_install = nullptr;

	Ui::Animations::Simple _slide;
	float64 _progress = 0.;
	QRect _baseGeometry;
	bool _closing = false;
	int _lines = 1;

};

InstallPanel::InstallPanel(
		QWidget *parent,
		not_null<Window::SessionController*> controller,
		const QString &moiFilePath)
: Ui::RpWidget(parent)
, _controller(controller)
, _moiFilePath(moiFilePath) {
	// Реальные данные manifest.toml из .moi (xuo_inspect, без установки).
	const auto card = InspectPlugin(_moiFilePath);
	const auto fallback = QFileInfo(_moiFilePath).completeBaseName();
	_name = card.name.isEmpty()
		? (fallback.isEmpty() ? u"plugin"_q : fallback)
		: card.name;
	_version = card.version;
	_author = card.author;
	_id = card.id.isEmpty() ? _name : card.id;
	_icon = card.icon; // строка-стикер-id — пока не рендерим
	_descriptionText = card.description;
	_installed = card.installed; // «Обновить» вместо «Установить»
	if (_author.isEmpty()) {
		_author = u"@"_q + _id;
	}
	setupTexts();

	// Клик вне панели / Esc / resize родителя — через app-level фильтр
	// (снимется автоматически при уничтожении панели).
	QCoreApplication::instance()->installEventFilter(this);

	// Смена чата закрывает панель.
	_controller->activeChatEntryChanges(
	) | rpl::on_next([=] {
		closeAnimated();
	}, lifetime());

	const auto opacity = [this] { return _progress; };
	_open = Ui::CreateChild<CardButton>(
		this,
		u"Открыть"_q,
		kButtonRadius,
		st::boxDividerBg,
		st::menuBgOver,
		st::windowActiveTextFg,
		st::boxButtonFont,
		opacity,
		[=] {
			File::Launch(_moiFilePath);
		});
	_install = Ui::CreateChild<CardButton>(
		this,
		_installed ? u"Обновить"_q : u"Установить"_q,
		kButtonRadius,
		st::activeButtonBg,
		st::activeButtonBgOver,
		st::activeButtonFg,
		st::boxButtonFont,
		opacity,
		[=] {
			const auto result = InstallPluginResult(_moiFilePath);
			if (result == 0) {
				if (!BootPlugins()) {
					_controller->showToast(_installed
						? u"Плагин обновлён, но перезапуск не удался"_q
						: u"Плагин установлен, но перезапуск не удался"_q);
				} else {
					_controller->showToast(_installed
						? u"Плагин обновлён"_q
						: u"Плагин установлен"_q);
					// xuoGram UI-DOM: новый плагин сразу получает снимок.
					Gram::DispatchUiHook(u"ui.changed"_q);
				}
				closeAnimated();
			} else {
				_controller->showToast(
					_installed
						? u"Не удалось обновить плагин (код %1)"_q.arg(result)
						: u"Не удалось установить плагин (код %1)"_q.arg(result));
			}
		});

	reposition();
	_slide.setFinishedCallback([=] {
		if (_closing) {
			closeNow();
		}
	});
	slideIn();
}

void InstallPanel::setupTexts() {
	// Описание: 14px (st::boxTextFont), перенос до 3 строк + ellipsis.
	_descriptionStyle = std::make_unique<style::TextStyle>(
		style::TextStyle{ .font = st::boxTextFont });
	_description.setText(
		*_descriptionStyle,
		(_descriptionText.isEmpty()
			? u"Установите плагин, чтобы включить его."_q
			: _descriptionText),
		kPlainTextOptions);
}

void InstallPanel::reposition() {
	const auto parent = parentWidget();
	if (!parent) {
		return;
	}
	// Ширина области чата (composer) минус боковые отступы 16.
	const auto width = parent->width() - 2 * kSideMargin;
	const auto descWidth = width - 2 * kSideMargin;
	const auto descStep = st::boxTextFont->height + 3;
	const auto full = _description.countHeight(descWidth);
	const auto line = _descriptionStyle->font->height;
	_lines = std::clamp(
		int((full + line - 1) / line),
		1,
		kMaxDescLines);
	const auto idTop = kDescTop
		+ _lines * descStep
		+ kDescToId;
	const auto height = idTop
		+ st::normalFont->height
		+ kIdToButtons
		+ kButtonHeight
		+ kBottomMargin;


	_baseGeometry = QRect(
		(parent->width() - width) / 2,
		parent->height() - height,
		width,
		height);
	resize(width, height);
	applyProgress();

	const auto buttonWidth = (width
		- 2 * kSideMargin
		- kButtonGap) / 2;
	const auto buttonTop = height - kBottomMargin - kButtonHeight;
	_open->setGeometry(
		kSideMargin,
		buttonTop,
		buttonWidth,
		kButtonHeight);
	_install->setGeometry(
		kSideMargin + buttonWidth + kButtonGap,
		buttonTop,
		width - kSideMargin - (kSideMargin + buttonWidth + kButtonGap),
		kButtonHeight);
}

void InstallPanel::applyProgress() {
	// Слайд снизу: при progress=0 панель полностью под нижней кромкой.
	move(
		_baseGeometry.x(),
		_baseGeometry.y() + int((1. - _progress) * _baseGeometry.height()));
	update();
	if (_open) {
		_open->update();
	}
	if (_install) {
		_install->update();
	}
}

void InstallPanel::slideIn() {
	_slide.start([=](float64 value) {
		_progress = value;
		applyProgress();
	}, 0., 1., kSlideDuration, anim::easeOutCubic);
}

void InstallPanel::closeAnimated() {
	if (_closing) {
		return;
	}
	_closing = true;
	_slide.stop();
	_slide.start([=](float64 value) {
		_progress = value;
		applyProgress();
	}, _progress, 0., kSlideDuration, anim::easeOutCubic);
}

void InstallPanel::closeNow() {
	hide();
	deleteLater();
}

void InstallPanel::paintEvent(QPaintEvent *event) {
	auto p = Painter(this);
	p.setOpacity(_progress);
	p.setRenderHint(QPainter::Antialiasing);

	// Плоскость панели: st::boxBg, верхние углы st::bubbleRadiusLarge,
	// нижние прилегают к низу (рисуем прямоугольник на радиус выше —
	// нижнее скругление уходит за границу виджета).
	const auto radius = st::bubbleRadiusLarge;
	auto panel = QPainterPath();
	panel.addRoundedRect(
		QRectF(rect().adjusted(0, 0, 0, radius)),
		radius,
		radius);
	p.fillPath(panel, st::boxBg);

	// Квадрат-иконка 48×48 r14 st::windowBgActive, в центре "{ }".
	const auto icon = QRect(kSideMargin, kTopMargin, kIconSize, kIconSize);
	auto iconPath = QPainterPath();
	iconPath.addRoundedRect(QRectF(icon), kIconRadius, kIconRadius);
	p.fillPath(iconPath, st::windowBgActive);
	p.setPen(st::activeButtonFg);
	auto mono = QFont(u"Consolas"_q);
	mono.setPixelSize(kIconFontSize);
	p.setFont(mono);
	p.drawText(icon, Qt::AlignCenter, kIconGlyph);

	drawHeader(p);

	// Описание 14px st::windowSubTextFg на всю ширину: перенос до
	// 3 строк, дальше ellipsis.
	p.setPen(st::windowSubTextFg);
	_description.drawElided(
		p,
		kSideMargin,
		kDescTop,
		width() - 2 * kSideMargin,
		_lines);

	drawIdRow(p);
}

void InstallPanel::drawHeader(Painter &p) const {
	// Имя 16px semibold st::boxTextFg + версия 13px st::windowSubTextFg
	// (через 8px, по базовой линии имени); под ними @author 13px
	// st::windowActiveTextFg. Блок по центру вертикали иконки.
	const auto nameMetrics = QFontMetrics(st::boxTitleFont);
	const auto nameAscent = nameMetrics.ascent();
	const auto nameHeight = nameMetrics.height();
	const auto authorHeight = st::normalFont->height;
	const auto blockTop = kTopMargin
		+ (kIconSize - nameHeight - authorHeight) / 2;
	const auto textLeft = kSideMargin + kIconSize + kNameGap;

	p.setPen(st::boxTextFg);
	p.setFont(st::boxTitleFont);
	const auto nameBaseline = blockTop + nameAscent;
	p.drawText(textLeft, nameBaseline, _name);

	const auto nameWidth = nameMetrics.horizontalAdvance(_name);
	p.setPen(st::windowSubTextFg);
	p.setFont(st::normalFont);
	p.drawText(
		textLeft + nameWidth + kVersionGap,
		nameBaseline,
		(_version.isEmpty() ? u"—"_q : _version));

	p.setPen(st::windowActiveTextFg);
	p.setFont(st::normalFont);
	p.drawText(
		textLeft,
		blockTop + nameHeight + QFontMetrics(st::normalFont).ascent(),
		_author);
}

void InstallPanel::drawIdRow(Painter &p) const {
	// "ID" + значение 13px st::windowSubTextFg в один ряд (отступ 10px).
	const auto descStep = st::boxTextFont->height + 3;
	const auto idTop = kDescTop
		+ _lines * descStep
		+ kDescToId;
	const auto baseline = idTop + QFontMetrics(st::normalFont).ascent();

	p.setPen(st::windowSubTextFg);
	p.setFont(st::normalFont);
	p.drawText(kSideMargin, baseline, u"ID"_q);
	const auto labelWidth = QFontMetrics(st::normalFont)
		.horizontalAdvance(u"ID"_q);
	p.drawText(kSideMargin + labelWidth + kIdGap, baseline, _id);
}

// app-level фильтр: клик вне панели закрывает, Esc закрывает, resize
// родителя переposition'ит. События не поглощаются (кроме Esc).
bool InstallPanel::eventFilter(QObject *watched, QEvent *event) {
	switch (event->type()) {
	case QEvent::MouseButtonPress: {
		const auto position = static_cast<QMouseEvent*>(
			event)->globalPosition().toPoint();
		if (!rect().contains(mapFromGlobal(position))) {
			closeAnimated();
		}
		break;
	}
	case QEvent::KeyPress: {
		if (static_cast<QKeyEvent*>(event)->key() == Qt::Key_Escape) {
			closeAnimated();
			return true;
		}
		break;
	}
	case QEvent::Resize: {
		if (watched == parentWidget()) {
			reposition();
		}
		break;
	}
	default:
		break;
	}
	return Ui::RpWidget::eventFilter(watched, event);
}

// Виджет области чата (справа от сайдбара) — HistoryView::ChatWidget из
// дерева body widget'а. Без него (другая секция) — сам body.
[[nodiscard]] QWidget *FindChatArea(not_null<QWidget*> root) {
	QWidget *found = nullptr;
	for (const auto child : root->findChildren<QWidget*>()) {
		if (const auto chat = dynamic_cast<HistoryView::ChatWidget*>(
				child)) {
			if (child->isVisible()) {
				return child;
			} else if (!found) {
				found = child;
			}
		}
	}
	return found;
}

} // namespace

void ShowMoiInstallCard(
		not_null<Window::SessionController*> controller,
		not_null<DocumentData*> document,
		FullMsgId itemId) {
	if (document->isNull()) {
		return;
	}
	const auto path = document->filepath(true);
	if (!path.isEmpty()) {
		// Уже скачан — панель сразу с путём файла.
		ShowInstallPanel(controller, path);
		return;
	}
	// Файл может лежать в кэше (байты уже в памяти) — штатная мгновенная
	// запись в файл по умолчанию, без загрузки по сети (и без события
	// documentLoadProgress).
	if (document->saveFromData()) {
		const auto cached = document->filepath(true);
		if (!cached.isEmpty()) {
			ShowInstallPanel(controller, cached);
			return;
		}
	}
	// Ещё не скачан: штатная загрузка tdesktop (в кэш или в файл в
	// Downloads, как DocumentSaveClickHandler::SaveAndTrack) и панель
	// по завершению загрузки.
	DocumentSaveClickHandler::SaveAndTrack(itemId, document);
	const auto weak = base::make_weak(controller);
	controller->session().data().documentLoadProgress(
	) | rpl::filter([=](not_null<DocumentData*> d) {
		return d == document && !d->filepath(true).isEmpty();
	}) | rpl::on_next([=](not_null<DocumentData*> d) {
		const auto strong = weak.get();
		if (!strong) {
			return;
		}
		ShowInstallPanel(
			not_null<Window::SessionController*>(strong),
			d->filepath(true));
	}, controller->lifetime());
}

void ShowInstallPanel(
		not_null<Window::SessionController*> controller,
		const QString &moiFilePath) {
	if (moiFilePath.isEmpty()) {
		return;
	}
	const auto body = controller->window().widget()->bodyWidget();

	// CloseOther-логика: одна панель на окно, повторный клик не дублирует.
	const auto current = controller->lifetime().make_state<
		base::weak_qptr<InstallPanel>>();
	if (const auto existing = current->get()) {
		existing->closeAnimated();
		*current = nullptr;
	}

	// Область чата (справа от сайдбара); fallback — весь body.
	const auto chat = FindChatArea(body);
	const auto parent = (chat
		? static_cast<QWidget*>(chat)
		: static_cast<QWidget*>(body));

	const auto panel = Ui::CreateChild<InstallPanel>(
		parent,
		controller,
		moiFilePath);
	*current = base::weak_qptr<InstallPanel>(panel);
	panel->show();
	panel->raise();
}

} // namespace Gram
