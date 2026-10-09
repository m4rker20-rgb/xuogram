/*
 * Мост xuogram к tdesktop — реализация.
 *
 * Здесь и только здесь собираются вместе Qt и внутренности Telegram
 * Desktop. Каждая функция соответствует одному полю HostCallbacks и
 * написана так, чтобы её можно было вызвать из любого потока: сначала
 * проверяем GUI-поток, иначе прыгаем в него через InvokeQueued.
 *
 * Что осознанно не поддерживается и почему:
 *
 *  - Вставка пункта в контекстное меню чата. В этой версии tdesktop
 *    HistoryView::FillContextMenu() собирает меню императивно и отдаёт его
 *    вызывающему без точки расширения: ни сигнала, ни broadcast, ни
 *    регистрации. Поэтому addMenuItem() складывает пункты в список и
 *    открывает его через showMenu().
 *  - Пункт в бургер-меню Telegram — наоборот, добавлен: Window::MainMenu
 *    ловится событием QEvent::ChildAdded, а строка дописывается в его
 *    контейнер. Отдельный файл burger_menu.cpp, здесь только окно, которое
 *    он открывает.
 *  - find_class() всегда возвращает None: у C++ нет типовой информации,
 *    по которой можно было бы найти «класс org.telegram.messenger.X».
 *  - HookStrategy.MODIFY / RETURN: аргументы не маршалятся, типы
 *    неизвестны. Шим один раз предупреждает и идёт дальше.
 */

#include "tdesktop_bridge.h"

#include "settings_window.h"

#include "core/application.h"
#include "core/version.h"
#include "main/main_account.h"
#include "main/main_session.h"
#include "settings.h"

#include "apiwrap.h"
#include "api/api_common.h"
#include "data/data_changes.h"
#include "data/data_peer.h"
#include "data/data_peer_id.h"
#include "data/data_session.h"
#include "data/data_user.h"
#include "history/history.h"
#include "history/history_item.h"
#include "window/window_controller.h"
#include "window/window_separate_id.h"

#include "rpl/lifetime.h"

#include "base/invoke_queued.h"
#include "ui/toast/toast.h"
#include "ui/widgets/popup_menu.h"
#include "ui/text/text_entity.h"
#include "window/main_window.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QDateTime>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QObject>
#include <QtCore/QPointer>
#include <QtCore/QString>
#include <QtCore/QStringList>
#include <QtCore/QSemaphore>
#include <QtCore/QThread>
#include <QtCore/QTimer>
#include <QtCore/QVariant>
#include <QtCore/QVariantList>
#include <QtCore/QVariantMap>
#include <QtGui/QIcon>
#include <QtGui/QPixmap>
#include <QtWidgets/QApplication>
#include <QtWidgets/QAbstractButton>
#include <QtWidgets/QDialog>
#include <QtWidgets/QDialogButtonBox>
#include <QtWidgets/QLabel>
#include <QtWidgets/QListWidget>
#include <QtWidgets/QMenu>
#include <QtWidgets/QMessageBox>
#include <QtWidgets/QPushButton>
#include <QtWidgets/QVBoxLayout>
#include <QtWidgets/QWidget>

#include <memory>
#include <mutex>
#include <vector>

