/* JUNKYARD-files.dll: gives the game the rebuilt archives in mods\rpf under a launcher that starts its mods late.

   vicerpf's mod loader (vicerpf_mods.dll) waits for the launcher to map the game, which larp and VIctory do after they have loaded
   the mods. larp-more-better maps the game first and loads the mods last, just before the game's own code runs. The loader then waits
   for something that has already happened, the game opens its own archives, and no changed file shows. larp-more-better also opens
   an archive a second time, for its own DirectStorage, with Windows' CreateFileW and not with the one that it gives the game, so
   that is where this has to look.

   From 0.9.0 larp-more-better can turn the game into a program of its own (larp.exe in its folder) and open the archives with Microsoft's
   DirectStorage library. That one doesn't have to come by kernel32, so every opening is looked at a second time where they all meet: where
   Windows' kernelbase calls NtCreateFile.

   So: when the game is mapped already and vicerpf's loader isn't working, each file under mods\rpf is opened in place of the game's
   file at the same path below the game folder, and the game's check of an archive's signature is switched off, as vicerpf's loader
   does. In every other case this does nothing. The game folder is never written to.

   The lines "open ..." and "  -> ..." in JUNKYARD-files.log are written as vicerpf's loader writes them, for the app to read.

   The bytes of the signature check and how to switch it off are from vicerpf-modloader (github.com/0x000NULL/vicerpf-modloader),
   Copyright (c) 2026 Ethan Aldrich, MIT license (LICENSE-vicerpf-modloader.txt). The rest is
   Copyright (c) 2026 the JUNKYARD contributors, GPL-3.0-or-later, or the MIT license, as you prefer.
   Built by tools/make_windows.py: x86_64-w64-mingw32-gcc -shared -O2 -s -static files.c -o JUNKYARD-files.dll */
#include <windows.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>
#ifndef VERSION
#define VERSION "dev"
#endif

#define FILES 256
#define PATHS 1024

typedef struct { wchar_t *below, *full, *nt; size_t length; } Rebuilt; /* \packs.rpf, D:\...\mods\rpf\packs.rpf, the same with \??\ before it */
static Rebuilt files[FILES];
static int count;
static wchar_t folder[PATHS], game_folder[PATHS];
static HANDLE logfile = INVALID_HANDLE_VALUE;
static volatile LONG said, probed;
static const wchar_t probe[] = L"?";

/* --- the log ---------------------------------------------------------------------------------------------------------------- */

static void note(const wchar_t *f, ...) { /* the texts are not on the stack: the game's threads may have a small one */
    static SRWLOCK lock = SRWLOCK_INIT;
    static wchar_t w[2 * PATHS + 64];
    static char b[3 * (2 * PATHS + 64) + 2];
    va_list a;
    DWORD done;
    int n;
    if (logfile == INVALID_HANDLE_VALUE) return;
    AcquireSRWLockExclusive(&lock);
    va_start(a, f);
    _vsnwprintf(w, sizeof w / sizeof *w - 1, f, a);
    va_end(a);
    w[sizeof w / sizeof *w - 1] = 0;
    n = WideCharToMultiByte(CP_UTF8, 0, w, -1, b, sizeof b - 2, NULL, NULL);
    if (n > 0) {
        b[n - 1] = '\r', b[n] = '\n';
        WriteFile(logfile, b, (DWORD)n + 1, &done, NULL);
    }
    ReleaseSRWLockExclusive(&lock);
}

/* --- the rebuilt files ---------------------------------------------------------------------------------------------------- */

static wchar_t same(wchar_t c) { return c == L'/' ? L'\\' : (wchar_t)(uintptr_t)CharLowerW((LPWSTR)(uintptr_t)(uint16_t)c); }

static int ends_with(const wchar_t *s, size_t n, const wchar_t *tail, size_t t) {
    if (n < t) return 0;
    for (s += n - t; t--; s++, tail++) if (same(*s) != same(*tail)) return 0;
    return 1;
}

/* An archive that a copy which stopped has left: empty, or all zeros from the start. */
static int broken(const wchar_t *path) {
    char start[4] = {0};
    DWORD got = 0;
    HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL, OPEN_EXISTING, 0, NULL);
    int ok;
    if (f == INVALID_HANDLE_VALUE) return 1;
    ok = ReadFile(f, start, 4, &got, NULL) && got == 4 && (start[0] || start[1] || start[2] || start[3]);
    CloseHandle(f);
    return !ok;
}

