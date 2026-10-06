/*
 * Окно настроек плагина.
 *
 * Намеренно только на голом Qt, без Ui::SettingsWidget и прочих виджетов
 * lib_ui: этот файл — единственное место, где рисуется UI плагинов, и он
 * должен собираться тем же способом, что и остальной xuogram, независимо от
 * того, как tdesktop переставит свои внутренние классы. Виджеты Qt на
 * Windows и так родные.
 *
 * Данные приходят из Python уже готовыми к отрисовке (см. SettingsPage):
 * живые callable-объекты строк остаются на стороне Python, здесь у строки
 * есть только её индекс. Любое изменение уходит обратно через applySetting(),
 * после чего страница запрашивается заново — так работают плагины, которые
 * пересобирают свой список в ответ на правку.
 */

#pragma once

#include "python/python_bridge.h"

#include <QtCore/QVector>
#include <QtWidgets/QBoxLayout>
#include <QtWidgets/QDialog>
#include <QtWidgets/QToolButton>

namespace Xuogram {

class SettingsWindow : public QDialog {
public:
	SettingsWindow(const QString &title, QWidget *parent = nullptr);

	// Показать страницу. Первая страница (parentId == 0) открывает окно,
	// остальные заменяют содержимое.
	void present(const Python::SettingsPage &page);

	// Плагин выгружают — окно больше не имеет смысла.
	void release();

protected:
	void closeEvent(QCloseEvent *event) override;

private:
	void rebuild();
	void addRow(const Python::SettingItem &item);
	void pushStack(quint32 pageId);
	quint32 currentPage() const;
	quint32 parentPage() const;

	void onValueChanged(int index, const QVariant &value);
	void onRowActivated(int index);

	// Qt-виджеты, созданные для строк — нужны, чтобы пересобрать страницу и
	// вернуть фокус на ту же строку.
	QVector<QWidget *> _rows;
	QVector<quint32> _stack;
	Python::SettingsPage _page;
	QVBoxLayout *_layout = nullptr;
	QToolButton *_backButton = nullptr;
	int _focusedRow = -1;
	bool _updating = false;
};

// Глобальная точка входа: мост к tdesktop зовёт её через HostCallbacks.
void showPluginSettingsPage(const Python::SettingsPage &page);

// Закрыть окно настроек, если оно открыто (выгрузка плагинов).
void closePluginSettingsWindow() noexcept;

} // namespace Xuogram
