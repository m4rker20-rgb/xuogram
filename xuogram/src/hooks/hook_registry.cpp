#pragma once

#include "hooks/hook_registry.h"

#include <algorithm>
#include <map>
#include <mutex>
#include <shared_mutex>
#include <vector>

namespace Xuogram {
namespace hooks {
namespace {

// Р РѕРІРЅРѕ РѕРґРЅР° РєСЌС€-Р»РёРЅРёСЏ, РІС‹СЂРѕРІРЅРµРЅРЅР°СЏ, Р±РµР· false sharing: С€РёРј С‡РёС‚Р°РµС‚ СЌС‚Рѕ РїРѕР»Рµ
// РІ РіРѕСЂСЏС‡РµРј РїСѓС‚Рё РїСЂРё РєР°Р¶РґРѕРј РІС‹Р·РѕРІРµ С‚РѕС‡РєРё РїРµСЂРµС…РІР°С‚Р°.
alignas(64) std::atomic<bool> g_anyHook{ false };

// РџРѕС‚РѕР»РѕРє РІР»РѕР¶РµРЅРЅРѕСЃС‚Рё: РїСЂРё РїСЂРµРІС‹С€РµРЅРёРё РІС‹Р·РѕРІС‹ РЅРµ РґРѕС…РѕРґСЏС‚ РґРѕ РїР»Р°РіРёРЅРѕРІ,
// РІРјРµСЃС‚Рѕ РїРµСЂРµРїРѕР»РЅРµРЅРёСЏ СЃС‚РµРєР°.
constexpr std::uint32_t kMaxDepth = 32;

struct Frame {
	PluginId plugin = 0;
	std::uint64_t target = 0;
};

struct ThreadRecursion {
	std::vector<Frame> stack;
};

thread_local ThreadRecursion t_recursion;

struct Entry {
	CallbackId id = 0;
	PluginId plugin = 0;
	Options options;
	Callback callback;
	// Копия Options::userData, чтобы обработчик получал её через контекст
	// без обратного поиска по дескриптору.
	void *userData = nullptr;
};

struct Chain {
	std::vector<Entry> before;
	std::vector<Entry> after;
	std::vector<Entry> replace;
};

using ChainPtr = std::shared_ptr<const Chain>;

void publish(std::vector<Entry> &list, Phase phase) {
	// Before вЂ” РїРѕ РІРѕР·СЂР°СЃС‚Р°РЅРёСЋ order; After вЂ” РїРѕ СѓР±С‹РІР°РЅРёСЋ (РѕР±СЂР°С‚РЅС‹Р№ РїРѕСЂСЏРґРѕРє,
	// РєР°Рє СЂР°Р·РјРѕС‚РєР° RAII-РіР°РёС‚РѕРІ); Replace вЂ” РїРѕ РІРѕР·СЂР°СЃС‚Р°РЅРёСЋ.
	std::stable_sort(list.begin(), list.end(),
		[](const Entry &a, const Entry &b) {
			return a.options.order < b.options.order;
		});
	if (phase == Phase::After) {
		std::reverse(list.begin(), list.end());
	}
}

// РЎРѕР±СЂР°РЅРЅР°СЏ С†РµРїРѕС‡РєР° Р’Р›РђР”Р•Р•Рў СЃРЅР°РїС€РѕС‚Р°РјРё, РЅР° РєРѕС‚РѕСЂС‹Рµ СѓРєР°Р·С‹РІР°СЋС‚ Entry*,
// РїРѕСЌС‚РѕРјСѓ РїР°СЂР°Р»Р»РµС‡РЅР°СЏ РїРµСЂРµСЂРµРіРёСЃС‚СЂР°С†РёСЏ РЅРµ РјРѕР¶РµС‚ РёС… РёРЅРІР°Р»РёРґРёСЂРѕРІР°С‚СЊ.
struct Collected {
	ChainPtr exact;
	ChainPtr wildcard;
	std::vector<const Entry *> before;
	std::vector<const Entry *> after;
	std::vector<const Entry *> replace;