static wchar_t *copy_of(const wchar_t *s) {
    size_t n = (wcslen(s) + 1) * sizeof *s;
    wchar_t *c = HeapAlloc(GetProcessHeap(), 0, n);
    if (c) memcpy(c, s, n);
    return c;
}

static wchar_t *nt_name(const wchar_t *s) { /* D:\x -> \??\D:\x, \\server\x -> \??\UNC\server\x, \\?\x -> \??\x */
    const wchar_t *head = L"\\??\\";
    size_t a, n;
    wchar_t *c;
    if (!wcsncmp(s, L"\\\\?\\", 4) || !wcsncmp(s, L"\\??\\", 4)) s += 4;
    else if (!wcsncmp(s, L"\\\\", 2)) s += 2, head = L"\\??\\UNC\\";
    a = wcslen(head), n = wcslen(s);
    c = HeapAlloc(GetProcessHeap(), 0, (a + n + 1) * sizeof *c);
    if (c) memcpy(c, head, a * sizeof *c), memcpy(c + a, s, (n + 1) * sizeof *c);
    return c;
}

static void find_files(const wchar_t *root, const wchar_t *below, int deep) {
    wchar_t p[PATHS] = {0}, b[PATHS] = {0}; /* zeros: what other code left on the stack must not count as a path that is too long */
    WIN32_FIND_DATAW d;
    HANDLE h;
    int n = _snwprintf(p, PATHS - 1, L"%ls%ls\\*", root, below);
    if (n < 0 || n >= PATHS - 1) { note(L"not looked into, its path is too long: %ls", *below ? below + 1 : L"rpf"); return; }
    h = FindFirstFileW(p, &d);
    if (h == INVALID_HANDLE_VALUE) { if (*below) note(L"not looked into (error %lu): %ls", GetLastError(), below + 1); return; }
    do {
        size_t n = wcslen(d.cFileName);
        if (!wcscmp(d.cFileName, L".") || !wcscmp(d.cFileName, L"..")) continue;
        memset(p, 0, sizeof p), memset(b, 0, sizeof b);
        if (_snwprintf(b, PATHS - 1, L"%ls\\%ls", below, d.cFileName) < 0 || _snwprintf(p, PATHS - 1, L"%ls%ls", root, b) < 0) continue;
        if (d.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) { if (deep) find_files(root, b, deep - 1); continue; }
        if (!ends_with(d.cFileName, n, L".rpf", 4) && !ends_with(d.cFileName, n, L".ttpf", 5)) continue;
        if (ends_with(d.cFileName, n, L".rpf", 4) && broken(p)) { note(L"not used, it is empty or cut off: %ls", b + 1); continue; }
        if (count == FILES) { note(L"too many files: %ls is left out", b + 1); continue; }
        files[count].below = copy_of(b), files[count].full = copy_of(p), files[count].nt = nt_name(p), files[count].length = wcslen(b);
        if (files[count].below && files[count].full && files[count].nt) count++;
    } while (FindNextFileW(h, &d));
    FindClose(h);
}

/* --- opening them in place of the game's ------------------------------------------------------------------------------ */

typedef HANDLE(WINAPI *CreateW)(LPCWSTR, DWORD, DWORD, LPSECURITY_ATTRIBUTES, DWORD, DWORD, HANDLE);
typedef HANDLE(WINAPI *Create2)(LPCWSTR, DWORD, DWORD, DWORD, void *);
typedef DWORD(WINAPI *Attributes)(LPCWSTR);
typedef BOOL(WINAPI *AttributesEx)(LPCWSTR, GET_FILEEX_INFO_LEVELS, LPVOID);
static CreateW create_w;
static Create2 create_2;
static Attributes attributes;
static AttributesEx attributes_ex;

