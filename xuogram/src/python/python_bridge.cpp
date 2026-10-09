/*
 * Мост к CPython — реализация.
 *
 * Ключевые решения:
 *  - интерпретатор инициализируется один раз, GIL главного потока сразу
 *    отпускается (PyEval_SaveThread), поэтому PyGILState_Ensure() из
 *    GUI-потока Qt работает и не блокируется;
 *  - Python-объект обработчика лежит в Binding, а его указатель
 *    передаётся в реестр как Options::userData. Обратного поиска по
 *    дескриптору нет, поэтому обход цепочки ни за что не цепляется;
 *  - модуль объявляется через PyImport_AppendInittab ДО инициализации
 *    интерпретатора, иначе import не найдёт его в sys.modules;
 *  - аргументы вызова намеренно не маршалятся: у C++ нет типовой
 *    информации. Плагин получает их позже, через типизированные аксессоры,
 *    которые добавляются вместе с реальными точками хуков.
 */

#include "python/python_bridge.h"

#ifdef XUOGRAM_HAVE_CPYTHON

#include <Python.h>
// Нужен для PyFunction_Type / Py_IS_TYPE: мы линкуем полный CPython,
// а не Py_LIMITED_API.
#include <cpython/funcobject.h>

#include "hooks/hook_registry.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonParseError>
#include <QStringView>

#include <cstring>
#include <memory>
#include <mutex>
#include <unordered_map>
#include <utility>

// ВНИМАНИЕ: подключается последним из заголовков — он переопределяет
// макросы CPython (Py_None, Py_RETURN_NONE, *_Check), рассчитанные на
// символы данных, которые /DELAYLOAD не умеет. См. python_no_data.h.
#include "python/python_no_data.h"

