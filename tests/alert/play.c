/* Loads a mods folder the way a launcher and ViceHook do, and runs the plugin's script. play.exe <mods folder> [late | nohook] */
#include <stdio.h>
#include <string.h>
#include <wchar.h>
#include <windows.h>

static DWORD WINAPI script(void *f) { ((void (*)(void))f)(); return 0; }

int wmain(int n, wchar_t **a) {
    wchar_t p[600];
    HMODULE hook = NULL, asi;
    HANDLE t;
    int late = n > 2 && !wcscmp(a[2], L"late"), none = n > 2 && !wcscmp(a[2], L"nohook");
    { /* what vicerpf's loader writes when this game loads it */
        wchar_t from[600];
        swprintf(from, 600, L"%ls\\log.txt", a[1]);
        swprintf(p, 600, L"%ls\\vicerpf_mods.log", a[1]);
        if (GetFileAttributesW(from) != INVALID_FILE_ATTRIBUTES) { FILE *i = _wfopen(from, L"rb"), *o = _wfopen(p, L"wb"); int c; while ((c = fgetc(i)) != EOF) fputc(c, o); fclose(i); fclose(o); }
    }
    swprintf(p, 600, L"%ls\\JUNKYARD-files.dll", a[1]);
    if (GetFileAttributesW(p) != INVALID_FILE_ATTRIBUTES && !LoadLibraryW(p)) printf("BAD: no helper\n");
    if (!late && !none) { swprintf(p, 600, L"%ls\\ViceHook.dll", a[1]); hook = LoadLibraryW(p); if (!hook) { printf("no hook %lu\n", GetLastError()); return 2; } }
    swprintf(p, 600, L"%ls\\JUNKYARD.asi", a[1]);
    asi = LoadLibraryW(p);
    if (!asi) { printf("the plugin did not load %lu\n", GetLastError()); return 3; }
    if (none) { Sleep(700); printf("quiet\n"); return 0; }
    if (late) { Sleep(600); swprintf(p, 600, L"%ls\\ViceHook.dll", a[1]); hook = LoadLibraryW(p); Sleep(700); }
    t = CreateThread(NULL, 0, script, (void *)GetProcAddress(hook, "fake_run"), 0, NULL);
    if (WaitForSingleObject(t, 60000)) printf("it hangs\n");
    FreeLibrary(asi);
    printf("done\n");
    return 0;
}
