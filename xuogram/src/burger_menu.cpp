/*
 * Пункт xuogram в бургер-меню Telegram — реализация.
 *
 * Как это работает
 * ---------------
 *
 * Window::MainMenu (SourceFiles/window/window_main_menu.cpp) создаётся так:
 *
 *     MainWindow::showMainMenu()
 *         -> object_ptr<Window::MainMenu>(body(), sessionController())
 *              -> LayerWidget(parent)          // QWidget с родителем
 *                 -> _scroll = new Ui::ScrollArea(this)
 *                 -> _inner  = _scroll->setOwnedWidget(VerticalLayout)
 *                 -> _menu   = _inner->add(VerticalLayout)   // строки меню
 *                 -> setupMenu()               // ~10 строк в _menu
 *
 * Пункт «xuogram» добавляется в _menu. Сам _menu приватный, но найти его
 * можно структурно, без единой правки tdesktop: см. findMenuRows.
 *
 * Почему dynamic_cast, а не qobject_cast
 * --------------------------------------
 *
 * Q_OBJECT есть только у Ui::RpWidget. Ui::LayerWidget (база MainMenu) и
 * Ui::ScrollArea (база _scroll) Q_OBJECT не объявляют, поэтому у обоих
 * metaObject()->className() == "Ui::RpWidget". Ни qobject_cast, ни inherits,
 * ни findChild по этим типам работать не будут. Остаётся RTTI: сборка
 * tdesktop идёт с /GR (RTTI включён по умолчанию), и dynamic_cast работает.
 *
 * Чего этот файл не делает
 * ------------------------
 *
 * Не трогает виджеты до того, как конструктор MainMenu отработал: подписка
 * стоит на QEvent::ChildAdded, то есть инъекция происходит сразу после
 * создания меню, когда setupMenu() уже собрал строки. Благодаря этому
 * MainMenu::updateInnerControlsGeometry() сразу учитывает высоту новой
 * строки и подвал не наезжает на меню.
 */

#include "burger_menu.h"

#include "plugin_host.h"
#include "tdesktop_bridge.h"

#include "settings/settings_common.h"
#include "window/window_main_menu.h"

#include "ui/widgets/buttons.h"
#include "ui/widgets/scroll_area.h"
#include "ui/wrap/vertical_layout.h"

#include "styles/style_menu_icons.h"
#include "styles/style_window.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QEvent>
#include <QtCore/QObject>
#include <QtCore/QString>
#include <QtGui/QWidget>
#include <QtWidgets/QApplication>

#include <rpl/rpl.h>

namespace Xuogram {
namespace {

void log(const QString &line) {
	Host::instance().writeLog(line);
}

// Имя пункта. Живёт дольше приложения: подпись должна переживать пересоздание
// меню (окно могло закрыться до логина и открыться снова).
rpl::variable<QString> &BurgerText() {
	static auto value = rpl::variable<QString>(
		QStringLiteral("xuogram"));
	return value;
}

// Контейнер строк бургер-меню.
//
// Внутри Window::MainMenu ровно один Ui::VerticalLayout, у которого прямой
// родитель — тоже Ui::VerticalLayout:
//   _menu      -> родитель _inner (VerticalLayout)   <-- наш
//   _inner     -> родитель _scroll (Ui::ScrollArea), а не VerticalLayout
//   аккаунты   -> родитель Ui::SlideWrap<VerticalLayout>, а не VerticalLayout
//   тень       -> родитель Ui::SlideWrap<PlainShadow>, а не VerticalLayout
//
// Дополнительно проверяем, что до предков дошёл Ui::ScrollArea: это
// отсекает любые другие вертикальные макеты, если tdesktop их добавит.
Ui::VerticalLayout *findMenuRows(QWidget *root) {
	if (!root) {
		return nullptr;
	}
	const auto widgets = root->findChildren<QWidget *>();
	for (auto widget : widgets) {
		const auto layout = dynamic_cast<Ui::VerticalLayout *>(widget);
		if (!layout) {
			continue;
		}
		if (!dynamic_cast<Ui::VerticalLayout *>(layout->parentWidget())) {
			continue;
		}
		for (auto parent = layout->parentWidget()->parentWidget();
			 parent != nullptr;
			 parent = parent->parentWidget()) {
			if (dynamic_cast<Ui::ScrollArea *>(parent)) {
				return layout;
			}
		}
	}
	return nullptr;
}

class Injector final : public QObject {
public:
	static Injector *Instance() {
		// Живёт до конца приложения, удалять не нужно: фильтр событий не
		// должен исчезнуть раньше, чем перестанут создаваться окна.
		static auto *instance = new Injector();
		return instance;
	}