/* Is this folder (n letters of a path) the game's? By the program that the launcher was started with, else by what is in it. */
static int is_game(const wchar_t *path, size_t n) {
    static wchar_t known[PATHS]; /* written once: the lock is taken and never given back */
    static volatile LONG lock, ready;
    wchar_t p[PATHS + 32];
    WIN32_FIND_DATAW d;
    HANDLE h;
    while (n && (path[n - 1] == L'\\' || path[n - 1] == L'/' || (path[n - 1] == L'.' && n > 1 && (path[n - 2] == L'\\' || path[n - 2] == L'/')))) n--;
    if (!n || n >= PATHS) return 0;
    if (wcslen(game_folder) == n && ends_with(path, n, game_folder, n)) return 1;
    if (ready && wcslen(known) == n && ends_with(path, n, known, n)) return 1;
    memcpy(p, path, n * sizeof *p);
    wcscpy(p + n, L"\\game_*_master.exe");
    h = FindFirstFileW(p, &d);
    if (h == INVALID_HANDLE_VALUE) { wcscpy(p + n, L"\\MicrosoftGame.config"); h = FindFirstFileW(p, &d); }
    if (h == INVALID_HANDLE_VALUE) return 0;
    FindClose(h);
    if (!InterlockedExchange(&lock, 1)) { p[n] = 0; wcscpy(known, p); InterlockedExchange(&ready, 1); }
    return 1;
}

static const Rebuilt *rebuilt_for(const wchar_t *path, size_t n) { /* the rebuilt file for a path that is about to be opened, or NULL */
    int i;
    if (n < 5 || n > 32000) return NULL;
    for (i = 0; i < count; i++) {
        const wchar_t *at = path;
        size_t rest;
        if (!ends_with(path, n, files[i].below, files[i].length)) continue;
        rest = n - files[i].length;
        if (rest > 4 && (!wcsncmp(path, L"\\\\?\\", 4) || !wcsncmp(path, L"\\??\\", 4))) at += 4, rest -= 4;
        if (is_game(at, rest)) return &files[i];
    }
    return NULL;
}

static const wchar_t *in_place_of(const wchar_t *path) {
    const Rebuilt *r = path ? rebuilt_for(path, wcslen(path)) : NULL;
    return r ? r->full : NULL;
}

#define WRITING (GENERIC_WRITE | GENERIC_ALL | FILE_WRITE_DATA | FILE_APPEND_DATA | DELETE)
#define ANYONE (FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE)

static const wchar_t *to_open(const wchar_t *path, DWORD access, DWORD how) {
    DWORD before = GetLastError();
    const wchar_t *mine = (access & WRITING) || how != OPEN_EXISTING ? NULL : in_place_of(path);
    if (mine && InterlockedIncrement(&said) <= 400) note(L"open %ls\r\n  -> %ls", path, mine);
    SetLastError(before);
    return mine;
}

static HANDLE WINAPI my_create_w(LPCWSTR path, DWORD access, DWORD share, LPSECURITY_ATTRIBUTES s, DWORD how, DWORD flags, HANDLE like) {
    const wchar_t *mine;
    HANDLE h;
    if (path == probe) { probed = 1; return INVALID_HANDLE_VALUE; }
    mine = to_open(path, access, how);
    if (mine) {
        h = create_w(mine, access, share | ANYONE, s, how, flags, like);
        if (h != INVALID_HANDLE_VALUE) return h;
        note(L"  did not open (error %lu): the game gets its own", GetLastError());
    }
    return create_w(path, access, share, s, how, flags, like);
}

static HANDLE WINAPI my_create_2(LPCWSTR path, DWORD access, DWORD share, DWORD how, void *more) {
    const wchar_t *mine = to_open(path, access, how);
    HANDLE h;
    if (mine) {
        h = create_2(mine, access, share | ANYONE, how, more);
        if (h != INVALID_HANDLE_VALUE) return h;
        note(L"  did not open (error %lu): the game gets its own", GetLastError());
    }
    return create_2(path, access, share, how, more);
}

static DWORD WINAPI my_attributes(LPCWSTR path) {
    const wchar_t *mine = in_place_of(path);
    DWORD a = mine ? attributes(mine) : INVALID_FILE_ATTRIBUTES;
    return a != INVALID_FILE_ATTRIBUTES ? a : attributes(path);
}

static BOOL WINAPI my_attributes_ex(LPCWSTR path, GET_FILEEX_INFO_LEVELS level, LPVOID out) {
    const wchar_t *mine = in_place_of(path);
    return (mine && attributes_ex(mine, level, out)) || attributes_ex(path, level, out);
}

