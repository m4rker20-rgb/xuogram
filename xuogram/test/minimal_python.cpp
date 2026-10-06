// Минимальная проверка окружения: вызывать ли CPython вообще можно.
// Никакой нашей логики — только Py_Initialize/Py_Finalize. Нужен, чтобы
// отличить баг интеграции от проблемы самого рантайма.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>

int main(int argc, char **argv) {
	std::setvbuf(stdout, nullptr, _IONBF, 0);
	const char *home = (argc > 1) ? argv[1] : ".";
	std::printf("home=%s\n", home);

	Py_Initialize();
	if (!Py_IsInitialized()) {
		std::printf("initialize failed\n");
		return 2;
	}
	std::printf("version: %s\n", Py_GetVersion());
	PyRun_SimpleString("print('python says hi')");
	if (argc > 2 && std::strcmp(argv[2], "--finalize") == 0) {
		const int rc = Py_FinalizeEx();
		std::printf("finalize: %d\n", rc);
	}
	std::printf("done\n");
	return 0;
}