	// Меню могло быть создано до установки фильтра — проверяем то, что есть.
	void sweepExisting() {
		const auto tops = QApplication::topLevelWidgets();
		for (auto widget : tops) {
			injectIfMenu(widget);
		}
	}

protected:
	bool eventFilter(QObject *watched, QEvent *event) override {
		const auto type = event->type();
		if (type == QEvent::ChildAdded || type == QEvent::ChildPolished) {
			// QChildEvent — единственный способ узнать, какой именно ребёнок
			// появился: сам QObject такого события не несёт. ChildPolished
			// ловим на всякий случай (повторно вставка не пойдёт: пункт
			// помечен свойством, см. inject).
			const auto childEvent = static_cast<const QChildEvent *>(event);
			injectIfMenu(childEvent->child());
		}
		return QObject::eventFilter(watched, event);
	}

private:
	void injectIfMenu(QObject *object) {
		const auto menu = dynamic_cast<Window::MainMenu *>(object);
		if (menu) {
			inject(menu);
		}
	}

	void inject(Window::MainMenu *menu) {
		static constexpr auto kInjected = "_xuogramBurger";
		if (!menu || menu->property(kInjected).toBool()) {
			return;
		}
		const auto rows = findMenuRows(menu);
		if (!rows || rows->count() < 4) {
			// Структура меню изменилась. Молча выходим: лучше нет пункта,
			// чем падение на чужом виджете.
			log(QStringLiteral(
				"[xuogram/menu] структура бургер-меню не распознана"));
			return;
		}
		menu->setProperty(kInjected, true);

		const auto button = Settings::AddButtonWithIcon(
			not_null<Ui::VerticalLayout *>(rows),
			BurgerText().events(),
			st::mainMenuButton,
			{ &st::menuIconSettings });
		button->setClickedCallback([] {
			showPluginMenuWindow();
		});

		// add() кладёт строку в конец. Последняя строка штатного меню —
		// переключатель ночного режима, а перед ним «Настройки». Ставим наш
		// пункт перед последней строкой, чтобы он стоял рядом с «Настройки».
		const auto count = rows->count();
		if (count > 1) {
			rows->reorderRows(count - 1, count - 2);
		}
		log(QStringLiteral(
			"[xuogram/menu] пункт добавлен в бургер-меню"));
	}
};

} // namespace

void installBurgerMenu() {
	auto *app = QApplication::instance();
	if (!app) {
		log(QStringLiteral(
			"[xuogram/menu] QApplication ещё нет, пункт не установлен"));
		return;
	}
	auto *injector = Injector::Instance();
	app->installEventFilter(injector);
	injector->sweepExisting();
	log(QStringLiteral("[xuogram/menu] фильтр бургер-меню установлен"));
}

void updateBurgerMenuLabel(int plugins, int enabled) {
	if (plugins <= 0) {
		BurgerText().fire(QStringLiteral("xuogram"));
		return;
	}
	BurgerText().fire(QStringLiteral("xuogram · %1 (%2)")
		.arg(plugins)
		.arg(enabled));
}

} // namespace Xuogram