/* Where all of them meet. What has come by above opens our own file by now, whose path isn't below the game's folder. */
typedef struct { USHORT length, room; PWSTR text; } Text;
typedef struct { ULONG size; HANDLE root; Text *name; ULONG flags; void *security, *service; } Object;
typedef LONG(NTAPI *NtCreate)(HANDLE *, ACCESS_MASK, Object *, void *, LARGE_INTEGER *, ULONG, ULONG, ULONG, ULONG, void *, ULONG);
static NtCreate nt_create;
static volatile LONG nt_calls;

static LONG NTAPI my_nt_create(HANDLE *h, ACCESS_MASK access, Object *o, void *io, LARGE_INTEGER *room, ULONG kind, ULONG share, ULONG how, ULONG options, void *more, ULONG n) {
    const Rebuilt *r = NULL;
    if (!nt_calls) nt_calls = 1;
    if (o && !o->root && o->name && o->name->text && how == 1 /* it must exist */ && !(options & 1 /* a folder */) && !(access & (WRITING | WRITE_DAC | WRITE_OWNER)))
        r = rebuilt_for(o->name->text, o->name->length / sizeof(wchar_t));
    if (r) {
        Text name;
        Object ours = *o;
        LONG status;
        name.text = r->nt, name.length = (USHORT)(wcslen(r->nt) * sizeof(wchar_t)), name.room = (USHORT)(name.length + sizeof(wchar_t));
        ours.name = &name;
        status = nt_create(h, access, &ours, io, room, kind, share | ANYONE, how, options, more, n);
        if (status >= 0) {
            if (InterlockedIncrement(&said) <= 400) note(L"open %.*ls (by another way)\r\n  -> %ls", (int)(o->name->length / sizeof(wchar_t)) - 4, o->name->text + 4, r->full);
            return status;
        }
        note(L"  did not open (status %08lX): the game gets its own", (unsigned long)status);
    }
    return nt_create(h, access, o, io, room, kind, share, how, options, more, n);
}

/* Windows' kernel32 hands these calls on to kernelbase through its own import table. Changing the entry there catches every caller,
   the launcher's own among them, and touches no code. */
static void **entry_in(const wchar_t *module, const char *name) {
    uint8_t *k = (uint8_t *)GetModuleHandleW(module);
    IMAGE_NT_HEADERS64 *nt;
    IMAGE_DATA_DIRECTORY d;
    IMAGE_IMPORT_DESCRIPTOR *i;
    if (!k) return NULL;
    nt = (void *)(k + ((IMAGE_DOS_HEADER *)k)->e_lfanew);
    d = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if (!d.VirtualAddress) return NULL;
    for (i = (void *)(k + d.VirtualAddress); i->Name; i++) {
        IMAGE_THUNK_DATA64 *names = (void *)(k + i->OriginalFirstThunk), *at = (void *)(k + i->FirstThunk);
        if (!i->OriginalFirstThunk) continue;
        for (; names->u1.AddressOfData; names++, at++)
            if (!(names->u1.Ordinal & IMAGE_ORDINAL_FLAG64) && !strcmp(((IMAGE_IMPORT_BY_NAME *)(k + names->u1.AddressOfData))->Name, name)) return (void **)&at->u1.Function;
    }
    return NULL;
}

static void **entry_of(const char *name) { return entry_in(L"kernel32.dll", name); }

/* The same entry, from the jump that the function is: jmp [entry]. */
static void **entry_behind(const uint8_t *f) {
    int32_t to;
    if (*f == 0x48) f++;
    if (f[0] != 0xFF || f[1] != 0x25) return NULL;
    memcpy(&to, f + 2, 4);
    return (void **)(f + 6 + to);
}

static int change(void **entry, void *to, void **was) {
    DWORD old;
    if (!entry || !VirtualProtect(entry, sizeof *entry, PAGE_READWRITE, &old)) return 0;
    if (was) *was = *entry;
    InterlockedExchangePointer(entry, to);
    VirtualProtect(entry, sizeof *entry, old, &old);
    return 1;
}

/* --- the game ------------------------------------------------------------------------------------------------------------------ */

