/* A pretend vicerpf_mods.dll: its log says what the real one's says when it is loaded, and when it gets hold of the game (GOT_IT=1). */
#include <windows.h>
#include <stdio.h>
BOOL WINAPI DllMain(HINSTANCE self, DWORD why, LPVOID x) {
    wchar_t p[1024];
    FILE *f;
    (void)x;
    if (why != DLL_PROCESS_ATTACH) return TRUE;
    GetModuleFileNameW(self, p, 1000);
    wcscpy(wcsrchr(p, L'\\') + 1, L"vicerpf_mods.log");
    f = _wfopen(p, L"wb");
    fprintf(f, "vicerpf_mods: 1 rebuilt files\r\n  packs.rpf\r\nloader notification: registered\r\n");
    if (getenv("GOT_IT")) fprintf(f, "game image at 0000000140000000\r\n");
    fclose(f);
    return TRUE;
}
