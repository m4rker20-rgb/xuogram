#pragma once

// xuogram — реестр хуков.
//
// Заголовок намеренно самодостаточен: только стандартная библиотека C++.
// Он подключается из кода, который не имеет доступа к Qt и base/, поэтому
// никаких Qt-типов здесь быть не должно.
//
// Модель соответствует API плагинов AyuGram/exteraGram:
//   * на одну цель (класс.метод) вешается НЕСКОЛЬКО обработчиков;
//   * различаются wildcard-подписка и подписка на точную арность;
//   * фазы Before / After / Replace, приоритет (порядок) и защита от рекурсии.

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <memory>
#include <string>

namespace Xuogram {
namespace hooks {

// Идентификатор установленного плагина (или системного владельца).
using PluginId = std::uint32_t;
using CallbackId = std::uint32_t;

inline constexpr PluginId kHostPlugin = 0;

enum class Phase : std::uint8_t {
	Before,
	After,
	Replace,
};

// Что должен сделать диспетчер после вызова обработчика.
enum class Outcome : std::uint8_t {
	Continue, // обычное продолжение цепочки
	Skip,     // тело метода не выполняется (только для Before)
	Replace,  // заменяем результат, остальные Before не вызываются
};

// Описание перехватываемой цели.
//   owner  — имя класса в нотации Android,
//            напр. "org.telegram.messenger.MessagesController"
//   method — имя метода
//   arity  — точное число аргументов; kAnyArity = подписка на все перегрузки
inline constexpr std::uint32_t kAnyArity = 0xFFFFFFFFu;

struct Target {
	std::string owner;
	std::string method;
	std::uint32_t arity = kAnyArity;

	Target() = default;
	Target(const char *owner_, const char *method_, std::uint32_t arity_) noexcept
	: owner(owner_)
	, method(method_)
	, arity(arity_) {}

	[[nodiscard]] std::uint64_t key() const noexcept;

	friend bool operator==(const Target &a, const Target &b) noexcept {
		return a.arity == b.arity && a.method == b.method && a.owner == b.owner;
	}
	friend bool operator!=(const Target &a, const Target &b) noexcept {
		return !(a == b);
	}
	friend bool operator<(const Target &a, const Target &b) noexcept {
		if (a.owner != b.owner) {
			return a.owner < b.owner;
		}
		if (a.method != b.method) {
			return a.method < b.method;
		}
		return a.arity < b.arity;
	}
};

// Типобезопасский доступ к аргументам вызова.
class Args {
public:
	Args() noexcept = default;
	Args(const void *const *values, std::size_t count) noexcept
	: _values(values), _count(count) {}

	[[nodiscard]] std::size_t size() const noexcept { return _count; }
	const void *operator[](std::size_t index) const noexcept {
		return (index < _count) ? _values[index] : nullptr;
	}

	template <typename T>
	const T *get(std::size_t index) const noexcept {
		return static_cast<const T *>(operator[](index));
	}

private:
	const void *const *_values = nullptr;
	std::size_t _count = 0;
};

// Контекст одного вызова, передаваемый обработчикам.
class CallContext {
public:
	CallContext(void *self,
		const void *const *args,
		std::size_t argCount,
		PluginId owner,
		std::uint32_t depth,
		void *userData = nullptr) noexcept
	// Порядок инициализаторов ОБЯЗАН совпадать с порядком объявления полей
	// ниже: при расхождении MSVC (C5038) считает часть полей «оставленными
	// неинициализированными» и ругается на каждой компиляции.
	: _owner(owner)
	, _self(self)
	, _userData(userData)
	, _args(args)
	, _argCount(argCount)
	, _depth(depth) {
	}

	[[nodiscard]] void *self() const noexcept { return _self; }
	[[nodiscard]] Args args() const noexcept { return Args(_args, _argCount); }
	[[nodiscard]] std::uint32_t depth() const noexcept { return _depth; }
	[[nodiscard]] PluginId owner() const noexcept { return _owner; }
	// Произвольные данные подписки. Мост к Python кладёт сюда указатель на
	// своё состояние, поэтому обработчику не нужен обратный поиск по id.
	[[nodiscard]] void *userData() const noexcept { return _userData; }

