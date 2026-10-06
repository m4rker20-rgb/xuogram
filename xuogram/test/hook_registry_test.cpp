// Автономная проверка реестра хуков. Не зависит от Qt и от tdesktop:
// собирается обычным cl.exe и проверяет требования, выявленные при разборе
// 16 .plugin файлов (N обработчиков на метод, wildcard против точной арности,
// приоритеты, защита от рекурсии, горячее отключение).

#include "hooks/hook_registry.h"

#include <atomic>
#include <cstdio>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>
#include <vector>

using namespace Xuogram::hooks;

namespace {

int g_failed = 0;
int g_passed = 0;

void check(bool condition, const char *what) {
	if (condition) {
		++g_passed;
	} else {
		++g_failed;
		std::printf("  FAIL: %s\n", what);
	}
}

void section(const char *name) { std::printf("[%s]\n", name); }

// Subscription снимает хук в деструкторе, поэтому тест обязан удерживать
// подписку живой до конца проверки. Это и есть проверка семантики RAII.
std::vector<Subscription> g_kept;

void keep(Subscription subscription) {
	g_kept.push_back(std::move(subscription));
}

void reset() {
	g_kept.clear();
	Registry::instance().removeAll(0);
}

void testEmpty() {
	section("empty");
	reset();
	check(!Registry::fastPath(), "fastPath false without hooks");
	check(Registry::instance().size() == 0, "size == 0");
	check(!Registry::dispatchBefore(
		Target("org.telegram.messenger.MessagesController", "sendMessage", 1),
		nullptr, nullptr, 0), "dispatch on empty registry");
}

// Требование N1 из анализа .plugin: на один метод вешается несколько
// обработчиков (MessagesController.saveUserFull - два хука и т.п.).
void testMultipleHandlers() {
	section("multiple handlers + order");
	Registry &registry = Registry::instance();
	reset();

	std::vector<int> order;
	keep(registry.add(1, Target("C", "m", 1), Phase::Before,
		[&](CallContext &) { order.push_back(30); }, Options{ 30 }));
	keep(registry.add(2, Target("C", "m", 1), Phase::Before,
		[&](CallContext &) { order.push_back(10); }, Options{ 10 }));
	keep(registry.add(3, Target("C", "m", 1), Phase::Before,
		[&](CallContext &) { order.push_back(20); }, Options{ 20 }));

	Registry::dispatchBefore(Target("C", "m", 1), nullptr, nullptr, 0);
	check(order.size() == 3, "все три обработчика вызваны");
	check(order.size() == 3 && order[0] == 10 && order[1] == 20 && order[2] == 30,
		"порядок по возрастанию order");
	check(registry.size() == 3, "size == 3");
}

// Требование N2: hook_all_methods берёт все перегрузки, а фильтр по
// getParameterTypes().length - только конкретную арность.
void testWildcardVersusArity() {
	section("wildcard vs exact arity");
	Registry &registry = Registry::instance();
	reset();

	int anyArity = 0;
	int oneArity = 0;
	int otherArity = 0;
	keep(registry.add(1, Target("A", "setTitle", kAnyArity), Phase::Before,
		[&](CallContext &) { ++anyArity; }));
	keep(registry.add(2, Target("A", "setTitle", 1), Phase::Before,
		[&](CallContext &) { ++oneArity; }));
	keep(registry.add(3, Target("A", "setTitle", 3), Phase::Before,
		[&](CallContext &) { ++otherArity; }));

	Registry::dispatchBefore(Target("A", "setTitle", 1), nullptr, nullptr, 0);
	check(anyArity == 1 && oneArity == 1 && otherArity == 0,
		"wildcard + точная арность 1, арность 3 не тронута");

	Registry::dispatchBefore(Target("A", "setTitle", 3), nullptr, nullptr, 0);
	check(otherArity == 1 && oneArity == 1, "wildcard + точная арность 3");

	Registry::dispatchBefore(Target("A", "setTitle", 2), nullptr, nullptr, 0);
	check(anyArity == 3 && oneArity == 1 && otherArity == 1,
		"для незнакомой арности сработал только wildcard");
	reset();
}

void testSkipAndCancel() {
	section("skip / cancel");
	Registry &registry = Registry::instance();
	reset();

	int second = 0;
	keep(registry.add(1, Target("S", "m", 0), Phase::Before,
		[&](CallContext &c) { c.skip(); }));
	keep(registry.add(2, Target("S", "m", 0), Phase::Before,
		[&](CallContext &) { ++second; }));
	const auto skipped = Registry::dispatchBefore(
		Target("S", "m", 0), nullptr, nullptr, 0);
	check(skipped, "skip возвращает true");
	check(second == 0, "после Skip цепочка не продолжается");
	reset();

	int third = 0;
	keep(registry.add(3, Target("C2", "m", 0), Phase::Before,
		[&](CallContext &c) { c.cancel(); }));
	keep(registry.add(4, Target("C2", "m", 0), Phase::Before,
		[&](CallContext &) { ++third; }));
	Registry::dispatchBefore(Target("C2", "m", 0), nullptr, nullptr, 0);
	check(third == 0, "cancel останавливает цепочку");
	reset();
}

void testAfterReverseOrder() {
	section("after reverse order");
	Registry &registry = Registry::instance();
	reset();

	std::vector<int> order;
	keep(registry.add(1, Target("F", "m", 0), Phase::After,
		[&](CallContext &) { order.push_back(10); }, Options{ 10 }));
	keep(registry.add(2, Target("F", "m", 0), Phase::After,
		[&](CallContext &) { order.push_back(20); }, Options{ 20 }));
	Registry::dispatchAfter(Target("F", "m", 0), nullptr, nullptr, 0);
	check(order.size() == 2 && order[0] == 20 && order[1] == 10,
		"After выполняется в обратном порядке");
	reset();
}

void testReplace() {
	section("replace");
	Registry &registry = Registry::instance();
	reset();

	int value = 1;
	keep(registry.add(1, Target("R", "get", 0), Phase::Replace,
		[&](CallContext &c) { c.cancel(); }));
	const auto replaced = Registry::dispatchReplace(
		Target("R", "get", 0), nullptr, nullptr, 0,
		[&](CallContext &) { value = 42; });
	check(replaced, "replace сработал");
	check(value == 42, "значение заменено");
	reset();
	value = 1;
	Registry::dispatchReplace(Target("R", "get", 0), nullptr, nullptr, 0,
		[&](CallContext &) { value = 42; });
	check(value == 1, "после снятия хука writer больше не вызывается");
}

void testRecursion() {
	section("recursion guard");
	Registry &registry = Registry::instance();
	reset();

	int calls = 0;
	keep(registry.add(7, Target("R2", "m", 0), Phase::Before, [&](CallContext &) {
		++calls;
		Registry::dispatchBefore(Target("R2", "m", 0), nullptr, nullptr, 0);
	}));
	Registry::dispatchBefore(Target("R2", "m", 0), nullptr, nullptr, 0);
	check(calls == 1, "повторный вход того же хука отсечён");
	reset();

	calls = 0;
	keep(registry.add(7, Target("R2", "m", 0), Phase::Before, [&](CallContext &) {
		++calls;
		Registry::dispatchBefore(Target("R2", "m", 0), nullptr, nullptr, 0);
	}, Options{ 0, false, true }));
	Registry::dispatchBefore(Target("R2", "m", 0), nullptr, nullptr, 0);
	check(calls == static_cast<int>(Registry::maxDepth()),
		"с allowReentry рекурсия упирается в kMaxDepth");
	reset();
}

void testEnableDisable() {
	section("enable / disable");
	Registry &registry = Registry::instance();
	reset();

	int calls = 0;
	keep(registry.add(9, Target("E", "m", 0), Phase::Before,
		[&](CallContext &) { ++calls; }));
	Registry::dispatchBefore(Target("E", "m", 0), nullptr, nullptr, 0);
	check(calls == 1, "до отключения хук работает");

	registry.setEnabled(9, false);
	Registry::dispatchBefore(Target("E", "m", 0), nullptr, nullptr, 0);
	check(calls == 1, "после setEnabled(false) хук молчит, модуль не выгружен");
	check(registry.size() == 1, "подписка сохранена, отключена только логика");

	registry.setEnabled(9, true);
	Registry::dispatchBefore(Target("E", "m", 0), nullptr, nullptr, 0);
	check(calls == 2, "повторное включение возвращает работоспособность");
	reset();
}

void testRaii() {
	section("RAII subscription");
	Registry &registry = Registry::instance();
	reset();
	{
		auto sub = registry.add(11, Target("D", "m", 0), Phase::Before,
			[](CallContext &) {});
		check(sub.valid(), "подписка валидна");
		check(registry.size() == 1, "одна подписка");
	}
	check(registry.size() == 0, "деструктор снял подписку");
	check(!Registry::fastPath(), "fastPath снова false");
}

void testRemoveOne() {
	section("remove(id)");
	Registry &registry = Registry::instance();
	reset();

	int a = 0;
	int b = 0;
	auto first = registry.add(1, Target("X", "m", 0), Phase::Before,
		[&](CallContext &) { ++a; });
	keep(registry.add(2, Target("X", "m", 0), Phase::Before,
		[&](CallContext &) { ++b; }));

	check(registry.remove(first.id()), "remove вернул true");
	check(!registry.remove(first.id()), "повторный remove идемпотентен");
	Registry::dispatchBefore(Target("X", "m", 0), nullptr, nullptr, 0);
	check(a == 0 && b == 1, "снят только первый обработчик");
	check(registry.size() == 1, "осталась одна подписка");
	reset();
}

void testArgsAndContext() {
	section("args / context");
	Registry &registry = Registry::instance();
	reset();

	PluginId owner = 0;
	int argSum = 0;
	size_t argCount = 0;
	size_t depth = 0;
	int self = 0;
	keep(registry.add(13, Target("G", "m", 2), Phase::Before, [&](CallContext &c) {
		owner = c.owner();
		argCount = c.args().size();
		const auto *first = c.args().get<int>(0);
		const auto *second = c.args().get<int>(1);
		if (first && second) {
			argSum = *first + *second;
		}
		depth = c.depth();
		self = *(static_cast<int *>(c.self()));
	}));

	int object = 7;
	const int a = 3;
	const int b = 4;
	const void *args[2] = { &a, &b };
	Registry::dispatchBefore(Target("G", "m", 2), &object, args, 2);
	check(owner == 13, "context.owner == plugin id");
	check(argCount == 2, "args.size() == 2");
	check(argSum == 7, "аргументы прочитаны типобезопасно");
	check(self == 7, "self передан");
	check(depth == 1, "depth == 1 на верхнем уровне");
	reset();
}

void testExceptionIsolation() {
	section("exception isolation");
	Registry &registry = Registry::instance();
	reset();

	int reached = 0;
	keep(registry.add(1, Target("H", "m", 0), Phase::Before, [](CallContext &) {
		throw std::runtime_error("plugin blew up");
	}));
	keep(registry.add(2, Target("H", "m", 0), Phase::Before,
		[&](CallContext &) { ++reached; }));

	Registry::dispatchBefore(Target("H", "m", 0), nullptr, nullptr, 0);
	check(reached == 1, "исключение плагина не выходит наружу, цепочка жива");
	reset();
}

void testConcurrency() {
	section("concurrency");
	Registry &registry = Registry::instance();
	reset();

	std::atomic<int> hits{ 0 };
	auto subscriber = registry.add(1, Target("P", "m", 0), Phase::Before,
		[&](CallContext &) { hits.fetch_add(1, std::memory_order_relaxed); });

	std::vector<std::thread> readers;
	for (int i = 0; i < 4; ++i) {
		readers.emplace_back([&] {
			for (int n = 0; n < 2000; ++n) {
				Registry::dispatchBefore(
					Target("P", "m", 0), nullptr, nullptr, 0);
			}
		});
	}
	// Параллельно снимаем и возвращаем подписки - самый опасный сценарий:
	// снапшот обязан удерживать замыкания живыми до конца обхода.
	std::thread mutator([&] {
		for (int n = 0; n < 200; ++n) {
			keep(registry.add(2, Target("P", "m", 0), Phase::Before,
				[&](CallContext &) { hits.fetch_add(1, std::memory_order_relaxed); }));
			registry.removeAll(2);
			keep(registry.add(3, Target("P", "m", 0), Phase::Before,
				[&](CallContext &) { hits.fetch_add(1, std::memory_order_relaxed); }));
			registry.removeAll(3);
		}
	});
	for (auto &t : readers) {
		t.join();
	}
	mutator.join();
	check(hits.load() >= 8000, "ни один вызов не потерян при гонке с мутацией");

	subscriber.cancel();
	reset();
}

} // namespace

int main() {
	testEmpty();
	testMultipleHandlers();
	testWildcardVersusArity();
	testSkipAndCancel();
	testAfterReverseOrder();
	testReplace();
	testRecursion();
	testEnableDisable();
	testRaii();
	testRemoveOne();
	testArgsAndContext();
	testExceptionIsolation();
	testConcurrency();

	std::printf("\npassed: %d, failed: %d\n", g_passed, g_failed);
	return g_failed == 0 ? 0 : 1;
}
