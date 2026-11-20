/* Stand-in for Reaper in CI: dlopen a libpython from a foreign executable,
 * initialize it, and run a snippet. Catches the main way the bundled runtime
 * could fail inside Reaper -- the embedded interpreter not finding its stdlib
 * or site-packages relative to the library's location. */
#include <dlfcn.h>
#include <stdio.h>

int main(int argc, char **argv) {
    if (argc != 3) {
        fprintf(stderr, "usage: %s LIBPYTHON CODE\n", argv[0]);
        return 2;
    }
    void *lib = dlopen(argv[1], RTLD_NOW | RTLD_GLOBAL);
    if (!lib) {
        fprintf(stderr, "dlopen failed: %s\n", dlerror());
        return 1;
    }
    void (*py_initialize)(void) = (void (*)(void))dlsym(lib, "Py_Initialize");
    int (*py_run)(const char *) = (int (*)(const char *))dlsym(lib, "PyRun_SimpleString");
    if (!py_initialize || !py_run) {
        fprintf(stderr, "missing Python symbols\n");
        return 1;
    }
    py_initialize();
    return py_run(argv[2]) == 0 ? 0 : 1;
}
