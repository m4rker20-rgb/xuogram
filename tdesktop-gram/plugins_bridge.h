/*
This file is part of Telegram Desktop,
the official desktop application for the Telegram messaging service.

For license and copyright information please follow this link:
https://github.com/telegramdesktop/tdesktop/blob/master/LEGAL
*/
#pragma once

// xuoGram plugin host (wasmtime).
//
// Мост линкуется СТАТИЧЕСКИ: Rust staticlib xuo_plugin_host.lib (workspace
// E:\Проекты\xuogram\plugin-host, crate `bridge`, crate-type =
// ["cdylib", "staticlib"]) вшивается прямо в Telegram.exe — никакого
// xuo_plugin_host.dll рядом с бинарём больше не нужно (плагины *.wasm/*.moi
// лежат в <app dir>/plugins/ как раньше).
//
// Чтобы сборка Telegram нашла библиотеку, в Telegram/CMakeLists.txt в цель
// Telegram добавлено (переменная PLUGINS_HOST_LIB, см. target_link_libraries):
//   set(PLUGINS_HOST_LIB "E:/Проекты/xuogram/plugin-host/target/release/xuo_plugin_host.lib")
//   ... PLUGINS_HOST_LIB ws2_32 ntdll userenv synchronization legacy_stdio_definitions
// (системные либы — вывод `cargo rustc -- --print native-static-libs`;
// kernel32/user32/gdi32/shell32/ole32 и пр. тянутся стандартным дефолтом
// линковки tdesktop, bcrypt не нужен — Rust использует raw-dylib
// bcryptprimitives). CRT: Rust собирается с динамическим MSVCRT (/MD),
// совпадает с конфигурацией tdesktop.
//
// Прототипы extern "C" (xuo_boot / xuo_list_json / xuo_set_enabled /
// xuo_install / xuo_shutdown) объявлены прямо в plugins_bridge.cpp; при
// смене сигнатур в crates/bridge не забудьте обновить их и этот комментарий.

#include "base/basic_types.h"
#include "core/credits_amount.h"
#include "data/data_msg_id.h"

#include <QtCore/QByteArray>
#include <QtCore/QJsonObject>
#include <QtCore/QString>

#include <memory>
#include <optional>
#include <vector>

class History;
class HistoryItem;
class PeerData;

namespace Data {
struct StarGift;
struct UniqueGift;
} // namespace Data

namespace Main {
class Session;
} // namespace Main

namespace Window {
class SessionController;
} // namespace Window

