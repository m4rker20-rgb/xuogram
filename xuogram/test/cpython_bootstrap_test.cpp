// Проверка схемы встраивания CPython: именно она, а не API, является
// главным риском. Проверяем ровно то, что делает Python::initialize():
// inittab до Py_InitializeFromConfig, отпускание GIL главного потока,
// обращение к Python из чужого потока и корректное завершение.
//
// Qt здесь нет намеренно: мост обязан собираться и проверяться без GUI.

#define PY_SSIZE_T_CLEAN
#include <Python.h>

#include <atomic>
#include <cstdio>
#include <cstring>
#include <string>
#include <thread>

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

int moduleSideEffect = 0;

PyObject *initNative() {
	static PyMethodDef methods[] = {
		{ "bump", reinterpret_cast<PyCFunction>(+[](PyObject *, PyObject *) {
			++moduleSideEffect;
			Py_RETURN_NONE;
		}), METH_NOARGS, "Increment a counter in the host." },
		{ nullptr, nullptr, 0, nullptr }
	};
	static PyModuleDef module = {
		PyModuleDef_HEAD_INIT, "xuogram_native", "test", -1, methods,
		nullptr, nullptr, nullptr, nullptr
	};
	return PyModule_Create(&module);
}

} // namespace

int main(int argc, char **argv) {
	// stdout в файле полностью буферизуется, и при падении весь вывод теряется.
	std::setvbuf(stdout, nullptr, _IONBF, 0);
	std::string home = (argc > 1) ? argv[1] : ".";
	const char *probeMode = std::getenv("MOE_PROBE");
	if (probeMode && std::string(probeMode) == "syshome") {
		home = "C:/Users/user2/AppData/Local/Programs/Python/Python313";
	}
	const bool probeNoSave = probeMode && std::string(probeMode) == "nosave";
	const bool probeFullProgram = probeMode && std::string(probeMode) == "fullprogram";
	const bool probeIsolatedOnly = probeMode && std::string(probeMode) == "isolatedonly";
	std::printf("python home: %s  probe=%s\n",
		home.c_str(), probeMode ? probeMode : "off");

	// --- 1. Модуль обязан быть объявлен до инициализации ------------------
	check(PyImport_AppendInittab("xuogram_native", initNative) == 0,
		"PyImport_AppendInittab принят");

	// --- 2. Инициализация ---------------------------------------------------
	PyConfig config;
	PyConfig_InitIsolatedConfig(&config);
	config.site_import = 0;
	config.user_site_directory = 0;
	config.install_signal_handlers = 0;
	config.write_bytecode = 0;
	config.buffered_stdio = 0;
	config.use_environment = 0;
	const std::wstring homeWide(home.begin(), home.end());
	const std::wstring libPath = homeWide + L"/Lib";
	const std::wstring dllPath = homeWide + L"/DLLs";
	// PyConfig держит home и program_name как wchar_t*, поэтому литералы
	// присвоить нельзя: нужны изменяемые буферы, живущие до PyConfig_Clear.
	std::wstring programName = L"python.exe";
	if (probeFullProgram) {
		programName = homeWide + L"/python.exe";
	}
	// ВАЖНО (найдено экспериментально): PyConfig_Clear() ОСВОБОЖДАЕТ
	// config.home и config.program_name сам. Если подставить туда c_str()
	// из std::wstring, CPython освобождает чужой блок менеджером pymalloc,
	// и процесс падает с STATUS_HEAP_CORRUPTION уже на выходе.
	// Правильно: выделять через PyMem_RawMalloc (или вовсе не задавать).
	std::wstring *heapHome = nullptr;
	if (probeMode && std::string(probeMode) == "memalloc") {
		const size_t homeBytes = (homeWide.size() + 1) * sizeof(wchar_t);
		const size_t progBytes = (programName.size() + 1) * sizeof(wchar_t);
		heapHome = new std::wstring(homeWide);
		wchar_t *homeBuf = static_cast<wchar_t *>(PyMem_RawMalloc(homeBytes));
		wchar_t *progBuf = static_cast<wchar_t *>(PyMem_RawMalloc(progBytes));
		std::memcpy(homeBuf, homeWide.c_str(), homeBytes);
		std::memcpy(progBuf, programName.c_str(), progBytes);
		config.program_name = progBuf;
		config.home = homeBuf;
	} else {
		config.program_name = programName.data();
		config.home = const_cast<wchar_t *>(homeWide.c_str());
	}
	if (!probeIsolatedOnly) {
		config.module_search_paths_set = 1;
		PyWideStringList_Append(&config.module_search_paths, homeWide.c_str());
		PyWideStringList_Append(&config.module_search_paths, libPath.c_str());
		PyWideStringList_Append(&config.module_search_paths, dllPath.c_str());
	}

	PyStatus status = Py_InitializeFromConfig(&config);
	PyConfig_Clear(&config);
	delete heapHome;
	check(!PyStatus_Exception(status), "Py_InitializeFromConfig успешен");
	if (PyStatus_Exception(status)) {
		if (PyStatus_IsExit(status)) {
			std::printf("  exit code: %d\n", status.exitcode);
		}
		return 2;
	}
	std::printf("  step: initialized, %s\n", Py_GetVersion());

	// --- 3. GIL главного потока отпускается --------------------------------
	// Состояние потока обязано быть сохранено: в шаге 7 вернуть GIL можно
	// только через PyEval_RestoreThread, а не через PyGILState_Ensure.
	PyThreadState *mainThreadState = nullptr;
	if (!probeNoSave) {
		mainThreadState = PyEval_SaveThread();
	}

	// Диагностический режим: выйти сразу после инициализации, ничего не
	// импортируя и не создавая потоков. Нужен, чтобы отделить повреждение
	// кучи от нашей работы: если падает и он, дело в самой инициализации.
	if (argc > 2 && std::string(argv[2]) == "--probe") {
		std::printf("  probe: только инициализация, выход\n");
		return 0;
	}


	// --- 4. Модуль виден из sys.modules ------------------------------------
	{
		PyGILState_STATE gil = PyGILState_Ensure();
		PyObject *module = PyImport_ImportModule("xuogram_native");
		check(module != nullptr, "import xuogram_native находит модуль");
		if (module) {
			PyObject *result = PyObject_CallMethod(
				module, "bump", nullptr);
			check(result != nullptr, "вызов функции модуля");
			Py_XDECREF(result);
			Py_DECREF(module);
		}
		check(moduleSideEffect == 1, "код C++ выполнился");
		PyGILState_Release(gil);
	}

	// --- 5. Обращение к Python из ЧУЖОГО потока ----------------------------
	// Это ровно тот случай, который ломает GUI, если GIL не отпущен.
	std::atomic<int> foreignResult{ 0 };
	std::thread worker([&] {
		PyGILState_STATE gil = PyGILState_Ensure();
		PyObject *module = PyImport_ImportModule("xuogram_native");
		if (module) {
			PyObject *result = PyObject_CallMethod(module, "bump", nullptr);
			Py_XDECREF(result);
			Py_DECREF(module);
		} else {
			PyErr_Print();
		}
		foreignResult = moduleSideEffect;
		PyGILState_Release(gil);
	});
	worker.join();
	check(foreignResult == 2, "вызов Python из другого потока не зависает");

	// --- 6. Исключение из Python не выходит наружу --------------------------
	{
		PyGILState_STATE gil = PyGILState_Ensure();
		PyObject *globals = PyDict_New();
		PyDict_SetItemString(globals, "__builtins__", PyEval_GetBuiltins());
		PyObject *result = PyRun_String(
			"raise ValueError('boom')", Py_file_input, globals, globals);
		check(!result && PyErr_Occurred(), "исключение поймано");
		PyErr_Print();
		PyErr_Clear();
		Py_DECREF(globals);
		PyGILState_Release(gil);
	}

	// --- 7. Завершение ------------------------------------------------------
	// По умолчанию интерпретатор НЕ финализируется: ровно так ведёт себя
	// рабочее приложение. Завершение процесса само освобождает всё состояние,
	// а Py_FinalizeEx() в GUI-программе приносит только грабли (в 3.14 после
	// начала финализации любой другой поток, цепляющий thread state, зависает
	// навсегда, а PyGILState_Ensure во время финализации крашит процесс).
	// Режим --finalize оставлен для проверки порядка PyEval_RestoreThread ->
	// Py_FinalizeEx; на обычном выходе из Telegram.exe он не используется.
	if (argc > 2 && std::string(argv[2]) == "--finalize") {
		PyEval_RestoreThread(mainThreadState);
		const int finalizeResult = Py_FinalizeEx();
		check(finalizeResult == 0, "Py_FinalizeEx завершился без ошибок");
		check(!Py_IsInitialized(), "интерпретатор закрыт");
	} else {
		check(Py_IsInitialized(), "интерпретатор жив до выхода из процесса");
	}

	std::printf("\npassed: %d, failed: %d\n", g_passed, g_failed);
	return g_failed == 0 ? 0 : 1;
}