namespace Xuogram {
namespace Python {

namespace hk = hooks;

// Определения GilScope — до анонимного пространства: класс объявлен в
// Xuogram::Python, и определять его в namespace {} нельзя (C2888).
GilScope::GilScope(bool active)
: _released(active && Py_IsInitialized() && PyGILState_Check() == 1) {
	if (_released) {
		_state = PyEval_SaveThread();
	}
}

GilScope::~GilScope() {
	if (_state) {
		// Порядок важен: сначала забираем GIL, потом чистим флаг — иначе
		// повторный вход в деструктор (если он случится) уже ничего не сделает.
		auto *state = _state;
		_state = nullptr;
		_released = false;
		PyEval_RestoreThread(state);
	}
}

namespace {

struct Binding {
	PyObject *callable = nullptr;
	PyObject *bound = nullptr;
};

std::mutex g_mutex;
std::unordered_map<hk::CallbackId, std::unique_ptr<Binding>> g_bindings;
std::vector<unsigned int> g_pluginStack;
std::string g_error;
QString g_runtimePath;
QString g_pluginsPath;
QString g_pythonHome;
HostCallbacks g_host;
bool g_ready = false;
// Экземпляр python-side PluginManager. Держим сильную ссылку: без неё
// GC может собрать модуль между вызовами, и следующий load_all() упал бы
// с AttributeError на None.
PyObject *g_manager = nullptr;
// Класс NotificationCenter — тот самый, у которого зовётся post(). Сильная
// ссылка: иначе сборщик мусора мог бы убрать класс между событиями, и
// postNotification молча перестал бы публиковать.
PyObject *g_postCallable = nullptr;
// Счётчик доставленных событий. Нужен не для красоты: без него нечем
// отличить «мост не подписан на поток rpl» от «подписан, но поток молчит».
quint64 g_postedNotifications = 0;

// Писать в лог хоста, если колбэк ещё установлен. Отдельная мелочь, но без
// неё нечем поймать зависание: qInfo() у tdesktop по умолчанию гасится,
// а writeLog() живёт в другом слое.
std::function<void(const QString &)> hostLog() {
	return g_host.log;
}

} // namespace

// --- объекты вместо символов данных ---------------------------------------
// См. python_no_data.h: python313.dll подключена отложенно, а /DELAYLOAD
// не поддерживает символы данных. Все нужные объекты лежат в builtins/types,
// поэтому берём их один раз и держим сильные ссылки на всё время жизни
// интерпретатора.

namespace {

PyObject *g_none = nullptr;
PyObject *g_true = nullptr;
PyObject *g_false = nullptr;
PyObject *g_typeError = nullptr;
PyObject *g_moduleType = nullptr;
PyObject *g_functionType = nullptr;
PyObject *g_floatType = nullptr;
PyObject *g_boolType = nullptr;

PyObject *moduleAttr(const char *moduleName, const char *attribute) {
	PyObject *module = PyImport_ImportModule(moduleName);
	if (!module) {
		PyErr_Clear();
		return nullptr;
	}
	PyObject *value = PyObject_GetAttrString(module, attribute);
	Py_DECREF(module);
	if (!value) {
		PyErr_Clear();
	}
	return value; // новая ссылка, либо nullptr
}

PyObject *builtin(const char *attribute) {
	return moduleAttr("builtins", attribute);
}

PyObject *&slotFor(PyObject **slot, const char *attribute, bool useTypes) {
	if (!*slot) {
		*slot = useTypes
			? moduleAttr("types", attribute)
			: builtin(attribute);
	}
	return *slot;
}

// ---------------------------------------------------------------------------
// Слушатели событий хоста.
//
// Отдельное пространство дескрипторов, намеренно не пересекающееся с
// hk::CallbackId: base_plugin.py держит и хуки, и слушатели в одном списке
// self._listeners и различает их по тому, каким методом их снимает. Старшая
// база делает дескрипторы слушателей различимыми и в дампах.
// ---------------------------------------------------------------------------
constexpr quint32 kListenerHandleBase = 0x4D000000u;

struct ListenerBinding {
	PyObject *callable = nullptr; // владеющая ссылка
	quint32 pluginId = 0;
	QString event;
};

std::mutex g_listenerMutex;
std::unordered_map<quint32, std::unique_ptr<ListenerBinding>> g_listeners;
quint32 g_nextListenerHandle = kListenerHandleBase;

// Текст последней ошибки Python, снятый и очищенный. Вызывать под GIL.
std::string describePythonError() {
	PyObject *type = nullptr;
	PyObject *value = nullptr;
	PyObject *trace = nullptr;
	PyErr_Fetch(&type, &value, &trace);
	if (!type && !value) {
		return "unknown error";
	}
	PyErr_NormalizeException(&type, &value, &trace);
	std::string text;
	if (value) {
		PyObject *printed = PyObject_Str(value);
		if (printed) {
			if (const char *utf8Text = PyUnicode_AsUTF8(printed)) {
				text = utf8Text;
			}
			Py_DECREF(printed);
		}
	}
	if (trace) {
		PyObject *module = PyImport_ImportModule("traceback");
		if (module) {
			if (PyObject *lines = PyObject_CallMethod(
					module, "format_exception", "OOO", type, value, trace)) {
				PyObject *joined = PyUnicode_Join(PyUnicode_FromString("\n"),
												 lines);
				if (joined) {
					if (const char *utf8Text = PyUnicode_AsUTF8(joined)) {
						text += "\n";
						text += utf8Text;
					}
					Py_DECREF(joined);
				}
			}
			Py_DECREF(module);
		}
	}
	Py_XDECREF(type);
	Py_XDECREF(value);
	Py_XDECREF(trace);
	PyErr_Clear();
	return text;
}

unsigned int currentPlugin() noexcept {
	return g_pluginStack.empty() ? hk::kHostPlugin : g_pluginStack.back();
}

void setError(const QString &text) {
	const std::lock_guard lock(g_mutex);
	g_error = text.toStdString();
}

QString takeError() {
	const std::lock_guard lock(g_mutex);
	return QString::fromStdString(g_error);
}

void hostLog(const QString &line) {
	if (g_host.log) {
		g_host.log(line);
	}
}

// C++ -> Python. Единственное место, где трогаются объекты обработчиков.
void invokeBinding(hk::CallContext &context) {
	auto *binding = static_cast<Binding *>(context.userData());
	if (!binding || !binding->callable) {
		return;
	}

	PyGILState_STATE gil = PyGILState_Ensure();

	PyObject *kwargs = PyDict_New();
	if (kwargs) {
		PyObject *value = PyUnicode_FromString("");
		PyDict_SetItemString(kwargs, "owner", value);
		Py_XDECREF(value);

		value = PyUnicode_FromString("");
		PyDict_SetItemString(kwargs, "method", value);
		Py_XDECREF(value);

		value = PyLong_FromSize_t(context.args().size());
		PyDict_SetItemString(kwargs, "arity", value);
		Py_XDECREF(value);

		value = PyLong_FromUnsignedLong(context.depth());
		PyDict_SetItemString(kwargs, "depth", value);
		Py_XDECREF(value);

		value = PyLong_FromUnsignedLong(context.owner());
		PyDict_SetItemString(kwargs, "plugin_id", value);
		Py_XDECREF(value);

		value = PyList_New(0);
		PyDict_SetItemString(kwargs, "args", value);
		Py_XDECREF(value);

		value = binding->bound ? binding->bound : Py_None;
		PyDict_SetItemString(kwargs, "self", value);
	}

	PyObject *result = kwargs
		? PyObject_Call(binding->callable, nullptr, kwargs)
		: nullptr;
	Py_XDECREF(kwargs);

	if (!result) {
		// Исключение плагина не должно выходить в tdesktop.
		PyObject *type = nullptr;
		PyObject *value = nullptr;
		PyObject *trace = nullptr;
		PyErr_Fetch(&type, &value, &trace);
		PyErr_NormalizeException(&type, &value, &trace);
		QString text = u"plugin raised an exception"_q;
		if (value && PyObject_Str(value)) {
			PyObject *printed = PyObject_Str(value);
			if (const char *utf8 = PyUnicode_AsUTF8(printed)) {
				text = QString::fromUtf8(utf8);
			}
			Py_DECREF(printed);
		}
		hostLog(u"[xuogram] hook error: %1"_q.arg(text));
		Py_XDECREF(type);
		Py_XDECREF(value);
		Py_XDECREF(trace);
		PyErr_Clear();
	} else {
		if (PyUnicode_Check(result)) {
			const char *mode = PyUnicode_AsUTF8(result);
			if (mode) {
				if (std::strcmp(mode, "skip") == 0) {
					context.skip();
				} else if (std::strcmp(mode, "cancel") == 0) {
					context.cancel();
				}
			}
		} else if (PyLong_Check(result)) {
			const long code = PyLong_AsLong(result);
			if (code == 1) {
				context.skip();
			} else if (code == 2) {
				context.cancel();
			}
		} else if (result == Py_True) {
			context.cancel();
		}
		Py_DECREF(result);
	}

	PyGILState_Release(gil);
}

void dropBinding(hk::CallbackId handle) {
	std::unique_ptr<Binding> taken;
	{
		const std::lock_guard lock(g_mutex);
		const auto it = g_bindings.find(handle);
		if (it == g_bindings.end()) {
			return;
		}
		taken = std::move(it->second);
		g_bindings.erase(it);
	}
	if (Py_IsInitialized()) {
		PyGILState_STATE gil = PyGILState_Ensure();
		Py_XDECREF(taken->callable);
		Py_XDECREF(taken->bound);
		PyGILState_Release(gil);
	}
}

// --- Модуль xuogram_native ------------------------------------------------

PyObject *nativeLog(PyObject *, PyObject *args) {
	const char *text = nullptr;
	if (!PyArg_ParseTuple(args, "s", &text)) {
		return nullptr;
	}
	hostLog(u"[xuogram/plugin] %1"_q.arg(QString::fromUtf8(text)));
	Py_RETURN_NONE;
}

PyObject *nativeAddHook(PyObject *, PyObject *args, PyObject *kwargs) {
	const char *owner = nullptr;
	const char *method = nullptr;
	long arity = 0;
	const char *phase = "before";
	long order = 0;
	PyObject *callable = nullptr;
	PyObject *bound = nullptr;
	static const char *keywords[] = {
		"owner", "method", "arity", "phase", "order", "callable", "self", nullptr
	};
	if (!PyArg_ParseTupleAndKeywords(args, kwargs, "sslslOO",
		const_cast<char **>(keywords),
		&owner, &method, &arity, &phase, &order, &callable, &bound)) {
		return nullptr;
	}
	if (!PyCallable_Check(callable)) {
		PyErr_SetString(PyExc_TypeError, "callable is not callable");
		return nullptr;
	}

	const hk::Phase parsed = (std::strcmp(phase, "after") == 0)
		? hk::Phase::After
		: (std::strcmp(phase, "replace") == 0)
		? hk::Phase::Replace
		: hk::Phase::Before;

	const auto plugin = currentPlugin();
	const hk::Target target(owner, method, static_cast<std::uint32_t>(arity));

	// userData известен до add(), поэтому обратный поиск по id не нужен.
	auto binding = std::make_unique<Binding>();
	binding->callable = callable;
	Py_INCREF(callable);
	binding->bound = bound;
	Py_XINCREF(bound);
	auto *raw = binding.get();

	const auto subscription = hk::Registry::instance().add(
		plugin, target, parsed, invokeBinding,
		hk::Options{ static_cast<int>(order), false, false, raw });
	if (!subscription.valid()) {
		return PyLong_FromUnsignedLong(0);
	}
	{
		const std::lock_guard lock(g_mutex);
		g_bindings[subscription.id()] = std::move(binding);
	}
	return PyLong_FromUnsignedLong(subscription.id());
}

PyObject *nativeRemoveHook(PyObject *, PyObject *args) {
	unsigned long long handle = 0;
	if (!PyArg_ParseTuple(args, "K", &handle)) {
		return nullptr;
	}
	const auto removed = hk::Registry::instance().remove(
		static_cast<hk::CallbackId>(handle));
	dropBinding(static_cast<hk::CallbackId>(handle));
	return PyBool_FromLong(removed ? 1 : 0);
}

PyObject *nativeSetEnabled(PyObject *, PyObject *args) {
	unsigned long long plugin = 0;
	int enabled = 1;
	if (!PyArg_ParseTuple(args, "Kp", &plugin, &enabled)) {
		return nullptr;
	}
	hk::Registry::instance().setEnabled(
		static_cast<hk::PluginId>(plugin), enabled != 0);
	Py_RETURN_NONE;
}

PyObject *nativeIsEnabled(PyObject *, PyObject *args) {
	unsigned long long plugin = 0;
	if (!PyArg_ParseTuple(args, "K", &plugin)) {
		return nullptr;
	}
	return PyBool_FromLong(hk::Registry::instance().isEnabled(
		static_cast<hk::PluginId>(plugin)) ? 1 : 0);
}

PyObject *nativeStats(PyObject *, PyObject *) {
	return Py_BuildValue("{s:n,s:n}",
		"hooks", hk::Registry::instance().size(),
		"targets", hk::Registry::instance().targetCount());
}

PyObject *nativeAppVersion(PyObject *, PyObject *) {
	return PyUnicode_FromString(
		g_host.appVersion ? g_host.appVersion().toUtf8().constData() : "xuogram");
}

PyObject *nativeDataPath(PyObject *, PyObject *args) {
	const char *name = nullptr;
	if (!PyArg_ParseTuple(args, "s", &name)) {
		return nullptr;
	}
	if (!g_host.dataPath) {
		return PyUnicode_FromString(g_pluginsPath.toUtf8().constData());
	}
	return PyUnicode_FromString(
		g_host.dataPath(QString::fromUtf8(name)).toUtf8().constData());
}

PyObject *nativePluginsPath(PyObject *, PyObject *) {
	return PyUnicode_FromString(g_pluginsPath.toUtf8().constData());
}

PyObject *nativeRuntimePath(PyObject *, PyObject *args) {
	const char *name = nullptr;
	if (!PyArg_ParseTuple(args, "s", &name)) {
		return nullptr;
	}
	return PyUnicode_FromString(
		(g_runtimePath + u'/' + QString::fromUtf8(name)).toUtf8().constData());
}

PyObject *nativePushPlugin(PyObject *, PyObject *args) {
	unsigned long long id = 0;
	if (!PyArg_ParseTuple(args, "K", &id)) {
		return nullptr;
	}
	g_pluginStack.push_back(static_cast<unsigned int>(id));
	Py_RETURN_NONE;
}

PyObject *nativePopPlugin(PyObject *, PyObject *) {
	if (!g_pluginStack.empty()) {
		g_pluginStack.pop_back();
	}
	Py_RETURN_NONE;
}

PyObject *nativePluginId(PyObject *, PyObject *) {
	return PyLong_FromUnsignedLong(currentPlugin());
}

PyObject *nativeDispatch(PyObject *, PyObject *args) {
	const char *owner = nullptr;
	const char *method = nullptr;
	long arity = 0;
	if (!PyArg_ParseTuple(args, "ssl", &owner, &method, &arity)) {
		return nullptr;
	}
	const hk::Target target(owner, method, static_cast<std::uint32_t>(arity));
	hk::Registry::dispatchBefore(target, nullptr, nullptr, 0);
	hk::Registry::dispatchAfter(target, nullptr, nullptr, 0);
	Py_RETURN_NONE;
}

// --- необязательные возможности приложения ------------------------------
// Каждая возвращает «пустое» значение, если хост не зарегистрировал
// соответствующий колбэк: так тестовая сборка и сборка без Qt работают.

PyObject *nativeUserName(PyObject *, PyObject *args) {
	unsigned long long id = 0;
	int isCurrent = 0;
	if (!PyArg_ParseTuple(args, "Ki", &id, &isCurrent)) {
		return nullptr;
	}
	if (!g_host.userName) {
		return PyUnicode_FromString("");
	}
	return PyUnicode_FromString(
		g_host.userName(static_cast<quint64>(id), isCurrent != 0)
			.toUtf8()
			.constData());
}

PyObject *nativeUserField(PyObject *, PyObject *args) {
	const char *which = nullptr;
	unsigned long long id = 0;
	if (!PyArg_ParseTuple(args, "sK", &which, &id)) {
		return nullptr;
	}
	const QString field = QString::fromUtf8(which);
	const quint64 userId = static_cast<quint64>(id);
	QString result;
	if (field == QStringLiteral("username") && g_host.userUsername) {
		result = g_host.userUsername(userId);
	} else if (field == QStringLiteral("phone") && g_host.userPhone) {
		result = g_host.userPhone(userId);
	} else if (field == QStringLiteral("premium") && g_host.userPremium) {
		return PyBool_FromLong(g_host.userPremium(userId) ? 1 : 0);
	} else if (field == QStringLiteral("verified") && g_host.userVerified) {
		return PyBool_FromLong(g_host.userVerified(userId) ? 1 : 0);
	}
	return PyUnicode_FromString(result.toUtf8().constData());
}

PyObject *nativeIsLoggedIn(PyObject *, PyObject *) {
	return PyBool_FromLong(g_host.loggedIn && g_host.loggedIn() ? 1 : 0);
}

// Опережающее объявление: определение pyToPyObject лежит ниже по файлу, а
// nativeCurrentUser уже пользуется им.
PyObject *pyToPyObject(const QVariant &value);

PyObject *nativeCurrentUser(PyObject *, PyObject *) {
	// METH_NOARGS: аккаунт на десктопе ровно один, поэтому и номера нет.
	PyObject *dict = PyDict_New();
	if (!dict) {
		return nullptr;
	}
	if (!g_host.currentUser) {
		return dict;
	}
	const auto data = g_host.currentUser();
	for (auto it = data.constBegin(); it != data.constEnd(); ++it) {
		PyObject *value = pyToPyObject(it.value());
		if (!value) {
			PyErr_Clear();
			continue;
		}
		PyDict_SetItemString(dict, it.key().toUtf8().constData(), value);
		Py_DECREF(value);
	}
	return dict;
}

PyObject *nativeSendText(PyObject *, PyObject *args) {
	unsigned long long peer = 0;
	const char *text = nullptr;
	int silent = 0;
	if (!PyArg_ParseTuple(args, "Ksp", &peer, &text, &silent)) {
		return nullptr;
	}
	if (!g_host.sendText) {
		return PyBool_FromLong(0);
	}
	return PyBool_FromLong(
		g_host.sendText(static_cast<quint64>(peer), QString::fromUtf8(text),
						silent != 0)
			? 1
			: 0);
}

PyObject *nativeShowDialog(PyObject *, PyObject *args) {
	const char *title = nullptr;
	const char *text = nullptr;
	PyObject *buttons = nullptr;
	if (!PyArg_ParseTuple(args, "ssO", &title, &text, &buttons)) {
		return nullptr;
	}
	QStringList list;
	if (PyList_Check(buttons)) {
		const Py_ssize_t size = PyList_Size(buttons);
		for (Py_ssize_t i = 0; i != size; ++i) {
			PyObject *item = PyList_GetItem(buttons, i); // borrowed
			PyObject *asText = item ? PyObject_Str(item) : nullptr;
			if (asText) {
				if (const char *utf8Text = PyUnicode_AsUTF8(asText)) {
					list.append(QString::fromUtf8(utf8Text));
				}
				Py_DECREF(asText);
			}
		}
	}
	if (!g_host.showDialog) {
		return PyLong_FromLong(-1);
	}
	return PyLong_FromLong(
		g_host.showDialog(QString::fromUtf8(title), QString::fromUtf8(text),
						  list));
}

PyObject *nativeChoose(PyObject *, PyObject *args) {
	const char *title = nullptr;
	PyObject *items = nullptr;
	if (!PyArg_ParseTuple(args, "sO", &title, &items)) {
		return nullptr;
	}
	QStringList list;
	if (PyList_Check(items)) {
		const Py_ssize_t size = PyList_Size(items);
		for (Py_ssize_t i = 0; i != size; ++i) {
			PyObject *item = PyList_GetItem(items, i); // borrowed
			PyObject *asText = item ? PyObject_Str(item) : nullptr;
			if (asText) {
				if (const char *utf8Text = PyUnicode_AsUTF8(asText)) {
					list.append(QString::fromUtf8(utf8Text));
				}
				Py_DECREF(asText);
			}
		}
	}
	if (!g_host.choose) {
		return PyLong_FromLong(-1);
	}
	return PyLong_FromLong(
		g_host.choose(QString::fromUtf8(title), list));
}

PyObject *nativeAddMenuItem(PyObject *, PyObject *args, PyObject *kwargs) {
	// base_plugin.add_menu_item() зовёт это по ключам, поэтому разбираем
	// именно kwargs; позиционный разбор оставлен для ручных вызовов.
	static const char *keywords[] = {
		"menu_type", "text", "icon", "plugin_id", nullptr };
	long long kind = 0;
	const char *text = "";
	const char *icon = "";
	PyObject *pluginIdObject = nullptr;
	// Формат "|issO": plugin_id разбираем объектом, а не "K", потому что
	// BasePlugin.__plugin_id__ у части плагинов — строка (имя плагина), а не
	// число. С "K" это давало
	//   TypeError: argument 4 must be int, not str
	// и пункт меню не создавался (base_plugin.py:871, hook_inspector.plugin:1344).
	if (!PyArg_ParseTupleAndKeywords(
			args, kwargs, "|issO", const_cast<char **>(keywords), &kind,
			&text, &icon, &pluginIdObject)) {
		return nullptr;
	}
	// Раньше стояло "|isssK" (лишний 's'), из-за чего любой add_menu_item()
	// падал с SystemError: more argument specifiers than keyword list
	// entries (remaining format:'K').
	quint64 pluginId = 0;
	if (pluginIdObject && PyUnicode_Check(pluginIdObject)) {
		// Строковый __plugin_id__ — это имя плагина, а не handle. Идентификатор
		// назначает PluginHost, поэтому выводим его из имени детерминированно.
		pluginId = qHash(QString::fromUtf8(PyUnicode_AsUTF8(pluginIdObject)));
	} else if (pluginIdObject && PyLong_Check(pluginIdObject)) {
		pluginId = static_cast<quint64>(PyLong_AsUnsignedLongLong(pluginIdObject));
	}
	if (!g_host.addMenuItem) {
		return PyLong_FromUnsignedLong(0);
	}
	return PyLong_FromUnsignedLong(
		g_host.addMenuItem(static_cast<quint32>(pluginId),
						   static_cast<int>(kind),
						   QString::fromUtf8(text), QString::fromUtf8(icon)));
}

PyObject *nativeRemoveMenuItem(PyObject *, PyObject *args) {
	unsigned long long item = 0;
	if (!PyArg_ParseTuple(args, "K", &item)) {
		return nullptr;
	}
	return PyBool_FromLong(
		(g_host.removeMenuItem && g_host.removeMenuItem(static_cast<quint32>(item)))
			? 1
			: 0);
}

PyObject *nativeShowMenu(PyObject *, PyObject *) {
	if (g_host.showMenu) {
		g_host.showMenu();
	}
	Py_RETURN_NONE;
}

PyObject *nativeActiveWindowTitle(PyObject *, PyObject *) {
	return PyUnicode_FromString(
		g_host.activeWindowTitle ? g_host.activeWindowTitle().toUtf8().constData()
								 : "");
}

PyObject *nativeActiveWindow(PyObject *, PyObject *) {
	PyObject *result = PyDict_New();
	if (!result) {
		return nullptr;
	}
	if (!g_host.activeWindow) {
		// Приложение ещё не запущено — пустой словарь, а не исключение:
		// плагин проверяет наличие окна сравнением, а не через try/except.
		return result;
	}
	const QHash<QString, QVariant> window = g_host.activeWindow();
	for (auto it = window.constBegin(); it != window.constEnd(); ++it) {
		const QString key = it.key();
		const QVariant &value = it.value();
		PyObject *item = nullptr;
		switch (value.typeId()) {
		case QMetaType::Bool: item = PyBool_FromLong(value.toBool() ? 1 : 0); break;
		case QMetaType::Int:
		case QMetaType::UInt:
		case QMetaType::LongLong:
		case QMetaType::ULongLong:
			item = PyLong_FromUnsignedLongLong(
				value.toULongLong());
			break;
		default: item = PyUnicode_FromString(value.toString().toUtf8().constData()); break;
		}
		if (item) {
			PyDict_SetItemString(result, key.toUtf8().constData(), item);
			Py_DECREF(item);
		}
	}
	return result;
}

// ---------------------------------------------------------------------------
// Страница настроек
//
// settings_model.publish() зовёт сюда со страницей, у которой все поля уже
// приведены к простым скалярам. Обратного вызова нет: живой callable
// через границу не маршалится, поэтому C++ обращается к строке позже по
// (pageId, index) через applySetting / activateSetting.
// ---------------------------------------------------------------------------

QVariant pyToVariant(PyObject *object) {
	if (!object || object == Py_None) {
		return {};
	}
	if (PyBool_Check(object)) {
		return (object == Py_True);
	}
	if (PyLong_Check(object)) {
		return QVariant::fromValue<qlonglong>(PyLong_AsLongLong(object));
	}
	if (PyUnicode_Check(object)) {
		const char *utf8 = PyUnicode_AsUTF8(object);
		return utf8 ? QVariant(QString::fromUtf8(utf8)) : QVariant();
	}
	if (PyFloat_Check(object)) {
		return QVariant(PyFloat_AsDouble(object));
	}
	// repr() возвращает новый объект: конвертируем и сразу отпускаем.
	PyObject *repr = PyObject_Repr(object);
	if (!repr) {
		PyErr_Clear();
		return QVariant();
	}
	const char *utf8 = PyUnicode_AsUTF8(repr);
	QVariant result = utf8 ? QVariant(QString::fromUtf8(utf8)) : QVariant();
	Py_DECREF(repr);
	return result;
}

PyObject *pyToPyObject(const QVariant &value) {
	if (!value.isValid() || value.isNull()) {
		return Py_None == nullptr ? nullptr : (Py_INCREF(Py_None), Py_None);
	}
	switch (value.typeId()) {
	case QMetaType::Bool:
		return PyBool_FromLong(value.toBool() ? 1 : 0);
	case QMetaType::Int:
	case QMetaType::UInt:
	case QMetaType::LongLong:
	case QMetaType::ULongLong:
		return PyLong_FromLongLong(
			static_cast<long long>(value.toLongLong()));
	case QMetaType::Double:
	case QMetaType::Float:
		return PyFloat_FromDouble(value.toDouble());
	case QMetaType::QStringList: {
		// Android-овский ArrayList в уведомлении: AutoOtVet.plugin:569-605
		// зовёт args[1].size() и args[1].get(i), а NotificationCenter._Args
		// сам оборачивает список в _JavaList — здесь нужен обычный list.
		PyObject *list = PyList_New(0);
		if (!list) {
			return nullptr;
		}
		const QStringList items = value.toStringList();
		for (const QString &item : items) {
			PyObject *text = PyUnicode_FromString(item.toUtf8().constData());
			if (!text) {
				Py_DECREF(list);
				return nullptr;
			}
			PyList_Append(list, text);
			Py_DECREF(text);
		}
		return list;
	}
	case QMetaType::QVariantList: {
		PyObject *list = PyList_New(0);
		if (!list) {
			return nullptr;
		}
		const QVariantList items = value.toList();
		for (const QVariant &item : items) {
			PyObject *converted = pyToPyObject(item);
			if (!converted) {
				Py_DECREF(list);
				return nullptr;
			}
			PyList_Append(list, converted);
			Py_DECREF(converted);
		}
		return list;
	}
	case QMetaType::QVariantMap: {
		PyObject *map = PyDict_New();
		if (!map) {
			return nullptr;
		}
		const QVariantMap entries = value.toMap();
		for (auto it = entries.constBegin(); it != entries.constEnd(); ++it) {
			PyObject *converted = pyToPyObject(it.value());
			if (!converted) {
				Py_DECREF(map);
				return nullptr;
			}
			PyDict_SetItemString(map, it.key().toUtf8().constData(), converted);
			Py_DECREF(converted);
		}
		return map;
	}
	default:
		break;
	}
	const QString text = value.toString();
	return PyUnicode_FromString(text.toUtf8().constData());
}

QString dictString(PyObject *dict, const char *key) {
	if (!dict || !PyDict_Check(dict)) {
		return {};
	}
	PyObject *value = PyDict_GetItemString(dict, key); // borrowed
	if (!value) {
		return {};
	}
	if (PyUnicode_Check(value)) {
		const char *utf8 = PyUnicode_AsUTF8(value);
		return utf8 ? QString::fromUtf8(utf8) : QString();
	}
	if (PyBool_Check(value)) {
		return (value == Py_True) ? QStringLiteral("true")
								  : QStringLiteral("false");
	}
	if (PyLong_Check(value)) {
		return QString::number(PyLong_AsLongLong(value));
	}
	return {};
}

int dictInt(PyObject *dict, const char *key, int fallback = 0) {
	if (!dict || !PyDict_Check(dict)) {
		return fallback;
	}
	PyObject *value = PyDict_GetItemString(dict, key); // borrowed
	if (!value || !PyLong_Check(value)) {
		return fallback;
	}
	return static_cast<int>(PyLong_AsLong(value));
}

bool dictBool(PyObject *dict, const char *key, bool fallback) {
	if (!dict || !PyDict_Check(dict)) {
		return fallback;
	}
	PyObject *value = PyDict_GetItemString(dict, key); // borrowed
	if (!value) {
		return fallback;
	}
	return PyObject_IsTrue(value) == 1;
}

SettingItem::Kind kindFromString(const QString &name) {
	static const std::pair<const char *, SettingItem::Kind> table[] = {
		{ "header", SettingItem::Header },
		{ "divider", SettingItem::Divider },
		{ "switch", SettingItem::Switch },
		{ "input", SettingItem::Input },
		{ "textarea", SettingItem::TextArea },
		{ "selector", SettingItem::Selector },
		{ "action", SettingItem::Action },
		{ "subpage", SettingItem::SubPage },
		{ "info", SettingItem::Info },
	};
	for (const auto &[key, kind] : table) {
		if (name == QLatin1StringView(key)) {
			return kind;
		}
	}
	return SettingItem::Unknown;
}

PyObject *nativeShowSettingsPage(PyObject *, PyObject *args) {
	unsigned long long pageId = 0;
	unsigned long long parentId = 0;
	const char *title = "";
	PyObject *rows = nullptr;
	if (!PyArg_ParseTuple(args, "KzKzO", &pageId, &title, &parentId, &rows)) {
		return nullptr;
	}

	SettingsPage page;
	page.pageId = static_cast<quint32>(pageId);
	page.parentId = static_cast<quint32>(parentId);
	page.title = QString::fromUtf8(title);

	if (rows && PyList_Check(rows)) {
		const Py_ssize_t count = PyList_Size(rows);
		page.items.reserve(static_cast<int>(count));
		for (Py_ssize_t i = 0; i != count; ++i) {
			PyObject *row = PyList_GetItem(rows, i); // borrowed
			if (!row || !PyDict_Check(row)) {
				continue;
			}
			SettingItem item;
			item.index = dictInt(row, "index", static_cast<int>(i));
			item.kind = kindFromString(dictString(row, "type"));
			item.title = dictString(row, "title");
			item.subtitle = dictString(row, "subtitle");
			item.text = dictString(row, "text");
			item.icon = dictString(row, "icon");
			item.key = dictString(row, "key");
			item.alias = dictString(row, "alias");
			item.hint = dictString(row, "hint");
			item.placeholder = dictString(row, "placeholder");
			item.enabled = dictBool(row, "enabled", true);
			item.visible = dictBool(row, "visible", true);
			item.selected = dictInt(row, "selected", -1);
			item.rows = dictInt(row, "rows", 4);
			item.value = pyToVariant(PyDict_GetItemString(row, "value"));
			PyObject *options = PyDict_GetItemString(row, "options"); // borrowed
			if (options && PyList_Check(options)) {
				for (Py_ssize_t k = 0; k != PyList_Size(options); ++k) {
					item.options.append(
						pyToVariant(PyList_GetItem(options, k)).toString());
				}
			}
			PyObject *optionValues = PyDict_GetItemString(row, "option_values");
			if (optionValues && PyList_Check(optionValues)) {
				for (Py_ssize_t k = 0; k != PyList_Size(optionValues); ++k) {
					item.optionValues.append(
						pyToVariant(PyList_GetItem(optionValues, k)));
				}
			}
			page.items.push_back(item);
		}
	}
	page.empty = page.items.isEmpty();
	if (!g_host.showSettingsPage) {
		Py_RETURN_NONE;
	}
	g_host.showSettingsPage(page);
	Py_RETURN_NONE;
}

PyObject *nativeShowBulletin(PyObject *, PyObject *args) {
	const char *text = "";
	const char *kind = "info";
	int timeoutMs = 0;
	if (!PyArg_ParseTuple(args, "ss|i", &text, &kind, &timeoutMs)) {
		return nullptr;
	}
	if (g_host.showBulletin) {
		g_host.showBulletin(QString::fromUtf8(text), QString::fromUtf8(kind),
							timeoutMs);
	}
	Py_RETURN_NONE;
}

// ---------------------------------------------------------------------------
// find_class
//
// В Android это поиск класса в загруженном DEX. DEX-классов у нас нет и
// быть не может (см. spam_collapse), поэтому ищем ближайший честный
// аналог: класс с таким именем среди УЖЕ импортированных модулей —
// то есть в shim-пакетах (android.*, org.telegram.*) или в самих
// плагинах. Ничего не импортируется и не выполняется: find_class не должен
// ни запускать код, ни подменять отсутствие класса исключением — плагины
// проверяют результат на None.
// ---------------------------------------------------------------------------
PyObject *nativeFindClass(PyObject *, PyObject *args) {
	const char *name = "";
	if (!PyArg_ParseTuple(args, "s", &name)) {
		return nullptr;
	}
	const QString wanted = QString::fromUtf8(name);
	const QString simple = wanted.section(QLatin1Char('.'), -1);
	if (simple.isEmpty()) {
		Py_RETURN_NONE;
	}
	PyObject *modules = PyImport_GetModuleDict(); // borrowed
	if (!modules) {
		Py_RETURN_NONE;
	}
	PyObject *found = nullptr;
	Py_ssize_t position = 0;
	PyObject *key = nullptr;
	PyObject *value = nullptr;
	while (PyDict_Next(modules, &position, &key, &value)) {
		if (!PyModule_Check(value)) {
			continue;
		}
		PyObject *candidate = PyObject_GetAttrString(value, simple.toUtf8().constData());
		if (!candidate) {
			PyErr_Clear();
			continue;
		}
		// PyObject_IsFunction() в CPython не существует; каноническая
		// проверка из cpython/funcobject.h — Py_IS_TYPE по типу функции.
		// Сам PyFunction_Type брать нельзя (символ данных), поэтому
		// сравнение делает pyIsFunction() через types.FunctionType.
		if (PyType_Check(candidate) || pyIsFunction(candidate)) {
			found = candidate; // забираем ссылку candidate
			break;
		}
		Py_DECREF(candidate);
	}
	if (!found) {
		Py_RETURN_NONE;
	}
	// Имя класса должно совпадать: одноимённый метод не является «классом».
	PyObject *className = PyObject_GetAttrString(found, "__name__"); // borrowed
	if (!className) {
		PyErr_Clear();
	} else {
		const bool same = (PyUnicode_Check(className))
			? (QString::fromUtf8(PyUnicode_AsUTF8(className)) == simple)
			: false;
		if (!same) {
			Py_DECREF(found);
			Py_RETURN_NONE;
		}
	}
	return found;
}

// ---------------------------------------------------------------------------
// Слушатели и вызовы с GUI-потока
// ---------------------------------------------------------------------------
PyObject *nativeAddListener(PyObject *, PyObject *args) {
	const char *event = "";
	PyObject *callable = nullptr;
	unsigned long long pluginId = 0;
	if (!PyArg_ParseTuple(args, "sO|K", &event, &callable, &pluginId)) {
		return nullptr;
	}
	if (!PyCallable_Check(callable)) {
		PyErr_SetString(PyExc_TypeError, "add_listener expects a callable");
		return nullptr;
	}
	Py_INCREF(callable);
	// Без const: иначе std::move даёт const unique_ptr&&, который не
	// подходит конструктору перемещения и emplace не находит перегрузки.
	auto binding = std::make_unique<ListenerBinding>();
	binding->callable = callable;
	binding->pluginId = static_cast<quint32>(pluginId);
	binding->event = QString::fromUtf8(event);
	quint32 handle = 0;
	{
		const std::lock_guard<std::mutex> lock(g_listenerMutex);
		handle = g_nextListenerHandle++;
		g_listeners.emplace(handle, std::move(binding));
	}
	return PyLong_FromUnsignedLong(handle);
}

PyObject *nativeRemoveListener(PyObject *, PyObject *args) {
	unsigned long long handle = 0;
	if (!PyArg_ParseTuple(args, "K", &handle)) {
		return nullptr;
	}
	ListenerBinding *released = nullptr;
	{
		const std::lock_guard<std::mutex> lock(g_listenerMutex);
		const auto it = g_listeners.find(static_cast<quint32>(handle));
		if (it != g_listeners.end()) {
			released = it->second.release();
			g_listeners.erase(it);
		}
	}
	if (!released) {
		Py_RETURN_NONE;
	}
	Py_DECREF(released->callable);
	delete released;
	Py_RETURN_NONE;
}

PyObject *nativeDispatchEvent(PyObject *, PyObject *args) {
	const char *event = "";
	PyObject *values = nullptr;
	PyObject *keywords = nullptr;
	if (!PyArg_ParseTuple(args, "sO|O", &event, &values, &keywords)) {
		return nullptr;
	}
	if (!PyTuple_Check(values)) {
		PyErr_SetString(PyExc_TypeError,
						"dispatch_event expects an args tuple");
		return nullptr;
	}
	if (keywords && !PyDict_Check(keywords)) {
		keywords = nullptr;
	}
	PyObject *emptyTuple = PyTuple_New(0);
	PyObject *emptyDict = PyDict_New();
	if (!emptyTuple || !emptyDict) {
		Py_XDECREF(emptyTuple);
		Py_XDECREF(emptyDict);
		return nullptr;
	}
	// Реестр копируем под GIL и держим лок: обработчик вправе звать
	// remove_listener на самого себя, и итерация по живому контейнеру
	// была бы use-after-free.
	std::vector<std::pair<quint32, ListenerBinding *>> snapshot;
	{
		const std::lock_guard<std::mutex> lock(g_listenerMutex);
		snapshot.reserve(g_listeners.size());
		for (const auto &entry : g_listeners) {
			snapshot.emplace_back(entry.first, entry.second.get());
		}
	}
	for (const auto &entry : snapshot) {
		Py_INCREF(entry.second->callable);
		PyObject *result = PyObject_Call(entry.second->callable, values, keywords);
		Py_DECREF(entry.second->callable);
		if (!result) {
			// Ошибка в одном обработчике не должна ронять рассылку.
			PyErr_Print();
		} else {
			Py_DECREF(result);
		}
	}
	Py_DECREF(emptyTuple);
	Py_DECREF(emptyDict);
	Py_RETURN_NONE;
}

PyObject *nativeRunOnUiThread(PyObject *, PyObject *args) {
	PyObject *callable = nullptr;
	int delayMs = 0;
	if (!PyArg_ParseTuple(args, "O|i", &callable, &delayMs)) {
		return nullptr;
	}
	if (!PyCallable_Check(callable)) {
		PyErr_SetString(PyExc_TypeError,
						"run_on_ui_thread expects a callable");
		return nullptr;
	}
	Py_INCREF(callable); // перехватывает std::function в lambda
	if (delayMs > 0) {
		if (!g_host.scheduleOnUiThread) {
			Py_DECREF(callable);
			Py_RETURN_NONE;
		}
		const bool queued = g_host.scheduleOnUiThread(
			[callable]() {
				PyGILState_STATE gil = PyGILState_Ensure();
				PyObject *emptyTuple = PyTuple_New(0);
				if (emptyTuple) {
					PyObject *result = PyObject_Call(callable, emptyTuple,
													 nullptr);
					if (!result) {
						PyErr_Print();
					} else {
						Py_DECREF(result);
					}
					Py_DECREF(emptyTuple);
				}
				Py_DECREF(callable);
				PyGILState_Release(gil);
			},
			delayMs);
		return PyBool_FromLong(queued ? 1 : 0);
	}
	if (!g_host.runOnUiThread) {
		Py_DECREF(callable);
		Py_RETURN_NONE;
	}
	const bool queued = g_host.runOnUiThread([callable]() {
		PyGILState_STATE gil = PyGILState_Ensure();
		PyObject *emptyTuple = PyTuple_New(0);
		if (emptyTuple) {
			PyObject *result = PyObject_Call(callable, emptyTuple, nullptr);
			if (!result) {
				PyErr_Print();
			} else {
				Py_DECREF(result);
			}
			Py_DECREF(emptyTuple);
		}
		Py_DECREF(callable);
		PyGILState_Release(gil);
	});
	return PyBool_FromLong(queued ? 1 : 0);
}

PyObject *nativeActiveChatPeerId(PyObject *, PyObject *args) {
	unsigned long long fallback = 0;
	if (!PyArg_ParseTuple(args, "|K", &fallback)) {
		return nullptr;
	}
	return PyLong_FromUnsignedLongLong(
		g_host.activeChatPeerId ? g_host.activeChatPeerId(static_cast<quint64>(fallback))
								: static_cast<quint64>(fallback));
}

PyObject *nativeInvoke(PyObject *, PyObject *args) {
	const char *target = nullptr;
	PyObject *values = nullptr;
	if (!PyArg_ParseTuple(args, "sO", &target, &values)) {
		return nullptr;
	}
	QStringList list;
	if (PyList_Check(values)) {
		const Py_ssize_t size = PyList_Size(values);
		for (Py_ssize_t i = 0; i != size; ++i) {
			PyObject *item = PyList_GetItem(values, i); // borrowed
			PyObject *asText = item ? PyObject_Str(item) : nullptr;
			if (asText) {
				if (const char *utf8Text = PyUnicode_AsUTF8(asText)) {
					list.append(QString::fromUtf8(utf8Text));
				}
				Py_DECREF(asText);
			}
		}
	}
	if (!g_host.invoke) {
		return PyBool_FromLong(0);
	}
	return PyBool_FromLong(
		g_host.invoke(QString::fromUtf8(target), list) ? 1 : 0);
}

PyObject *nativeOpenSettings(PyObject *, PyObject *args) {
	unsigned long long plugin = 0;
	if (!PyArg_ParseTuple(args, "K", &plugin)) {
		return nullptr;
	}
	if (g_host.openSettings) {
		g_host.openSettings(static_cast<quint32>(plugin));
	}
	Py_RETURN_NONE;
}

PyMethodDef g_methods[] = {
	{ "add_hook", reinterpret_cast<PyCFunction>(nativeAddHook),
		METH_VARARGS | METH_KEYWORDS, "Register a hook; returns its id." },
	{ "remove_hook", nativeRemoveHook, METH_VARARGS, "Remove a single hook." },
	{ "set_enabled", nativeSetEnabled, METH_VARARGS, "Enable or disable a plugin." },
	{ "is_enabled", nativeIsEnabled, METH_VARARGS, "Query a plugin state." },
	{ "stats", nativeStats, METH_NOARGS, "Return {hooks, targets}." },
	{ "log", nativeLog, METH_VARARGS, "Write a line to the host log." },
	{ "app_version", nativeAppVersion, METH_NOARGS, "Return the host app version." },
	{ "data_path", nativeDataPath, METH_VARARGS, "Return a writable directory." },
	{ "plugins_path", nativePluginsPath, METH_NOARGS, "Return the plugins directory." },
	{ "runtime_path", nativeRuntimePath, METH_VARARGS, "Return a path in the runtime dir." },
	{ "push_plugin", nativePushPlugin, METH_VARARGS, "Enter a plugin scope." },
	{ "pop_plugin", nativePopPlugin, METH_NOARGS, "Leave a plugin scope." },
	{ "plugin_id", nativePluginId, METH_NOARGS, "Return the current plugin id." },
	{ "dispatch", nativeDispatch, METH_VARARGS, "Fire hooks around a method call." },
	{ "user_name", nativeUserName, METH_VARARGS, "Name of a user; id 0 means self." },
	{ "user_field", nativeUserField, METH_VARARGS,
		"One of username/phone/premium/verified for a user id." },
	{ "is_logged_in", nativeIsLoggedIn, METH_NOARGS, "True when a session exists." },
	{ "current_user", nativeCurrentUser, METH_NOARGS,
		"Signed-in user as a dict; empty when not signed in." },
	{ "send_text", nativeSendText, METH_VARARGS, "Send plain text to a peer." },
	{ "show_dialog", nativeShowDialog, METH_VARARGS,
		"Modal dialog; returns the pressed button index or -1." },
	{ "choose", nativeChoose, METH_VARARGS,
		"Item picker; returns the chosen index or -1." },
	{ "add_menu_item", reinterpret_cast<PyCFunction>(nativeAddMenuItem),
		METH_VARARGS | METH_KEYWORDS,
		"Add a plugin menu entry; returns its handle." },
	{ "remove_menu_item", nativeRemoveMenuItem, METH_VARARGS,
		"Remove a plugin menu entry by id." },
	{ "show_menu", nativeShowMenu, METH_NOARGS, "Open the xuogram menu window." },
	{ "active_window_title", nativeActiveWindowTitle, METH_NOARGS,
		"Title of the focused window, empty when none." },
	{ "active_chat_peer_id", nativeActiveChatPeerId, METH_VARARGS,
		"Peer id of the focused chat, or the fallback." },
	{ "invoke", nativeInvoke, METH_VARARGS, "Call Owner::method on the host." },
	{ "open_settings", nativeOpenSettings, METH_VARARGS,
		"Open the plugin settings window." },
	{ "active_window", nativeActiveWindow, METH_NOARGS,
		"Active window as a dict (title, peer_id, is_primary, window_id)." },
	{ "show_bulletin", nativeShowBulletin, METH_VARARGS,
		"Show a toast. Args: text, kind ('info'/'success'/'error'), ms." },
	{ "find_class", nativeFindClass, METH_VARARGS,
		"Find an already-imported class by name, or None." },
	{ "add_listener", nativeAddListener, METH_VARARGS,
		"Subscribe a callable to a host event. Returns a handle." },
	{ "remove_listener", nativeRemoveListener, METH_VARARGS,
		"Drop a listener created by add_listener." },
	{ "dispatch_event", nativeDispatchEvent, METH_VARARGS,
		"Fire a host event at every listener. Args: event, args, kwargs." },
	{ "run_on_ui_thread", nativeRunOnUiThread, METH_VARARGS,
		"Run a callable on the Qt GUI thread. Args: callable, delay_ms." },
	{ "show_settings_page", nativeShowSettingsPage, METH_VARARGS,
		"Hand the host a settings page: id, title, parent id, rows." },
	{ nullptr, nullptr, 0, nullptr }
};

PyModuleDef g_module = {
	PyModuleDef_HEAD_INIT, "xuogram_native", "xuogram host bridge", -1, g_methods,
	nullptr, nullptr, nullptr, nullptr
};

PyObject *initNative() {
	return PyModule_Create(&g_module);
}

} // namespace

// --- реализация доступа к объектам вместо символов данных ----------------
// См. python_no_data.h. Все ссылки borrowed и живут до конца работы
// интерпретатора: синглтоны CPython не выгружаются, а типы builtins/types
// тоже постоянны.
void initPySingletons() {
	if (!g_none) {
		g_none = builtin("None");
	}
	if (!g_true) {
		g_true = builtin("True");
	}
	if (!g_false) {
		g_false = builtin("False");
	}
	if (!g_typeError) {
		g_typeError = builtin("TypeError");
	}
	if (!g_moduleType) {
		g_moduleType = builtin("ModuleType");
	}
	if (!g_functionType) {
		g_functionType = moduleAttr("types", "FunctionType");
	}
	if (!g_floatType) {
		g_floatType = builtin("float");
	}
	if (!g_boolType) {
		g_boolType = builtin("bool");
	}
}

PyObject *noneObject() noexcept {
	return slotFor(&g_none, "None", false);
}

PyObject *trueObject() noexcept {
	return slotFor(&g_true, "True", false);
}

PyObject *typeErrorObject() noexcept {
	return slotFor(&g_typeError, "TypeError", false);
}

PyObject *returnNone() noexcept {
	PyObject *value = noneObject();
	Py_XINCREF(value);
	return value;
}

PyObject *boolObject(bool value) noexcept {
	PyObject *result = slotFor(value ? &g_true : &g_false,
		value ? "True" : "False",
		false);
	Py_XINCREF(result);
	return result;
}

bool pyBoolCheck(PyObject *object) noexcept {
	PyObject *type = slotFor(&g_boolType, "bool", false);
	return type && Py_IS_TYPE(object, reinterpret_cast<PyTypeObject *>(type));
}

bool pyFloatCheck(PyObject *object) noexcept {
	PyObject *type = slotFor(&g_floatType, "float", false);
	return type && Py_IS_TYPE(object, reinterpret_cast<PyTypeObject *>(type));
}

bool pyModuleCheck(PyObject *object) noexcept {
	PyObject *type = slotFor(&g_moduleType, "ModuleType", false);
	return type && Py_IS_TYPE(object, reinterpret_cast<PyTypeObject *>(type));
}

bool pyIsFunction(PyObject *object) noexcept {
	PyObject *type = slotFor(&g_functionType, "FunctionType", true);
	return type && Py_IS_TYPE(object, reinterpret_cast<PyTypeObject *>(type));
}

void setHostCallbacks(HostCallbacks callbacks) noexcept {
	g_host = std::move(callbacks);
}

void setRuntimePath(const QString &path) noexcept {
	g_runtimePath = path;
}

QString runtimePath() noexcept {
	return g_runtimePath;
}

void setPluginsPath(const QString &path) noexcept {
	g_pluginsPath = path;
}

QString lastError() noexcept {
	return takeError();
}

bool initialize(const QString &pythonHome) {
	if (g_ready) {
		return true;
	}
	g_pythonHome = pythonHome;
	g_error.clear();

	// Модуль объявляется ДО инициализации интерпретатора: иначе он не
	// появится в sys.modules и import его не найдёт.
	if (PyImport_AppendInittab("xuogram_native", initNative) == -1) {
		g_error = "PyImport_AppendInittab failed";
		return false;
	}

	const std::wstring home = g_pythonHome.toStdWString();
	const std::wstring libPath = home + L"/Lib";
	const std::wstring dllPath = home + L"/DLLs";
	const std::wstring runtime = g_runtimePath.toStdWString();
	const std::wstring plugins = g_pluginsPath.toStdWString();
	// ВАЖНО, найдено экспериментом: PyConfig_Clear() освобождает config.home
	// и config.program_name САМ. Если подставить c_str() из std::wstring,
	// CPython освободит чужой блок менеджером pymalloc, и процесс упадёт с
	// STATUS_HEAP_CORRUPTION (0xC0000374) уже на выходе — без всяких
	// сообщений. Оба поля обязаны быть выделены через PyMem_RawMalloc.
	// То же касается config.executable.
	const std::wstring executable = home + L"/python.exe";
	wchar_t *homeBuffer = static_cast<wchar_t *>(
		PyMem_RawMalloc((home.size() + 1) * sizeof(wchar_t)));
	wchar_t *programBuffer = static_cast<wchar_t *>(
		PyMem_RawMalloc((11) * sizeof(wchar_t)));
	wchar_t *executableBuffer = static_cast<wchar_t *>(
		PyMem_RawMalloc((executable.size() + 1) * sizeof(wchar_t)));
	if (!homeBuffer || !programBuffer || !executableBuffer) {
		PyMem_RawFree(homeBuffer);
		PyMem_RawFree(programBuffer);
		PyMem_RawFree(executableBuffer);
		g_error = "out of memory while building PyConfig";
		return false;
	}
	std::memcpy(homeBuffer, home.c_str(), (home.size() + 1) * sizeof(wchar_t));
	std::memcpy(programBuffer, L"python.exe", 11 * sizeof(wchar_t));
	std::memcpy(executableBuffer, executable.c_str(),
				(executable.size() + 1) * sizeof(wchar_t));

	PyConfig config;
	PyConfig_InitIsolatedConfig(&config);
	config.site_import = 0;
	config.user_site_directory = 0;
	config.install_signal_handlers = 0;
	config.write_bytecode = 0;
	config.buffered_stdio = 0;
	config.use_environment = 0;
	config.program_name = programBuffer;
	config.home = homeBuffer;
	// sys.executable обязан указывать на python.exe рядом с интерпретатором,
	// а не на образ нашего процесса. Иначе sys.executable == Telegram.exe,
	// и любой subprocess из плагина (pip install, python -m ...) запускает
	// клиент заново как интерпретатор — так kangel_plugins_manager ставил
	// себя командой `Telegram.exe -m pip install ...`.
	config.executable = executableBuffer;
	config.module_search_paths_set = 1;
	PyWideStringList_Append(&config.module_search_paths, home.c_str());
	PyWideStringList_Append(&config.module_search_paths, libPath.c_str());
	PyWideStringList_Append(&config.module_search_paths, dllPath.c_str());
	PyWideStringList_Append(&config.module_search_paths, runtime.c_str());
	PyWideStringList_Append(&config.module_search_paths, plugins.c_str());

	PyStatus status = Py_InitializeFromConfig(&config);
	PyConfig_Clear(&config);
	if (PyStatus_Exception(status)) {
		g_error = "Py_InitializeFromConfig failed";
		return false;
	}

	// До PyEval_SaveThread: объекты builtins/types нужны при первом же
	// обращении из плагинов, а ленивое добрать их потом нельзя — GIL
	// отпускается, и каждый вызов всё равно будет заворачиваться в
	// PyGILState_Ensure.
	initPySingletons();

	// Отпускаем GIL главного потока — иначе PyGILState_Ensure() из
	// GUI-потока Qt зависнет навсегда.
	PyEval_SaveThread();

	g_ready = true;
	return true;
}

bool ensureManager(QString *error) {
	if (!g_ready) {
		if (error) {
			*error = QStringLiteral("interpreter is not running");
		}
		return false;
	}
	g_error.clear();

	// Маркеры записи в лог: без них зависание неотличимо от «просто ещё грузит».
	if (const auto host = hostLog(); host) {
		host(QStringLiteral("[xuogram/py] ensureManager: беру GIL"));
	}
	PyGILState_STATE gil = PyGILState_Ensure();
	if (const auto host = hostLog(); host) {
		host(QStringLiteral("[xuogram/py] GIL взят"));
	}
	bool ok = false;
	if (!g_manager) {
		// runtime/ лежит в module_search_paths (его туда кладёт initialize),
		// поэтому import plugin_manager работает без sys.path manipulation.
		PyObject *module = PyImport_ImportModule("plugin_manager");
		if (!module) {
			g_error = "cannot import plugin_manager: " + describePythonError();
		} else {
			// Модуль держит единственный экземпляр `manager`; он же читает
			// папку плагинов через file_utils -> xuogram_native.plugins_path.
			g_manager = PyObject_GetAttrString(module, "manager");
			Py_DECREF(module);
			if (!g_manager) {
				g_error = "plugin_manager has no 'manager' object";
			} else {
				ok = true;
			}
		}
	} else {
		ok = true;
	}
	PyGILState_Release(gil);

	if (const auto host = hostLog(); host) {
		host(QStringLiteral("[xuogram/py] ensureManager: отпустил GIL, ok=%1")
				.arg(ok ? 1 : 0));
	}
	if (error) {
		*error = takeError();
	}
	return ok;
}

quint64 postedNotificationCount() noexcept {
	return g_postedNotifications;
}

void postNotification(const QString &event, qint64 dialogId,
					  const QVariantMap &payload) {
	if (!g_ready) {
		return;
	}
	PyGILState_STATE gil = PyGILState_Ensure();
	// Импорт кэшируем: postNotification зовут на каждое новое сообщение, а
	// PyImport_ImportModule каждый раз искал бы модуль по sys.path.
	PyObject *center = nullptr;
	if (g_postCallable) {
		center = PyObject_CallFunction(g_postCallable, nullptr);
	} else {
		PyObject *module = PyImport_ImportModule("org.telegram.messenger");
		if (module) {
			PyObject *class_ = PyObject_GetAttrString(module, "NotificationCenter");
			Py_DECREF(module);
			if (class_) {
				center = PyObject_CallMethod(class_, "post", nullptr);
				if (center) {
					g_postCallable = class_;  // класс, а не bound-метод
				}
				Py_DECREF(class_);
			}
		}
	}
	if (!center) {
		if (PyErr_Occurred()) {
			PyErr_Clear();
		}
		PyGILState_Release(gil);
		return;
	}
	// Имена значений в QVariantMap идут в kwargs, порядок словаря сохраняется,
	// а NotificationCenter склеивает его в позиционный Object[] — так
	// AutoOtVet.plugin:569-605 получает args[0]=dialog id, args[1]=сообщения.
	PyObject *keywords = PyDict_New();
	if (!keywords) {
		Py_DECREF(center);
		PyGILState_Release(gil);
		return;
	}
	for (auto it = payload.constBegin(); it != payload.constEnd(); ++it) {
		PyObject *value = pyToPyObject(it.value());
		if (!value) {
			PyErr_Clear();
			continue;
		}
		PyDict_SetItemString(keywords, it.key().toUtf8().constData(), value);
		Py_DECREF(value);
	}
	// post(name_or_event, event=0, account=0, **kwargs): event — dialog id,
	// account всегда 0, потому что на десктопе аккаунт ровно один.
	const QByteArray name = event.toUtf8();
	PyObject *result = PyObject_CallFunction(center, "sLLlO", name.constData(),
											 static_cast<long long>(dialogId),
											 0LL, keywords);
	Py_DECREF(keywords);
	Py_DECREF(center);
	if (!result) {
		// Плагин бросил исключение — публикация не должна ронять клиент.
		PyErr_Print();
	} else {
		Py_DECREF(result);
	}
	++g_postedNotifications;
	PyGILState_Release(gil);
}

QString summary() {
	QString result;
	if (!ensureManager()) {
		return result;
	}
	PyGILState_STATE gil = PyGILState_Ensure();
	if (PyObject *text = PyObject_CallMethod(g_manager, "summary", nullptr)) {
		if (const char *utf8Text = PyUnicode_AsUTF8(text)) {
			result = QString::fromUtf8(utf8Text);
		}
		Py_DECREF(text);
	} else {
		PyErr_Clear();
	}
	PyGILState_Release(gil);
	return result;
}

PluginCounts pluginCounts() {
	PluginCounts counts;
	const auto text = summary();
	if (text.isEmpty()) {
		return counts;
	}
	QJsonParseError error;
	const auto document = QJsonDocument::fromJson(
		text.toUtf8(), &error);
	if (error.error != QJsonParseError::NoError || !document.isObject()) {
		return counts;
	}
	const auto root = document.object();
	counts.total = root.value("available").toArray().size();
	counts.enabled = root.value("loaded").toArray().size();
	return counts;
}

bool loadAll(QString *report) {
	QString error;
	if (!ensureManager(&error)) {
		g_error = error.toStdString();
		if (report) {
			*report = error;
		}
		return false;
	}

	PyGILState_STATE gil = PyGILState_Ensure();
	// load_all возвращает список; исключения поднимаются только если сломан
	// сам менеджер — individual failures он переваривает сам и печатает.
	PyObject *loaded = PyObject_CallMethod(g_manager, "load_all", nullptr);
	if (!loaded) {
		g_error = "load_all failed: " + describePythonError();
		PyGILState_Release(gil);
		if (report) {
			*report = takeError();
		}
		return false;
	}
	const auto count = PyList_Size(loaded);
	Py_DECREF(loaded);
	PyGILState_Release(gil);

	if (report) {
		*report = summary();
	}
	return count >= 0;
}

void unloadAll() noexcept {
	if (!g_ready || !g_manager) {
		return;
	}
	// Порядок важен: сначала снимаем хуки, потом освобождаем Python-объекты,
	// на которые они ссылались. Иначе обход на другом потоке может
	// встретить уже освобождённый callable.
	const auto pluginIds = hk::Registry::instance().pluginIds();
	for (const auto pluginId : pluginIds) {
		const auto handles = hk::Registry::instance().handlesOf(pluginId);
		hk::Registry::instance().setEnabled(pluginId, false);
		hk::Registry::instance().removeAll(pluginId);
		for (const auto handle : handles) {
			dropBinding(handle);
		}
	}

	PyGILState_STATE gil = PyGILState_Ensure();
	PyObject *result = PyObject_CallMethod(g_manager, "unload_all", nullptr);
	Py_XDECREF(result);
	if (!result) {
		PyErr_Print();          // в stderr, Qt-лог уже недоступен отсюда
		PyErr_Clear();
	}
	PyGC_Collect();
	PyGILState_Release(gil);
}

bool reloadPlugin(const QString &pluginId, QString *report) {
	QString error;
	if (!ensureManager(&error)) {
		if (report) {
			*report = error;
		}
		return false;
	}
	const QByteArray utf8 = pluginId.toUtf8();

	PyGILState_STATE gil = PyGILState_Ensure();
	PyObject *result = PyObject_CallMethod(
		g_manager, "reload", "s", utf8.constData());
	PyGILState_Release(gil);

	bool ok = false;
	if (result) {
		ok = (PyObject_IsTrue(result) == 1);
		Py_DECREF(result);
	} else {
		g_error = "reload failed: " + describePythonError();
		PyErr_Clear();
	}
	if (report) {
		*report = ok ? QString() : takeError();
	}
	return ok;
}

// Вызывает Python-обработчик пункта меню. base_plugin держит реестр
// handle -> MenuItemData, потому что сам callable через C-границу не
// маршалится.
bool fireMenuItem(quint32 handle) noexcept {
	if (!g_ready) {
		return false;
	}
	PyGILState_STATE gil = PyGILState_Ensure();
	PyObject *module = PyImport_ImportModule("base_plugin");
	PyObject *result = nullptr;
	if (module) {
		result = PyObject_CallMethod(
			module, "fire_menu_item", "K", static_cast<unsigned long long>(handle));
		Py_DECREF(module);
	}
	bool ok = false;
	if (result) {
		ok = (PyObject_IsTrue(result) == 1);
		Py_DECREF(result);
	} else {
		setError(QStringLiteral("fire_menu_item failed: %1")
					 .arg(QString::fromStdString(describePythonError())));
		PyErr_Clear();
	}
	PyGILState_Release(gil);
	return ok;
}

void openPluginSettings(quint32 pluginId) noexcept {
	if (!g_ready) {
		return;
	}
	PyGILState_STATE gil = PyGILState_Ensure();
	PyObject *result = nullptr;
	if (g_manager) {
		result = PyObject_CallMethod(
			g_manager, "open_settings", "K",
			static_cast<unsigned long long>(pluginId));
	}
	if (!result) {
		setError(QStringLiteral("open_settings failed: %1")
					 .arg(QString::fromStdString(describePythonError())));
		PyErr_Clear();
	} else {
		Py_DECREF(result);
	}
	PyGILState_Release(gil);
}

// Зовёт settings_model напрямую, а не через PluginManager: реестр страниц
// живёт в settings_model, и двойной indirection здесь только путает.
static bool callSettingsModel(const char *method,
							  const std::function<PyObject *(PyObject *)> &call) {
	if (!g_ready) {
		return false;
	}
	PyGILState_STATE gil = PyGILState_Ensure();
	PyObject *module = PyImport_ImportModule("settings_model");
	PyObject *result = nullptr;
	if (module) {
		result = call(module);
		Py_DECREF(module);
	}
	bool ok = false;
	if (result) {
		ok = (PyObject_IsTrue(result) == 1);
		Py_DECREF(result);
	} else {
		setError(QStringLiteral("%1 failed: %2")
					 .arg(QLatin1StringView(method),
						  QString::fromStdString(describePythonError())));
		PyErr_Clear();
	}
	PyGILState_Release(gil);
	return ok;
}

bool applySetting(quint32 pageId, int index, const QVariant &value,
				  bool *rebuild) noexcept {
	PyObject *boxed = pyToPyObject(value);
	if (!boxed) {
		return false;
	}
	const bool result = callSettingsModel(
		"apply_change", [=](PyObject *module) {
			return PyObject_CallMethod(module, "apply_change", "KiO",
				static_cast<unsigned long long>(pageId), index, boxed);
		});
	Py_XDECREF(boxed);
	if (rebuild) {
		*rebuild = result;
	}
	return result;
}

bool activateSetting(quint32 pageId, int index) noexcept {
	return callSettingsModel("activate_row", [=](PyObject *module) {
		// Возвращается словарь страницы, а не bool, поэтому результат
		// трактуется как «был ли экран»: под-страница приходит отдельным
		// вызовом show_settings_page из settings_model.publish().
		PyObject *result = PyObject_CallMethod(
			module, "activate_row", "Ki",
			static_cast<unsigned long long>(pageId), index);
		return result;
	});
}

bool buildSettingsPage(quint32 pageId) noexcept {
	return callSettingsModel("refresh", [=](PyObject *module) {
		// refresh(page_id) перечитывает страницу и сам зовёт publish(),
		// который и приходит в g_host.showSettingsPage.
		return PyObject_CallMethod(module, "refresh", "K",
			static_cast<unsigned long long>(pageId));
	});
}

void releaseSettingsPage(quint32 pageId) noexcept {
	callSettingsModel("release_page", [=](PyObject *module) {
		return PyObject_CallMethod(module, "release_page", "K",
			static_cast<unsigned long long>(pageId));
	});
}

void shutdown() noexcept {
	// Порядок: сначала все хуки, потом объекты Python, потом GIL, потом finalize.
	// GIL нельзя отпускать ПОСЛЕ Py_FinalizeEx: PyGILState_Release трогает уже
	// освобождённое состояние и даёт STATUS_HEAP_CORRUPTION.
	hk::Registry::instance().removeAll(hk::kHostPlugin);
	for (const auto plugin : hk::Registry::instance().pluginIds()) {
		hk::Registry::instance().removeAll(plugin);
	}

	PyGILState_STATE gil = PyGILState_Ensure();
	{
		const std::lock_guard lock(g_mutex);
		for (auto &[id, binding] : g_bindings) {
			(void)id;
			Py_XDECREF(binding->callable);
			Py_XDECREF(binding->bound);
		}
		g_bindings.clear();
	}
	Py_XDECREF(g_manager);
	g_manager = nullptr;
	Py_XDECREF(g_postCallable);
	g_postCallable = nullptr;
	PyGC_Collect();
	PyGILState_Release(gil);

	// В Qt-приложении при обычном выходе интерпретатор НЕ финализируется:
	// завершение процесса освобождает всё, а Py_FinalizeEx() приносит грабли
	// (в 3.14 после начала финализации любой поток, цепляющий thread state,
	// зависает навсегда). Финализация нужна только для горячего перезапуска
	// рантайма, и тогда её зовёт отдельный сценарий, а не выход из приложения.
	g_ready = false;
}

} // namespace Python
} // namespace Xuogram

#endif // XUOGRAM_HAVE_CPYTHON
