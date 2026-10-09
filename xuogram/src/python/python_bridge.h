/*
 * Мост к CPython.
 *
 * Схема: интерпретатор живёт в процессе, плагины грузятся как обычные
 * модули. Python ничего не знает про Qt — всё, что нужно приложению,
 * выполняется через функции, которые C++ регистрирует здесь. Плагин не
 * может уронить GUI и не зависит от внутренностей tdesktop.
 *
 * Файл целиком выключается, если CMake не нашёл Development.Embed: тогда
 * xuogram собирается и работает без плагинов, а не падает.
 */

#pragma once

#include <QHash>
#include <QString>
#include <QStringList>
#include <QVariant>
#include <QVariantList>
#include <QVector>

#include <functional>
#include <vector>

// Опережающее объявление состояния потока CPython. Нужен только чтобы
// хранить указатель в GilScope; сам Python.h в заголовок не тащим —
// иначе он потянет за собой половину интерпретатора во все .cpp файлы.
struct _ts;

namespace Xuogram {
namespace Python {

// One settings row, already reduced to JSON-safe scalars by
// runtime/settings_model.py.  The live Python objects stay on the Python side
// — a bound method cannot cross the boundary — and are addressed by
// (pageId, index).
struct SettingItem {
	enum Kind {
		Header,
		Divider,
		Switch,
		Input,
		TextArea,
		Selector,
		Action,
		SubPage,
		Info,
		Unknown,
	};

	Kind kind = Unknown;
	int index = -1;              // row index inside the page, as Python saw it
	QString title;
	QString subtitle;
	QString text;
	QString icon;
	QString key;
	QString alias;
	QString hint;
	QString placeholder;
	QVariant value;
	QStringList options;
	QVariantList optionValues;
	int selected = -1;           // selector index; -1 elsewhere
	bool enabled = true;
	bool visible = true;
	int rows = 4;
};

// A page, plus enough to know where "back" goes.
struct SettingsPage {
	quint32 pageId = 0;
	quint32 parentId = 0;        // 0 == this is the page's root
	QString title;
	QVector<SettingItem> items;
	bool empty = true;           // the plugin returned an empty list
};

// Текущий пользователь и любой другой собеседник. Идентификатор — это
// userId().bare из tdesktop: uint64 без Test-DC-сдвига.
struct SelfUser {
	QString name;
	QString username;
	QString phone;
	bool premium = false;
	bool verified = false;
};

// То, что умеет делать приложение. Заполняется на старте из кода, который
// знаком с Qt, — сам мост остаётся чистым и не включает Qt-заголовки.
struct HostCallbacks {
	std::function<void(const QString &)> log;
	std::function<void(const QString &)> bulletin;
	std::function<QString(const QString &)> dataPath;
	std::function<QString()> appVersion;
	// Синхронный вызов в GUI-потоке. Возвращает false, если вызов из
	// GUI-потока (тогда лямбда исполняется сразу).
	std::function<bool(const std::function<void()> &)> runOnUiThread;

	// --- необязательные; остаются пустыми в тестовой сборке -------------
	// Профиль. isCurrent=true — профиль авторизованного пользователя.
	std::function<QString(quint64 userId, bool isCurrent)> userName;
	std::function<QString(quint64 userId)> userUsername;
	std::function<QString(quint64 userId)> userPhone;
	std::function<bool(quint64 userId)> userPremium;
	std::function<bool(quint64 userId)> userVerified;
	std::function<bool()> loggedIn;

	// Отправка текста в чат. peerId — bare-id собеседника.
	// silent=true — без звука, replyTo — MsgId/bare-id для ответа.
	std::function<bool(quint64 peerId, const QString &text, bool silent)> sendText;

	// Модальный диалог: возвращает индекс нажатой кнопки, -1 если закрыт.
	std::function<int(const QString &title, const QString &text,
					   const QStringList &buttons)> showDialog;
	// Список выбора: возвращает индекс, -1 если отменён.
	std::function<int(const QString &title, const QStringList &items)> choose;

	// Пункты меню плагинов. kind — MenuItemType из base_plugin.py.
	// showMenu открывает собственное окно xuogram (встроенного меню чата
	// в tdesktop нет точки расширения, см. docs).
	std::function<quint32(quint32 pluginId, int kind, const QString &text,
						  const QString &icon)> addMenuItem;
	std::function<bool(quint32 itemId)> removeMenuItem;
	std::function<void()> showMenu;

	// Заголовок активного окна и id чата, если окно с чатом найдено.
	std::function<QString()> activeWindowTitle;
	std::function<quint64(quint64 fallback)> activeChatPeerId;