	[[nodiscard]] bool empty() const noexcept {
		return before.empty() && after.empty() && replace.empty();
	}
};

void append(std::vector<const Entry *> &out, const std::vector<Entry> &list) {
	out.reserve(out.size() + list.size());
	for (const auto &e : list) {
		out.push_back(&e);
	}
}

} // namespace

std::uint64_t Target::key() const noexcept {
	const auto a = std::hash<std::string>{}(owner);
	const auto b = std::hash<std::string>{}(method);
	return static_cast<std::uint64_t>(a) * 1099511628211ull
		^ (static_cast<std::uint64_t>(b) + 0x9e3779b9ull)
		^ (static_cast<std::uint64_t>(arity) * 2654435761ull);
}

// ---------------------------------------------------------------------------
// РҐСЂР°РЅРёР»РёС‰Рµ.
//
// РњСѓС‚Р°С†РёСЏ РІСЃРµРіРґР° СЃС‚СЂРѕРёС‚ РЅРѕРІС‹Р№ СЃРЅР°РїС€РѕС‚; С‡РёС‚Р°С‚РµР»Рё Р±РµСЂСѓС‚ shared_ptr Рё РґРµСЂР¶Р°С‚
// РµРіРѕ РґРѕ РєРѕРЅС†Р° РѕР±С…РѕРґР°. РћС‚СЃСЋРґР° hot-unload Р±РµР· РєСЂР°С€Р°: СЃРЅСЏР»Рё РїРѕРґРїРёСЃРєРё ->
// РґРѕР¶РґР°Р»РёСЃСЊ in-flight -> РїРµСЂРµР·Р°РіСЂСѓР·РёР»Рё РјРѕРґСѓР»СЊ. РљРѕРґ РїР»Р°РіРёРЅР° РЅРµ РјРѕР¶РµС‚ Р±С‹С‚СЊ
// РІС‹РіСЂСѓР¶РµРЅ РїРѕСЃСЂРµРґРё РІС‹РїРѕР»РЅРµРЅРёСЏ, РїРѕС‚РѕРјСѓ С‡С‚Рѕ СЃРЅР°РїС€РѕС‚ РґРµСЂР¶РёС‚ shared_ptr
// РЅР° std::function, Р·Р°С…РІР°С‚С‹РІР°СЋС‰РёР№ РµРіРѕ Р·Р°РјС‹РєР°РЅРёРµ.
// ---------------------------------------------------------------------------

struct Registry::Impl {
	mutable std::shared_mutex mutex;
	// РћС‚РґРµР»СЊРЅС‹Р№ РјСЊСЋС‚РµРєСЃ: РїСЂРѕРІРµСЂРєР° В«РІРєР»СЋС‡С‘РЅ Р»Рё РїР»Р°РіРёРЅВ» РІС‹РїРѕР»РЅСЏРµС‚СЃСЏ РР—РќРЈРўР Р
	// РґРёСЃРїРµС‚С‡РµСЂР°, РєРѕС‚РѕСЂС‹Р№ СѓР¶Рµ РґРµСЂР¶РёС‚ shared_lock РЅР° chains. std::shared_mutex
	// РЅРµ РїРµСЂРµРЅРѕСЃРёС‚ РІР»РѕР¶РµРЅРЅСѓСЋ Р±Р»РѕРєРёСЂРѕРІРєСѓ, РїРѕСЌС‚РѕРјСѓ Р·Р°РјРєРё РїСЂРёРЅС†РёРїРёР°Р»СЊРЅРѕ СЂР°Р·РЅС‹Рµ.
	mutable std::shared_mutex stateMutex;
	std::map<Target, ChainPtr> chains;   // С‚РѕС‡РЅР°СЏ Р°СЂРЅРѕСЃС‚СЊ
	std::map<Target, ChainPtr> wildcards; // kAnyArity
	// РҐСЂР°РЅРёС‚СЃСЏ РёРјРµРЅРЅРѕ РїСЂРёР·РЅР°Рє В«РІС‹РєР»СЋС‡РµРЅВ», РїРѕСЌС‚РѕРјСѓ РїСЂРѕРІРµСЂРєР° РѕР±СЏР·Р°РЅР° РµРіРѕ
	// РёРЅРІРµСЂС‚РёСЂРѕРІР°С‚СЊ. РҐСЂР°РЅРµРЅРёРµ С„Р»Р°РіР° В«РІРєР»СЋС‡С‘РЅВ» Р·РґРµСЃСЊ Р¶Рµ вЂ” РёСЃС‚РѕС‡РЅРёРє РѕС€РёР±РєРё,
	// РёР·-Р·Р° РєРѕС‚РѕСЂРѕР№ РѕС‚РєР»СЋС‡РµРЅРёРµ РїР»Р°РіРёРЅР° РЅРµ РґР°РІР°Р»Рѕ СЌС„С„РµРєС‚Р°.
	std::map<PluginId, bool> disabled;
	std::atomic<CallbackId> nextId{ 1 };
	std::atomic<std::size_t> count{ 0 };

