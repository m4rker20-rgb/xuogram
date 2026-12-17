/*
This file is part of Telegram Desktop,
the official desktop application for the Telegram messaging service.

For license and copyright information please follow this link:
https://github.com/telegramdesktop/tdesktop/blob/master/LEGAL
*/
#include "settings/sections/settings_xuogram.h"

#include "base/flat_map.h"
#include "gram/plugins_bridge.h"
#include "gram/ui_dom.h"
#include "gram/ui_overlay.h"
#include "ui/boxes/confirm_box.h"
#include "lang/lang_keys.h"
#include "settings/sections/settings_main.h"
#include "settings/settings_builder.h"
#include "settings/settings_common_session.h"
#include "styles/style_layers.h"
#include "ui/effects/animations.h"
#include "ui/painter.h"
#include "ui/ui_utility.h"
#include "ui/vertical_list.h"
#include "ui/widgets/buttons.h"
#include "ui/widgets/checkbox.h"
#include "ui/widgets/continuous_sliders.h"
#include "ui/widgets/fields/input_field.h"
#include "ui/widgets/labels.h"
#include "ui/wrap/vertical_layout.h"
#include "window/window_session_controller.h"
#include "styles/style_menu_icons.h"
#include "styles/style_settings.h"

#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <rpl/variable.h>