	// Выполнить произвольный метод цели по строке "Owner::method".
	// Нужен для _invoke_static и хуков, привязанных к внутренностям.
	std::function<bool(const QString &target, const QStringList &args)> invoke;

	// Открыть настройки плагина в родном Qt-окне.
	std::function<void(quint32 pluginId)> openSettings;

	// Пункт меню нажат: (pluginId, MenuItemType). Ставит PluginHost —
	// он знает про python-side PluginManager, а мост к tdesktop не знает.
	// Пункт меню нажат: его handle. Ставит PluginHost — он умеет
	// fireMenuItem(), а мост к tdesktop о Python не знает.
	std::function<void(quint32 handle)> menuAction;

	// ------------------------------------------------------------------------
	// Тост/бюллетень. kind — строка "info"/"success"/"error"; tdesktop
	// рисует только текст, иконки успеха/ошибки в UI нет (см. docs), но
	// тип сохраняем — при появлении иконок его можно передать напрямую.
	std::function<void(const QString &text, const QString &kind,
					   int timeoutMs)> showBulletin;

	// Активное окно как словарь: {"title", "peer_id", "is_primary",
	// "window_id"}. В отличие от activeWindowTitle не теряет id чата.
	std::function<QHash<QString, QVariant>()> activeWindow;

	// Авторизованный пользователь как словарь: {"id", "first_name",
	// "last_name", "username", "phone", "premium", "bot", "verified",
	// "photo"}. Пустой, пока вход не выполнен.
	//
	// Отдельная функция, а не сборка из userName/userField, потому что id
	// собственного аккаунта через них не достаётся: peerFromUser(0) не
	// существует, и UserConfig.getClientUserId() молча возвращал 0 — плагин
	// number_in_profile_randomizer_rn печатал «Ошибка при получении ID
	// пользователя», а auto_reply писал my_id=0 и не мог отличить свои
	// сообщения от чужих.
	std::function<QHash<QString, QVariant>()> currentUser;

	// Имя класса по find_class() ищет сам мост: он обходит sys.modules,
	// и приложение в этом не участвует.

	// То же, что runOnUiThread, но с задержкой в миллисекундах.
	// Отдельный слот потому, что таймер — это Qt.
	std::function<bool(const std::function<void()> &, int delayMs)>
		scheduleOnUiThread;

	// Страница настроек готова. Её рисует Qt-слой; сам мост про Qt не знает.
	std::function<void(const SettingsPage &)> showSettingsPage;
};

void setHostCallbacks(HostCallbacks callbacks) noexcept;

// -------------------------------------------------------------------------
// postNotification — доставить событие в Python-шину NotificationCenter.
//
// Зачем отдельная функция, а не ещё один слот HostCallbacks: её зовут НЕ из
// Python, а из C++-слоя tdesktop (см. src/notification_bridge.cpp), который
// подписан на штатные потоки rpl и уже находится в GUI-потоке. Слот в
// HostCallbacks по определению ставится кодом, знакомым с Qt, и ходил бы
// через runOnUiThread — лишний переход на тот же поток, который сейчас же
// выполняет вызов.
//
// event    — имя константы Android ("didReceiveNewMessages", …).
// payload  — именованные аргументы события; порядок словаря значим:
//            NotificationCenter склеивает его в позиционный Object[] так,
//            что args[0] — dialog id, args[1] — список сообщений, как ждёт
//            AutoOtVet.plugin:569-605.
// dialogId — значение первого позиционного аргумента (0, если его нет).
// -------------------------------------------------------------------------
void postNotification(const QString &event, qint64 dialogId,
					  const QVariantMap &payload);

// Сколько событий доставлено и доставлено ли хоть что-нибудь (для тестов).
quint64 postedNotificationCount() noexcept;

// -------------------------------------------------------------------------
// GilScope — временный отпуск GIL.
//
// Зачем он вообще нужен. Мы входим в C++ из Python, а значит держим GIL.
// Если здесь заблокироваться на другом потоке, а тот поток должен войти в
// Python (PyGILState_Ensure), получается взаимоблокировка:
//
//   поток A (загрузка плагинов)          поток B (GUI, Qt)
//   держит GIL                             ждёт GIL
//   ждёт поток B                          ждёт поток A
//
// Каждая сторона делает единственно правильное с её стороны действие, и
// поэтому баг не виден ни в одном логе. Лечится единственным способом: на
// время ожидания GIL отпускаем (PyEval_SaveThread), а по возвращении
// забираем обратно (PyEval_RestoreThread).
//
// RAII, а не пара ручных вызовов: забытый RestoreThread оставляет поток без
// GIL, и следующий же Python-вызов падает с «Python GILState TLS not found».
// -------------------------------------------------------------------------
class GilScope {
public:
	// active=true — отпустить GIL, если он у нас сейчас есть.
	// Если GIL не наш (мы в GUI-потоке) или интерпретатор не поднят —
	// ничего не делаем, и released() вернёт false.
	explicit GilScope(bool active);
	~GilScope();