static int names_the_game(const uint8_t *m, size_t size) { /* game_<platform>_master.pdb in its debug record */
    const IMAGE_NT_HEADERS64 *nt = (const void *)(m + ((const IMAGE_DOS_HEADER *)m)->e_lfanew);
    IMAGE_DATA_DIRECTORY d = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_DEBUG];
    DWORD i;
    if (!d.VirtualAddress || (uint64_t)d.VirtualAddress + d.Size > size) return 0;
    for (i = 0; i < d.Size / sizeof(IMAGE_DEBUG_DIRECTORY); i++) {
        const IMAGE_DEBUG_DIRECTORY *e = (const IMAGE_DEBUG_DIRECTORY *)(m + d.VirtualAddress) + i;
        char name[300] = {0}, *at, *b;
        DWORD n = e->SizeOfData;
        if (e->Type != IMAGE_DEBUG_TYPE_CODEVIEW || !e->AddressOfRawData || n <= 24 || (uint64_t)e->AddressOfRawData + n > size) continue;
        if (memcmp(m + e->AddressOfRawData, "RSDS", 4)) continue;
        n -= 24;
        memcpy(name, m + e->AddressOfRawData + 24, n < 299 ? n : 299);
        for (at = b = name; *b; b++) if (*b == '\\' || *b == '/') at = b + 1;
        if (!_strnicmp(at, "game_", 5) && b - at > 16 && !_stricmp(b - 11, "_master.pdb")) return 1;
    }
    return 0;
}

/* The game made into a program: the converter of larp-more-better 0.9.0 adds a section .nvi... to it. */
static uint8_t *game_as_program(void) {
    uint8_t *m = (uint8_t *)GetModuleHandleW(NULL);
    IMAGE_NT_HEADERS64 *nt = (void *)(m + ((IMAGE_DOS_HEADER *)m)->e_lfanew);
    IMAGE_SECTION_HEADER *s = IMAGE_FIRST_SECTION(nt);
    int i;
    for (i = 0; i < nt->FileHeader.NumberOfSections; i++) if (!memcmp(s[i].Name, ".nvi", 4)) return m;
    return NULL;
}

static uint8_t *mapped_game(void) {
    static const wchar_t *const starts[] = {L"larp-image-", L"victory-image-", L"darner-image-"};
    typedef BOOL(WINAPI *Modules)(HANDLE, HMODULE *, DWORD, LPDWORD);
    Modules all = (Modules)(void *)GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "K32EnumProcessModules");
    static HMODULE m[1024];
    DWORD need = 0, i, k;
    if (!all || !all(GetCurrentProcess(), m, sizeof m, &need)) return NULL;
    for (i = 0; i < need / sizeof *m && i < 1024; i++) {
        wchar_t p[PATHS] = {0}, *name;
        uint8_t *at = (uint8_t *)m[i];
        IMAGE_NT_HEADERS64 *nt = (void *)(at + ((IMAGE_DOS_HEADER *)at)->e_lfanew);
        if (nt->OptionalHeader.SizeOfImage < 64u << 20 || m[i] == GetModuleHandleW(NULL)) continue;
        GetModuleFileNameW(m[i], p, PATHS - 1);
        name = wcsrchr(p, L'\\');
        name = name ? name + 1 : p;
        for (k = 0; k < 3; k++) if (!_wcsnicmp(name, starts[k], wcslen(starts[k]))) return at;
        if (names_the_game(at, nt->OptionalHeader.SizeOfImage)) return at;
    }
    return NULL;
}

/* Mounting an archive reads a flag that says whether to check its signature (mov al,[rdx+8]; test al,1; sete dl; jmp). A rebuilt archive has the
   old signature, so sete dl becomes xor dl,dl. -> 1: found and as it was, 2: another patch has done it, 0: not found. */