namespace Settings {
namespace {

using namespace Builder;

struct PluginRow {
	not_null<Ui::SettingsButton*> button;
	not_null<rpl::variable<bool>*> state;
};

// ---------------------------------------------------------------- настройки
// Декларативные настройки плагина: схему ([settings.item] из manifest.toml)
// читает хост и строит нативный UI (стандартные компоненты настроек тг).
// Плагин ничего не рисует — он декларирует и читает значения.

// QJsonValue -> JSON-литерал строки ("true", "100", "\"текст\" с экранированием").
QString JsonLiteralOf(const QJsonValue &v) {
	if (v.isBool()) {
		return v.toBool() ? u"true"_q : u"false"_q;
	} else if (v.isDouble()) {
		return QString::number(v.toDouble());
	} else if (v.isString()) {
		// Экранирование JSON через QJsonDocument: упаковываем в массив
		// [value] и срезаем скобки.
		auto s = QString::fromUtf8(QJsonDocument(
			QJsonArray{ v }).toJson(QJsonDocument::Compact));
		s.chop(1);
		s.remove(0, 1);
		return s;
	}
	return {};
}

void BuildPluginSettingsRows(
		not_null<Ui::VerticalLayout*> container,
		const QString &pluginId) {
	const auto schema = QJsonDocument::fromJson(
		Gram::SettingsSchemaJson(pluginId).toUtf8()).array();
	if (schema.isEmpty()) {
		Ui::AddDividerText(
			container,
			tr::lng_xuogram_plugin_settings_empty());
		return;
	}
	const auto values = QJsonDocument::fromJson(
		Gram::SettingsValuesJson(pluginId).toUtf8()).object();

	// Текстовые/числовые поля сохраняются при Enter и по кнопке «Готово».
	// Числовое поле принимает целые и дробные (',' и '.' — разделитель);
	// host сам приводит целые к целому типу.
	const auto numberLiteralOf = [](QString text) {
		text.replace(u',', u'.');
		return QString::number(text.toDouble(), 'f', 9);
	};
	struct FieldState {
		not_null<Ui::InputField*> field;
		bool number = false;
	};
	const auto textFields = container->lifetime()
		.make_state<base::flat_map<QString, FieldState>>();
	const auto saveTextFields = [=] {
		for (const auto &[key, state] : *textFields) {
			if (state.number) {
				Gram::SetSettingValue(
					pluginId,
					key,
					numberLiteralOf(state.field->getLastText()));
			} else {
				Gram::SetSettingValue(
					pluginId,
					key,
					JsonLiteralOf(QJsonValue(state.field->getLastText())));
			}
		}
		textFields->clear();
	};

	for (const auto &itemValue : schema) {
		const auto item = itemValue.toObject();
		const auto kind = item.value(u"type"_q).toString();
		const auto title = item.value(u"title"_q).toString();
		const auto key = item.value(u"id"_q).toString();

		if (kind == u"header"_q) {
			Ui::AddSubsectionTitle(container, rpl::single(title));
		} else if (kind == u"divider"_q) {
			Ui::AddDivider(container);
		} else if (kind == u"switch"_q) {
			const auto value = values.value(key).toBool();
			const auto button = container->add(
				object_ptr<Ui::SettingsButton>(
					container,
					rpl::single(TextWithEntities{ title }),
					st::settingsButtonNoIcon));
			const auto state = button->lifetime()
				.make_state<rpl::variable<bool>>(value);
			button->toggleOn(state->value());
			button->toggledChanges(
			) | rpl::filter([=](bool toggled) {
				return toggled != state->current();
			}) | rpl::on_next([=](bool toggled) {
				*state = toggled;
				Gram::SetSettingValue(
					pluginId,
					key,
					toggled ? u"true"_q : u"false"_q);
			}, button->lifetime());
		} else if (kind == u"text"_q || kind == u"number"_q) {
			const auto raw = values.value(key);
			const auto number = raw.toDouble();
			const auto text = kind == u"number"_q
				? QString::number(number)
				: raw.toString();
			const auto field = container->add(
				object_ptr<Ui::InputField>(
					container,
					st::defaultInputField,
					rpl::single(title),
					text),
				QMargins(22, 4, 22, 10));
				const auto save = [=] {
					if (kind == u"number"_q) {
						Gram::SetSettingValue(
							pluginId,
							key,
							numberLiteralOf(field->getLastText()));
					} else {
					Gram::SetSettingValue(
						pluginId,
						key,
						JsonLiteralOf(QJsonValue(field->getLastText())));
				}
			};
			field->submits(
			) | rpl::on_next(save, field->lifetime());
			textFields->emplace(key, FieldState{ field, kind == u"number"_q });
		} else if (kind == u"select"_q) {
			const auto options = item.value(u"options"_q).toArray();
			const auto current = values.value(key).toInt();
			const auto group = std::make_shared<Ui::RadiobuttonGroup>(
				current);
			group->setChangedCallback([=](int v) {
				Gram::SetSettingValue(pluginId, key, QString::number(v));
			});
			for (auto i = 0; i != options.size(); ++i) {
				container->add(
					object_ptr<Ui::Radiobutton>(
						container,
						group,
						i,
						options.at(i).toString(),
						st::defaultBoxCheckbox,
						st::defaultRadio),
					QMargins(22, 4, 22, 4));
			}
			Ui::AddSkip(container);
		} else if (kind == u"slider"_q) {
			const auto min = item.contains(u"min"_q)
				? int(item.value(u"min"_q).toDouble())
				: 0;
			const auto max = item.contains(u"max"_q)
				? int(item.value(u"max"_q).toDouble())
				: 100;
			const auto value = values.value(key).toInt();
			const auto valueVar = container->lifetime()
				.make_state<rpl::variable<int>>(value);
			container->add(
				object_ptr<Ui::FlatLabel>(
					container,
					rpl::combine(
						rpl::single(title),
						valueVar->value()
					) | rpl::map([t = title](const QString &, int v) {
						return t + u" — "_q + QString::number(v);
					}),
					st::defaultFlatLabel),
				QMargins(22, 4, 22, 0));
			const auto slider = container->add(
				object_ptr<Ui::MediaSlider>(
					container,
					st::defaultContinuousSlider),
				QMargins(22, 8, 22, 8));
			slider->resize(
				slider->width(),
				st::defaultContinuousSlider.seekSize.height());
			slider->setPseudoDiscrete(
				(max - min + 1),
				[=](int64_t idx) { return min + int(idx); },
				(value - min),
				[=](int64_t v) {
					*valueVar = int(v);
					Gram::SetSettingValue(
						pluginId,
						key,
						QString::number(int(v)));
				});
		}
	}
	// Кнопка «Готово» не нужна: switch/select/slider применяются мгновенно,
	// текстовые/числовые поля сохраняются по Enter. Рядом с каждым полем
	// нет отдельной кнопки — как в нативных настройках тг.
}

// ------------------------------------------------------- секция настроек
// Настройки плагина — полноценная секция настроек (как «Уведомления»):
// открывается из списка плагинов по шестерёнке, наверху — заголовок с
// именем плагина и кнопка «Назад» к разделу xuoGram. Не бокс поверх.

// Выбранный плагин: читается секцией при построении (id задаётся перед
// showOther). Один экран настроек = одна секция.
struct SelectedPlugin {
	QString id;
	QString name;
};

SelectedPlugin &SelectedPluginSettings() {
	static auto result = SelectedPlugin();
	return result;
}

class PluginSettingsSection final
	: public Section<PluginSettingsSection> {
public:
	PluginSettingsSection(
		QWidget *parent,
		not_null<Window::SessionController*> controller);

	[[nodiscard]] rpl::producer<QString> title() override;

private:
	void setupContent();

};

PluginSettingsSection::PluginSettingsSection(
	QWidget *parent,
	not_null<Window::SessionController*> controller)
: Section(parent, controller) {
	setupContent();
}

rpl::producer<QString> PluginSettingsSection::title() {
	return rpl::single(SelectedPluginSettings().name);
}

void PluginSettingsSection::setupContent() {
	const auto content = Ui::CreateChild<Ui::VerticalLayout>(this);

	const SectionBuildMethod buildMethod =
		[](not_null<Ui::VerticalLayout*> container,
			not_null<Window::SessionController*> controller,
			Fn<void(Type)> showOther,
			rpl::producer<>) {
		auto builder = SectionBuilder(WidgetContext{
			.container = container,
			.controller = controller,
			.showOther = std::move(showOther),
		});
		builder.addSkip();
		BuildPluginSettingsRows(container, SelectedPluginSettings().id);
		builder.addSkip();
	};
	build(content, buildMethod);

	Ui::ResizeFitChild(this, content);
}

void OpenPluginSettings(
		Fn<void(Type)> showOther,
		const QString &id,
		const QString &name) {
	auto &selected = SelectedPluginSettings();
	selected.id = id;
	selected.name = name;
	if (showOther) {
		showOther(PluginSettingsSection::Id());
	}
}

// ---------------------------------------------------------------- список

void BuildPluginsList(
		SectionBuilder &builder,
		base::flat_map<QString, PluginRow> &rows) {
	const auto controller = builder.controller();
	const auto plugins = Gram::ListPlugins();
	if (plugins.empty()) {
		builder.addDividerText(tr::lng_xuogram_plugins_empty());
		return;
	}
	for (const auto &plugin : plugins) {
		const auto row = builder.addButton({
			.title = rpl::single(
				plugin.version.isEmpty()
					? plugin.name
					: (plugin.name + " (" + plugin.version + ")")),
			.st = &st::settingsButtonNoIcon,
		});
		if (!row) {
			continue;
		}
		const auto state = row->lifetime().make_state<rpl::variable<bool>>(
			plugin.enabled);
		// Шестерёнка (если есть настройки) — видна корзине для раскладки.
		Ui::RippleButton *gearButton = nullptr;
		row->toggleOn(state->value());
		row->toggledChanges(
		) | rpl::filter([=](bool toggled) {
			return toggled != state->current();
		}) | rpl::on_next([=](bool toggled) {
			// Точечное вкл/выкл: xuo_set_enabled применяет изменение к
			// живому реестру (загружает/выгружает только этот плагин),
			// без перезапуска остальных плагинов (BootPlugins не нужен).
			const auto applied = Gram::SetPluginEnabled(plugin.id, toggled);
			if (!applied) {
				*state = !toggled;
				controller->showToast(
					tr::lng_xuogram_plugins_toggle_failed(tr::now));
				return;
			}
			*state = toggled;
			// xuoGram UI-DOM: набор плагинов изменился — выключенный
			// больше не переapply-ит правки, включённый получает снимок.
			if (toggled) {
				Gram::DispatchUiHook(u"ui.changed"_q);
			} else {
				// Откат только правок этого плагина (остальные не трогаем)
				// и удаление только его оверлеев.
				Gram::ClearUiEdits(plugin.id);
				Gram::Ui::DestroyOverlays(plugin.id);
			}
		}, row->lifetime());

		// Серая шестерёнка слева от капсулы включения/выключения: плагин
		// декларирует настройки в manifest.toml — UI строит хост. Кнопка
		// прозрачная, как у тг: ripple-подсветка + плавный переход цвета
		// иконки (menuIconFg -> menuIconFgOver) при наведении.
		if (plugin.hasSettings) {
			const auto showOther = builder.showOther();
			const auto gear = Ui::CreateChild<Ui::RippleButton>(
				row,
				st::defaultRippleAnimation);
			gearButton = gear;
			const auto kGearSize = 28;
			gear->resize(kGearSize, kGearSize);
			gear->setCursor(style::cur_pointer);
			gear->show();
			const auto over = gear->lifetime()
				.make_state<Ui::Animations::Simple>();
			gear->events(
			) | rpl::on_next([=](not_null<QEvent*> event) {
				if (event->type() == QEvent::Enter) {
					over->start([=] { gear->update(); }, 0., 1., 150.);
				} else if (event->type() == QEvent::Leave) {
					over->start([=] { gear->update(); }, 1., 0., 150.);
				}
			}, gear->lifetime());
			gear->paintRequest(
			) | rpl::on_next([=] {
				auto p = QPainter(gear);
				gear->paintRipple(p, 0, 0);
				const auto t = over->value(1.);
				const auto base = st::menuIconFg->c;
				const auto hovered = st::menuIconFgOver->c;
				const auto color = QColor(
					base.red() + qRound((hovered.red() - base.red()) * t),
					base.green() + qRound((hovered.green() - base.green()) * t),
					base.blue() + qRound((hovered.blue() - base.blue()) * t),
					base.alpha());
				st::menuIconSettings.paint(
					p,
					QPoint(
						(kGearSize - st::menuIconSettings.width()) / 2,
						(kGearSize - st::menuIconSettings.height()) / 2),
					kGearSize,
					color);
			}, gear->lifetime());
			gear->setClickedCallback([=] {
				OpenPluginSettings(showOther, plugin.id, plugin.name);
			});
			row->sizeValue(
			) | rpl::on_next([=](QSize size) {
				// Аналог SettingsButton::toggleRect (protected): тогл
				// прижат к правому краю с отступом toggleSkip.
				const auto &st = st::settingsButtonNoIcon;
				const auto toggleWidth = 2 * st.toggle.border
					+ st.toggle.diameter
					+ st.toggle.width;
				const auto toggleLeft = size.width()
					- st.toggleSkip
					- toggleWidth;
				gear->move(
					toggleLeft - gear->width() - 2,
					(size.height() - gear->height()) / 2);
			}, gear->lifetime());
		}
		// Красная корзина справа от капсулы: удаление плагина с
		// подтверждением (стиль тг: menuIconDelete + attentionButtonFg).
		{
			const auto trash = Ui::CreateChild<Ui::RippleButton>(
				row,
				st::defaultRippleAnimation);
			const auto kTrashSize = 28;
			trash->resize(kTrashSize, kTrashSize);
			trash->setCursor(style::cur_pointer);
			trash->show();
			const auto trashOver = trash->lifetime()
				.make_state<Ui::Animations::Simple>();
			trash->events(
			) | rpl::on_next([=](not_null<QEvent*> event) {
				if (event->type() == QEvent::Enter) {
					trashOver->start([=] { trash->update(); }, 0., 1., 150.);
				} else if (event->type() == QEvent::Leave) {
					trashOver->start([=] { trash->update(); }, 1., 0., 150.);
				}
			}, trash->lifetime());
			trash->paintRequest(
			) | rpl::on_next([=] {
				auto p = QPainter(trash);
				trash->paintRipple(p, 0, 0);
				const auto t = trashOver->value(1.);
				const auto base = st::attentionButtonFg->c;
				const auto hovered = st::attentionButtonFgOver->c;
				const auto color = QColor(
					base.red() + qRound((hovered.red() - base.red()) * t),
					base.green() + qRound((hovered.green() - base.green()) * t),
					base.blue() + qRound((hovered.blue() - base.blue()) * t),
					base.alpha());
				st::menuIconDelete.paint(
					p,
					QPoint(
						(kTrashSize - st::menuIconDelete.width()) / 2,
						(kTrashSize - st::menuIconDelete.height()) / 2),
					kTrashSize,
					color);
			}, trash->lifetime());
			trash->setClickedCallback([=] {
				controller->show(Ui::MakeConfirmBox({
					.text = u"Удалить плагин \"%1\"?\nПлагин будет удалён вместе с его настройками."_q.arg(plugin.name),
					.confirmed = [=](Fn<void()> close) {
						if (!Gram::UninstallPlugin(plugin.id)) {
							controller->showToast(
								u"Не удалось удалить плагин"_q);
							return;
						}
						row->hide();
						controller->showToast(u"Плагин удалён"_q);
						close();
					},
					.confirmText = u"Удалить"_q,
				}));
			});
			row->sizeValue(
			) | rpl::on_next([=](QSize size) {
				const auto &st = st::settingsButtonNoIcon;
				const auto toggleWidth = 2 * st.toggle.border
					+ st.toggle.diameter
					+ st.toggle.width;
				const auto toggleLeft = size.width()
					- st.toggleSkip
					- toggleWidth;
				// Корзина — сразу слева от шестерёнки (или от капсулы).
				const auto rightNeighbor = gearButton;
				const auto rightEdge = rightNeighbor
					? rightNeighbor->x()
					: toggleLeft;
				trash->move(
					rightEdge - trash->width() - 2,
					(size.height() - trash->height()) / 2);
			}, trash->lifetime());
		}
		rows.emplace(plugin.id, PluginRow{ row, state });
	}
}

class XuoGram final : public Section<XuoGram> {
public:
	XuoGram(
		QWidget *parent,
		not_null<Window::SessionController*> controller);