	[[nodiscard]] Collected collect(const Target &target) const {
		Collected result;
		const Target wildcard{ target.owner.c_str(), target.method.c_str(), kAnyArity };

		const auto exactIt = chains.find(target);
		if (exactIt != chains.end()) {
			result.exact = exactIt->second;
		}
		const auto wildIt = wildcards.find(wildcard);
		if (wildIt != wildcards.end()) {
			result.wildcard = wildIt->second;
		}

		// РћР±С‰РёРµ (wildcard) Before РІС‹РїРѕР»РЅСЏСЋС‚СЃСЏ СЂР°РЅСЊС€Рµ С‚РѕС‡РЅС‹С….
		if (result.wildcard) {
			append(result.before, result.wildcard->before);
		}
		if (result.exact) {
			append(result.before, result.exact->before);
		}
		// After Рё Replace РЅР°С‡РёРЅР°СЋС‚СЃСЏ СЃ С‚РѕС‡РЅРѕР№ С†РµР»Рё Рё РґРѕР±РёСЂР°СЋС‚ РѕР±С‰СѓСЋ.
		if (result.exact) {
			append(result.after, result.exact->after);
			append(result.replace, result.exact->replace);
		}
		if (result.wildcard) {
			append(result.after, result.wildcard->after);
			append(result.replace, result.wildcard->replace);
		}
		return result;
	}

