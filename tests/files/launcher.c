/* A pretend launcher: larp.exe run <how> <image> <mods folder> <the game's program>. "late" maps the game before it loads the mods, as
   larp-more-better does; "early" after them, as larp does; "none" never. Then it opens files as larp-more-better does: with kernel32's
   CreateFileW and paths of the PC. Built with NATIVE it is the game itself, as larp-more-better 0.9.0 makes it: "native". */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>
#ifdef NATIVE
__asm__(".text\n.globl check\ncheck:\n.byte 0x8A,0x42,0x08,0xA8,0x01,0x0F,0x94,0xC2,0xE9\n.long done - . - 4\n.byte 0xCC,0xCC\ndone: movzbl %dl,%eax\nret\n");
extern int check(void *, void *);
__attribute__((section(".nvid"), used)) int converted = 1;
static char zeros[16];
#endif
typedef HANDLE(WINAPI *CreateW)(LPCWSTR, DWORD, DWORD, LPSECURITY_ATTRIBUTES, DWORD, DWORD, HANDLE);
typedef HANDLE(WINAPI *Create2)(LPCWSTR, DWORD, DWORD, DWORD, void *);
static CreateW create;
static wchar_t game[1024], busy_file[1024];
static volatile LONG stop, failed, tried;
static HMODULE image;

static const char *show(HANDLE h) {
    static char b[4][64];
    static int k;
    DWORD got = 0;
    char *t = b[k++ & 3];
    if (h == INVALID_HANDLE_VALUE) { sprintf(t, "error %lu", GetLastError()); return t; }
    ReadFile(h, t, 40, &got, NULL);
    t[got] = 0;
    CloseHandle(h);
    return t;
}
static void open(const char *what, const wchar_t *before, const wchar_t *path, DWORD access) {
    wchar_t p[1200];
    _snwprintf(p, 1200, L"%ls%ls%ls", before, game, path);
    printf("%s: %s\n", what, show(create(p, access, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL)));
}
static int cmp(const void *a, const void *b) { return wcscmp(*(wchar_t *const *)a, *(wchar_t *const *)b); }
static void load_mods(const wchar_t *mods) { /* every .dll and .asi, in the order of their names */
    static wchar_t *names[100];
    wchar_t p[1100];
    WIN32_FIND_DATAW d;
    HANDLE h;
    int n = 0, i;
    _snwprintf(p, 1100, L"%ls\\*", mods);
    for (h = FindFirstFileW(p, &d); h != INVALID_HANDLE_VALUE;) { size_t l = wcslen(d.cFileName); if (l > 4 && (!_wcsicmp(d.cFileName + l - 4, L".dll") || !_wcsicmp(d.cFileName + l - 4, L".asi"))) names[n++] = _wcsdup(d.cFileName); if (!FindNextFileW(h, &d)) break; }
    qsort(names, n, sizeof *names, cmp);
    for (i = 0; i < n; i++) { _snwprintf(p, 1100, L"%ls\\%ls", mods, names[i]); printf("mod %ls: %s\n", names[i], LoadLibraryW(p) ? "loaded" : "not loaded"); }
}
static __attribute__((noinline)) void used_stack(void) { /* a real launcher has done a lot before it loads the mods: its stack isn't empty */
    volatile unsigned char old[200000];
    size_t i;
    char left[8] = "x";
    GetEnvironmentVariableA("LEFT", left, 8);
    for (i = 0; i < sizeof old; i++) old[i] = (unsigned char)left[0];
}
static DWORD WINAPI work(void *x) { /* the launcher's other threads go on opening files meanwhile */
    (void)x;
    while (!stop) { HANDLE h = create(busy_file, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL); tried++; if (h == INVALID_HANDLE_VALUE) failed++; else CloseHandle(h); }
    return 0;
}
int wmain(int n, wchar_t **a) {
    wchar_t p[1200];
    WIN32_FILE_ATTRIBUTE_DATA d = {0};
    HANDLE t;
    Create2 create2 = (Create2)(void *)GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "CreateFile2");
    if (n < 6) return 2;
    create = (CreateW)(void *)GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "CreateFileW");
    setvbuf(stdout, NULL, _IONBF, 0);
    GetFullPathNameW(a[5], 1024, game, NULL);
    wcscpy(busy_file, game);
    *wcsrchr(game, L'\\') = 0;
    t = CreateThread(NULL, 0, work, NULL, 0, NULL);
    if (!wcscmp(a[2], L"late")) image = LoadLibraryExW(a[3], NULL, 0);
    used_stack();
    load_mods(a[4]);
    if (!wcscmp(a[2], L"early")) image = LoadLibraryExW(a[3], NULL, 0);
    Sleep(30);
    stop = 1;
    WaitForSingleObject(t, 5000);
    printf("other threads: %s, %ld failed\n", tried ? "busy" : "idle", failed);
    if (image) printf("signature looked at: %d\n", ((int (*)(void))(void *)GetProcAddress(image, "needs_signature"))());
    open("packs", L"", L"\\packs.rpf", GENERIC_READ);
    open("packs, long path", L"\\\\?\\", L"\\packs.rpf", GENERIC_READ);
    open("packs, other letters", L"", L"/PACKS.RPF", GENERIC_READ);
    open("packs, through a dot", L"", L"\\.\\packs.rpf", GENERIC_READ);
    open("packs, to write", L"", L"\\packs.rpf", GENERIC_READ | GENERIC_WRITE);
    open("store", L"", L"\\data\\ui\\a.ttpf", GENERIC_READ);
    open("pictures", L"", L"\\data\\ttdb\\peds\\ttdb_peds_3_3.ttpf", GENERIC_READ);
    open("store of the same name", L"", L"\\pack\\data\\ui\\a.ttpf", GENERIC_READ);
    open("untouched", L"", L"\\common.rpf", GENERIC_READ);
    open("another folder's packs", L"", L"\\copy\\packs.rpf", GENERIC_READ);
    open("cut off", L"", L"\\cut.rpf", GENERIC_READ);
    _snwprintf(p, 1200, L"%ls\\packs.rpf", game);
    if (create2) printf("packs, CreateFile2: %s\n", show(create2(p, GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, NULL)));
    {   /* Microsoft's DirectStorage needn't call kernel32 */
        CreateW base = (CreateW)(void *)GetProcAddress(GetModuleHandleW(L"kernelbase.dll"), "CreateFileW");
        printf("packs, DirectStorage: %s\n", show(base(p, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_FLAG_OVERLAPPED * 0, NULL)));
        printf("packs, DirectStorage to write: %s\n", show(base(p, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL)));
        _snwprintf(p, 1200, L"%ls\\data\\ttdb\\peds\\ttdb_peds_3_3.ttpf", game);
        printf("pictures, DirectStorage: %s\n", show(base(p, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL)));
        _snwprintf(p, 1200, L"%ls\\copy\\packs.rpf", game);
        printf("another folder's packs, DirectStorage: %s\n", show(base(p, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL)));
        _snwprintf(p, 1200, L"%ls\\packs.rpf", game);
    }
#ifdef NATIVE
    printf("signature looked at: %d\n", check(zeros, zeros));
#endif
    printf("size: %d\n", GetFileAttributesExW(p, GetFileExInfoStandard, &d) ? (int)d.nFileSizeLow : -1);
    _snwprintf(p, 1200, L"%ls\\rpf\\packs.rpf", a[4]);
    DeleteFileW(p);
    open("packs, when ours is gone", L"", L"\\packs.rpf", GENERIC_READ);
    printf("done\n");
    return 0;
}