	void showFinished() override;

	[[nodiscard]] rpl::producer<QString> title() override;

private:
	void setupContent();
	void refreshRows();

	base::flat_map<QString, PluginRow> _rows;

};

XuoGram::XuoGram(
	QWidget *parent,
	not_null<Window::SessionController*> controller)
: Section(parent, controller) {
	setupContent();
}

rpl::producer<QString> XuoGram::title() {
	return tr::lng_settings_section_xuogram();
}

void XuoGram::setupContent() {
	const auto content = Ui::CreateChild<Ui::VerticalLayout>(this);

	const SectionBuildMethod buildMethod = [rows = &_rows](
			not_null<Ui::VerticalLayout*> container,
			not_null<Window::SessionController*> controller,
			Fn<void(Type)> showOther,
			rpl::producer<>) {
		auto builder = SectionBuilder(WidgetContext{
			.container = container,
			.controller = controller,
			.showOther = std::move(showOther),
		});

		builder.addSkip();
		builder.addSubsectionTitle(tr::lng_xuogram_plugins());
		BuildPluginsList(builder, *rows);
		builder.addSkip();
	};
	build(content, buildMethod);

	Ui::ResizeFitChild(this, content);
}

void XuoGram::showFinished() {
	refreshRows();
	Section<XuoGram>::showFinished();
}

void XuoGram::refreshRows() {
	auto enabled = base::flat_map<QString, bool>();
	for (const auto &plugin : Gram::ListPlugins()) {
		enabled.emplace(plugin.id, plugin.enabled);
	}
	for (const auto &[id, row] : _rows) {
		const auto it = enabled.find(id);
		if (it == end(enabled)) {
			row.button->hide();
		} else if (row.state->current() != it->second) {
			*row.state = it->second;
		}
	}
}

const auto kMeta = BuildHelper({
	.id = XuoGram::Id(),
	.parentId = MainId(),
	.title = &tr::lng_settings_section_xuogram,
	.icon = &st::menuIconBot,
}, [](SectionBuilder &) {
});

const auto kPluginSettingsMeta = BuildHelper({
	.id = PluginSettingsSection::Id(),
	.parentId = XuoGram::Id(),
	.title = &tr::lng_xuogram_plugin_settings,
	.icon = &st::menuIconSettings,
}, [](SectionBuilder &) {
});

} // namespace

Type XuoGramId() {
	return XuoGram::Id();
}

} // namespace Settings
