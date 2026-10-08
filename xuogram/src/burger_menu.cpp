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
 * Не трогает виджеты, пока конструктор MainMenu не отработал. _menu создаётся
 * ДО вызова setupMenu(), поэтому «нашли VerticalLayout — вставили кнопку» здесь
 * не годится: в этот момент он ещё пустой, и reorderRows() поставил бы пункт
 * не туда. Поэтому инъекция отложена на QTimer::singleShot(0): к следующему
 * витку цикла событий конструктор давно завершён, строки на месте, а
 * updateInnerControlsGeometry() сразу учитывает высоту новой строки и подвал
 * не наезжает на меню.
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
#include <QtCore/QMetaObject>
#include <QtCore/QObject>
#include <QtCore/QPointer>
#include <QtCore/QSet>
#include <QtCore/QString>
#include <QtCore/QThread>
#include <QtCore/QTimer>
#include <QtWidgets/QApplication>
#include <QtWidgets/QWidget>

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
// Внутри Window::MainMenu есть ровно один Ui::VerticalLayout, у которого
// прямой родитель — тоже Ui::VerticalLayout:
//   _menu      -> родитель _inner (VerticalLayout)   <-- наш
//   _inner     -> родитель _scroll (Ui::ScrollArea), а не VerticalLayout
//   аккаунты   -> родитель Ui::SlideWrap<VerticalLayout>, а не VerticalLayout
//   тень       -> родитель Ui::SlideWrap<PlainShadow>, а не VerticalLayout
//
// Дополнительно проверяем, что до предков дошёл Ui::ScrollArea: это
// отсекает любые другие вертикальные макеты, если tdesktop их добавит.
//
// Кандидатов берём МАКСИМУМ по числу строк, а не первый попавшийся: пока
// setupMenu() не отработал, пустой _menu выглядит валидным кандидатом так же,
// как и заполненный, и «первый» был бы неверным ответом.
Ui::VerticalLayout *findMenuRows(QWidget *root) {
	if (!root) {
		return nullptr;
	}
	Ui::VerticalLayout *best = nullptr;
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
				if (!best || layout->count() > best->count()) {
					best = layout;
				}
				break;
			}
		}
	}
	return best;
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
	// Window::MainMenu не top-level (родитель — body() главного окна), поэтому
	// нужен обход всех виджетов, а не только верхнего уровня.
	void sweepExisting() {
		const auto widgets = QApplication::allWidgets();
		for (auto widget : widgets) {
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
			schedule(menu);
		}
	}

	// Откладываем вставку и повторяем, если строки ещё не собраны.
	//
	// Window::MainMenu добавляет _menu в _inner до вызова setupMenu(), поэтому
	// на QEvent::ChildAdded мы видим пустой контейнер. Даже и через 0 мс
	// строк может не оказаться: меню на экране авторизации собирается иначе,
	// а SetupMenuBots() добавляет пункты асинхронно, уже после показа.
	// Поэтому не одна попытка, а короткая цепочка с нарастающей паузой:
	// 0 / 60 / 200 / 600 / 1500 мс. Суммарно меньше двух с половиной секунд,
	// а последняя попытка всё равно ничего не ломает — просто пишет в лог.
	static constexpr auto kInjected = "_xuogramBurger";
	void schedule(Window::MainMenu *menu, int attempt = 0) {
		if (!menu || menu->property(kInjected).toBool()) {
			return;
		}
		if (m_pending.contains(menu)) {
			return;
		}
		m_pending.insert(menu);
		const auto raw = menu;
		const QPointer<Window::MainMenu> guard(menu);
		QTimer::singleShot(retryDelay(attempt), this, [this, raw, guard, attempt] {
			m_pending.remove(raw);
			if (guard) {
				inject(guard.data(), attempt);
			}
		});
	}

	// Пауза перед попыткой N: 0 / 60 / 200 / 600 / 1500 мс. За пределами
	// таблицы повторяем последнюю — бесконечно ждать нечего.
	static int retryDelay(int attempt) {
		static const int kDelays[] = { 0, 60, 200, 600, 1500 };
		const int last = static_cast<int>(sizeof(kDelays) / sizeof(kDelays[0])) - 1;
		if (attempt < 0 || attempt > last) {
			attempt = last;
		}
		return kDelays[attempt];
	}

	static constexpr int kMinRows = 4;
	static constexpr int kAttempts = 5;

	void inject(Window::MainMenu *menu, int attempt) {
		static constexpr auto kInjected = "_xuogramBurger";
		if (!menu || menu->property(kInjected).toBool()) {
			return;
		}
		const auto rows = findMenuRows(menu);
		const auto found = (rows ? rows->count() : 0);
		if (!rows || found < kMinRows) {
			// Структура ещё не готова. Ещё рано жаловаться в лог: возможно,
			// setupMenu() просто не успел. Молча пробуем ещё раз и только на
			// последней попытке пишем, что именно нашли — иначе «не
			// распознана» ничего не объясняет.
			if (attempt + 1 < kAttempts) {
				schedule(menu, attempt + 1);
				return;
			}
			log(QStringLiteral("[xuogram/menu] бургер-меню: %1")
				.arg(rows
					? QStringLiteral("строк %1 — мало").arg(found)
					: QStringLiteral("контейнер не найден")));
			return;
		}
		menu->setProperty(kInjected, true);

		const auto button = Settings::AddButtonWithIcon(
			not_null<Ui::VerticalLayout *>(rows),
			BurgerText().value(),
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
		log(QStringLiteral("[xuogram/menu] пункт добавлен в бургер-меню, строк: %1")
			.arg(rows->count()));
	}

	// Меню, для которых вставка уже запланирована. Сырые указатели: снимаются
	// в обработчике таймера, а если виджет к тому моменту удалён — тоже.
	QSet<Window::MainMenu *> m_pending;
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
	const auto text = (plugins > 0)
		? QStringLiteral("xuogram · %1 (%2)").arg(plugins).arg(enabled)
		: QStringLiteral("xuogram");

	// Подпись читает GUI-поток (кнопка в бургер-меню), а пишет поток загрузки
	// плагинов. Перекладываем запись в GUI-поток, иначе это гонка за QString
	// и за сам _changes.
	//
	// У rpl::variable нет fire(): подписка живёт на _changes, который лежит в
	// статической переменной и переживает и меню, и кнопку. Оператор присваивания
	// сам стреляет в подписчиков, но только если значение действительно изменилось
	// (у QString есть сравнение), поэтому повторная загрузка не будет дёргать
	// подпись 16 раз подряд.
	auto *app = QApplication::instance();
	if (!app || QThread::currentThread() == app->thread()) {
		BurgerText() = text;
		return;
	}
	QMetaObject::invokeMethod(app, [text] { BurgerText() = text; },
							  Qt::QueuedConnection);
}

} // namespace Xuogram