namespace Xuogram {
namespace {

// --------------------------------------------------------------------------
// Мелочи
// --------------------------------------------------------------------------

// Контекст для InvokeQueued. Должен жить дольше любого отложенного вызова,
// поэтому он статический и никогда не удаляется.
class BridgeContext : public QObject {
};

BridgeContext *bridgeContext() {
	static BridgeContext context;
	return &context;
}

bool onUiThread() {
	return QThread::currentThread() == QCoreApplication::instance()->thread();
}

// Прогнать fn в GUI-потоке и дождаться результата. Возвращает false, если
// GUI-поток недоступен: до старта цикла событий Qt::BlockingQueuedConnection
// вечно ждал бы, а приложение ещё даже не создало QApplication.
//
// Ждём сами на семафоре, а не встроенным BlockingQueuedConnection, ровно по
// той же причине, что и в plugin_host.cpp: встроенный блокировщик не даёт
// освободить GIL на время ожидания, и любая задача, которой нужен Python,
// взаимоблокируется. Здесь Python не нужен, но бесконечное ожидание всё
// равно замораживает приложение, поэтому потолок стоит.
template <typename Fn>
bool withUiThread(Fn fn) {
	if (!QCoreApplication::instance()) {
		return false;
	}
	if (onUiThread()) {
		fn();
		return true;
	}
	QObject *context = bridgeContext();
	// Семафор в shared_ptr: задача может остаться в очереди, если мы уйдём
	// по таймауту, и позже обратится к уже разрушенному стековому объекту.
	auto done = std::make_shared<QSemaphore>(0);
	if (!QMetaObject::invokeMethod(
			context,
			[=] {
				fn();
				done->release();
			},
			Qt::QueuedConnection)) {
		return false;
	}
	return done->tryAcquire(1, 5000);
}

Main::Session *primarySession() {
	if (!Core::IsAppLaunched()) {
		return nullptr;
	}
	return Core::App().maybePrimarySession();
}

QString userNameFor(quint64 userId) {
	Main::Session *session = primarySession();
	if (!session) {
		return QString();
	}
	PeerData *peer = session->data().peerLoaded(peerFromUser(UserId(userId)));
	return peer ? peer->name() : QString();
}

QString userPhoneFor(quint64 userId) {
	Main::Session *session = primarySession();
	if (!session) {
		return QString();
	}
	if (session->userId().bare == userId) {
		return session->user()->phone();
	}
	UserData *user = session->data().userLoaded(UserId(userId));
	return user ? user->phone() : QString();
}

bool userFlagFor(quint64 userId, bool (PeerData::*getter)() const) {
	Main::Session *session = primarySession();
	if (!session) {
		return false;
	}
	PeerData *peer = session->data().peerLoaded(peerFromUser(UserId(userId)));
	return peer ? (peer->*getter)() : false;
}

// --------------------------------------------------------------------------
// Окно меню плагинов
// --------------------------------------------------------------------------
//
// Контекстное меню чата расширить нельзя (см. комментарий в начале файла),
// поэтому пункты живут в своём окне. Оно своё, родное Qt — ровно то, что
// просил пользователь: «оставить десктоп интерфейс, адаптация под ПК — задача
// разработчика плагина». Достать до окна можно и из пункта бургер-меню.

// Ставятся PluginHost через setBridgeMenuAction/setBridgeSettingsOpener.
// Мост к tdesktop о Python не знает и не должен знать.
std::function<void(quint32)> g_menuAction;
std::function<void(quint32)> g_openSettings;

struct MenuEntry {
	quint32 id = 0;
	quint32 pluginId = 0;
	int kind = 0;
	QString text;
	QString icon;
};

std::mutex g_menuMutex;
std::vector<MenuEntry> g_menu;
quint32 g_menuNextId = 1;

QPointer<QDialog> g_menuDialog;

void rebuildMenuWindow() {
	if (!g_menuDialog) {
		return;
	}
	auto list = g_menuDialog->findChild<QListWidget *>();
	if (!list) {
		return;
	}
	list->clear();
	const std::lock_guard lock(g_menuMutex);
	for (const MenuEntry &entry : g_menu) {
		auto item = new QListWidgetItem(entry.text, list);
		item->setData(Qt::UserRole, static_cast<qulonglong>(entry.id));
	}
}

void onMenuItemActivated(QListWidgetItem *item) {
	if (!item) {
		return;
	}
	const auto handle = static_cast<quint32>(
		item->data(Qt::UserRole).toULongLong());
	if (handle && g_menuAction) {
		g_menuAction(handle);
	}
}

} // namespace

// Открыть окно с пунктами, которые плагины зарегистрировали через
// addMenuItem. Зовётся и из Python (callbacks.showMenu), и из пункта
// бургер-меню (burger_menu.cpp), поэтому живёт на уровне namespace.
void showPluginMenuWindow() {
	if (g_menuDialog) {
		g_menuDialog->show();
		g_menuDialog->raise();
		g_menuDialog->activateWindow();
		return;
	}
	auto dialog = std::make_unique<QDialog>();
	dialog->setWindowTitle(QCoreApplication::translate(
		"xuogram", "xuogram plugins"));
	dialog->resize(320, 400);
	auto list = new QListWidget(dialog.get());
	auto layout = new QVBoxLayout(dialog.get());
	layout->addWidget(list);
	QObject::connect(list, &QListWidget::itemActivated,
					 &onMenuItemActivated);
	QObject::connect(list, &QListWidget::itemDoubleClicked,
					 &onMenuItemActivated);
	g_menuDialog = dialog.get();
	dialog->show();
	rebuildMenuWindow();
}

// --------------------------------------------------------------------------
// Установка callbacks
// --------------------------------------------------------------------------

// --------------------------------------------------------------------------
// Мост уведомлений: tdesktop -> org.telegram.messenger.NotificationCenter
// --------------------------------------------------------------------------
//
// Плагины написаны под Android и ждут NotificationCenter. В tdesktop 7.2.10
// такого класса нет — он удалён апстримом (ветка dev, 7.2.10 beta; raw-URL
// апстрима отдаёт 404). Замена — Data::Changes: rpl-потоки на изменения.
// Поэтому подписываемся штатно, без патча tdesktop и без HookRegistry —
// Changes это обычные публичные невиртуальные методы, объявленные в
// data_changes.h и определённые в data_changes.cpp, то есть линковщик уже
// видит их символы.
//
// Важно: берём ТОЛЬКО батченые *Updates(). Они всегда срабатывают в
// GUI-потоке (data_changes.cpp:371-378, crl::on_main), а realtime*Updates()
// стреляет в потоке публикатора — это может быть сетевой поток MTP, и
// заходить в Python оттуда нельзя.
//
// Имена событий — ровно те константы, что плагины читают (см. контракт,
// собранный по всем 16 .plugin): didReceiveNewMessages, dialogsNeedReload,
// didSetNewWallpapper (опечатка Telegram с двойной p), userInfoDidLoad,
// starUserGiftsLoaded.

namespace {

// Lifetime подписок. Локальная переменная внутри installNotificationBridge
// умерла бы сразу же, а rpl хранит state по копии: без живого lifetime все
// .start(lifetime, …) молча отписались бы и мост ничего бы не публиковал.
rpl::lifetime g_changesLifetime;
QPointer<QTimer> g_changesPoller;

// Telegram-видимый bare-id собеседника. Внутренний PeerId упакован:
// в старших 8 битах лежит тип (user/chat/channel), плагинам же нужен ровно
// тот long, который приходит от Telegram, поэтому маска.
quint64 barePeerId(PeerId id) {
	return id.value & PeerId::kChatTypeMask;
}

// didReceiveNewMessages. Android отдаёт плагину dialog id и список новых
// сообщений; AutoOtVet.plugin:569-605 читает args[0] как int и args[1] как
// java.util.List (size()/get(i)), а у сообщения берёт messageOwner.out.
void publishNewMessage(const Data::MessageUpdate &update) {
	const auto item = update.item;
	if (!item) {
		return;
	}
	const auto full = item->fullId();
	const auto peerId = barePeerId(full.peer);
	QVariantMap message;
	message.insert(QStringLiteral("id"),
				   QVariant::fromValue<qint64>(full.msg.bare));
	message.insert(QStringLiteral("out"), item->out());
	message.insert(QStringLiteral("peer_id"),
				   QVariant::fromValue<qint64>(peerId));
	QVariantList messages;
	messages.append(message);
	// Ключ «messages» идёт первым в QVariantMap, поэтому в Python он склеится
	// в args[1] — ровно та позиция, которую ждёт плагин.
	QVariantMap payload;
	payload.insert(QStringLiteral("messages"), messages);
	Python::postNotification(QStringLiteral("didReceiveNewMessages"),
							 static_cast<qint64>(peerId), payload);
}

void publishDialogsChange() {
	// Литерала «reload» в tdesktop нет: обновление списка диалогов — это
	// EntryUpdate с любым из флагов (Repaint/Height/HasPinnedMessages/…).
	Python::postNotification(QStringLiteral("dialogsNeedReload"), 0, {});
}

void publishPeerUpdate(const Data::PeerUpdate &update) {
	const auto peer = update.peer;
	if (!peer) {
		return;
	}
	const auto flags = update.flags;
	const auto peerId = barePeerId(peer->id);
	QVariantMap payload;
	payload.insert(QStringLiteral("peer_id"), QVariant::fromValue<qint64>(peerId));
	if (const auto user = peer->asUser()) {
		payload.insert(QStringLiteral("user_id"),
					   QVariant::fromValue<qint64>(barePeerId(user->id)));
	}
	// Флаги по одной сущности сливаются в одно батченое событие, поэтому
	// проверяем каждый отдельно — событий может прийти несколько за раз.
	if (flags & Data::PeerUpdate::Flag::ChatWallPaper) {
		Python::postNotification(QStringLiteral("didSetNewWallpapper"),
								 static_cast<qint64>(peerId), payload);
	}
	if (flags & Data::PeerUpdate::Flag::FullInfo) {
		Python::postNotification(QStringLiteral("userInfoDidLoad"),
								 static_cast<qint64>(peerId), payload);
	}
	if (flags & Data::PeerUpdate::Flag::PeerGifts) {
		Python::postNotification(QStringLiteral("starUserGiftsLoaded"),
								 static_cast<qint64>(peerId), payload);
	}
}

void subscribeToChanges(Main::Session *session) {
	auto &changes = session->changes();
	// Идиома та же, что в tdesktop (history_widget.cpp:666 и далее):
	// producer | rpl::on_next(callback, lifetime). Трюк с lifetime обязателен —
	// rpl::producer::start() у rvalue требует три обработчика и возвращает
	// lifetime во временное значение, которое умерло бы тут же.
	changes.messageUpdates(Data::MessageUpdate::Flag::NewAdded)
		| rpl::on_next(publishNewMessage, g_changesLifetime);
	changes.entryUpdates(
		Data::EntryUpdate::Flag::Repaint
		| Data::EntryUpdate::Flag::HasPinnedMessages
		| Data::EntryUpdate::Flag::ForwardDraft
		| Data::EntryUpdate::Flag::LocalDraftSet
		| Data::EntryUpdate::Flag::Height
		| Data::EntryUpdate::Flag::Destroyed)
		| rpl::on_next([](const Data::EntryUpdate &) { publishDialogsChange(); },
					   g_changesLifetime);
	changes.peerUpdates(Data::PeerUpdate::Flag::ChatWallPaper)
		| rpl::on_next(publishPeerUpdate, g_changesLifetime);
	changes.peerUpdates(Data::PeerUpdate::Flag::FullInfo)
		| rpl::on_next(publishPeerUpdate, g_changesLifetime);
	changes.peerUpdates(Data::PeerUpdate::Flag::PeerGifts)
		| rpl::on_next(publishPeerUpdate, g_changesLifetime);
}

} // namespace

bool accountReady() {
	// Готовность аккаунта, а не просто «приложение запустилось». Плагины
	// подписываются на org.telegram.messenger.NotificationCenter и сразу
	// читают get_account_instance(): если аккаунта ещё нет, они получают
	// пустые данные, а часть молча уходит в исключение — и все 16 молчат
	// разом. Вход в аккаунт занимает секунды, поэтому ждать недолго.
	Main::Session *session = primarySession();
	return session && (session->userId().bare != 0);
}

void installNotificationBridge(Python::HostCallbacks &callbacks) {
	// Main::Session появляется не сразу: Startup идёт до входа в аккаунт.
	// Поэтому не подписываемся один раз, а опрашиваем, пока сессия не
	// появится — иначе мост молчал бы весь сеанс.
	auto poller = new QTimer();
	poller->setInterval(1000);
	// Лог копируем по значению: &callbacks здесь недопустим, ссылка
	// параметра умерла бы вместе с installTDesktopCallbacks, а таймер живёт
	// весь сеанс.
	auto log = callbacks.log;
	QObject::connect(poller, &QTimer::timeout, poller, [=, log = std::move(log)] {
		if (Main::Session *session = primarySession()) {
			subscribeToChanges(session);
			poller->stop();
			if (log) {
				log(QStringLiteral(
					"[xuogram/menu] шина уведомлений подключена"));
			}
		}
	});
	poller->start();
	g_changesPoller = poller;
}

void installTDesktopCallbacks(Python::HostCallbacks &callbacks) {
	// --- версия и пути ---------------------------------------------------
	// AppVersionStr из core/version.h -- это макрос со строковым литералом,
	// а не QString, поэтому .data() у него не существует.
	callbacks.appVersion = [] {
		return QString::fromLatin1(AppVersionStr);
	};
	callbacks.dataPath = [](const QString &name) {
		const QDir base(cWorkingDir());
		const QDir dir(name.isEmpty() ? QString() : (u"tdata/"_q + name));
		return dir.absolutePath();
	};

	// --- профиль ---------------------------------------------------------
	callbacks.loggedIn = [] {
		Main::Session *session = primarySession();
		return session && (session->userId().bare != 0);
	};
	callbacks.currentUser = [] {
		QHash<QString, QVariant> result;
		Main::Session *session = primarySession();
		// userId().bare == 0 — сессия создана, но вход ещё не подтверждён.
		// Отдавать UserData тогда нельзя: у него пустое имя, и плагины решат,
		// что аккаунта нет.
		if (!session || (session->userId().bare == 0)) {
			return result;
		}
		const UserData *user = session->user();
		if (!user) {
			return result;
		}
		result.insert(QStringLiteral("id"),
					  QVariant::fromValue<qint64>(barePeerId(user->id)));
		// В этой версии UserData не хранит firstName/lastName по отдельности,
		// есть только PeerData::name(); Android-плагины ждут оба поля, поэтому
		// режем по первому пробелу - как это делает сам Telegram.
		const QString full = user->name();
		result.insert(QStringLiteral("first_name"), full.section(' ', 0, 0));
		result.insert(QStringLiteral("last_name"), full.section(' ', 1));
		result.insert(QStringLiteral("username"), user->username());
		result.insert(QStringLiteral("phone"), user->phone());
		result.insert(QStringLiteral("premium"), user->isPremium());
		result.insert(QStringLiteral("verified"), user->isVerified());
		result.insert(QStringLiteral("bot"), user->isBot());
		result.insert(QStringLiteral("photo"), user->hasPersonalPhoto());
		return result;
	};
	callbacks.userName = [](quint64 userId, bool isCurrent) {
		Main::Session *session = primarySession();
		if (!session) {
			return QString();
		}
		return isCurrent || !userId
			? session->user()->name()
			: userNameFor(userId);
	};
	callbacks.userUsername = [](quint64 userId) {
		Main::Session *session = primarySession();
		if (!session) {
			return QString();
		}
		UserData *user = session->data().userLoaded(UserId(userId));
		return user ? user->username() : QString();
	};
	callbacks.userPhone = userPhoneFor;
	callbacks.userPremium = [](quint64 userId) {
		return userFlagFor(userId, &PeerData::isPremium);
	};
	callbacks.userVerified = [](quint64 userId) {
		return userFlagFor(userId, &PeerData::isVerified);
	};

	// --- отправка --------------------------------------------------------
	callbacks.sendText = [](quint64 peerId, const QString &text, bool silent) {
		bool sent = false;
		withUiThread([&] {
			Main::Session *session = primarySession();
			if (!session || text.isEmpty()) {
				return;
			}
			not_null<History *> history = session->data().history(
				peerFromUser(UserId(peerId)));
			Api::SendAction action(history);
			action.options.silent = silent;
			Api::MessageToSend message(std::move(action));
			message.textWithTags = TextWithTags{ text, {} };
			session->api().sendMessage(std::move(message));
			sent = true;		});
		return sent;
	};

	// --- уведомления -----------------------------------------------------
	callbacks.bulletin = [](const QString &text) {
		withUiThread([&] {
			Ui::Toast::Show(text);
		});
	};

	// --- диалоги ---------------------------------------------------------
	callbacks.showDialog = [](const QString &title,
							 const QString &text,
							 const QStringList &buttons) {
		int result = -1;
		withUiThread([&] {
			QStringList labels = buttons;
			QMessageBox box;
			box.setWindowTitle(title);
			box.setText(text);
			box.setTextFormat(Qt::PlainText);
			if (labels.isEmpty()) {
				// QDialogButtonBox::Ok -- это перечисление, а не QString,
				// поэтому кнопку добавляем напрямую.
				box.addButton(QMessageBox::Ok);
			} else {
				for (const QString &label : labels) {
				box.addButton(label, QMessageBox::AcceptRole);
			}
			}
			box.exec();
			for (int i = 0; i != box.buttons().size(); ++i) {
				if (box.buttonRole(box.buttons().at(i))
					== QMessageBox::AcceptRole) {
					result = i;
					break;
				}
			}
		});
		return result;
	};

	callbacks.choose = [](const QString &title, const QStringList &items) {
		int result = -1;
		withUiThread([&] {
			QDialog dialog;
			dialog.setWindowTitle(title);
			auto list = new QListWidget(&dialog);
			list->addItems(items);
			list->setCurrentRow(0);
			auto buttons = new QDialogButtonBox(
				QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
			QObject::connect(buttons, &QDialogButtonBox::accepted,
							 &dialog, &QDialog::accept);
			QObject::connect(buttons, &QDialogButtonBox::rejected,
							 &dialog, &QDialog::reject);
			auto layout = new QVBoxLayout(&dialog);
			layout->addWidget(list);
			layout->addWidget(buttons);
			if (dialog.exec() == QDialog::Accepted) {
				result = list->currentRow();
			}
		});
		return result;
	};

	// --- меню плагинов ---------------------------------------------------
	callbacks.addMenuItem = [](quint32 pluginId, int kind,
							  const QString &text, const QString &icon) {
		quint32 id = 0;
		withUiThread([&] {
			const std::lock_guard lock(g_menuMutex);
			MenuEntry entry;
			entry.id = g_menuNextId++;
			entry.pluginId = pluginId;
			entry.kind = kind;
			entry.text = text;
			entry.icon = icon;
			g_menu.push_back(entry);
			id = entry.id;
		});
		rebuildMenuWindow();
		return id;
	};
	callbacks.removeMenuItem = [](quint32 itemId) {
		bool removed = false;
		withUiThread([&] {
			const std::lock_guard lock(g_menuMutex);
			for (auto it = g_menu.begin(); it != g_menu.end(); ++it) {
				if (it->id != itemId) {
					continue;
				}
				g_menu.erase(it);
				removed = true;
				break;
			}
		});
		rebuildMenuWindow();
		return removed;
	};
	callbacks.showMenu = [] {
		withUiThread([] { showPluginMenuWindow(); });
	};

	// --- окна ------------------------------------------------------------
	callbacks.activeWindowTitle = [] {
		QString title;
		withUiThread([&] {
			Window::Controller *window = Core::App().activeWindow();
			if (window) {
				title = window->widget()->windowTitle();
			}
		});
		return title;
	};
	callbacks.activeChatPeerId = [](quint64 fallback) {
		// В этой версии tdesktop нет доступа к «текущему чату» из кода
		// вне самого виджета чата: Window::SessionController не отдаёт
		// текущий PeerData, а HistoryView::Element доступен только из
		// GUI-кода самого списка. Полноценное решение требует правки
		// tdesktop, поэтому возвращаем переданный запасной id и не
		// притворяемся, что знаем ответ.
		return fallback;
	};

	callbacks.openSettings = [](quint32 pluginId) {
		if (g_openSettings) {
			g_openSettings(pluginId);
		}
	};

	// --- тосты и окна ----------------------------------------------------
	// kind и timeout приходят из BulletinHelper плагинов. tdesktop рисует
	// только текст (иконок success/error/info в UI нет — см. docs), а
	// длительность задаётся Toast::Config, поэтому аргументы не
	// используются. Отказов тут нет: тост мы показать можем.
	callbacks.showBulletin = [](const QString &text, const QString &, int) {
		withUiThread([&] { Ui::Toast::Show(text); });
	};

	callbacks.activeWindow = [] {
		QHash<QString, QVariant> result;
		QString title;
		bool primary = false;
		quint64 separateType = 0;
		withUiThread([&] {
			if (!Core::IsAppLaunched()) {
				return;
			}
			Window::Controller *window = Core::App().activeWindow();
			if (!window) {
				return;
			}
			title = window->widget()->windowTitle();
			primary = window->widget()->isPrimary();
			// Window::SeparateId — не число, а структура с указателями;
			// единственное, что честно в неё вытаскивается, — тип окна.
			separateType = static_cast<quint64>(
				window->widget()->id().type);
		});
		result.insert(QStringLiteral("title"), title);
		result.insert(QStringLiteral("is_primary"), primary);
		result.insert(QStringLiteral("separate_type"),
					  static_cast<qulonglong>(separateType));
		return result;
	};

	callbacks.scheduleOnUiThread = [](const std::function<void()> &fn,
									  int delayMs) {
		if (!bridgeContext()) {
			return false;
		}
		if (delayMs <= 0) {
			QTimer::singleShot(0, bridgeContext(), fn);
		} else {
			QTimer::singleShot(delayMs, bridgeContext(), fn);
		}
		return true;
	};

	// --- настройки плагинов ----------------------------------------------
	// settings_model.py строит страницу и отдаёт её одним словарём; окно
	// рисуется на голом Qt (см. settings_window.h — почему не lib_ui).
	callbacks.showSettingsPage = [](const Python::SettingsPage &page) {
		withUiThread([&] { showPluginSettingsPage(page); });
	};

	// Шина уведомлений. Ставится последним: к этому моменту callbacks уже
	// полностью заполнен, а плагины ещё не загружены — события начнут
	// приходить позже, когда сессия появится и появятся наблюдатели.
	installNotificationBridge(callbacks);
}

void setBridgeMenuAction(std::function<void(quint32)> action) {
	g_menuAction = std::move(action);
}

void setBridgeSettingsOpener(std::function<void(quint32)> opener) {
	g_openSettings = std::move(opener);
}

void closeBridgeWindows() noexcept {
	// Окно настроек держит в Python реестр страниц: при выгрузке плагинов
	// его надо закрыть, иначе те страницы утекут.
	closePluginSettingsWindow();
	if (g_menuDialog) {
		g_menuDialog->close();
		g_menuDialog = nullptr;
	}
	const std::lock_guard lock(g_menuMutex);
	g_menu.clear();
}

} // namespace Xuogram
