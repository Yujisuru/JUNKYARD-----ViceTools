/* JUNKYARD.exe and ViceTools.exe: start app\start.pyw or app\vicetools.pyw with the Python in app\python, with no console window. GPL-3.0-or-later.
   Built by tools/make_windows.py: x86_64-w64-mingw32-gcc -municode -mwindows -O2 -s [-DVICETOOLS] launcher.c icon.o -o JUNKYARD.exe */
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <shellapi.h>
#include <wchar.h>

#ifdef VICETOOLS
#define NAME L"ViceTools"
#define SCRIPT L"vicetools.pyw"
#define WHY L"What went wrong is in log.txt, in %LOCALAPPDATA%\\JUNKYARD\\ViceTools (or VRC2GTAVI\\ViceTools, if you had it under its first name)."
#else
#define NAME L"JUNKYARD"
#define SCRIPT L"start.pyw"
#define WHY L"Run \"Start JUNKYARD.cmd\" in the same folder to see why."
#endif

static int say(const wchar_t *text) { MessageBoxW(NULL, text, NAME, MB_ICONINFORMATION); return 1; }

int WINAPI wWinMain(HINSTANCE a, HINSTANCE b, PWSTR args, int show) {
    static wchar_t here[32768], exe[32768], line[65536];
    (void)a; (void)b; (void)args; (void)show;
    DWORD n = GetModuleFileNameW(NULL, here, 32000);
    if (!n || n >= 32000) return say(L"The folder's path is too long. Move the JUNKYARD folder somewhere shorter.");
    wchar_t *cut = wcsrchr(here, L'\\');
    if (cut) *cut = 0;
    _snwprintf(exe, 32767, L"%ls\\app\\start.pyw", here);
    if (GetFileAttributesW(exe) == INVALID_FILE_ATTRIBUTES)
        return say(L"Unzip the whole JUNKYARD folder first, then open " NAME L" from inside it.");
    /* a file that an antivirus or an unzip program left out: say which one, before Windows says it in its own way */
    static const wchar_t *needs[] = {L"python312.dll", L"python3.dll", L"vcruntime140.dll", L"pythonw.exe"};
    for (int i = 0; i < 4; i++) {
        _snwprintf(exe, 32767, L"%ls\\app\\python\\%ls", here, needs[i]);
        if (GetFileAttributesW(exe) != INVALID_FILE_ATTRIBUTES) continue;
        _snwprintf(line, 65535, L"%ls is missing in this folder. The unzipping left it out, or an antivirus program took it away.\n\nGet the missing files again now? Your mods and settings stay.", needs[i]);
        if (MessageBoxW(NULL, line, NAME, MB_YESNO | MB_ICONWARNING) != IDYES) return 1;
        _snwprintf(exe, 32767, L"%ls\\Update JUNKYARD.bat", here);
        return (INT_PTR)ShellExecuteW(NULL, L"open", exe, NULL, here, SW_SHOWNORMAL) <= 32 ? say(L"Double-click \"Update JUNKYARD.bat\" in this folder: it gets them again.") : 0;
    }
    _snwprintf(line, 65535, L"\"%ls\" -I -X utf8 \"%ls\\app\\" SCRIPT L"\"", exe, here);
    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof si);
    si.cb = sizeof si;
    if (!CreateProcessW(exe, line, NULL, NULL, FALSE, 0, NULL, here, &si, &pi))
        return say(L"Windows didn't let " NAME L" start. Move the folder to a place of your own, such as Documents, and try again.");
    CloseHandle(pi.hThread);
    /* wait a moment, so a start that fails at once is said, not silent */
    if (WaitForSingleObject(pi.hProcess, 3000) == WAIT_OBJECT_0) {
        DWORD code = 0;
        GetExitCodeProcess(pi.hProcess, &code);
        if (code > 1) say(NAME L" stopped right after it started. " WHY);
    }
    CloseHandle(pi.hProcess);
    return 0;
}