	[[nodiscard]] Outcome outcome() const noexcept { return _outcome; }
	[[nodiscard]] bool skipped() const noexcept { return _outcome == Outcome::Skip; }

	void continueCall() noexcept { _outcome = Outcome::Continue; }
	void skip() noexcept { _outcome = Outcome::Skip; }
	void cancel() noexcept { _outcome = Outcome::Replace; }

private:
	PluginId _owner = kHostPlugin;
	void *_self = nullptr;
	void *_userData = nullptr;
	const void *const *_args = nullptr;
	std::size_t _argCount = 0;
	std::uint32_t _depth = 0;
	Outcome _outcome = Outcome::Continue;
};

struct Options {
	// Меньше — раньше для Before; для After порядок обратный (как RAII-гаиты).
	int order = 0;
	// Обработчик выполняется вне потока tdesktop.
	bool async = false;
	// Разрешить повторный вход того же хука (по умолчанию защита от рекурсии).
	bool allowReentry = false;
	// Произвольные данные подписки, доступные как CallContext::userData().
	void *userData = nullptr;
};

using Callback = std::function<void(CallContext &)>;

// RAII-обёртка: подписка снимается при разрушении, поэтому исключение
// внутри плагина не приводит к висячим обработчикам.
class Subscription {
public:
	Subscription() noexcept = default;
	Subscription(Subscription &&other) noexcept;
	Subscription &operator=(Subscription &&other) noexcept;
	~Subscription() { cancel(); }

	Subscription(const Subscription &) = delete;
	Subscription &operator=(const Subscription &) = delete;

	void cancel() noexcept;
	[[nodiscard]] bool valid() const noexcept { return _id != 0; }
	[[nodiscard]] CallbackId id() const noexcept { return _id; }

private:
	friend class Registry;
	explicit Subscription(CallbackId id) noexcept : _id(id) {}

	CallbackId _id = 0;
};

class Registry {
public:
	static Registry &instance() noexcept;

	Registry(const Registry &) = delete;
	Registry &operator=(const Registry &) = delete;

	// Регистрация обработчика. Потокобезопасно, из любого потока.
	Subscription add(PluginId plugin,
		Target target,
		Phase phase,
		Callback callback,
		Options options = {});

	// Снять одну подписку. Идемпотентно, из любого потока.
	bool remove(CallbackId id) noexcept;
	std::size_t removeAll(PluginId plugin) noexcept;

	// Дескрипторы всех подписок плагина. Нужны мостам при выгрузке: сначала
	// снимаем хуки, затем освобождаем ресурсы, на которые они ссылались.
	std::vector<CallbackId> handlesOf(PluginId plugin) const;

	// Все PluginId, у которых есть хотя бы одна подписка. Мост зовёт это
	// перед unloadAll(), чтобы снять хуки именно живых плагинов.
	std::vector<PluginId> pluginIds() const;

	// Горячее отключение без выгрузки модуля.
	void setEnabled(PluginId plugin, bool enabled) noexcept;
	[[nodiscard]] bool isEnabled(PluginId plugin) const noexcept;

	[[nodiscard]] std::size_t size() const noexcept;
	[[nodiscard]] std::size_t targetCount() const noexcept;

	// ---- горячий путь -----------------------------------------------------
	// Одна расслабленная загрузка; при отсутствии хуков шим компилируется
	// в «test + идеально предсказанный переход».
	static bool fastPath() noexcept;

	// Возвращает true, если обработчик запросил Skip.
	static bool dispatchBefore(const Target &target,
		void *self,
		const void *const *args,
		std::size_t argCount) noexcept;

	// Результат Replace: замыкание, которое записывает значение в примитив.
	static bool dispatchReplace(const Target &target,
		void *self,
		const void *const *args,
		std::size_t argCount,
		const std::function<void(CallContext &)> &writer) noexcept;

	// Цепочка After выполняется обратным порядком — как размотка RAII-гаитов.
	static void dispatchAfter(const Target &target,
		void *self,
		const void *const *args,
		std::size_t argCount) noexcept;

	[[nodiscard]] static std::uint32_t currentDepth() noexcept;
	[[nodiscard]] static std::uint32_t maxDepth() noexcept;

private:
	Registry() noexcept;
	~Registry();

	struct Impl;
	std::unique_ptr<Impl> _impl;
};

} // namespace hooks
} // namespace Xuogram