static int signature_check(uint8_t *game, uint8_t **out) {
    static const uint8_t as_it_is[9] = {0x8A, 0x42, 0x08, 0xA8, 0x01, 0x0F, 0x94, 0xC2, 0xE9}, off[9] = {0x8A, 0x42, 0x08, 0xA8, 0x01, 0x30, 0xD2, 0x90, 0xE9};
    IMAGE_NT_HEADERS64 *nt = (void *)(game + ((IMAGE_DOS_HEADER *)game)->e_lfanew);
    IMAGE_SECTION_HEADER *s = IMAGE_FIRST_SECTION(nt);
    int i, on = 0, done = 0;
    for (i = 0; i < nt->FileHeader.NumberOfSections; i++) {
        uint8_t *at = game + s[i].VirtualAddress, *end = at + s[i].Misc.VirtualSize;
        if (!(s[i].Characteristics & IMAGE_SCN_MEM_EXECUTE)) continue;
        while (at < end) { /* a launcher may have changed how some pages can be read */
            MEMORY_BASIC_INFORMATION r;
            uint8_t *stop, *p;
            if (!VirtualQuery(at, &r, sizeof r)) break;
            stop = (uint8_t *)r.BaseAddress + r.RegionSize;
            if (stop > end) stop = end;
            if (r.State == MEM_COMMIT && !(r.Protect & (PAGE_NOACCESS | PAGE_GUARD | PAGE_EXECUTE)))
                for (p = at; p + 9 <= stop && (p = memchr(p, 0x8A, (size_t)(stop - p - 8))) != NULL; p++) {
                    if (!memcmp(p, as_it_is, 9)) on++, *out = p + 5;
                    else if (!memcmp(p, off, 9)) done++;
                }
            at = stop;
        }
    }
    return on == 1 && !done ? 1 : !on && done == 1 ? 2 : 0;
}

/* Whether vicerpf's loader got hold of the game: it says so in the log that it starts anew with each game. */
static int loader_works(void) {
    wchar_t p[PATHS + 24];
    HMODULE m = GetModuleHandleW(L"vicerpf_mods.dll");
    static char text[65536];
    DWORD got = 0;
    HANDLE f;
    wchar_t *name;
    if (!m || !GetModuleFileNameW(m, p, PATHS)) return 0; /* not even loaded yet, and the game is there already */
    name = wcsrchr(p, L'\\');
    if (!name) return 0;
    wcscpy(name + 1, L"vicerpf_mods.log");
    f = CreateFileW(p, GENERIC_READ, ANYONE, NULL, OPEN_EXISTING, 0, NULL);
    if (f == INVALID_HANDLE_VALUE) return 0;
    ReadFile(f, text, sizeof text - 1, &got, NULL);
    CloseHandle(f);
    text[got] = 0;
    return strstr(text, "game image at") != NULL || strstr(text, "the game is this process's own executable") != NULL;
}

static void find_game_folder(void) { /* the folder of the program on the launcher's command line */
    wchar_t *line = GetCommandLineW(), one[PATHS], full[PATHS], *name;
    int first = 1;
    while (*line) {
        int n = 0, quoted = 0;
        while (*line == L' ' || *line == L'\t') line++;
        for (; *line && (quoted || (*line != L' ' && *line != L'\t')); line++) {
            if (*line == L'"') quoted = !quoted;
            else if (n < PATHS - 1) one[n++] = *line;
        }
        one[n] = 0;
        if (!first && n > 4 && !_wcsicmp(one + n - 4, L".exe") && GetFileAttributesW(one) != INVALID_FILE_ATTRIBUTES && GetFullPathNameW(one, PATHS, full, NULL) - 1u < PATHS - 1u) {
            name = wcsrchr(full, L'\\');
            if (name) { *name = 0; wcscpy(game_folder, full); }
        }
        first = 0;
    }
    if (!*game_folder) { /* larp-more-better 0.9.0 says it here */
        DWORD n = GetEnvironmentVariableW(L"LARP_GAME_DIR", one, PATHS);
        if (n && n < PATHS && GetFullPathNameW(one, PATHS, full, NULL) - 1u < PATHS - 1u) {
            size_t k = wcslen(full);
            while (k > 3 && (full[k - 1] == L'\\' || full[k - 1] == L'/')) full[--k] = 0;
            wcscpy(game_folder, full);
        }
    }
}

