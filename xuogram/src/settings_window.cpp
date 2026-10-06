/*
 * Окно настроек плагина — реализация. См. settings_window.h: почему здесь
 * только голый Qt.
 */

#include "settings_window.h"

#include "python/python_bridge.h"

#include <QtCore/QTimer>
// QCloseEvent живёт в QtGui начиная с Qt6 — в QtWidgets такого заголовка нет.
#include <QtGui/QCloseEvent>
#include <QtWidgets/QCheckBox>
#include <QtWidgets/QComboBox>
#include <QtWidgets/QDialogButtonBox>
#include <QtWidgets/QFormLayout>
#include <QtWidgets/QHBoxLayout>
#include <QtWidgets/QLabel>
#include <QtWidgets/QLineEdit>
#include <QtWidgets/QPlainTextEdit>
#include <QtWidgets/QPushButton>
#include <QtWidgets/QScrollArea>
#include <QtWidgets/QToolButton>
#include <QtWidgets/QVBoxLayout>

#include <memory>

namespace Xuogram {

namespace {

std::unique_ptr<SettingsWindow> g_window;

QLabel *makeCaption(const QString &text, bool bold) {
	auto label = new QLabel(text);
	label->setWordWrap(true);
	if (bold) {
		auto font = label->font();
		font.setBold(true);
		label->setFont(font);
	}
	return label;
}

QLabel *makeMuted(const QString &text) {
	auto label = makeCaption(text, false);
	label->setStyleSheet("color: palette(mid);");
	return label;
}

// Кнопка-ссылка для строк-действий и под-страниц.
QPushButton *makeLinkButton(const QString &text) {
	auto button = new QPushButton(text);
	button->setFlat(true);
	button->setCursor(Qt::PointingHandCursor);
	button->setSizePolicy(QSizePolicy::Minimum, QSizePolicy::Fixed);
	return button;
}

} // namespace

SettingsWindow::SettingsWindow(const QString &title, QWidget *parent)
: QDialog(parent) {
	setWindowTitle(title);
	resize(520, 560);

	auto outer = new QVBoxLayout(this);
	outer->setContentsMargins(16, 16, 16, 16);
	outer->setSpacing(10);

	auto header = new QHBoxLayout;
	_backButton = new QToolButton(this);
	_backButton->setText(QStringLiteral("←"));
	_backButton->setToolTip(QStringLiteral("Back"));
	_backButton->setAutoRaise(true);
	_backButton->setVisible(false);
	QObject::connect(_backButton, &QToolButton::clicked, this, [=] {
		if (_stack.size() > 1) {
			_stack.removeLast();
			Python::buildSettingsPage(currentPage());
		}
	});
	header->addWidget(_backButton);
	auto titleLabel = makeCaption(title, true);
	header->addWidget(titleLabel, 1);
	outer->addLayout(header);

	auto scroll = new QScrollArea(this);
	scroll->setWidgetResizable(true);
	scroll->setFrameShape(QFrame::NoFrame);
	auto content = new QWidget(scroll);
	_layout = new QVBoxLayout(content);
	_layout->setContentsMargins(0, 0, 8, 0);
	_layout->setSpacing(8);
	_layout->addStretch(1);
	scroll->setWidget(content);
	outer->addWidget(scroll, 1);

	auto buttons = new QDialogButtonBox(QDialogButtonBox::Close, this);
	QObject::connect(buttons, &QDialogButtonBox::rejected,
				 this, &SettingsWindow::close);
	outer->addWidget(buttons);
}

quint32 SettingsWindow::currentPage() const {
	return _stack.isEmpty() ? 0 : _stack.last();
}

quint32 SettingsWindow::parentPage() const {
	return _page.parentId;
}

void SettingsWindow::pushStack(quint32 pageId) {
	if (_stack.isEmpty() || currentPage() != pageId) {
		_stack.push_back(pageId);
	}
}

void SettingsWindow::present(const Python::SettingsPage &page) {
	if (page.pageId == 0) {
		return;
	}
	pushStack(page.pageId);
	_page = page;
	_backButton->setVisible(page.parentId != 0);
	rebuild();
	show();
	raise();
	activateWindow();
}

void SettingsWindow::rebuild() {
	// Запомнить, где был фокус: страница пересобирается целиком, и без этого
	// пользователь терял бы место ввода при каждом нажатии Enter.
	int restore = -1;
	for (int i = 0; i != _rows.size(); ++i) {
		if (_rows[i] && _rows[i]->hasFocus()) {
			restore = i;
			break;
		}
	}
	if (restore >= 0) {
		_focusedRow = restore;
	}

	while (QLayoutItem *item = _layout->takeAt(0)) {
		if (item->widget()) {
			item->widget()->deleteLater();
		}
		delete item;
	}
	_rows.clear();

	_updating = true;
	for (const auto &item : _page.items) {
		addRow(item);
	}
	_updating = false;

	_layout->addStretch(1);
	if (_focusedRow >= 0 && _focusedRow < _rows.size() && _rows[_focusedRow]) {
		_rows[_focusedRow]->setFocus();
	} else {
		_focusedRow = -1;
	}
}

void SettingsWindow::addRow(const Python::SettingItem &item) {
	const int index = item.index;

	if (!item.visible) {
		return;
	}

	switch (item.kind) {
	case Python::SettingItem::Header: {
		auto label = makeCaption(
			item.title.isEmpty() ? item.text : item.title, true);
		_layout->addWidget(label);
		_rows.append(label);
		return;
	}
	case Python::SettingItem::Divider: {
		auto line = new QWidget(this);
		line->setFixedHeight(1);
		line->setStyleSheet("background: palette(mid);");
		_layout->addWidget(line);
		_rows.append(line);
		return;
	}
	case Python::SettingItem::Info: {
		auto label = makeCaption(item.text.isEmpty() ? item.title : item.text,
								 false);
		_layout->addWidget(label);
		_rows.append(label);
		if (!item.subtitle.isEmpty()) {
			auto hint = makeMuted(item.subtitle);
			_layout->addWidget(hint);
			_rows.append(hint);
		}
		return;
	}
	case Python::SettingItem::Switch: {
		auto box = new QCheckBox(item.title, this);
		box->setChecked(item.value.toBool());
		box->setToolTip(item.hint);
		box->setEnabled(item.enabled);
		if (!item.subtitle.isEmpty()) {
			box->setToolTip(item.subtitle);
		}
		QObject::connect(box, &QCheckBox::toggled, this, [=](bool checked) {
			if (!_updating) {
				onValueChanged(index, checked);
			}
		});
		_layout->addWidget(box);
		_rows.append(box);
		return;
	}
	case Python::SettingItem::Input:
	case Python::SettingItem::TextArea: {
		auto row = new QWidget(this);
		auto form = new QFormLayout(row);
		form->setContentsMargins(0, 0, 0, 0);
		form->setFieldGrowthPolicy(
			QFormLayout::AllNonFixedFieldsGrow);
		auto caption = makeCaption(item.title, false);
		caption->setWordWrap(true);
		if (!item.subtitle.isEmpty()) {
			caption->setToolTip(item.subtitle);
		}
		if (item.kind == Python::SettingItem::TextArea) {
			auto area = new QPlainTextEdit(row);
			area->setPlainText(item.value.toString());
			area->setPlaceholderText(item.placeholder);
			area->setEnabled(item.enabled);
			area->setToolTip(item.hint);
			QObject::connect(area, &QPlainTextEdit::textChanged, this,
							 [=] {
				if (!_updating) {
					onValueChanged(index, area->toPlainText());
				}
			});
			form->addRow(caption, area);
		} else {
			auto edit = new QLineEdit(row);
			edit->setText(item.value.toString());
			edit->setPlaceholderText(item.placeholder);
			edit->setEnabled(item.enabled);
			edit->setToolTip(item.hint);
			QObject::connect(edit, &QLineEdit::editingFinished, this, [=] {
				if (!_updating) {
					onValueChanged(index, edit->text());
				}
			});
			form->addRow(caption, edit);
		}
		_layout->addWidget(row);
		_rows.append(row);
		return;
	}
	case Python::SettingItem::Selector: {
		auto row = new QWidget(this);
		auto form = new QFormLayout(row);
		form->setContentsMargins(0, 0, 0, 0);
		form->setFieldGrowthPolicy(QFormLayout::AllNonFixedFieldsGrow);
		auto caption = makeCaption(item.title, false);
		if (!item.subtitle.isEmpty()) {
			caption->setToolTip(item.subtitle);
		}
		auto combo = new QComboBox(row);
		combo->addItems(item.options);
		if (item.selected >= 0 && item.selected < combo->count()) {
			combo->setCurrentIndex(item.selected);
		}
		combo->setEnabled(item.enabled && combo->count() > 0);
		combo->setToolTip(item.hint);
		QObject::connect(combo, &QComboBox::currentIndexChanged, this,
						 [=](int position) {
			if (!_updating) {
				onValueChanged(index, position);
			}
		});
		form->addRow(caption, combo);
		_layout->addWidget(row);
		_rows.append(row);
		return;
	}
	case Python::SettingItem::Action:
	case Python::SettingItem::SubPage: {
		const bool isSub = (item.kind == Python::SettingItem::SubPage);
		auto row = new QWidget(this);
		auto line = new QHBoxLayout(row);
		line->setContentsMargins(0, 0, 0, 0);
		auto button = makeLinkButton(item.title);
		button->setEnabled(item.enabled);
		if (isSub) {
			button->setToolTip(
				QStringLiteral("Open %1").arg(item.title));
		}
		button->setToolTip(item.hint.isEmpty() ? button->toolTip() : item.hint);
		QObject::connect(button, &QPushButton::clicked, this, [=] {
			if (!_updating) {
				onRowActivated(index);
			}
		});
		line->addWidget(button, 1);
		_layout->addWidget(row);
		_rows.append(row);
		return;
	}
	case Python::SettingItem::Unknown:
	default: {
		// Строка непонятного типа не прячется: лучше показать её заголовок и
		// подсказку, чем сделать вид, будто плагин её не объявлял.
		auto label = makeCaption(
			QStringLiteral("%1 (%2)").arg(item.title, item.key), false);
		label->setStyleSheet("color: palette(mid); font-style: italic;");
		_layout->addWidget(label);
		_rows.append(label);
		if (!item.hint.isEmpty()) {
			auto hint = makeMuted(item.hint);
			_layout->addWidget(hint);
			_rows.append(hint);
		}
		return;
	}
	}
}

void SettingsWindow::onValueChanged(int index, const QVariant &value) {
	bool rebuild = false;
	Python::applySetting(currentPage(), index, value, &rebuild);
	if (rebuild) {
		// Плагин мог пересобрать список — перечитываем страницу целиком.
		_focusedRow = index;
		Python::buildSettingsPage(currentPage());
	}
}

void SettingsWindow::onRowActivated(int index) {
	_focusedRow = -1;
	Python::activateSetting(currentPage(), index);
}

void SettingsWindow::release() {
	for (const auto pageId : _stack) {
		Python::releaseSettingsPage(pageId);
	}
	_stack.clear();
}

void SettingsWindow::closeEvent(QCloseEvent *event) {
	// Страницы у Python больше не нужны: их реестр иначе растёт при каждом
	// открытии настроек.
	release();
	event->accept();
	// Удалять окно прямо здесь нельзя: closeEvent приходит из QDialog::close(),
	// и delete this посреди обработки события сносит объект на полпути.
	// Глобальный владелец подберёт его через isVisible() (см.
	// showPluginSettingsPage) либо deleteLater() по сработавшему таймеру.
	QTimer::singleShot(0, this, &QObject::deleteLater);
}

void showPluginSettingsPage(const Python::SettingsPage &page) {
	if (g_window && !g_window->isVisible()) {
		// Пользователь закрыл окно — заводим новое, если что-то снова пришло.
		g_window.reset();
	}
	if (!g_window && !page.empty) {
		g_window = std::make_unique<SettingsWindow>(page.title);
	}
	if (!g_window) {
		// Пустой create_settings() — это «настраивать нечего», а не ошибка:
		// окно просто не открываем.
		return;
	}
	if (g_window->windowTitle() != page.title && page.parentId == 0) {
		g_window->setWindowTitle(page.title);
	}
	g_window->present(page);
}

void closePluginSettingsWindow() noexcept {
	if (g_window) {
		g_window->release();
		g_window->close();
		g_window.reset();
	}
}

} // namespace Xuogram