	void refreshFlag() noexcept {
		g_anyHook.store(!chains.empty() || !wildcards.empty(),
			std::memory_order_relaxed);
	}
};

Registry::Registry() noexcept : _impl(std::make_unique<Impl>()) {}
Registry::~Registry() = default;

Registry &Registry::instance() noexcept {
	static Registry registry;
	return registry;
}

Subscription::Subscription(Subscription &&other) noexcept
: _id(other._id) {
	other._id = 0;
}

Subscription &Subscription::operator=(Subscription &&other) noexcept {
	if (this != &other) {
		cancel();
		_id = other._id;
		other._id = 0;
	}
	return *this;
}

void Subscription::cancel() noexcept {
	if (_id != 0) {
		Registry::instance().remove(_id);
		_id = 0;
	}
}

Subscription Registry::add(PluginId plugin,
	Target target,
	Phase phase,
	Callback callback,
	Options options) {
	if (!callback) {
		return {};
	}
	auto &impl = *_impl;
	const auto id = impl.nextId.fetch_add(1, std::memory_order_relaxed);

	const std::unique_lock lock(impl.mutex);
	auto &map = (target.arity == kAnyArity) ? impl.wildcards : impl.chains;

	const auto it = map.find(target);
	auto next = std::make_shared<Chain>();
	if (it != map.end()) {
		*next = *it->second; // РєРѕРїРёСЏ СЃРЅР°РїС€РѕС‚Р°, РѕСЂРёРіРёРЅР°Р» РЅРµ С‚СЂРѕРіР°РµРј
	}

	Entry entry;
	entry.id = id;
	entry.plugin = plugin;
	entry.options = options;
	entry.userData = options.userData;
	entry.callback = std::move(callback);

	auto &list = (phase == Phase::Before)
		? next->before
		: (phase == Phase::After ? next->after : next->replace);
	list.push_back(std::move(entry));
	publish(list, phase);

	map[target] = next;
	impl.count.fetch_add(1, std::memory_order_relaxed);
	impl.refreshFlag();
	return Subscription{ id };
}

bool Registry::remove(CallbackId id) noexcept {
	if (id == 0) {
		return false;
	}
	auto &impl = *_impl;
	const std::unique_lock lock(impl.mutex);

	for (auto *map : { &impl.chains, &impl.wildcards }) {
		for (auto it = map->begin(); it != map->end();) {
			if (!it->second) {
				it = map->erase(it);
				continue;
			}
			auto next = std::make_shared<Chain>(*it->second);
			const auto drop = [id](std::vector<Entry> &list) {
				const auto old = list.size();
				list.erase(std::remove_if(list.begin(), list.end(),
					[id](const Entry &e) { return e.id == id; }),
					list.end());
				return old - list.size();
			};
			const auto removed = drop(next->before) + drop(next->after) + drop(next->replace);
			if (removed == 0) {
				++it;
				continue;
			}
			impl.count.fetch_sub(removed, std::memory_order_relaxed);
			if (next->before.empty() && next->after.empty() && next->replace.empty()) {
				it = map->erase(it);
			} else {
				it->second = next;
				++it;
			}
			impl.refreshFlag();
			return true;
		}
	}
	return false;
}

std::size_t Registry::removeAll(PluginId plugin) noexcept {
	auto &impl = *_impl;
	const std::unique_lock lock(impl.mutex);
	std::size_t removed = 0;

	for (auto *map : { &impl.chains, &impl.wildcards }) {
		for (auto it = map->begin(); it != map->end();) {
			auto next = std::make_shared<Chain>(*it->second);
			const auto drop = [plugin](std::vector<Entry> &list) {
				const auto old = list.size();
				list.erase(std::remove_if(list.begin(), list.end(),
					[plugin](const Entry &e) { return e.plugin == plugin; }),
					list.end());
				return old - list.size();
			};
			const auto n = drop(next->before) + drop(next->after) + drop(next->replace);
			removed += n;
			if (n == 0) {
				++it;
				continue;
			}
			if (next->before.empty() && next->after.empty() && next->replace.empty()) {
				it = map->erase(it);
			} else {
				it->second = next;
				++it;
			}
		}
	}
	impl.count.fetch_sub(removed, std::memory_order_relaxed);
	impl.refreshFlag();
	return removed;
}

std::vector<CallbackId> Registry::handlesOf(PluginId plugin) const {
	auto &impl = *_impl;
	const std::shared_lock lock(impl.mutex);
	std::vector<CallbackId> result;
	result.reserve(impl.count.load(std::memory_order_relaxed));
	const auto take = [plugin, &result](const std::vector<Entry> &list) {
		for (const auto &entry : list) {
			if (entry.plugin == plugin) {
				result.push_back(entry.id);
			}
		}
	};
	for (const auto *map : { &impl.chains, &impl.wildcards }) {
		for (const auto &[target, chain] : *map) {
			(void)target;
			take(chain->before);
			take(chain->after);
			take(chain->replace);
		}
	}
	return result;
}

std::vector<PluginId> Registry::pluginIds() const {
	auto &impl = *_impl;
	const std::shared_lock lock(impl.mutex);
	std::vector<PluginId> result;
	const auto take = [&result](const std::vector<Entry> &list) {
		for (const auto &entry : list) {
			if (std::find(result.begin(), result.end(), entry.plugin)
				== result.end()) {
				result.push_back(entry.plugin);
			}
		}
	};
	for (const auto *map : { &impl.chains, &impl.wildcards }) {
		for (const auto &[target, chain] : *map) {
			(void)target;
			take(chain->before);
			take(chain->after);
			take(chain->replace);
		}
	}
	return result;
}

void Registry::setEnabled(PluginId plugin, bool enabled) noexcept {
	const std::unique_lock lock(_impl->stateMutex);
	_impl->disabled[plugin] = !enabled;
}

bool Registry::isEnabled(PluginId plugin) const noexcept {
	const std::shared_lock lock(_impl->stateMutex);
	const auto it = _impl->disabled.find(plugin);
	return (it == _impl->disabled.end()) || !it->second;
}

std::size_t Registry::size() const noexcept {
	return _impl->count.load(std::memory_order_relaxed);
}

std::size_t Registry::targetCount() const noexcept {
	const std::shared_lock lock(_impl->mutex);
	return _impl->chains.size() + _impl->wildcards.size();
}

bool Registry::fastPath() noexcept {
	return g_anyHook.load(std::memory_order_relaxed);
}

std::uint32_t Registry::currentDepth() noexcept {
	return static_cast<std::uint32_t>(t_recursion.stack.size());
}

std::uint32_t Registry::maxDepth() noexcept {
	return kMaxDepth;
}

bool Registry::dispatchBefore(const Target &target,
	void *self,
	const void *const *args,
	std::size_t argCount) noexcept {
	if (!fastPath() || currentDepth() >= kMaxDepth) {
		return false;
	}
	const auto &impl = *instance()._impl;
	const std::shared_lock lock(impl.mutex);
	const auto chain = impl.collect(target);
	if (chain.before.empty()) {
		return false;
	}

	const auto key = target.key();
	const auto depth = currentDepth() + 1;
	for (const auto *entry : chain.before) {
		if (!instance().isEnabled(entry->plugin)) {
			continue;
		}
		if (!entry->options.allowReentry) {
			const auto reentrant = std::any_of(t_recursion.stack.begin(),
				t_recursion.stack.end(),
				[&](const Frame &f) {
					return f.plugin == entry->plugin && f.target == key;
				});
			if (reentrant) {
				continue;
			}
		}

		CallContext context(self, args, argCount, entry->plugin, depth, entry->userData);
		t_recursion.stack.push_back(Frame{ entry->plugin, key });
		try {
			entry->callback(context);
		} catch (...) {
			// РСЃРєР»СЋС‡РµРЅРёРµ РёР· РїР»Р°РіРёРЅР° РЅРµ РёРјРµРµС‚ РїСЂР°РІР° РїРµСЂРµСЃРµС‡СЊ РіСЂР°РЅРёС†Сѓ C++/Qt.
		}
		(void)t_recursion.stack.pop_back();

		if (context.skipped()) {
			return true;
		}
		if (context.outcome() == Outcome::Replace) {
			return false;
		}
	}
	return false;
}

bool Registry::dispatchReplace(const Target &target,
	void *self,
	const void *const *args,
	std::size_t argCount,
	const std::function<void(CallContext &)> &writer) noexcept {
	if (!fastPath() || currentDepth() >= kMaxDepth) {
		return false;
	}
	const auto &impl = *instance()._impl;
	const std::shared_lock lock(impl.mutex);
	const auto chain = impl.collect(target);
	if (chain.replace.empty()) {
		return false;
	}

	const auto key = target.key();
	const auto depth = currentDepth() + 1;
	for (const auto *entry : chain.replace) {
		if (!instance().isEnabled(entry->plugin)) {
			continue;
		}
		CallContext context(self, args, argCount, entry->plugin, depth, entry->userData);
		t_recursion.stack.push_back(Frame{ entry->plugin, key });
		try {
			entry->callback(context);
		} catch (...) {
		}
		(void)t_recursion.stack.pop_back();
		if (context.outcome() == Outcome::Continue) {
			continue; // СЃР»РµРґСѓСЋС‰РёР№ РѕР±СЂР°Р±РѕС‚С‡РёРє РїСЂРѕР±СѓРµС‚ РїРµСЂРµС…РІР°С‚РёС‚СЊ
		}
		if (writer) {
			writer(context);
		}
		return true;
	}
	return false;
}

void Registry::dispatchAfter(const Target &target,
	void *self,
	const void *const *args,
	std::size_t argCount) noexcept {
	if (!fastPath() || currentDepth() >= kMaxDepth) {
		return;
	}
	const auto &impl = *instance()._impl;
	const std::shared_lock lock(impl.mutex);
	const auto chain = impl.collect(target);
	if (chain.after.empty()) {
		return;
	}

	const auto key = target.key();
	const auto depth = currentDepth() + 1;
	for (const auto *entry : chain.after) {
		if (!instance().isEnabled(entry->plugin)) {
			continue;
		}
		CallContext context(self, args, argCount, entry->plugin, depth, entry->userData);
		t_recursion.stack.push_back(Frame{ entry->plugin, key });
		try {
			entry->callback(context);
		} catch (...) {
		}
		(void)t_recursion.stack.pop_back();
	}
}

} // namespace hooks
} // namespace Xuogram