namespace Gram {

struct PluginInfo {
	QString id;
	QString name;
	QString version;
	QString icon;
	bool enabled = false;
	// Есть ли у плагина декларативные настройки ([[settings.item]] в
	// manifest.toml) — для серой шестерёнки в списке плагинов.
	bool hasSettings = false;
};

// Данные manifest.toml для панели установки (xuo_inspect, без установки).
struct PluginCardData {
	QString id;
	QString name;
	QString version;
	QString author;
	QString description;
	QString icon;
	// true = плагин с таким id УЖЕ установлен (панель покажет «Обновить»,
	// а не «Установить»).
	bool installed = false;
};

[[nodiscard]] QString PluginsPath();

[[nodiscard]] bool BootPlugins();

[[nodiscard]] std::vector<PluginInfo> ListPlugins();

[[nodiscard]] bool SetPluginEnabled(const QString &id, bool enabled);

// Установить плагин из .moi-контейнера (клик по файлу в чате):
// распаковка в plugins_dir/<id>/ + upsert в router.rout (enabled=true).
// true = успех.
[[nodiscard]] bool InstallPlugin(const QString &moiFilePath);

// То же, что InstallPlugin, но возвращает код моста: 0 = успех,
// -1/-2/-3/-4/-99 — см. crates/bridge/src/lib.rs (для toast с кодом).
[[nodiscard]] int InstallPluginResult(const QString &moiFilePath);

// Удалить плагин по id: выгрузка из реестра, запись router.rout, папка
// (включая settings.toml). true = успех.
[[nodiscard]] bool UninstallPlugin(const QString &id);

// Прочитать manifest.toml из .moi-контейнера (БЕЗ установки): данные
// для панели установки. Пустые строки = поля нет / файл не читается.
[[nodiscard]] PluginCardData InspectPlugin(const QString &moiFilePath);

// Diagnostic-лог: append-строка в <plugins_dir>\xuogram.log (plugins_dir
// рядом с exe; каталог создаётся при отсутствии). Каждая запись с меткой
// времени. Файл — потому что пользователь без debug-консоли qDebug не видит.
void LogLine(const QString &line);

// ---- Медиа-действие: плагин может заменить отправку текста на фото/файл ----

// Что плагин попросил отправить вместо текста (rewrite {"media":{...}}).
struct MediaAction {
	// "photo" | "file" | "video" | "audio" | "voice" | "gift" | "none"
	QString kind;
	// Текст/подпись к медиа (м.б. пустой).
	QString caption;
	// Содержимое: для kind=photo — текст картинки, для file — имя файла-
	// заглушки; для kind=gift — id подарка из каталога звёзд.
	QString payload;
	// Ширина/высота для фото/видео (0 = авто).
	int width = 0;
	int height = 0;
	// Секунды длительности для video/audio/voice (0 = нет).
	int duration = 0;
};

// Результат dispatch исходящего: новый текст и/или медиа-действие.
struct DispatchResult {
	QString text;
	std::shared_ptr<MediaAction> media;
	// Плагин отменил отправку ({"action":"deny"}); message — текст для
	// пользователя (может быть пустым).
	bool deny = false;
	QString message;
};

// Диспетчеризация on_outgoing_message ПЕРЕД отправкой текстового сообщения:
// плагины с хуком on_outgoing_message могут переписать текст (xuo.rewrite)
// или вернуть медиа-действие (xuo.rewrite_media) — отправить фото/файл
// вместо текста. replyToId != 0 = отправка с ответом на это сообщение,
// replyToText — его текст (плагин может править НА него через .edit).
// Возвращает std::nullopt при отсутствии rewrite (fail-open).
[[nodiscard]] std::optional<DispatchResult> DispatchOutgoing(
	const QString &text,
	qint64 chatId,
	bool scheduled,
	qint64 replyToId,
	const QString &replyToText);

// Диспетчеризация правки сообщения (on_message_edit): посылается ПЕРЕД
// запросом к серверу; плагин с permission modify_messages может переписать
// новый текст. Fail-open, как DispatchOutgoing.
[[nodiscard]] std::optional<QString> DispatchEdit(
	const QString &text,
	qint64 chatId,
	qint64 messageId);

// Править СВОЁ сообщение (текст) — используется командой ".edit <текст>"
// с ответом на сообщение: вместо отправки правится целевое сообщение.
void EditMessageText(not_null<HistoryItem*> item, const QString &newText);

// Универсальная диспетчеризация события: hook-имя + полный JSON payload.
// Возвращает rewrite (текст и/или медиа-действие) или std::nullopt.
// Для будущих хуков волны 1+.
[[nodiscard]] std::optional<DispatchResult> DispatchEvent(
	const QString &hook,
	const QString &payloadJson);

// ---- Универсальные хост-точки (волна 1) ----

// Сырой dispatch хука: возвращает rewrite-байты как есть (без разбора
// текста/медиа). Нужен конвертам, которые не являются текстом — напр.
// {"ui_edits":[...]} от хуков ui.ready/ui.changed (см. gram/ui_dom.cpp).
// Пустой QByteArray = ни один плагин не ответил.
[[nodiscard]] QByteArray DispatchRawEvent(
	const QString &hook,
	const QString &payloadJson);

// Ask-хук: рассылает событие и возвращает полный ответ плагина
// ({"action":...,"message":...}; {"action":"deny"} от моста → action=deny).
// Пустой объект = ни один плагин не ответил. Клиент сам решает, что делает
// каждое действие; без плагина поведение приложения штатное.
[[nodiscard]] QJsonObject HookAsk(
	const QString &hook,
	const QJsonObject &fields);

// Показать сообщение от плагина (toast). Пустое — ничего не делает.
void ShowPluginMessage(
	not_null<Window::SessionController*> controller,
	const QString &message);

// Спросить плагины, какой баланс показывать (точка balance.get:
// {"action":"override","stars":N,"ton":M}), и подставить его во всех
// аккаунтах вместо реального. Нет ответа = показывается реальный баланс.
void RefreshShownBalance();

// Deny-хук ПЕРЕД оплатой: {"action":"deny"} от плагина отменяет платёж.
// true = оплата запрещена плагином.
[[nodiscard]] bool NotifyPaymentsSend(const QJsonObject &fields);

// Notify-хуки (события «после факта», rewrite игнорируется, fail-safe):
void NotifyPaymentsPaid(const QJsonObject &fields);
void NotifyBalanceUpdated(const QJsonObject &fields);
void NotifyGiftUpdate(const QJsonObject &fields);

// Отправить ЛОКАЛЬНУЮ визуальную карточку подарка Telegram (.gift команда
// из плагина): локальное сообщение от пользователя с MediaGiftBox
// (штатная отрисовка подарка, анимация) — БЕЗ оплаты и без обращения к
// серверу. payload = количество звёзд, caption = подпись.
void SendGiftAction(
	not_null<Window::SessionController*> controller,
	FullMsgId replyTo,
	const MediaAction &action);

// Локальная (без оплаты и сервера) отправка подарка из каталога: клиент
// зовёт это, когда плагин ответил {"action":"local"} на хук gift.send.
// Стикер, цена и лимиты — из самого подарка каталога. upgraded = покупка
// с апгрейдом (карточка получает пометку «отправлен с апгрейдом»).
void SendLocalStarGift(
	not_null<Window::SessionController*> controller,
	not_null<PeerData*> peer,
	const Data::StarGift &gift,
	bool anonymous,
	const TextWithEntities &text,
	bool upgraded = false);

// Локальная (без оплаты и сервера) покупка NFT — уникального подарка с
// ресейла: локальное сообщение с его настоящими атрибутами (модель, узор,
// фон, номер) и служебной строкой как у настоящего. Клиент зовёт это по
// действию local на gift.send kind=resale. cost — уплаченная цена.
void SendLocalUniqueGift(
	not_null<Main::Session*> session,
	not_null<PeerData*> recipient,
	const std::shared_ptr<Data::UniqueGift> &gift,
	bool anonymous,
	const TextWithEntities &text,
	CreditsAmount cost);

// «Подробнее» на ЛОКАЛЬНОЙ карточке уникального подарка (виртуальная
// покупка): открывает то же окно, что и после настоящей покупки, по
// локальным данным. false = сообщение не локальная карточка NFT.
[[nodiscard]] bool ShowLocalGiftDetails(
	not_null<Window::SessionController*> controller,
	not_null<HistoryItem*> item);

// Диспетчеризация входящего сообщения (on_incoming_message): событие
// вызывается после добавления сообщения в историю (History::newItemAdded);
// только чужие текстовые сообщения. Без rewrite — уведомление для плагина
// (автоответчики и т.д.). Безопасно звать из любого потока данных.
void DispatchIncoming(
	const QString &text,
	qint64 chatId,
	qint64 messageId,
	qint64 senderId);

// Отправить медиа-действие от лица пользователя: сгенерировать файл по
// описанию (photo -> PNG-картинка с текстом; file/video/audio/voice ->
// заглушка соответствующего типа) и отправить как сообщение (с ответом
// replyTo, если задан). Вызывается из sendTextWithTags, когда плагин
// вернул {"media":{...}}.
void SendMediaAction(
	not_null<History*> history,
	FullMsgId replyTo,
	const MediaAction &action);

// ---- Декларативные настройки плагина (схема из manifest.toml) ----

// JSON-массив схемы настроек: [{"type","id","title","default","min","max",
// "options"}]. Пустая строка = ошибка / плагин не найден / настроек нет.
[[nodiscard]] QString SettingsSchemaJson(const QString &id);

// Текущие значения настроек (merged: default + сохранённые):
// {"key": value, ...}. Пустая строка = ошибка.
[[nodiscard]] QString SettingsValuesJson(const QString &id);

// Записать значение настройки (JSON-строка значения: "true", "\"текст\"",
// "100"). Валидация по схеме, запись в песочницу плагина, обновление
// живого реестра. true = успех.
[[nodiscard]] bool SetSettingValue(
	const QString &id,
	const QString &key,
	const QString &valueJson);

} // namespace Gram
