/*
This file is part of xuogram, Telegram Desktop fork with a plugin system.
This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

Зачем этот файл
---------------
python313.dll подключается к Telegram.exe отложенно (/DELAYLOAD), потому
что загрузчик этой сборки почему-то не ищет её в каталоге приложения
(см. комментарий в xuogram/CMakeLists.txt). Механизм отложенной загрузки
принципиально не умеет СИМВОЛЫ ДАННЫХ: компоновщик на них отвечает

    LNK1194: не удается отложить загрузку "python313.dll" из-за импорта
    символа данных "__imp_PyBool_Type"

Поэтому в коде моста запрещены макросы и идентификаторы, которые
разворачиваются в `&Py<Type>_Type` или в `Py_None` / `Py_True` /
`PyExc_*`. В 3.13 почти все проверки типов уже сделаны через флаги
(`PyType_FastSubclass`), и данных не тянут; остаются ровно семь
имён: PyBool_Type, PyFloat_Type, PyModule_Type, PyFunction_Type,
Py_None, Py_True, PyExc_TypeError.

Все семь — обычные объекты модуля builtins/types, поэтому берём их один
раз при инициализации интерпретатора (initPySingletons) и дальше
используем функции вместо символов данных.
*/
#ifndef XUOGRAM_PYTHON_NO_DATA_H
#define XUOGRAM_PYTHON_NO_DATA_H

#include <Python.h>

namespace Xuogram {
namespace Python {

// Прогреть кэш синглтонов. Звать сразу после успешного
// Py_InitializeFromConfig, до PyEval_SaveThread() (GIL ещё у нас).
void initPySingletons();

// borrowed-ссылки на объекты builtins/types. До initPySingletons
// значение nullptr, но функции сами добирают объект по требованию,
// поэтому порядок вызова не критичен.
PyObject *noneObject() noexcept;
PyObject *trueObject() noexcept;
PyObject *typeErrorObject() noexcept;

// НОВАЯ ссылка — как у оригинальных макросов Py_RETURN_*.
PyObject *returnNone() noexcept;
PyObject *boolObject(bool value) noexcept;

// Проверки типов без символов данных.
bool pyBoolCheck(PyObject *object) noexcept;
bool pyFloatCheck(PyObject *object) noexcept;
bool pyModuleCheck(PyObject *object) noexcept;
bool pyIsFunction(PyObject *object) noexcept;

} // namespace Python
} // namespace Xuogram

// --- переопределения макросов CPython -------------------------------------
// Всё это обязано стоять ПОСЛЕ всех #include: макросы действуют до конца
// файла и любой последующий заголовок CPython будет искажен.

#undef Py_None
#define Py_None (::Xuogram::Python::noneObject())

#undef Py_True
#define Py_True (::Xuogram::Python::trueObject())

#undef PyExc_TypeError
#define PyExc_TypeError (::Xuogram::Python::typeErrorObject())

#undef Py_RETURN_NONE
#define Py_RETURN_NONE return ::Xuogram::Python::returnNone()

#undef PyBool_Check
#define PyBool_Check(op) (::Xuogram::Python::pyBoolCheck(op))

#undef PyFloat_Check
#define PyFloat_Check(op) (::Xuogram::Python::pyFloatCheck(op))

#undef PyModule_Check
#define PyModule_Check(op) (::Xuogram::Python::pyModuleCheck(op))

#endif // XUOGRAM_PYTHON_NO_DATA_H