	[[nodiscard]] bool released() const { return _released; }

	GilScope(const GilScope &) = delete;
	GilScope &operator=(const GilScope &) = delete;

private:
	_ts *_state = nullptr;
	bool _released = false;
};

// Каталог с нашими .py-шимками: base_plugin, hook_utils, org.telegram.* ...
void setRuntimePath(const QString &path) noexcept;
[[nodiscard]] QString runtimePath() noexcept;

// Каталог с самими .plugin. Python узнаёт его, чтобы читать настройки.
void setPluginsPath(const QString &path) noexcept;

// Инициализация интерпретатора. GIL главного потока отпускается сразу:
// иначе первый же PyGILState_Ensure() из GUI-потока Qt зависнет.
bool initialize(const QString &pythonHome);

// -------------------------------------------------------------------------
// Менеджер плагинов
//
// Загрузчиком ОДИН — python-side PluginManager (runtime/plugin_manager.py).
// Он же читает метаданные, ставит хуки через xuogram_native и зовёт
// lifecycle. C++ только держит ссылку на тот же объект и просит его
// загрузиться/выгрузиться. Дублировать этот код на C++ нельзя: две
// реализации разъезжаются на первом же плагине с нетривиальным импортом.
// -------------------------------------------------------------------------

// Импортирует plugin_manager и достаёт его модульный экземпляр manager.
bool ensureManager(QString *error = nullptr);

// Загрузить все .plugin из папки. report получает manager.summary().
bool loadAll(QString *report = nullptr);

// Выгрузить всё и вызвать lifecycle выгрузки. Без finalize: в Qt-приложении
// Py_FinalizeEx() на выходе не вызывается намеренно (см. shutdown()).
void unloadAll() noexcept;

// Перезагрузить один плагин по его __id__ (плагин должен быть выгружен первым).
bool reloadPlugin(const QString &pluginId, QString *report = nullptr);

// Строчный отчёт: сколько плагинов загрузилось, что сломалось.
[[nodiscard]] QString summary();

// Сколько плагинов видно в папке и сколько из них включено. Берется из
// того же summary(), поэтому новой Python-стороны не требует.
struct PluginCounts {
	int total = 0;
	int enabled = 0;
};
[[nodiscard]] PluginCounts pluginCounts();

[[nodiscard]] QString lastError() noexcept;

// Вызвать обработчик пункта меню по его handle. Обработчик — это Python-
// callable, через границу он не маршалится, поэтому C++ возвращает управление
// в base_plugin.fire_menu_item().
bool fireMenuItem(quint32 handle) noexcept;

// Открыть окно настроек плагина: PluginManager зовёт его create_settings() и
// возвращает описание виджетов, которое рисует нативный Qt.
void openPluginSettings(quint32 pluginId) noexcept;

// -------------------------------------------------------------------------
// Настройки
//
// Живые Python-объекты строк остаются в settings_model._pages; C++ держит
// только (pageId, index) и зовёт эти функции обратно.  afterChange=true у
// applySetting означает «перестрой страницу» — так работают плагины, которые
// пересобирают свой список в ответе на изменение.
// -------------------------------------------------------------------------

// Передать значение строке. value — bool для switch, QString для input,
// QStringList-выбор для selector (индекс).
bool applySetting(quint32 pageId, int index, const QVariant &value,
                  bool *rebuild = nullptr) noexcept;

// Нажать на строку-действие или перейти в под-страницу. Если под-страница
// построена, она приходит через HostCallbacks::showSettingsPage.
bool activateSetting(quint32 pageId, int index) noexcept;

// Пересобрать уже открытую страницу: «назад», либо после изменения значения.
// Новая страница придёт через HostCallbacks::showSettingsPage.
bool buildSettingsPage(quint32 pageId) noexcept;

// Отбросить страницу и всё, что открыто из неё (выгрузка плагина).
void releaseSettingsPage(quint32 pageId) noexcept;

void shutdown() noexcept;

} // namespace Python
} // namespace Xuogram
