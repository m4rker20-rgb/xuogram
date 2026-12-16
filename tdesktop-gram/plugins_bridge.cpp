/*
This file is part of Telegram Desktop,
the official desktop application for the Telegram messaging service.

For license and copyright information please follow this link:
https://github.com/telegramdesktop/tdesktop/blob/master/LEGAL
*/
#include "gram/plugins_bridge.h"
#include "gram/ui_dom.h"

#include "api/api_common.h"
#include "api/api_editing.h"
#include "apiwrap.h"
#include "base/random.h"
#include "base/unixtime.h"
#include "chat_helpers/stickers_gift_box_pack.h"
#include "core/application.h"
#include "core/credits_amount.h"
#include "data/components/credits.h"
#include "data/data_peer.h"
#include "data/data_session.h"
#include "data/data_star_gift.h"
#include "data/data_web_page.h"
#include "history/history.h"
#include "history/history_item.h"
#include "history/history_item_helpers.h"
#include "lang/lang_keys.h"
#include "main/main_account.h"
#include "main/main_domain.h"
#include "main/main_session.h"
#include "payments/payments_checkout_process.h"
#include "payments/payments_form.h"
#include "payments/payments_non_panel_process.h"
#include "settings/settings_credits_graphics.h"
#include "ui/text/text_entity.h"
#include "storage/localimageloader.h"
#include "window/window_session_controller.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QBuffer>
#include <QtCore/QDateTime>
#include <QtCore/QElapsedTimer>
#include <QtCore/QFileInfo>
#include <QtCore/QMutex>
#include <QtCore/QTimer>
#include <cmath>
#include <QtCore/QDebug>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtGui/QImage>
#include <QtGui/QPainter>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>

#include <algorithm>
#include <memory>
#include <utility>

#if defined Q_OS_WIN
#include <cstdint>

// xuoGram plugin host (wasmtime): WASM-хост вшит прямо в Telegram.exe —
// статическая линковка Rust staticlib вместо LoadLibrary/xuo_plugin_host.dll.
// Библиотека собирается ВМЕСТЕ с tdesktop_rust: наш crate `bridge`
// добавлен в cargo-workspace стадии tdesktop_rust (prepare.py: cargo add
// --path ../xuogram-host/bridge), поэтому xuo_boot/xuo_list_json/
// xuo_set_enabled/xuo_shutdown линкуются внутри tdesktop_rust.lib —
// отдельный xuo_plugin_host.lib НЕ нужен (вшито прямо в Telegram.exe).

// Прототипы совпадают с crates/bridge/src/lib.rs (extern "C", не менять):
//   int32_t xuo_boot(const uint8_t* dir, uint32_t len);
//   int32_t xuo_list_json(uint8_t* buf, uint32_t cap, uint32_t* out_len);
//   int32_t xuo_set_enabled(const uint8_t* dir, uint32_t dir_len,
//                           const uint8_t* id, uint32_t id_len, int32_t enabled);
//   int32_t xuo_install(const uint8_t* moi_path, uint32_t moi_path_len,
//                       const uint8_t* plugins_dir, uint32_t plugins_dir_len);
//   int32_t xuo_inspect(const uint8_t* path, uint32_t path_len,
//                       uint8_t* out, uint32_t cap, uint32_t* out_len);
//   int32_t xuo_dispatch_outgoing(const uint8_t* text, uint32_t text_len,
//                                 int64_t chat_id, uint8_t* out_buf,
//                                 uint32_t cap, uint32_t* out_len);
//   int32_t xuo_settings_schema_json(const uint8_t* dir, uint32_t dir_len,
//                 const uint8_t* id, uint32_t id_len, uint8_t* out,
//                 uint32_t cap, uint32_t* out_len);
//   int32_t xuo_settings_values_json( — та же сигнатура, что schema_json);
//   int32_t xuo_settings_set(const uint8_t* dir, uint32_t dir_len,
//                 const uint8_t* id, uint32_t id_len, const uint8_t* key,
//                 uint32_t key_len, const uint8_t* value, uint32_t value_len);
//   void xuo_shutdown(void);
extern "C" {
std::int32_t xuo_boot(
	const std::uint8_t *plugins_dir,
	std::uint32_t plugins_dir_len);
std::int32_t xuo_list_json(
	std::uint8_t *out_buf,
	std::uint32_t cap,
	std::uint32_t *out_len);
std::int32_t xuo_set_enabled(
	const std::uint8_t *plugins_dir,
	std::uint32_t plugins_dir_len,
	const std::uint8_t *id,
	std::uint32_t id_len,
	std::int32_t enabled);
std::int32_t xuo_install(
	const std::uint8_t *moi_path,
	std::uint32_t moi_path_len,
	const std::uint8_t *plugins_dir,
	std::uint32_t plugins_dir_len);
std::int32_t xuo_inspect(
	const std::uint8_t *path,
	std::uint32_t path_len,
	std::uint8_t *out_buf,
	std::uint32_t cap,
	std::uint32_t *out_len);
std::int32_t xuo_dispatch_outgoing(
	const std::uint8_t *text,
	std::uint32_t text_len,
	std::int64_t chat_id,
	std::uint8_t *out_buf,
	std::uint32_t cap,
	std::uint32_t *out_len);
std::int32_t xuo_settings_schema_json(
	const std::uint8_t *plugins_dir,
	std::uint32_t plugins_dir_len,
	const std::uint8_t *id,
	std::uint32_t id_len,
	std::uint8_t *out_buf,
	std::uint32_t cap,
	std::uint32_t *out_len);
std::int32_t xuo_settings_values_json(
	const std::uint8_t *plugins_dir,
	std::uint32_t plugins_dir_len,
	const std::uint8_t *id,
	std::uint32_t id_len,
	std::uint8_t *out_buf,
	std::uint32_t cap,
	std::uint32_t *out_len);
std::int32_t xuo_settings_set(
	const std::uint8_t *plugins_dir,
	std::uint32_t plugins_dir_len,
	const std::uint8_t *id,
	std::uint32_t id_len,
	const std::uint8_t *key,
	std::uint32_t key_len,
	const std::uint8_t *value,
	std::uint32_t value_len);
std::int32_t xuo_dispatch_event(
	const std::uint8_t *hook,
	std::uint32_t hook_len,
	const std::uint8_t *payload,
	std::uint32_t payload_len,
	std::uint8_t *out_buf,
	std::uint32_t cap,
	std::uint32_t *out_len);
std::int32_t xuo_last_denied(
	std::uint8_t *out_buf,
	std::uint32_t cap,
	std::uint32_t *out_len);
std::int32_t xuo_uninstall(
	const std::uint8_t *plugins_dir,
	std::uint32_t plugins_dir_len,
	const std::uint8_t *id,
	std::uint32_t id_len);
void xuo_shutdown();
} // extern "C"
#endif // Q_OS_WIN