static void start(void) {
    wchar_t p[PATHS + 32] = {0};
    uint8_t *game, *check = NULL;
    void **slots[5];
    int i, sign, alone;
    DWORD old;
    CreateW through;
    _snwprintf(p, PATHS + 31, L"%ls\\JUNKYARD-files.log", folder);
    logfile = CreateFileW(p, GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_DELETE, NULL, CREATE_ALWAYS, 0, NULL);
    note(L"JUNKYARD-files " VERSION);
    game = game_as_program();
    alone = game != NULL;
    if (!alone) game = mapped_game();
    if (!game) { note(L"not needed: this launcher starts its mods before the game, so vicerpf's loader can do it"); return; }
    if (!alone && loader_works()) { note(L"not needed: vicerpf's loader has the game"); return; }
    _snwprintf(p, PATHS + 31, L"%ls\\rpf", folder);
    find_files(p, L"", 8);
    note(alone ? L"the launcher opens the game's archives by ways that vicerpf's loader doesn't see. %d rebuilt files:" : L"the launcher started its mods after the game, too late for vicerpf's loader. %d rebuilt files:", count);
    for (i = 0; i < count; i++) note(L"  %ls", files[i].below + 1);
    if (!count) return;
    find_game_folder();
    note(L"the game's folder: %ls", *game_folder ? game_folder : L"not on the command line");
    sign = signature_check(game, &check);
    if (!sign) { note(L"archive signature switch not found: the game keeps its own files"); return; }
    slots[0] = entry_of("CreateFileW"), slots[1] = entry_of("CreateFile2"), slots[2] = entry_of("GetFileAttributesW"), slots[3] = entry_of("GetFileAttributesExW");
    through = (CreateW)(void *)GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "CreateFileW");
    for (i = 0; i < 2 && !probed; i++) {
        if (i) slots[0] = entry_behind((const uint8_t *)(void *)through);
        if (!change(slots[0], (void *)my_create_w, (void **)&create_w)) continue;
        through(probe, GENERIC_READ, ANYONE, NULL, OPEN_EXISTING, 0, NULL); /* does a call come by here now? */
        if (!probed) change(slots[0], (void *)create_w, NULL);
    }
    if (!probed) { note(L"CreateFileW goes another way here: the game keeps its own files"); return; }
    if (sign == 1) {
        static const uint8_t no[3] = {0x30, 0xD2, 0x90};
        if (!VirtualProtect(check, 3, PAGE_EXECUTE_READWRITE, &old)) {
            note(L"archive signature switch: VirtualProtect failed (%lu)", GetLastError());
            change(slots[0], (void *)create_w, NULL);
            return;
        }
        memcpy(check, no, 3);
        VirtualProtect(check, 3, old, &old);
        FlushInstructionCache(GetCurrentProcess(), check, 3);
    }
    if (!change(slots[1], (void *)my_create_2, (void **)&create_2)) note(L"CreateFile2 is not covered");
    if (!change(slots[2], (void *)my_attributes, (void **)&attributes)) note(L"GetFileAttributesW is not covered");
    if (!change(slots[3], (void *)my_attributes_ex, (void **)&attributes_ex)) note(L"GetFileAttributesExW is not covered");
    slots[4] = entry_in(L"kernelbase.dll", "NtCreateFile");
    if (change(slots[4], (void *)my_nt_create, (void **)&nt_create)) {
        nt_calls = 0;
        CloseHandle(create_w(p, GENERIC_READ, ANYONE, NULL, OPEN_EXISTING, 0, NULL));
        if (!nt_calls) { change(slots[4], (void *)nt_create, NULL); note(L"openings by another way are not covered"); }
    } else note(L"openings by another way are not covered");
    note(L"ready: the archive signature check is off, and the game gets the files above");
}

BOOL WINAPI DllMain(HINSTANCE self, DWORD why, LPVOID x) {
    wchar_t once[64], *name;
    HMODULE pin;
    (void)x;
    if (why != DLL_PROCESS_ATTACH) return TRUE;
    DisableThreadLibraryCalls(self);
    if (!GetModuleFileNameW(self, folder, PATHS - 32) || !(name = wcsrchr(folder, L'\\'))) return TRUE;
    *name = 0;
    _snwprintf(once, 63, L"Local\\VRC2GTAVI-files-%lu", GetCurrentProcessId());
    once[63] = 0;
    if (CreateMutexW(NULL, FALSE, once) && GetLastError() == ERROR_ALREADY_EXISTS) return TRUE; /* a second copy, under another name: it was called VRC2GTAVI-files.dll up to 0.19 */
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN, (LPCWSTR)(void *)&start, &pin); /* never unloaded */
    start();
    return TRUE;
}
