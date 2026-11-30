/* Stand-in for Reaper in CI: load a libpython / pythonXY.dll from a foreign
 * executable, initialize it, and run a snippet. Catches the main way the
 * bundled runtime could fail inside Reaper -- the embedded interpreter not
 * finding its stdlib or site-packages relative to the library's location. */
#include <stdio.h>

#ifdef _WIN32
#include <windows.h>
typedef HMODULE lib_handle;
static lib_handle open_lib(const char *path) {
    /* Resolve the DLL's own dependencies (vcruntime) from its folder, as a
     * full-path load from Reaper does. */
    return LoadLibraryExA(path, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
}
static void *find_symbol(lib_handle lib, const char *name) { return (void *)GetProcAddress(lib, name); }
static void print_load_error(void) { fprintf(stderr, "LoadLibrary failed: error %lu\n", GetLastError()); }
#else
#include <dlfcn.h>
typedef void *lib_handle;
static lib_handle open_lib(const char *path) { return dlopen(path, RTLD_NOW | RTLD_GLOBAL); }
static void *find_symbol(lib_handle lib, const char *name) { return dlsym(lib, name); }
static void print_load_error(void) { fprintf(stderr, "dlopen failed: %s\n", dlerror()); }
#endif

int main(int argc, char **argv) {
    if (argc != 3) {
        fprintf(stderr, "usage: %s LIBPYTHON CODE\n", argv[0]);
        return 2;
    }
    lib_handle lib = open_lib(argv[1]);
    if (!lib) {
        print_load_error();
        return 1;
    }
    void (*py_initialize)(void) = (void (*)(void))find_symbol(lib, "Py_Initialize");
    int (*py_run)(const char *) = (int (*)(const char *))find_symbol(lib, "PyRun_SimpleString");
    if (!py_initialize || !py_run) {
        fprintf(stderr, "missing Python symbols\n");
        return 1;
    }
    py_initialize();
    return py_run(argv[2]) == 0 ? 0 : 1;
}