namespace Gram {
namespace {

constexpr auto kInitialListBuffer = unsigned(64 * 1024);
constexpr auto kMaxListBuffer = unsigned(8 * 1024 * 1024);

#if defined Q_OS_WIN

// Коды возврата моста (см. crates/bridge): 0 = успех, отрицательные — ошибка.
bool XuoOk(std::int32_t result) {
	return result == 0;
}

// Вызвать xuo_shutdown при завершении процесса: выгружает реестр wasmtime
// (все Store'ы/инстансы). Guard создаётся при первом же вызове любого
// Gram::*-метода, поэтому деструктор отработает раньше уничтожения
// зависящих от Qt статиков, но после всей полезной работы приложения.
struct ShutdownGuard {
	~ShutdownGuard() {
		xuo_shutdown();
	}
};

void EnsureShutdownGuard() {
	static ShutdownGuard guard;
}

#endif // Q_OS_WIN

QByteArray ListJson() {
#if defined Q_OS_WIN
	for (auto size = kInitialListBuffer; size <= kMaxListBuffer; size *= 4) {
		auto buffer = QByteArray(size, Qt::Uninitialized);
		auto length = std::uint32_t(0);
		if (XuoOk(xuo_list_json(
			reinterpret_cast<std::uint8_t*>(buffer.data()),
			size,
			&length))
			&& length <= size) {
			buffer.resize(length);
			return buffer;
		}
	}
#endif // Q_OS_WIN
	return {};
}

std::vector<PluginInfo> ParseList(const QByteArray &json) {
	auto result = std::vector<PluginInfo>();
	const auto array = QJsonDocument::fromJson(json).array();
	result.reserve(array.size());
	for (const auto &value : array) {
		const auto object = value.toObject();
		result.push_back({
			.id = object.value(u"id"_q).toString(),
			.name = object.value(u"name"_q).toString(),
			.version = object.value(u"version"_q).toString(),
			.icon = object.value(u"icon"_q).toString(),
			.enabled = object.value(u"enabled"_q).toBool(),
			.hasSettings = object.value(u"has_settings"_q).toBool(),
		});
	}
	return result;
}

// Обрезать строку для одной строки лога (определение ниже).
QString ClipForLog(QString text);

// Общая обёртка «xuo_settings_*_json -> QString» с двухфазным размером
// буфера (мост возвращает требуемый размер при -2).
template <typename Fn>
QString CallSettingsStringOut(Fn &&call) {
	constexpr auto kInitial = unsigned(8 * 1024);
	for (auto size = kInitial; size <= kMaxListBuffer; size *= 4) {
		auto buffer = QByteArray(size, Qt::Uninitialized);
		auto length = std::uint32_t(0);
		const auto rc = call(
			reinterpret_cast<std::uint8_t*>(buffer.data()),
			size,
			&length);
		if (rc == 0 && length <= size) {
			buffer.resize(length);
			return QString::fromUtf8(buffer);
		} else if (rc == -2 && length > size) {
			continue; // буфер мал — мост вернул требуемый размер
		}
		return {};
	}
	return {};
}

QString SettingsJsonById(const QString &id, bool schema) {
	if (id.isEmpty()) {
		return {};
	}
#if defined Q_OS_WIN
	EnsureShutdownGuard();
	const auto dir = PluginsPath().toUtf8();
	const auto pluginId = id.toUtf8();
	const auto result = CallSettingsStringOut([&](std::uint8_t *buf,
			std::uint32_t cap, std::uint32_t *outLen) {
		const auto fn = schema
			? xuo_settings_schema_json
			: xuo_settings_values_json;
		return fn(
			reinterpret_cast<const std::uint8_t*>(dir.constData()),
			std::uint32_t(dir.size()),
			reinterpret_cast<const std::uint8_t*>(pluginId.constData()),
			std::uint32_t(pluginId.size()),
			buf,
			cap,
			outLen);
	});
	if (!result.isEmpty()) {
		LogLine(u"SETTINGS %1 id=%2 (%3)"_q
			.arg(schema ? u"schema"_q : u"values"_q)
			.arg(id)
			.arg(ClipForLog(result)));
	}
	return result;
#else // Q_OS_WIN
	return {};
#endif // Q_OS_WIN
}

// RAII-флаг защиты от рекурсии dispatch (см. DispatchOutgoing).
struct ThreadFlagGuard {
	bool &flag;
	explicit ThreadFlagGuard(bool &value) : flag(value) {
		flag = true;
	}
	~ThreadFlagGuard() {
		flag = false;
	}
	ThreadFlagGuard(const ThreadFlagGuard &) = delete;
	ThreadFlagGuard &operator=(const ThreadFlagGuard &) = delete;
};

// Плагин возвращает rewrite как свободную строку: либо plain-текст, либо
// JSON-конверт {"text":"..."} (calculator зовёт xuo.rewrite с
// {"text":"Ответ: 4"}). Конверт разворачиваем в строку; всё остальное
// (plain-текст, не-объектный JSON, объект без строкового "text") — как есть.
// Дополнительно распознаём {"media":{...}} — медиа-действие вместо текста.
QString UnwrapRewritePayload(const QByteArray &payload);

// Полный разбор rewrite: текст ({"text":...} или plain) + media-объект;
// {"action":"deny","message":...} — отмена действия плагином.
DispatchResult ParseRewriteResult(const QByteArray &payload) {
	auto result = DispatchResult();
	const auto doc = QJsonDocument::fromJson(payload);
	if (doc.isObject()) {
		const auto object = doc.object();
		if (object.value(u"action"_q).toString() == u"deny"_q) {
			result.deny = true;
			result.message = object.value(u"message"_q).toString();
			return result;
		}
		const auto text = object.value(u"text"_q);
		if (text.isString()) {
			result.text = text.toString();
		}
		const auto mediaValue = object.value(u"media"_q);
		if (mediaValue.isObject()) {
			const auto media = mediaValue.toObject();
			auto action = std::make_shared<MediaAction>();
			action->kind = media.value(u"kind"_q).toString();
			action->caption = media.value(u"caption"_q).toString();
			action->payload = media.value(u"payload"_q).toString();
			action->width = media.value(u"width"_q).toInt();
			action->height = media.value(u"height"_q).toInt();
			action->duration = media.value(u"duration"_q).toInt();
			result.media = std::move(action);
		}
		if (!result.text.isEmpty() || (result.media && result.media->kind != u"none"_q)) {
			return result;
		}
	}
	result.text = QString::fromUtf8(payload);
	return result;
}

QString UnwrapRewritePayload(const QByteArray &payload) {
	return ParseRewriteResult(payload).text;
}

// Обрезать строку для одной строки лога: максимум 60 символов, переводы
// строк -> пробелы.
QString ClipForLog(QString text) {
	text.replace(u'\r', u' ');
	text.replace(u'\n', u' ');
	if (text.size() > 60) {
		text.resize(60);
	}
	return text;
}

} // namespace

QString PluginsPath() {
	return QCoreApplication::applicationDirPath() + u"/plugins"_q;
}

bool BootPlugins() {
#if defined Q_OS_WIN
	EnsureShutdownGuard();
	const auto path = PluginsPath().toUtf8();
	const auto rc = xuo_boot(
		reinterpret_cast<const std::uint8_t*>(path.constData()),
		std::uint32_t(path.size()));
	// Диагностика: сколько плагинов в реестре после boot'а. Включённые из
	// них реально загружаются в wasmtime; отключённые и «не поднявшиеся» —
	// нет (причины видны в логах boot'а/CLI). Повторный вызов = перезагрузка.
	const auto list = ParseList(ListJson());
	const auto enabled = int(std::count_if(
		list.begin(),
		list.end(),
		[](const PluginInfo &info) { return info.enabled; }));
	LogLine(u"BOOT rc=%1 loaded=%2/%3 dir=%4"_q
		.arg(rc)
		.arg(enabled)
		.arg(int(list.size()))
		.arg(PluginsPath()));
	if (rc != 0) {
		qWarning() << "[xuoGram] plugins boot FAILED, rc =" << rc
			<< ", registry entries (enabled/total):"
			<< enabled << "/" << int(list.size());
	} else {
		qInfo() << "[xuoGram] plugins booted, enabled/total:"
			<< enabled << "/" << int(list.size());
	}
	return (rc == 0);
#else // Q_OS_WIN
	return false;
#endif // Q_OS_WIN
}

std::vector<PluginInfo> ListPlugins() {
#if defined Q_OS_WIN
	EnsureShutdownGuard();
#endif // Q_OS_WIN
	return ParseList(ListJson());
}

bool SetPluginEnabled(const QString &id, bool enabled) {
	if (id.isEmpty()) {
		return false;
	}
#if defined Q_OS_WIN
	EnsureShutdownGuard();
	const auto dir = PluginsPath().toUtf8();
	const auto pluginId = id.toUtf8();
	return XuoOk(xuo_set_enabled(
		reinterpret_cast<const std::uint8_t*>(dir.constData()),
		std::uint32_t(dir.size()),
		reinterpret_cast<const std::uint8_t*>(pluginId.constData()),
		std::uint32_t(pluginId.size()),
		enabled ? 1 : 0));
#else // Q_OS_WIN
	return false;
#endif // Q_OS_WIN
}

int InstallPluginResult(const QString &moiFilePath) {
	if (moiFilePath.isEmpty()) {
		LogLine(u"INSTALL rc=-1 (пустой путь .moi)"_q);
		return -1;
	}
#if defined Q_OS_WIN
	EnsureShutdownGuard();
	const auto moi = moiFilePath.toUtf8();
	const auto dir = PluginsPath().toUtf8();
	const auto rc = xuo_install(
		reinterpret_cast<const std::uint8_t*>(moi.constData()),
		std::uint32_t(moi.size()),
		reinterpret_cast<const std::uint8_t*>(dir.constData()),
		std::uint32_t(dir.size()));
	LogLine(u"INSTALL rc=%1 file=%2"_q.arg(rc).arg(moiFilePath));
	return rc;
#else // Q_OS_WIN
	return -1;
#endif // Q_OS_WIN
}

bool InstallPlugin(const QString &moiFilePath) {
	return InstallPluginResult(moiFilePath) == 0;
}

bool UninstallPlugin(const QString &id) {
	if (id.isEmpty()) {
		return false;
	}
#if defined Q_OS_WIN
	EnsureShutdownGuard();
	const auto dir = PluginsPath().toUtf8();
	const auto pluginId = id.toUtf8();
	const auto rc = xuo_uninstall(
		reinterpret_cast<const std::uint8_t*>(dir.constData()),
		std::uint32_t(dir.size()),
		reinterpret_cast<const std::uint8_t*>(pluginId.constData()),
		std::uint32_t(pluginId.size()));
	LogLine(u"UNINSTALL rc=%1 id=%2"_q.arg(rc).arg(id));
	return (rc == 0);
#else // Q_OS_WIN
	return false;
#endif // Q_OS_WIN
}

PluginCardData InspectPlugin(const QString &moiFilePath) {
	auto result = PluginCardData();
	if (moiFilePath.isEmpty()) {
		return result;
	}
#if defined Q_OS_WIN
	EnsureShutdownGuard();
	const auto moi = moiFilePath.toUtf8();
	constexpr auto kInitialInspectBuffer = unsigned(4 * 1024);
	for (auto size = kInitialInspectBuffer;
		size <= kMaxListBuffer;
		size *= 4) {
		auto buffer = QByteArray(size, Qt::Uninitialized);
		auto length = std::uint32_t(0);
		const auto rc = xuo_inspect(
			reinterpret_cast<const std::uint8_t*>(moi.constData()),
			std::uint32_t(moi.size()),
			reinterpret_cast<std::uint8_t*>(buffer.data()),
			size,
			&length);
		if (rc == 0 && length <= size) {
			buffer.resize(length);
			const auto object = QJsonDocument::fromJson(buffer).object();
			result.id = object.value(u"id"_q).toString();
			result.name = object.value(u"name"_q).toString();
			result.version = object.value(u"version"_q).toString();
			result.author = object.value(u"author"_q).toString();
			result.description = object.value(u"description"_q).toString();
			result.icon = object.value(u"icon"_q).toString();
			// Установлен ли уже плагин с таким id (для «Обновить»).
			const auto list = ListPlugins();
			result.installed = std::any_of(
				list.begin(),
				list.end(),
				[&](const PluginInfo &info) {
					return info.id == result.id;
				});
			LogLine(u"INSPECT id=%1 name=%2 installed=%3 (rc=0)"_q
				.arg(result.id)
				.arg(ClipForLog(result.name))
				.arg(result.installed ? 1 : 0));
			return result;
		} else if (rc == -2 && length > size) {
			continue; // буфер мал — мост вернул требуемый размер
		}
		LogLine(u"INSPECT failed (rc=%1, файл не .moi / не читается)"_q.arg(rc));
		break;
	}
#endif // Q_OS_WIN
	return result;
}

// Прочитать DENIED-строку моста (отказы мягкого no-op последнего dispatch)
// и залогировать. Вызывается после каждого dispatch. (Определение ниже.)
void LogDeniedIfNeeded();

QByteArray DispatchRawEvent(
		const QString &hook,
		const QString &payloadJson) {
#if defined Q_OS_WIN
	if (hook.isEmpty() || payloadJson.isEmpty()) {
		return {};
	}
	// Защита от рекурсии: см. комментарий в DispatchOutgoing.
	static thread_local bool dispatching = false;
	if (dispatching) {
		LogLine(u"DISPATCH skipped (рекурсия) hook=%1"_q.arg(hook));
		return {};
	}
	const ThreadFlagGuard guard(dispatching);

	EnsureShutdownGuard();
	const auto hookUtf = hook.toUtf8();
	const auto payload = payloadJson.toUtf8();
	constexpr auto kInitialDispatchBuffer = unsigned(64 * 1024);
	// Переиспользуемый буфер потока: не аллоцируем 16/64 КБ на каждый
	// dispatch (снимок дерева UI-DOM ~15 КБ — 64 КБ хватает с первого раза).
	static thread_local QByteArray reusable;
	if (reusable.size() < int(kInitialDispatchBuffer)) {
		reusable.resize(kInitialDispatchBuffer);
	}
	for (auto size = kInitialDispatchBuffer;
		size <= kMaxListBuffer;
		size *= 4) {
		if (unsigned(reusable.size()) < size) {
			reusable.resize(int(size));
		}
		auto length = std::uint32_t(0);
		const auto rc = xuo_dispatch_event(
			reinterpret_cast<const std::uint8_t*>(hookUtf.constData()),
			std::uint32_t(hookUtf.size()),
			reinterpret_cast<const std::uint8_t*>(payload.constData()),
			std::uint32_t(payload.size()),
			reinterpret_cast<std::uint8_t*>(reusable.data()),
			size,
			&length);
		if (rc == 1 && length <= size) {
			auto result = QByteArray(reusable.constData(), int(length));
			LogDeniedIfNeeded();
			return result;
		} else if (rc == -2 && length > size) {
			continue; // буфер мал — мост вернул требуемый размер
		}
		LogLine(u"DISPATCH-EVENT rc=%1 hook=%2 rewritten=no"_q.arg(rc).arg(hook));
		LogDeniedIfNeeded();
		return {};
	}
#endif // Q_OS_WIN
	Q_UNUSED(hook);
	Q_UNUSED(payloadJson);
	return {};
}

std::optional<DispatchResult> DispatchEvent(
		const QString &hook,
		const QString &payloadJson) {
	const auto raw = DispatchRawEvent(hook, payloadJson);
	if (raw.isEmpty()) {
		return std::nullopt;
	}
	auto result = ParseRewriteResult(raw);
	LogLine(u"DISPATCH-EVENT rc=1 hook=%1 text=%2 media=%3"_q
		.arg(hook)
		.arg(ClipForLog(result.text))
		.arg(result.media ? result.media->kind : QString()));
	return result;
}

// JSON-событие для xuo_dispatch_event: экранирование текста через
// QJsonObject (QJsonDocument::toJson(Compact)).
std::optional<DispatchResult> DispatchJsonEvent(
		const QString &hook,
		const QJsonObject &fields) {
	auto object = fields;
	object.insert(u"hook"_q, hook);
	const auto payload = QString::fromUtf8(
		QJsonDocument(object).toJson(QJsonDocument::Compact));
	return DispatchEvent(hook, payload);
}

// Прочитать DENIED-строку моста (отказы мягкого no-op последнего dispatch)
// и залогировать. Вызывается после каждого dispatch.
void LogDeniedIfNeeded() {
#if defined Q_OS_WIN
	constexpr auto kBuffer = unsigned(2 * 1024);
	auto buffer = QByteArray(kBuffer, Qt::Uninitialized);
	auto length = std::uint32_t(0);
	if (xuo_last_denied(
		reinterpret_cast<std::uint8_t*>(buffer.data()),
		kBuffer,
		&length) == 0
		&& length <= kBuffer
		&& length > 1) {
		buffer.resize(length - 1); // без NUL
		if (!buffer.isEmpty()) {
			LogLine(u"DENIED %1"_q.arg(QString::fromUtf8(buffer)));
		}
	}
#endif // Q_OS_WIN
}

bool NotifyPaymentsSend(const QJsonObject &fields) {
	// Deny: rc==2 = {"action":"deny"} от плагина.
#if defined Q_OS_WIN
	auto object = fields;
	object.insert(u"hook"_q, u"payments.send"_q);
	const auto payload = QString::fromUtf8(
		QJsonDocument(object).toJson(QJsonDocument::Compact));
	const auto rc = [&] {
		const auto hookUtf = u"payments.send"_q.toUtf8();
		const auto payloadUtf = payload.toUtf8();
		constexpr auto kBuffer = unsigned(4 * 1024);
		auto buffer = QByteArray(kBuffer, Qt::Uninitialized);
		auto length = std::uint32_t(0);
		EnsureShutdownGuard();
		return xuo_dispatch_event(
			reinterpret_cast<const std::uint8_t*>(hookUtf.constData()),
			std::uint32_t(hookUtf.size()),
			reinterpret_cast<const std::uint8_t*>(payloadUtf.constData()),
			std::uint32_t(payloadUtf.size()),
			reinterpret_cast<std::uint8_t*>(buffer.data()),
			kBuffer,
			&length);
	}();
	LogDeniedIfNeeded();
	LogLine(u"PAYMENTS.SEND rc=%1 (2=deny)"_q.arg(rc));
	return (rc == 2);
#else // Q_OS_WIN
	return false;
#endif // Q_OS_WIN
}

// Общая notify-обёртка: dispatch без интереса к результату.
void NotifyHook(const QString &hook, const QJsonObject &fields) {
#if defined Q_OS_WIN
	auto object = fields;
	object.insert(u"hook"_q, hook);
	const auto payload = QString::fromUtf8(
		QJsonDocument(object).toJson(QJsonDocument::Compact));
	DispatchEvent(hook, payload);
#endif // Q_OS_WIN
}

QJsonObject HookAsk(const QString &hook, const QJsonObject &fields) {
#if defined Q_OS_WIN
	auto object = fields;
	object.insert(u"hook"_q, hook);
	const auto payload = QString::fromUtf8(
		QJsonDocument(object).toJson(QJsonDocument::Compact));
	const auto hookUtf = hook.toUtf8();
	const auto payloadUtf = payload.toUtf8();
	constexpr auto kBuffer = unsigned(16 * 1024);
	auto buffer = QByteArray(kBuffer, Qt::Uninitialized);
	auto length = std::uint32_t(0);
	EnsureShutdownGuard();
	const auto rc = xuo_dispatch_event(
		reinterpret_cast<const std::uint8_t*>(hookUtf.constData()),
		std::uint32_t(hookUtf.size()),
		reinterpret_cast<const std::uint8_t*>(payloadUtf.constData()),
		std::uint32_t(payloadUtf.size()),
		reinterpret_cast<std::uint8_t*>(buffer.data()),
		kBuffer,
		&length);
	LogDeniedIfNeeded();
		if (rc == 2) {
			if (hook == u"gift.send"_q) {
				RefreshShownBalance();
			}
			return { { u"action"_q, u"deny"_q } };
		}
		if (rc != 1 || length > kBuffer) {
			LogLine(u"HOOK-ASK rc=%1 hook=%2 (плагин не ответил)"_q.arg(rc).arg(hook));
			return {};
		}
	QJsonParseError error;
	const auto document = QJsonDocument::fromJson(
		QByteArray(buffer.data(), int(length)),
		&error);
	if (error.error != QJsonParseError::NoError || !document.isObject()) {
		LogLine(u"HOOK-ASK hook=%1: ответ не JSON-объект"_q.arg(hook));
		return {};
	}
	const auto answer = document.object();
	LogLine(u"HOOK-ASK hook=%1 action=%2"_q
		.arg(hook)
		.arg(answer.value(u"action"_q).toString()));
	// Покупка могла изменить виртуальный баланс плагина — обновить
	// показываемый баланс (balance.get).
	if (hook == u"gift.send"_q) {
		RefreshShownBalance();
	}
	return answer;
#else // Q_OS_WIN
	Q_UNUSED(hook);
	Q_UNUSED(fields);
	return {};
#endif // Q_OS_WIN
}

void ShowPluginMessage(
		not_null<Window::SessionController*> controller,
		const QString &message) {
	if (message.isEmpty()) {
		return;
	}
	controller->showToast({ .text = message });
}

void RefreshShownBalance() {
#if defined Q_OS_WIN
	const auto answer = HookAsk(u"balance.get"_q, {});
	std::optional<CreditsAmount> stars;
	std::optional<CreditsAmount> ton;
	if (answer.value(u"action"_q).toString() == u"override"_q) {
		if (answer.contains(u"stars"_q)) {
			stars = CreditsAmount(int64(std::llround(
				answer.value(u"stars"_q).toDouble())));
		}
		if (answer.contains(u"ton"_q)) {
			const auto nanos = int64(std::llround(
				answer.value(u"ton"_q).toDouble() * kOneStarInNano));
			ton = CreditsAmount(
				nanos / kOneStarInNano,
				nanos % kOneStarInNano,
				CreditsType::Ton);
		}
		LogLine(u"BALANCE-SHOWN stars=%1 ton=%2"_q
			.arg(stars ? QString::number(stars->whole()) : QString())
			.arg(ton ? QString::number(ton->value()) : QString()));
	}
	for (const auto &[index, account] : Core::App().domain().accounts()) {
		if (account->sessionExists()) {
			account->session().credits().applyShown(stars, ton);
		}
	}
#endif // Q_OS_WIN
}

void NotifyPaymentsPaid(const QJsonObject &fields) {
	NotifyHook(u"payments.paid"_q, fields);
}

void NotifyBalanceUpdated(const QJsonObject &fields) {
	NotifyHook(u"balance.updated"_q, fields);
}

void NotifyGiftUpdate(const QJsonObject &fields) {
	NotifyHook(u"gift.update"_q, fields);
}

std::optional<DispatchResult> DispatchOutgoing(
		const QString &text,
		qint64 chatId,
		bool scheduled,
		qint64 replyToId,
		const QString &replyToText) {
#if defined Q_OS_WIN
	if (text.isEmpty()) {
		return std::nullopt;
	}
	auto fields = QJsonObject{
		{ u"chat_id"_q, static_cast<double>(chatId) },
		{ u"message_id"_q, 0 },
		{ u"sender_id"_q, 0 },
		{ u"out"_q, true },
		{ u"scheduled"_q, scheduled },
		{ u"text"_q, text },
	};
	if (replyToId != 0) {
		fields.insert(u"reply_to_id"_q, static_cast<double>(replyToId));
		if (!replyToText.isEmpty()) {
			fields.insert(u"reply_to_text"_q, replyToText);
		}
	}
	const auto result = DispatchJsonEvent(u"on_outgoing_message"_q, fields);
	if (result) {
		LogLine(u"DISPATCH rc=1 chat=%1 sched=%2 reply=%3 text=%4 media=%5"_q
			.arg(chatId)
			.arg(scheduled ? 1 : 0)
			.arg(replyToId)
			.arg(ClipForLog(result->text))
			.arg(result->media
				? result->media->kind
				: QString()));
	} else {
		LogLine(u"DISPATCH rewritten=no chat=%1 sched=%2 reply=%3 in=%4"_q
			.arg(chatId)
			.arg(scheduled ? 1 : 0)
			.arg(replyToId)
			.arg(ClipForLog(text)));
	}
	return result;
#else // Q_OS_WIN
	return std::nullopt;
#endif // Q_OS_WIN
}

std::optional<QString> DispatchEdit(
		const QString &text,
		qint64 chatId,
		qint64 messageId) {
#if defined Q_OS_WIN
	if (text.isEmpty()) {
		return std::nullopt;
	}
	const auto rewritten = DispatchJsonEvent(
		u"on_message_edit"_q,
		{
			{ u"chat_id"_q, static_cast<double>(chatId) },
			{ u"message_id"_q, static_cast<double>(messageId) },
			{ u"out"_q, true },
			{ u"text"_q, text },
		});
	if (rewritten) {
		LogLine(u"DISPATCH-EDIT rc=1 rewritten=yes chat=%1 msg=%2 out=%3"_q
			.arg(chatId)
			.arg(messageId)
			.arg(ClipForLog(rewritten->text)));
	} else {
		LogLine(u"DISPATCH-EDIT rewritten=no chat=%1 msg=%2 in=%3"_q
			.arg(chatId)
			.arg(messageId)
			.arg(ClipForLog(text)));
	}
	if (!rewritten) {
		return std::nullopt;
	}
	return rewritten->text;
#else // Q_OS_WIN
	return std::nullopt;
#endif // Q_OS_WIN
}

void DispatchIncoming(
		const QString &text,
		qint64 chatId,
		qint64 messageId,
		qint64 senderId) {
#if defined Q_OS_WIN
	if (text.isEmpty()) {
		return;
	}
	// Уведомление-событие: rewrite-результат игнорируется (входящее
	// сообщение уже в истории). Ошибки моста глушатся — fail-safe.
	auto fields = QJsonObject{
		{ u"chat_id"_q, static_cast<double>(chatId) },
		{ u"message_id"_q, static_cast<double>(messageId) },
		{ u"sender_id"_q, static_cast<double>(senderId) },
		{ u"out"_q, false },
		{ u"text"_q, text },
	};
	auto object = fields;
	object.insert(u"hook"_q, u"on_incoming_message"_q);
	const auto payload = QString::fromUtf8(
		QJsonDocument(object).toJson(QJsonDocument::Compact));
	if (DispatchEvent(u"on_incoming_message"_q, payload)) {
		LogLine(u"DISPATCH-IN chat=%1 msg=%2 text=%3 (плагин отреагировал)"_q
			.arg(chatId)
			.arg(messageId)
			.arg(ClipForLog(text)));
	}
#endif // Q_OS_WIN
}

QString SettingsSchemaJson(const QString &id) {
	return SettingsJsonById(id, true);
}

QString SettingsValuesJson(const QString &id) {
	return SettingsJsonById(id, false);
}

bool SetSettingValue(
		const QString &id,
		const QString &key,
		const QString &valueJson) {
	if (id.isEmpty() || key.isEmpty() || valueJson.isEmpty()) {
		return false;
	}
#if defined Q_OS_WIN
	EnsureShutdownGuard();
	const auto dir = PluginsPath().toUtf8();
	const auto pluginId = id.toUtf8();
	const auto keyUtf = key.toUtf8();
	const auto valueUtf = valueJson.toUtf8();
	const auto rc = xuo_settings_set(
		reinterpret_cast<const std::uint8_t*>(dir.constData()),
		std::uint32_t(dir.size()),
		reinterpret_cast<const std::uint8_t*>(pluginId.constData()),
		std::uint32_t(pluginId.size()),
		reinterpret_cast<const std::uint8_t*>(keyUtf.constData()),
		std::uint32_t(keyUtf.size()),
		reinterpret_cast<const std::uint8_t*>(valueUtf.constData()),
		std::uint32_t(valueUtf.size()));
	LogLine(u"SETTINGS set id=%1 key=%2 rc=%3"_q.arg(id).arg(key).arg(rc));
	if (rc == 0) {
		// Настройка могла изменить виртуальный баланс плагина.
		RefreshShownBalance();
		// Настройка могла изменить UI-правки плагина (UI-DOM): повторный
		// снимок дерева и применение обновлённых правок без перезапуска.
		// Debounce 150 мс: при перетаскивании слайдера/быстром вводе не
		// диспэтчим полный снимок дерева (15+ КБ) на каждое нажатие.
		static QTimer *uiChangedTimer = nullptr;
		if (!uiChangedTimer) {
			uiChangedTimer = new QTimer(QCoreApplication::instance());
			uiChangedTimer->setSingleShot(true);
			uiChangedTimer->setInterval(150);
			QObject::connect(uiChangedTimer, &QTimer::timeout, [] {
				Gram::DispatchUiHook(u"ui.changed"_q);
			});
		}
		uiChangedTimer->start();
	}
	return (rc == 0);
#else // Q_OS_WIN
	return false;
#endif // Q_OS_WIN
}

void LogLine(const QString &line) {
#if defined Q_OS_WIN
	// Буферизованный логгер: файл держим открытым (раньше открывался и
	// закрывался на каждый вызов — горячий путь!). Ротация при >4 МБ.
	static QMutex mutex;
	static QFile file;
	static QElapsedTimer flushTimer;
	static int linesSinceFlush = 0;
	QMutexLocker lock(&mutex);
	const auto path = PluginsPath() + u"/xuogram.log"_q;
	if (file.fileName() != path) {
		QDir().mkpath(PluginsPath());
		if (file.isOpen()) {
			file.close();
		}
		if (QFile::exists(path) && QFileInfo(path).size() > 4 * 1024 * 1024) {
			QFile::remove(path + u".old"_q);
			QFile::rename(path, path + u".old"_q);
		}
		file.setFileName(path);
		if (!file.open(
				QIODevice::WriteOnly
				| QIODevice::Append
				| QIODevice::Text)) {
			return;
		}
		flushTimer.start();
	}
	const auto stamped
		= QDateTime::currentDateTime().toString(u"[hh:mm:ss] "_q) + line;
	file.write(stamped.toUtf8());
	file.write("\n");
	if (++linesSinceFlush >= 16 || flushTimer.elapsed() > 500) {
		file.flush();
		linesSinceFlush = 0;
		flushTimer.restart();
	}
#endif // Q_OS_WIN
}

void EditMessageText(not_null<HistoryItem*> item, const QString &newText) {
#if defined Q_OS_WIN
	const auto history = item->history();
	auto &api = history->owner().session().api();
	const auto requestId = Api::EditTextMessage(
		item,
		{ newText, EntitiesInText() },
		Data::WebPageDraft(),
		Api::SendOptions(),
		[](mtpRequestId) {},
		[](const QString &error, mtpRequestId) {
			Gram::LogLine(u"EDIT-REPLY failed: %1"_q.arg(error));
		},
		false,
		Api::VideoCoverEdit());
	LogLine(u"EDIT-REPLY sent (rid=%1)"_q.arg(requestId));
#else // Q_OS_WIN
	Q_UNUSED(item);
	Q_UNUSED(newText);
#endif // Q_OS_WIN
}

// Служебная строка под карточкой подарка — та же, что у серверного
// сообщения (prepareStarGift / prepareStarGiftUnique в history_item.cpp)
// для отправителя: «Подарок отправлен · <цена>» или «Подарок куплен».
static PreparedServiceText GiftServiceText(
		not_null<PeerData*> peer,
		bool anonymous,
		const TextWithEntities &cost) {
	return { .text = (anonymous || peer->isSelf())
		? tr::lng_action_gift_self_bought(
			tr::now,
			lt_cost,
			cost,
			tr::marked)
		: tr::lng_action_gift_sent(
			tr::now,
			lt_cost,
			cost,
			tr::marked) };
}

// Цена подарка в звёздах — как в служебной строке серверного сообщения.
static TextWithEntities GiftStarsCost(uint64 stars) {
	return { tr::lng_action_gift_for_stars(tr::now, lt_count, stars) };
}

// Локальное сообщение с карточкой подарка (без оплаты и сервера):
// service-сообщение с той же служебной строкой, что у настоящего.
static void CreateLocalGiftCard(
		not_null<Main::Session*> session,
		not_null<PeerData*> peer,
		Data::GiftCode gift,
		PreparedServiceText &&serviceText) {
	auto &data = session->data();
	const auto history = data.history(peer);
	const auto item = history->addNewLocalMessage(HistoryItemCommonFields{
		// HasFromId обязателен: без него _from берётся из peer чата.
		.id = data.nextLocalMessageId(),
		.flags = MessageFlag::Outgoing
			| MessageFlag::Local
			| MessageFlag::HasFromId,
		.from = session->userPeerId(),
		.date = base::unixtime::now(),
	}, PreparedServiceText());
	item->updateServiceText(std::move(serviceText));
	item->overrideMedia(std::make_unique<Data::MediaGiftBox>(
		item,
		data.peer(session->userPeerId()),
		std::move(gift)));
}

void SendLocalStarGift(
		not_null<Window::SessionController*> controller,
		not_null<PeerData*> peer,
		const Data::StarGift &gift,
		bool anonymous,
		const TextWithEntities &text,
		bool upgraded) {
#if defined Q_OS_WIN
	CreateLocalGiftCard(&controller->session(), peer, Data::GiftCode{
		.stargiftId = gift.id,
		.document = gift.document.get(),
		.stargiftReleasedBy = gift.releasedBy,
		.message = text,
		.starsConverted = int(gift.starsConverted),
		.starsToUpgrade = int(gift.starsToUpgrade),
		.starsUpgradedBySender = upgraded ? int(gift.starsToUpgrade) : 0,
		.limitedCount = gift.limitedCount,
		.limitedLeft = gift.limitedLeft,
		.count = gift.stars,
		.type = Data::GiftType::StarGift,
		.upgradable = gift.upgradable,
		.anonymous = anonymous,
	}, GiftServiceText(
		peer,
		anonymous,
		GiftStarsCost(uint64(gift.stars
			+ (upgraded ? gift.starsToUpgrade : 0)))));
	LogLine(u"GIFT-LOCAL kind=gift id=%1 stars=%2 upgraded=%3 (без оплаты)"_q
		.arg(gift.id)
		.arg(gift.stars)
		.arg(upgraded));
#else // Q_OS_WIN
	Q_UNUSED(controller);
	Q_UNUSED(peer);
	Q_UNUSED(gift);
	Q_UNUSED(anonymous);
	Q_UNUSED(text);
	Q_UNUSED(upgraded);
#endif // Q_OS_WIN
}

void SendLocalUniqueGift(
		not_null<Main::Session*> session,
		not_null<PeerData*> recipient,
		const std::shared_ptr<Data::UniqueGift> &gift,
		bool anonymous,
		const TextWithEntities &text,
		CreditsAmount cost) {
#if defined Q_OS_WIN
	if (!gift) {
		LogLine(u"GIFT-LOCAL kind=resale: нет данных уникального подарка"_q);
		return;
	}
	CreateLocalGiftCard(session, recipient, Data::GiftCode{
		.stargiftId = gift->initialGiftId,
		.document = gift->model.document.get(),
		.unique = gift,
		.message = text,
		.messageAuthor = (text.text.isEmpty() || anonymous)
			? nullptr
			: session->data().peer(session->userPeerId()).get(),
		.type = Data::GiftType::StarGift,
		.messageFromUniqueAction = true,
		.anonymous = anonymous,
	}, GiftServiceText(
		recipient,
		anonymous,
		tr::marked(PrepareCreditsAmountText(cost))));
	LogLine(u"GIFT-LOCAL kind=resale id=%1 num=%2 (без оплаты)"_q
		.arg(gift->id)
		.arg(gift->number));
#else // Q_OS_WIN
	Q_UNUSED(session);
	Q_UNUSED(recipient);
	Q_UNUSED(gift);
	Q_UNUSED(anonymous);
	Q_UNUSED(text);
	Q_UNUSED(cost);
#endif // Q_OS_WIN
}

bool ShowLocalGiftDetails(
		not_null<Window::SessionController*> controller,
		not_null<HistoryItem*> item) {
#if defined Q_OS_WIN
	const auto media = item->media();
	const auto code = media ? media->gift() : nullptr;
	if (!code || !code->unique) {
		return false;
	}
	// То же окно, что открывается после настоящего payments.getSavedStarGift,
	// но по локальным данным — без запроса к серверу.
	auto info = Data::StarGift{
		.id = code->stargiftId,
		.unique = code->unique,
		.document = code->unique->model.document,
	};
	info.releasedBy = code->stargiftReleasedBy;
	info.limitedCount = code->limitedCount;
	info.limitedLeft = code->limitedLeft;
	auto saved = Data::SavedStarGift{ .info = std::move(info) };
	saved.message = code->message;
	saved.fromId = controller->session().userPeerId();
	saved.date = item->date();
	saved.giftNum = code->unique->number;
	saved.anonymous = code->anonymous;
	Settings::ShowSavedStarGiftBox(
		controller,
		controller->session().data().peer(
			controller->session().userPeerId()),
		saved);
	return true;
#else // Q_OS_WIN
	Q_UNUSED(controller);
	Q_UNUSED(item);
	return false;
#endif // Q_OS_WIN
}

void SendGiftAction(
		not_null<Window::SessionController*> controller,
		FullMsgId replyTo,
		const MediaAction &action) {
#if defined Q_OS_WIN
	// payload = количество звёзд (локальная визуальная карточка, без
	// реальной оплаты и без обращения к серверу).
	bool ok = false;
	const auto stars = action.payload.toInt(&ok);
	if (!ok || stars <= 0 || stars > 1000000) {
		LogLine(u"GIFT-SEND failed: некорректное количество звёзд \"%1\""_q
			.arg(action.payload));
		return;
	}
	auto &session = controller->session();
	const auto peer = session.data().peer(replyTo.peer);

	// Стикер подарка: giftBox-пак по количеству звёзд. Если пак ещё
	// не загрузился — подписаться на updated и создать карточку позже.
	auto &pack = session.giftBoxStickersPacks();
	const auto lookup = [=]() -> DocumentData* {
		auto &packs = controller->session().giftBoxStickersPacks();
		// Вариант коробки: <100 звёзд — самый простой (мишка), дальше
		// по нарастающей; >1000 — как штатная логика клиента.
		return packs.lookup((stars < 100)
			? 1
			: (stars < 250)
			? 3
			: (stars < 500)
			? 6
			: (stars < 1000)
			? 12
			: packs.monthsForStars(stars));
	};

	// Состояние: created-флаг (гарантия однократности), живёт до
	// создания карточки или выгрузки окна (destroy подписки).
	const auto state = std::make_shared<bool>(false);

	const auto createCard = [=](DocumentData *document) {
		if (std::exchange(*state, true)) {
			return; // уже создана
		}
		CreateLocalGiftCard(
			&controller->session(),
			peer,
			Data::GiftCode{
				.document = document,
				.message = TextWithEntities{ action.caption },
				.starsConverted = stars,
				.count = int64(stars),
				.type = Data::GiftType::StarGift,
			},
			GiftServiceText(peer, false, GiftStarsCost(uint64(stars))));
		LogLine(u"GIFT-SEND local stars=%1 (%2)"_q.arg(stars).arg(
			document ? u"коробка"_q : u"без стикера"_q));
	};

	if (const auto document = lookup()) {
		createCard(document);
		return;
	}
	// Пак не загружен: подписка на updated (живёт в lifetime сессии),
	// при первом же обновлении со стикером — создать карточку.
	pack.updated(
	) | rpl::on_next([=]() mutable {
		if (*state) {
			return;
		}
		if (const auto document = lookup()) {
			createCard(document);
		}
	}, session.lifetime());
	pack.load();
	LogLine(u"GIFT-SEND stars=%1 (пак стикеров догружается)"_q.arg(stars));
#else // Q_OS_WIN
	Q_UNUSED(controller);
	Q_UNUSED(replyTo);
	Q_UNUSED(action);
#endif // Q_OS_WIN
}

void SendMediaAction(
		not_null<History*> history,
		FullMsgId replyTo,
		const MediaAction &action) {
#if defined Q_OS_WIN
	const auto &kind = action.kind;
	// PNG-картинка с текстом payload (для kind=photo).
	const auto makePng = [](const QString &text, int width, int height)
			-> QByteArray {
		auto w = width > 0 ? width : 640;
		auto h = height > 0 ? height : 320;
		w = std::clamp(w, 64, 1280);
		h = std::clamp(h, 64, 720);
		auto image = QImage(w, h, QImage::Format_ARGB32_Premultiplied);
		image.fill(QColor(30, 136, 229)); // фирменный синий ТГ
		auto p = QPainter(&image);
		auto f = QFont();
		f.setPixelSize(28);
		f.setBold(true);
		p.setFont(f);
		p.setPen(Qt::white);
		p.setRenderHint(QPainter::Antialiasing);
		// Центрированный перенос строк текста по ширине картинки.
		const auto margin = 40;
		const auto flags = Qt::AlignCenter | Qt::TextWordWrap;
		p.drawText(
			QRect(margin, margin, w - 2 * margin, h - 2 * margin),
			flags,
			text);
		p.end();
		auto buffer = QBuffer();
		buffer.open(QIODevice::WriteOnly);
		image.save(&buffer, "PNG");
		return buffer.data();
	};
	// Файл-заглушка: текстовый файл с payload (для file/video/audio/voice).
	const auto makeStub = [](const QString &text) {
		return ("xuoGram media stub\r\n\r\n" + text + u"\r\n"_q).toUtf8();
	};

	auto content = QByteArray();
	auto type = SendMediaType::File;
	auto displayName = QString();
	if (kind == u"photo"_q) {
		content = makePng(action.payload, action.width, action.height);
		type = SendMediaType::Photo;
	} else if (kind == u"video"_q) {
		content = makeStub(action.payload);
		displayName = u"video.mp4"_q;
		type = SendMediaType::File;
	} else if (kind == u"audio"_q || kind == u"voice"_q) {
		content = makeStub(action.payload);
		displayName = kind == u"voice"_q
			? u"voice.ogg"_q
			: u"audio.mp3"_q;
		type = SendMediaType::File;
	} else { // file
		content = makeStub(action.payload);
		displayName = u"file.txt"_q;
		type = SendMediaType::File;
	}

	auto &api = history->owner().session().api();
	auto sendAction = Api::SendAction(history);
	if (replyTo && replyTo.peer == history->peer->id) {
		sendAction.replyTo.messageId = replyTo;
	}
	api.sendFile(content, type, sendAction);
	LogLine(u"MEDIA-SEND kind=%1 reply=%2 caption=%3"_q
		.arg(kind)
		.arg(replyTo.msg.bare)
		.arg(ClipForLog(action.caption)));
#else // Q_OS_WIN
	Q_UNUSED(history);
	Q_UNUSED(replyTo);
	Q_UNUSED(action);
#endif // Q_OS_WIN
}

} // namespace Gram
