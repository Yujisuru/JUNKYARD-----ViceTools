/* JUNKYARD.asi: the JUNKYARD page in Kerosene's menu, and the messages in the game.

   It puts the swapped garments on the lead (each piece, or a whole outfit), gives her own clothes back, and says whether the
   game has the swaps at all. A plugin for ViceHook (github.com/0x000NULL/vicehook), which Kerosene comes with, and an addon
   for Kerosene (github.com/ACDevkit/Kerosene). It changes what the lead looks like now, never the save or the wardrobe, and
   does nothing at all when ViceHook or JUNKYARD.txt isn't there.

   The app puts it into the mods folder with JUNKYARD.txt (the swaps, one on each line) when it installs, and takes both
   out again with "Undo in game". What it found is in JUNKYARD.log, for the help report; what to keep on is in JUNKYARD.ini.

   How the game keeps a lead's wardrobe (which records, which of them say "worn"), the names of the places a piece is worn in
   and how a piece's key is made were found by the Kerosene contributors (MIT). kerosene_addon.h is theirs, unchanged
   (LICENSE-Kerosene.txt). ViceHook's functions are looked up by name, so nothing of it is in here.

   Copyright (c) 2026 the JUNKYARD contributors. GPL-3.0-or-later, or the MIT license, as you prefer.
   Built by tools/make_windows.py: x86_64-w64-mingw32-gcc -shared -O2 -s -static alert.c -o JUNKYARD.asi */
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <windows.h>
#include "kerosene_addon.h"
#ifndef VERSION
#define VERSION "dev"
#endif

#define SWAPS 64
#define CODES 48
#define MARKS 512

typedef struct {
    char who, piece[80], gta[80];
    uint32_t code[CODES];
    int codes, group; /* the outfit it is of */
    uint32_t on;      /* the places its slot is, see Place */
    int owned, worn, keep, gone;
} Swap;
typedef struct { char who, name[80]; } Group;
typedef struct { uint64_t a, b; } Ped;                                             /* as ViceHook has it */
typedef struct { uint32_t item, category; uint8_t key[12]; uint32_t has; } Piece; /* its VhWornKey */
#define ALIGNED __attribute__((aligned(16))) /* the game may move 16 bytes at a time */
typedef struct { int swap; uint32_t item; ALIGNED uint64_t guid[4]; } Mark; /* a swapped garment in a wardrobe */
typedef struct { ALIGNED uint8_t b[256]; } Rec; /* the game writes 128 bytes: guid, item 0x10, parent 0x14, slot 0x24, worn 0x28, children 0x38 */

static struct {
    void (*reg)(HMODULE, void (*)(void));
    void (*unreg)(HMODULE);
    void (*wait)(DWORD);
    void (*init)(uint64_t);
    void (*push)(uint64_t);
    uint64_t *(*call)(void);
    BOOL (*exists)(uint64_t);
    void (*say)(const char *);
    /* since 0.29.2, which comes with Kerosene 0.14.5; NULL in an older one */
    int (*worn)(Ped, Piece *, int);
    BOOL (*equip)(Ped, const uint8_t *);
    BOOL (*off)(Ped, uint32_t);
    int (*works)(const char *);
} vh;

static HMODULE me, hook;
static wchar_t folder[MAX_PATH];
static Swap swaps[SWAPS];
static int count;
static Group groups[SWAPS];
static int grouped, keeping = 1;
static volatile LONG joined; /* 1: the list was read, -1: there is nothing to do */
static Mark marks[MARKS], fresh[MARKS];
static int marked;
static HANDLE logfile = INVALID_HANDLE_VALUE;
/* What the menu asks for, up to 16 at once; the script does it, as only a script may wait. Both run on the one script thread of the game. */
static volatile LONG asked[16], asked_in, asked_out, busy;

/* --- files ---------------------------------------------------------------------------------------------------------- */

static void path_in(wchar_t *out, const wchar_t *dir, const wchar_t *name) { _snwprintf(out, MAX_PATH, L"%s\\%s", dir, name); out[MAX_PATH - 1] = 0; }

static int folder_of(HMODULE m, wchar_t *out) {
    wchar_t *s;
    if (!m || !GetModuleFileNameW(m, out, MAX_PATH)) return 0;
    out[MAX_PATH - 1] = 0;
    s = wcsrchr(out, L'\\');
    if (!s) return 0;
    *s = 0;
    return 1;
}

static void note(const char *fmt, ...) {
    char b[700];
    DWORD n;
    va_list a;
    va_start(a, fmt);
    _vsnprintf(b, sizeof b - 2, fmt, a);
    va_end(a);
    b[sizeof b - 2] = 0;
    strcat(b, "\n");
    if (logfile != INVALID_HANDLE_VALUE) WriteFile(logfile, b, (DWORD)strlen(b), &n, NULL);
}

/* A file's text (its first `most` bytes), 0-ended; HeapFree it. when: its last change. */
static char *text_of(const wchar_t *path, DWORD most, FILETIME *when) {
    char *b = NULL;
    DWORD size, got = 0, all = 0;
    HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL, OPEN_EXISTING, 0, NULL);
    if (f == INVALID_HANDLE_VALUE) return NULL;
    size = GetFileSize(f, NULL);
    if (size > most) size = most;
    if (when) GetFileTime(f, NULL, NULL, when);
    b = HeapAlloc(GetProcessHeap(), 0, (SIZE_T)size + 1);
    while (b && all < size && ReadFile(f, b + all, size - all, &got, NULL) && got) all += got;
    if (b) b[all] = 0;
    CloseHandle(f);
    return b;
}

static char *cut(char **at, char end) { /* the text up to `end`, and `at` behind it */
    char *s = *at, *e = strchr(s, end);
    if (e) { *e = 0; *at = e + 1; } else *at = s + strlen(s);
    return s;
}

static void copy_to(char *to, size_t cap, const char *from) { /* never ends inside a letter of several bytes */
    size_t n = strlen(from);
    if (n >= cap) for (n = cap - 1; n && ((unsigned char)from[n] & 0xC0) == 0x80; n--) ;
    memcpy(to, from, n);
    to[n] = 0;
}

/* The places on the body. A piece takes the place of what is in the same one; one over it hides it. */
enum { BRA = 1, UNDIES = 2, TOP = 4, LOWER = 8, OVER = 16, FEET = 32, SOCKS = 64, HEAD = 128, FACE = 256, EYES = 512, HANDS = 1024 };

static uint32_t of_slot(const char *slot) { /* the app's names for its slots */
    static const struct { const char *name; uint32_t on; } slots[] = {
        {"Top", TOP}, {"Shirt", TOP}, {"Sweater or hoodie", TOP}, {"Jacket", OVER}, {"Gilet", OVER}, {"Trousers, shorts or skirt", LOWER}, {"Leggings", LOWER},
        {"Full body", TOP | LOWER}, {"Bra or bikini top", BRA}, {"Underwear", UNDIES}, {"Swimsuit", BRA | UNDIES}, {"Shoes", FEET}, {"Socks", SOCKS},
        {"Hat", HEAD}, {"Helmet", HEAD}, {"Mask", FACE}, {"Glasses", EYES}, {"Gloves", HANDS}};
    size_t i;
    for (i = 0; i < sizeof slots / sizeof *slots; i++) if (!strcmp(slots[i].name, slot)) return slots[i].on;
    return 0;
}

static int group_of(char who, const char *name) {
    int i;
    char cutname[80];
    copy_to(cutname, sizeof cutname, *name ? name : "My outfit");
    for (i = 0; i < grouped; i++) if (groups[i].who == who && !strcmp(groups[i].name, cutname)) return i;
    groups[grouped].who = who;
    strcpy(groups[grouped].name, cutname);
    return grouped++; /* never more than there are swaps */
}

/* JUNKYARD.txt: L|what the piece is called|the garment's name|0505c0fb,97b8895a|the garment's slot|the outfit */
static void read_swaps(void) {
    wchar_t p[MAX_PATH];
    char *text, *at;
    path_in(p, folder, L"JUNKYARD.txt");
    text = at = text_of(p, 1 << 20, NULL);
    while (at && *at && count < SWAPS) {
        char *line = cut(&at, '\n'), *who = cut(&line, '|'), *piece = cut(&line, '|'), *gta = cut(&line, '|'), *codes = cut(&line, '|'), *slot = cut(&line, '|');
        size_t n = strlen(line);
        if (n && line[n - 1] == '\r') line[n - 1] = 0;
        Swap *s = &swaps[count];
        if ((*who != 'L' && *who != 'J') || who[1]) continue;
        memset(s, 0, sizeof *s);
        s->who = *who;
        copy_to(s->piece, sizeof s->piece, piece);
        copy_to(s->gta, sizeof s->gta, gta);
        while (*codes && s->codes < CODES) {
            uint32_t v = 0;
            if (sscanf(cut(&codes, ','), "%8x", &v) == 1 && v) s->code[s->codes++] = v;
        }
        if (!s->codes) continue;
        s->on = of_slot(slot);
        s->group = group_of(*who, line);
        count++;
    }
    if (text) HeapFree(GetProcessHeap(), 0, text);
}

/* What to keep on: JUNKYARD.ini, one line "keep=1" and one "on=L|0505c0fb" for each piece. */
static void remember(int write) {
    wchar_t p[MAX_PATH];
    char line[40], *text, *at;
    int i;
    path_in(p, folder, L"JUNKYARD.ini");
    if (write) {
        DWORD n;
        HANDLE f = CreateFileW(p, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, 0, NULL);
        if (f == INVALID_HANDLE_VALUE) return;
        sprintf(line, "keep=%d\r\n", keeping);
        WriteFile(f, line, (DWORD)strlen(line), &n, NULL);
        for (i = 0; i < count; i++) if (swaps[i].keep) { sprintf(line, "on=%c|%08x\r\n", swaps[i].who, swaps[i].code[0]); WriteFile(f, line, (DWORD)strlen(line), &n, NULL); }
        CloseHandle(f);
        return;
    }
    text = at = text_of(p, 1 << 16, NULL);
    while (at && *at) {
        char *row = cut(&at, '\n'), who;
        uint32_t v;
        if (!strncmp(row, "keep=", 5)) keeping = row[5] != '0';
        else if (sscanf(row, "on=%c|%8x", &who, &v) == 2) for (i = 0; i < count; i++) if (swaps[i].who == who && swaps[i].code[0] == v) swaps[i].keep = 1;
    }
    if (text) HeapFree(GetProcessHeap(), 0, text);
}

/* --- did the game open our archive? From the log that vicerpf's loader starts anew with each game ----------------------- */

enum { ON, NO_LOADER, NOTHING, REFUSED, UNREAD };

static int ends_with(const char *s, size_t n, const char *tail) { size_t t = strlen(tail); return n >= t && !_strnicmp(s + n - t, tail, t); }

static int state_in(const wchar_t *name, HMODULE loader) {
    wchar_t dir[MAX_PATH], p[MAX_PATH];
    FILETIME made, x, y, z, when = {0, 0};
    char *text, *at;
    int listed = 0, opened = 0, refused = 0, asked = 0;
    if (!folder_of(loader, dir)) wcscpy(dir, folder);
    path_in(p, dir, name);
    text = at = text_of(p, 1 << 20, &when);
    GetProcessTimes(GetCurrentProcess(), &made, &x, &y, &z);
    if (!text || (!loader && CompareFileTime(&when, &made) < 0)) { /* none, or one of an earlier game */
        if (text) HeapFree(GetProcessHeap(), 0, text);
        return NO_LOADER;
    }
    while (*at) {
        char *line = cut(&at, '\n');
        size_t n = strlen(line);
        if (n && line[n - 1] == '\r') line[--n] = 0;
        if (asked && !strncmp(line, "  -> ", 5)) opened = 1;
        asked = !strncmp(line, "open ", 5) && ends_with(line, n, "packs.rpf") && (n < 10 || strchr("\\/: ", line[n - 10]));
        if (!_stricmp(line, "  packs.rpf")) listed = 1;
        if (strstr(line, "signature switch not found") || strstr(line, "signature switch: ") || strstr(line, "the game keeps its own files")) refused = 1;
        if (strstr(line, "not needed: ")) { HeapFree(GetProcessHeap(), 0, text); return NO_LOADER; }
    }
    HeapFree(GetProcessHeap(), 0, text);
    return !listed ? NOTHING : refused ? REFUSED : opened ? ON : UNREAD;
}

/* Our own helper does the loader's job under a launcher that starts its mods late (../files/files.c). Its word counts when it did. */
static int state(void) {
    HMODULE ours = GetModuleHandleW(L"JUNKYARD-files.dll");
    const wchar_t *log = L"JUNKYARD-files.log";
    int s;
    if (!ours && (ours = GetModuleHandleW(L"VRC2GTAVI-files.dll")) != NULL) log = L"VRC2GTAVI-files.log"; /* its name up to 0.19 */
    s = ours ? state_in(log, ours) : NO_LOADER;
    return s == NO_LOADER ? state_in(L"vicerpf_mods.log", GetModuleHandleW(L"vicerpf_mods.dll")) : s;
}

/* --- the lead and the wardrobe ------------------------------------------------------------------------------------------ */

#define PLAYER_PED_ID 0x6471F11FF69D8A77ull
#define DOES_ENTITY_EXIST 0xD1F0E9882BD42914ull
#define IS_SCREEN_FADED_OUT 0x20D007B80AB8D37Full
#define LOADING_SCREEN 0x6F9A64F38E2B40A7ull
#define CHARACTER_HASH 0xE14D40F7F7B2B95Dull  /* which story character a record is; for a ped itself it mostly says 0 */
#define RECORD_OF_HASH 0xCFF4391AEED220A9ull  /* a story character's record */
#define RECORD_OF_PED 0xC2AFEF69CD5E1C47ull
#define PED_OF_RECORD 0x9351E011CE38F58Eull   /* the ped that the game has for a story character now */
#define PLAYER_CHARACTER 0x6BB683FC651CCE47ull
#define IS_PED_MALE 0x8B7745B99260A055ull
#define INVENTORY_ID 0x5C09919CEC2DCB5Dull
#define GUID_FROM_ITEM 0xE7A37576779202C1ull
#define GET_ITEM 0x3B546F7668FF1710ull
#define GET_CHILD 0xD4C7C4BB3265B7A0ull
#define LUCIA 0xD058819Fu
#define JASON 0x072B3FF4u
#define CHARACTER 0x4F31C2D3u
#define WARDROBE 0x350BCC77u
#define WARDROBE_SLOT 0x3DABBFA7u
#define FEMALE 0xF31883A7u /* the body in Lucia's wardrobe */

static uint64_t *call(uint64_t id, int n, const uint64_t *a) {
    static ALIGNED uint64_t none[4];
    uint64_t *r;
    int i;
    vh.init(id);
    for (i = 0; i < n; i++) vh.push(a[i]);
    r = vh.call();
    return r ? r : none;
}

static uint32_t u32(const Rec *r, int at) { uint32_t v; memcpy(&v, r->b + at, 4); return v; }
static uint64_t ptr(const void *p) { return (uint64_t)(uintptr_t)p; }

static int get(int inv, const uint64_t *guid, Rec *r) {
    uint64_t a[4] = {(uint32_t)inv, ptr(guid), ptr(r), 0};
    memset(r, 0, sizeof *r);
    return (int)call(GET_ITEM, 4, a)[0] != 0;
}
static int child(int inv, const uint64_t *guid, uint32_t i, Rec *r) {
    uint64_t a[4] = {(uint32_t)inv, ptr(guid), i, ptr(r)};
    memset(r, 0, sizeof *r);
    return (int)call(GET_CHILD, 4, a)[0] != 0;
}

static int in_world(uint64_t ped[2]) {
    uint64_t *r = call(PLAYER_PED_ID, 0, NULL);
    ped[0] = r[0], ped[1] = r[1];
    if (!ped[0] && !ped[1]) return 0;
    if (vh.exists(DOES_ENTITY_EXIST) && !(int)call(DOES_ENTITY_EXIST, 2, ped)[0]) return 0;
    if (vh.exists(LOADING_SCREEN) && (int)call(LOADING_SCREEN, 0, NULL)[0]) return 0;
    return !vh.exists(IS_SCREEN_FADED_OUT) || !(int)call(IS_SCREEN_FADED_OUT, 0, NULL)[0];
}

static int can_look(void) {
    return vh.exists(INVENTORY_ID) && vh.exists(GUID_FROM_ITEM) && vh.exists(GET_ITEM) && vh.exists(GET_CHILD);
}

static int inventory_of(const uint64_t ped[2]) { return (int)call(INVENTORY_ID, 2, ped)[0]; }

static int ask_entity(uint64_t id, int n, const uint64_t *a, uint64_t out[2]) {
    uint64_t *r;
    out[0] = out[1] = 0;
    if (!vh.exists(id)) return 0;
    r = call(id, n, a);
    out[0] = r[0], out[1] = r[1];
    return out[0] || out[1];
}
static char lead_named(uint32_t hash) { return hash == LUCIA ? 'L' : hash == JASON ? 'J' : 0; }

/* Who the player is, 0 for somebody else. No single question always has an answer, so they are asked in turn, as Kerosene does: whose
   ped it is by each lead's own record; the ped's record; the ped itself; the player. The last word is the body's: only the two leads
   have a wardrobe, so with one a woman is Lucia and a man is Jason. `how` says which question had the answer. */
static char lead_of(const uint64_t ped[2]) {
    static const uint32_t hashes[2] = {LUCIA, JASON};
    static char told = 1;
    static int told_how;
    const uint64_t player = 0;
    uint64_t record[2], theirs[2];
    char who = 0;
    int i, how = 0;
    for (i = 0; i < 2 && !who; i++) {
        uint64_t hash = hashes[i];
        if (ask_entity(RECORD_OF_HASH, 1, &hash, record) && ask_entity(PED_OF_RECORD, 2, record, theirs) && theirs[0] == ped[0] && theirs[1] == ped[1]) who = lead_named(hashes[i]), how = 1;
    }
    if (!who && vh.exists(CHARACTER_HASH)) {
        if (ask_entity(RECORD_OF_PED, 2, ped, record)) who = lead_named((uint32_t)call(CHARACTER_HASH, 2, record)[0]), how = 2;
        if (!who) who = lead_named((uint32_t)call(CHARACTER_HASH, 2, ped)[0]), how = 3;
    }
    if (!who && vh.exists(INVENTORY_ID) && inventory_of(ped) != -1) {
        if (vh.exists(PLAYER_CHARACTER)) who = lead_named((uint32_t)call(PLAYER_CHARACTER, 1, &player)[0]), how = 4;
        if (!who && vh.exists(IS_PED_MALE)) who = (int)call(IS_PED_MALE, 2, ped)[0] ? 'J' : 'L', how = 5;
    }
    if (who != told || (who && how != told_how)) {
        told = who, told_how = how;
        note("the player is %s (answer %d)", who == 'L' ? "Lucia" : who == 'J' ? "Jason" : "somebody else", who ? how : 0);
    }
    return who;
}

/* Find the swapped garments in both leads' wardrobes: some 40 records a frame, so the game never waits for it. -1: not finished. */
static int find(int inv) {
    static Rec r, c, w, e;
    static ALIGNED uint64_t zero[4], g[4], cg[4], wg[4];
    uint64_t a[5] = {(uint32_t)inv, ptr(zero), WARDROBE, WARDROBE_SLOT, ptr(g)};
    uint32_t i, j, k;
    int up, s, x, first, seen = 0, n = 0, all = 0;
    memset(zero, 0, sizeof zero);
    memset(g, 0, sizeof g);
    if (!(int)call(GUID_FROM_ITEM, 5, a)[0]) return 0;
    for (up = 0; up < 8 && get(inv, g, &r) && (u32(&r, 0x14) | u32(&r, 0x18) | u32(&r, 0x1C) | u32(&r, 0x20)); up++) memcpy(g, r.b + 0x14, 16);
    if (!get(inv, g, &r)) return 0;
    for (i = 0; i < u32(&r, 0x38) && i < 64; i++) {
        if (!child(inv, g, i, &c) || u32(&c, 0x10) != CHARACTER) continue;
        memcpy(cg, c.b, 16);
        for (j = 0; j < u32(&c, 0x38) && j < 256; j++) {
            char who = 'J';
            if (!child(inv, cg, j, &w) || u32(&w, 0x10) != WARDROBE) continue;
            memcpy(wg, w.b, 16);
            first = n;
            for (k = 0; k < u32(&w, 0x38) && k < 8192; k++) {
                if (++all % 40 == 0) { if (asked_in != asked_out) return -1; vh.wait(0); } /* the player asked for something: that comes first */
                if (!child(inv, wg, k, &e)) continue;
                if (u32(&e, 0x10) == FEMALE) who = 'L';
                for (s = 0; s < count; s++)
                    for (x = 0; x < swaps[s].codes; x++)
                        if (swaps[s].code[x] == u32(&e, 0x10) && n < MARKS) {
                            fresh[n].swap = s;
                            fresh[n].item = u32(&e, 0x10);
                            memset(fresh[n].guid, 0, sizeof fresh[n].guid);
                            memcpy(fresh[n].guid, e.b, 16);
                            n++;
                        }
            }
            for (x = s = first; x < n; x++) if (swaps[fresh[x].swap].who == who) fresh[s++] = fresh[x]; /* the same garment in the other lead's wardrobe isn't it */
            n = s;
            seen++;
        }
    }
    if (!seen) return 0;
    memcpy(marks, fresh, sizeof marks);
    marked = n;
    for (s = 0; s < count; s++) swaps[s].owned = 0;
    for (x = 0; x < marked; x++) swaps[marks[x].swap].owned = 1;
    note("wardrobes read: %d, garments in them: %d, swapped ones: %d", seen, all, marked);
    return 1;
}

/* Which of them are worn now. 0: the wardrobe isn't the one that was read (another save was loaded). */
static int look(int inv) {
    static Rec r;
    int x, now[SWAPS] = {0};
    for (x = 0; x < marked; x++) {
        if (!get(inv, marks[x].guid, &r) || u32(&r, 0x10) != marks[x].item) return 0;
        if (r.b[0x28]) now[marks[x].swap] = 1;
    }
    for (x = 0; x < count; x++) swaps[x].worn = now[x];
    return 1;
}

/* --- what is said ------------------------------------------------------------------------------------------------------- */

static void tell(const char *fmt, ...) {
    char b[400];
    va_list a;
    va_start(a, fmt);
    _vsnprintf(b, sizeof b, fmt, a);
    va_end(a);
    b[sizeof b - 1] = 0;
    note("said: %s", b);
    vh.say(b);
}

/* "Cropped tank, Denim shorts and 2 more", of the swaps with want[i] set; how many. */
static int names(char *out, size_t cap, const int *want, int garment) {
    int i, n = 0, more = 0;
    *out = 0;
    for (i = 0; i < count; i++) {
        const char *s = garment ? swaps[i].gta : swaps[i].piece;
        if (!want[i]) continue;
        if (++n <= 3 && strlen(out) + strlen(s) + 24 < cap) { if (*out) strcat(out, ", "); strcat(out, s); } else more++;
    }
    if (more) sprintf(out + strlen(out), " and %d more", more);
    return n;
}

/* --- putting them on ------------------------------------------------------------------------------------------------------ */

#define PIECES 160
typedef struct { int name; uint32_t on; } Place; /* name: which of the list below, -1 for hair, the body and all that isn't clothing */

/* The game's names for where a piece is worn. Each has two more, with "alt" and "proxy" before it, for the same place. */
static const struct { const char *name; uint32_t on; } names_of_places[] = {
    {"undies", UNDIES}, {"bras", BRA}, {"lingerie", BRA | UNDIES}, {"swimsuit", BRA | UNDIES}, {"shirts", TOP}, {"tshirts", TOP}, {"tanktops", TOP},
    {"sweatshirts", TOP}, {"hoodies", TOP}, {"jackets", OVER}, {"coats", OVER}, {"vests", OVER}, {"gilets", OVER}, {"dress", TOP | LOWER},
    {"costume", TOP | LOWER}, {"cycling", LOWER}, {"pants", LOWER}, {"shorts", LOWER}, {"skirts", LOWER}, {"shoes", FEET}, {"boots", FEET},
    {"socks", SOCKS}, {"gloves", HANDS}, {"hats", HEAD}, {"helmets", HEAD}, {"haircaps", HEAD}, {"masks", FACE}, {"shades", EYES}, {"goggles", EYES},
    {"headphones", 0}, {"hairaccessories", 0}, {"bandanas", 0}, {"neckwear", 0}, {"necklaces", 0}, {"rings", 0}, {"bracelets", 0}, {"watches", 0},
    {"piercings", 0}, {"earrings", 0}, {"suspenders", 0}, {"beltbuckles", 0}, {"belts", 0}, {"aprons", 0}, {"backpacks", 0}, {"handbags", 0}, {"dufflebags", 0},
    {"slings", 0}, {"bagstraps", 0}, {"wraps", 0}, {"armortorso", 0}, {"armorarm", 0}, {"armorleg", 0}};
#define PLACES ((int)(sizeof names_of_places / sizeof *names_of_places))

static uint32_t joaat(const char *a, const char *b) {
    uint32_t h = 0;
    int i;
    for (i = 0; i < 2; i++, a = b) for (; *a; a++) h += (unsigned char)*a, h += h << 10, h ^= h >> 6;
    h += h << 3, h ^= h >> 11;
    return h + (h << 15);
}

static Place place_of(uint32_t category) {
    static uint32_t hash[PLACES][3];
    Place p = {-1, 0};
    int i, k;
    if (!hash[0][0]) for (i = PLACES; i--;) for (k = 0; k < 3; k++) hash[i][k] = joaat(k == 0 ? "" : k == 1 ? "alt" : "proxy", names_of_places[i].name);
    for (i = 0; i < PLACES; i++) for (k = 0; k < 3; k++) if (hash[i][k] == category) { p.name = i; p.on = names_of_places[i].on; return p; }
    return p;
}

static Piece on_now[PIECES], own[PIECES]; /* what the lead wears; the lead's own clothes from before the first swap was put on */
static int on_n, own_n;
static Ped who_is, own_of; /* the peds they are of */
static char lead;     /* who that is: L, J, or 0 for somebody else */
static int st = -1;   /* did the game open the swaps: state(), -1 before the first look */

static int same_place(Place a, Place b) { return a.name >= 0 && b.name >= 0 && (a.name == b.name || (a.on & b.on)); }
static int hides(Place over, Place under, int all) { /* all: a jacket over a top too */
    return ((under.on & BRA) && (over.on & (TOP | OVER))) || ((under.on & UNDIES) && (over.on & LOWER)) || (all && (under.on & TOP) && (over.on & OVER));
}

static int swap_of(uint32_t item) { /* which swap of this lead an item is, or -1 */
    int i, k;
    for (i = 0; i < count; i++) if (swaps[i].who == lead) for (k = 0; k < swaps[i].codes; k++) if (swaps[i].code[k] == item) return i;
    return -1;
}

static int read_worn(void) {
    int n = vh.worn ? vh.worn(who_is, on_now, PIECES) : -1, i, s;
    if (n < 0) return 0;
    on_n = n < PIECES ? n : PIECES;
    for (i = 0; i < count; i++) swaps[i].worn = 0;
    for (i = 0; i < on_n; i++) if ((s = swap_of(on_now[i].item)) >= 0) swaps[s].worn = 1;
    return 1;
}

static Place place_at(int i) { /* of the i-th piece that is worn */
    Place p = place_of(on_now[i].category);
    int s = p.name < 0 ? swap_of(on_now[i].item) : -1;
    if (s >= 0 && swaps[s].on) p.name = PLACES, p.on = swaps[s].on; /* a place the list doesn't have: go by the garment's slot */
    return p;
}

static int can_wear(void) { return vh.worn && vh.equip && vh.off && (!vh.works || vh.works("pedWornEquip") == 1); }
static int wears(uint32_t item) { int i; for (i = 0; i < on_n; i++) if (on_now[i].item == item) return 1; return 0; }

static void take(uint32_t item) { note("  %08x off: %s", item, vh.off(who_is, item) ? "yes" : "no"); }

/* One item, by the game's key for it: the item, its pack, the body, how much detail, and 0xFF. The body is the one in the
   keys of what the lead wears already. */
static int put_item(uint32_t item) {
    static const uint8_t usual[8] = {0x90, 0x1C, 0xE2, 0x44, 0x11, 0, 3, 0xFF};
    uint8_t key[12];
    int i, ok;
    memcpy(key + 4, usual, 8);
    if (lead == 'J') key[8] = 1;
    for (i = 0; i < on_n; i++) if (on_now[i].has && !memcmp(on_now[i].key + 4, usual, 4)) { memcpy(key + 4, on_now[i].key + 4, 8); break; }
    memcpy(key, &item, 4);
    key[10] = 0x0F; /* every level of detail, as the game asks for one itself */
    ok = vh.equip(who_is, key);
    if (!ok) { key[10] = 3; ok = vh.equip(who_is, key); }
    note("  %08x on: %s", item, ok ? "yes" : "no");
    return ok;
}

static int put_swap(int s) { /* the colour that is owned, else the first that the game takes */
    int k, x, tries = 0;
    if (swaps[s].worn) return 1;
    for (x = 0; x < marked && tries < 2; x++) if (marks[x].swap == s) { tries++; if (put_item(marks[x].item)) return 1; }
    for (k = 0; k < swaps[s].codes && tries < 2; k++) {
        for (x = 0; x < marked && !(marks[x].swap == s && marks[x].item == swaps[s].code[k]); x++) ;
        if (x < marked) continue; /* tried above */
        tries++;
        if (put_item(swaps[s].code[k])) return 1;
    }
    return 0;
}

static void keep_own(void) { /* before the first swap goes on */
    int i, any = 0;
    for (i = 0; i < count; i++) any |= swaps[i].worn;
    if (any && !memcmp(&own_of, &who_is, sizeof own_of)) return;
    for (i = own_n = 0; i < on_n; i++) if (swap_of(on_now[i].item) < 0 && place_of(on_now[i].category).name >= 0) own[own_n++] = on_now[i];
    own_of = who_is;
}

/* Put on the swaps with set[i]. all: a whole outfit, so what hides it comes off too. said: how the message starts, else "Lucia now wears". */
static void wear(const int *set, int all, const char *said) {
    static char list[320];
    static int done[SWAPS], failed[SWAPS];
    uint32_t off[PIECES];
    int i, k, s, n = 0, bad = 0, gone;
    if (!read_worn()) { tell("JUNKYARD: can't read what %s wears right now. Try again in a moment.", lead == 'L' ? "Lucia" : "Jason"); return; }
    keep_own();
    for (s = 0; s < count; s++) {
        done[s] = failed[s] = 0;
        if (!set[s] || swaps[s].who != lead) continue;
        note("put on %s (%s)", swaps[s].piece, swaps[s].gta);
        done[s] = put_swap(s);
        read_worn();
        if (!done[s] && swaps[s].on) { /* once more with its place free */
            Place want = {PLACES, swaps[s].on};
            for (i = gone = 0; i < on_n; i++) if ((k = swap_of(on_now[i].item), k < 0 || !set[k]) && same_place(place_at(i), want)) off[gone++] = on_now[i].item;
            for (i = 0; i < gone; i++) take(off[i]);
            read_worn();
            done[s] = gone && put_item(swaps[s].code[0]);
            read_worn();
            if (!done[s]) for (i = 0; i < own_n; i++) for (k = 0; k < gone; k++) if (own[i].has && own[i].item == off[k]) vh.equip(who_is, own[i].key);
            read_worn();
        }
    }
    /* what is in the same place, or over it, comes off */
    for (i = gone = 0; i < on_n; i++) {
        Place p = place_at(i);
        int other = swap_of(on_now[i].item);
        if (p.name < 0 || (other >= 0 && set[other])) continue;
        for (k = 0; k < on_n; k++) {
            Place q = place_at(k);
            s = swap_of(on_now[k].item);
            if (s < 0 || !done[s] || q.name < 0) continue;
            if (same_place(p, q) || (other < 0 && hides(p, q, all))) { off[gone++] = on_now[i].item; break; }
        }
    }
    for (i = 0; i < gone; i++) { if ((k = swap_of(off[i])) >= 0) swaps[k].keep = 0; take(off[i]); }
    read_worn();
    for (s = 0; s < count; s++) { /* two of an outfit in one place: the game keeps the last */
        if (!set[s] || swaps[s].who != lead) continue;
        done[s] = done[s] && swaps[s].worn;
        failed[s] = !done[s];
        n += done[s], bad += failed[s];
        if (done[s]) swaps[s].keep = 1, swaps[s].gone = 0;
    }
    remember(1);
    if (n && names(list, sizeof list, done, 0)) tell("%s: %s", said ? said : lead == 'L' ? "Lucia now wears" : "Jason now wears", list);
    if (bad && names(list, sizeof list, failed, 1)) tell("The game didn't put these on: %s. Wear them from the wardrobe instead.", list);
    if (n && st != ON) tell("They will still look like the game's own clothes: your swaps are not on. Open the JUNKYARD app for the fix.");
}

/* Put the lead's own clothes back, all that aren't in the way of the swaps that stay (stay[i]). */
static void give_back(const int *stay) {
    int i, k, s;
    for (i = 0; i < own_n; i++) {
        Place p = place_of(own[i].category);
        int free = own[i].has && !wears(own[i].item);
        for (k = 0; k < on_n && free; k++) {
            Place q = place_at(k);
            s = swap_of(on_now[k].item);
            if (s >= 0 && stay[s] && (same_place(p, q) || hides(p, q, 1))) free = 0;
        }
        if (free) note("  own %08x back: %s", own[i].item, vh.equip(who_is, own[i].key) ? "yes" : "no");
    }
}

/* Take the swaps with set[i] off. One that covers the body stays when there is nothing to put in its place. */
static void take_off(const int *set) {
    static char list[320];
    int i, k, s, stay[SWAPS], still[SWAPS] = {0}, n = 0;
    if (!read_worn()) return;
    for (i = 0; i < count; i++) stay[i] = swaps[i].worn && !set[i];
    if (!memcmp(&own_of, &who_is, sizeof own_of)) give_back(stay);
    read_worn();
    for (s = 0; s < count; s++) {
        uint32_t cover = 0, need = 0, item[8];
        int items = 0;
        if (!set[s] || swaps[s].who != lead) continue;
        swaps[s].keep = 0;
        if (!swaps[s].worn) continue;
        for (i = 0; i < on_n; i++) {
            Place p = place_at(i);
            k = swap_of(on_now[i].item);
            if (k == s) { need |= p.on; if (items < 8) item[items++] = on_now[i].item; } else if (k < 0 || !set[k]) cover |= p.on;
        }
        if ((lead == 'L' && (need & (BRA | TOP)) && !(cover & (BRA | TOP))) || ((need & (UNDIES | LOWER)) && !(cover & (UNDIES | LOWER)))) { still[s] = 1; n++; continue; }
        for (i = 0; i < items; i++) take(item[i]);
    }
    read_worn();
    remember(1);
    if (n && names(list, sizeof list, still, 0)) tell("Still on: %s. There is nothing to put on instead. Pick something in the wardrobe.", list);
}

/* --- the page in Kerosene's menu ------------------------------------------------------------------------------------------ */

enum { WEAR_OUTFIT = 1, WEAR_ONE, OFF_ONE, OWN_BACK };
static const KeroseneApiV1 *api;
static KeroMenu page;
static KeroItem outfit_row[SWAPS], more_row[SWAPS], piece_row[SWAPS], status_row, keep_row;
static int built, shown[SWAPS], shown_lead = -1, shown_state = -2;

static const char *why_not(void) {
    static const char *why[] = {"", "the mod loader didn't start", "the game found no swaps to load", "the mod loader doesn't know this game version", "the game never opened them"};
    return why[st < 0 ? 0 : st];
}

static void ask(int what, int which) { if (asked_in - asked_out < 16) asked[asked_in++ & 15] = what << 8 | which; }
static void KEROSENE_CALL on_outfit(void *x) { ask(WEAR_OUTFIT, (int)(intptr_t)x); }
static void KEROSENE_CALL on_piece(void *x, int32_t v) { shown[(intptr_t)x] = v; ask(v ? WEAR_ONE : OFF_ONE, (int)(intptr_t)x); }
static void KEROSENE_CALL on_back(void *x) { (void)x; ask(OWN_BACK, 0); }
static void KEROSENE_CALL on_keep(void *x, int32_t v) { (void)x; keeping = v; remember(1); }
static void KEROSENE_CALL on_status(void *x, char *out, uint32_t cap) { (void)x; _snprintf(out, cap, "%s", !count ? "None yet" : busy ? "One moment" : st < 0 ? "Looking" : st == ON ? "On" : "NOT on"); if (cap) out[cap - 1] = 0; }

static void piece_rows(KeroMenu m, int g) {
    char d[200];
    int i;
    for (i = 0; i < count; i++) {
        if (swaps[i].group != g) continue;
        _snprintf(d, sizeof d, "Takes the place of %s. Puts it on, or gives %s own back.", swaps[i].gta, swaps[i].who == 'L' ? "her" : "his");
        d[sizeof d - 1] = 0;
        piece_row[i] = api->add_toggle(api->context, m, swaps[i].piece, d, 0, on_piece, (void *)(intptr_t)i);
    }
}

static void build(void) {
    char t[140];
    int g;
    status_row = api->add_info(api->context, page, "Modded Clothes", count ? "Did the game load them?" : "Choose clothes in the JUNKYARD app and press Install.", on_status, NULL);
    note("the page is in Kerosene's menu (Kerosene %s)", api->kerosene_version ? api->kerosene_version : "?");
    if (!count) return;
    for (g = 0; g < grouped; g++) {
        _snprintf(t, sizeof t, "Wear %s", groups[g].name);
        t[sizeof t - 1] = 0;
        copy_to(t, KEROSENE_MAX_LABEL, t);
        outfit_row[g] = api->add_action(api->context, page, t, groups[g].who == 'L' ? "Lucia puts all of it on." : "Jason puts all of it on.", on_outfit, (void *)(intptr_t)g);
    }
    api->add_action(api->context, page, "My Own Clothes Back", "Takes the modded clothes off and puts back what was on before.", on_back, NULL);
    keep_row = api->add_toggle(api->context, page, "Keep Them On", "Puts them on again after a respawn, and each time you start the game.", keeping, on_keep, NULL);
    if (grouped == 1) {
        if (KEROSENE_API_HAS(api, add_header)) api->add_header(api->context, page, "Pieces");
        piece_rows(page, 0);
    } else for (g = 0; g < grouped; g++) {
        KeroMenu m = api->menu_create(api->context, groups[g].name);
        if (!m) break; /* more outfits than pages: each can still be worn whole */
        piece_rows(m, g);
        copy_to(t, KEROSENE_MAX_LABEL, groups[g].name);
        more_row[g] = api->add_link(api->context, page, t, "Its pieces, one by one.", m);
    }
}

/* Every frame, in Kerosene's menu fiber: the rows say what is so. */
static void KEROSENE_CALL tick(void *x, double seconds) {
    char d[200];
    int i;
    (void)x, (void)seconds;
    if (!api || !joined) return;
    if (!built) { built = 1; build(); }
    if (KEROSENE_API_HAS(api, item_set_description)) {
        if (shown_lead != lead && lead) {
            shown_lead = lead, shown_state = -2;
            for (i = 0; i < grouped; i++) {
                if (outfit_row[i]) api->item_set_visible(api->context, outfit_row[i], groups[i].who == lead);
                if (more_row[i]) api->item_set_visible(api->context, more_row[i], groups[i].who == lead);
            }
            if (grouped == 1) for (i = 0; i < count; i++) if (piece_row[i]) api->item_set_visible(api->context, piece_row[i], swaps[i].who == lead);
        }
        if (shown_state != st && st >= 0 && status_row) {
            int theirs = 0;
            shown_state = st;
            for (i = 0; i < grouped; i++) theirs |= groups[i].who == lead;
            if (st == ON && lead && !theirs) _snprintf(d, sizeof d, "Your modded clothes are all for %s. Switch to %s to wear them.", lead == 'L' ? "Jason" : "Lucia", lead == 'L' ? "him" : "her");
            else _snprintf(d, sizeof d, st == ON ? "The game has your modded clothes. Put them on below." : "They would look like the game's own: %s. Close the game and open the JUNKYARD app for the fix.", why_not());
            d[sizeof d - 1] = 0;
            api->item_set_description(api->context, status_row, d);
        }
    }
    if (asked_in != asked_out || busy) return;
    for (i = 0; i < count; i++) if (piece_row[i] && shown[i] != swaps[i].worn) api->item_set_toggle(api->context, piece_row[i], shown[i] = swaps[i].worn);
}

KEROSENE_ADDON_MANIFEST("io.github.junkyard", "JUNKYARD", VERSION, 0);

KEROSENE_EXPORT int32_t KEROSENE_CALL kerosene_addon_info(KeroseneAddonInfoV1 *out) {
    out->abi_major = KEROSENE_ADDON_ABI_MAJOR;
    out->abi_minor = 0;
    strcpy(out->id, "io.github.junkyard");
    strcpy(out->name, "JUNKYARD");
    strcpy(out->version, VERSION);
    return KEROSENE_OK;
}

KEROSENE_EXPORT int32_t KEROSENE_CALL kerosene_addon_init(const KeroseneApiV1 *a) {
    if (a->abi_major != KEROSENE_ADDON_ABI_MAJOR) return KEROSENE_UNSUPPORTED_ABI;
    memset(outfit_row, 0, sizeof outfit_row), memset(more_row, 0, sizeof more_row), memset(piece_row, 0, sizeof piece_row), memset(shown, 0, sizeof shown);
    status_row = keep_row = 0, built = 0, shown_lead = -1, shown_state = -2;
    page = a->menu_create(a->context, "JUNKYARD");
    if (!page) return KEROSENE_ERROR;
    api = a;
    return a->register_tick(a->context, tick, NULL);
}

KEROSENE_EXPORT void KEROSENE_CALL kerosene_addon_shutdown(void) { api = NULL; }

/* --- the script ------------------------------------------------------------------------------------------------------------- */

static void note_all(void) { /* read by the app, for "Don't see it?" */
    int i;
    for (i = 0; i < count; i++) note("  %c %s on %s (%08x%s): %s", swaps[i].who, swaps[i].piece, swaps[i].gta, swaps[i].code[0], swaps[i].codes > 1 ? ", ..." : "", swaps[i].worn ? "worn" : swaps[i].owned ? "owned" : "not owned");
}

static void obey(LONG what) {
    int set[SWAPS] = {0}, which = what & 255, i;
    char who = what >> 8 == WEAR_OUTFIT ? groups[which].who : what >> 8 == OWN_BACK ? 0 : swaps[which].who;
    uint64_t ped[2];
    if (!in_world(ped)) { tell("JUNKYARD: wait until you are in the game."); return; }
    who_is.a = ped[0], who_is.b = ped[1];
    lead = lead_of(ped);
    if (!can_wear()) { tell(vh.equip ? "JUNKYARD: ViceHook doesn't know this game version yet, so clothes can't be put on from here. Use the wardrobe." : "JUNKYARD: putting clothes on from here needs Kerosene 0.14.5 or newer. Update Kerosene, or use the wardrobe."); return; }
    if (!lead) { tell("JUNKYARD: you are playing as somebody else. Go back to Lucia or Jason first."); return; }
    if (who && who != lead) { tell("JUNKYARD: %s", who == 'L' ? "that one is Lucia's. Switch to her first." : "that one is Jason's. Switch to him first."); return; }
    if (st != ON && what >> 8 <= WEAR_ONE) st = state();
    if (what >> 8 == WEAR_OUTFIT) for (i = 0; i < count; i++) set[i] = swaps[i].group == which;
    else if (what >> 8 == OWN_BACK) for (i = 0; i < count; i++) set[i] = swaps[i].who == lead;
    else set[which] = 1;
    note("asked for: %ld %d", what >> 8, which);
    if (what >> 8 <= WEAR_ONE) wear(set, what >> 8 == WEAR_OUTFIT, NULL);
    else take_off(set);
    note_all();
}

static void first_words(void) { /* the first look at this lead: what is on, or how to put it on */
    static char list[320];
    int i, n, want[SWAPS], menu = api && can_wear();
    const char *who = lead == 'L' ? "Lucia" : "Jason";
    for (i = 0; i < count; i++) want[i] = swaps[i].who == lead && swaps[i].worn;
    if (names(list, sizeof list, want, 0)) tell("Wearing: %s", list);
    else {
        for (i = n = 0; i < count; i++) n += want[i] = swaps[i].who == lead && (menu || swaps[i].owned);
        if (n && menu) tell("To put them on: Kerosene's menu, Addons, JUNKYARD");
        else if (n && names(list, sizeof list, want, 1)) tell("To see them, %s has to wear: %s", who, list);
    }
    for (i = n = 0; i < count; i++) n += want[i] = swaps[i].who == lead && !swaps[i].owned;
    if (n && !menu && can_look() && names(list, sizeof list, want, 1)) tell("Not in %s's wardrobe yet: %s", who, list);
    note_all();
}

static void script(void) {
    static char list[320];
    uint64_t ped[2], was[2] = {0, 0};
    char greeted = 0;
    int i, n, steady = 0, fresh = 0, told = 0, known = 0, last[SWAPS] = {0}, want[SWAPS], look_again = 0;
    int beat = 0, searched = -1000;
    if (!count) for (;;) vh.wait(60000);
    for (;; vh.wait(100)) {
        for (busy = 1; asked_in != asked_out;) {
            obey(asked[asked_out++ & 15]);
            for (i = 0; i < count; i++) last[i] = swaps[i].worn;
        }
        busy = 0;
        if (++beat % 5) continue; /* twice a second */
        if (!in_world(ped)) { steady = 0; continue; }
        if (memcmp(ped, was, sizeof was)) { memcpy(was, ped, sizeof was); steady = 0; } /* another ped: a respawn, the other lead, a loaded game */
        if (++steady < 6) continue; /* three seconds in the world, so that a message is seen and the lead is dressed */
        who_is.a = ped[0], who_is.b = ped[1];
        if (!told) {
            told = 1;
            st = state();
            note("version " VERSION ", swaps: %d, state: %d%s%s, putting on from the menu: %s", count, st, st ? ", " : " (on)", why_not(), !vh.equip ? "ViceHook is too old" : can_wear() ? "yes" : "not in this game version");
            if (st) tell("JUNKYARD: your swaps are NOT on, %s. Close the game and open the JUNKYARD app for the fix.", why_not());
            else tell(count == 1 ? "JUNKYARD: your swap is on" : "JUNKYARD: your %d swaps are on", count);
        }
        if (steady == 6) { /* once for each ped */
            fresh = 1;
            lead = 0;
            for (i = 0; i < count; i++) swaps[i].worn = last[i] = swaps[i].gone = 0;
        }
        if (!lead && !(lead = lead_of(ped))) continue; /* it may only be known later */
        if (++look_again % 4 != 1 && !fresh) continue; /* every two seconds */
        if (can_look()) {
            int inv = inventory_of(ped);
            if (inv != -1 && (!known || (beat - searched > 450 && marked < count))) { /* a garment can be added while the game runs */
                int got = find(inv);
                if (got >= 0) searched = beat, known = got;
                if (!got) note("no wardrobe found");
                if (got < 0) continue; /* the player asked for something */
            }
            if (known && !look(inv)) known = 0;
        } else if (fresh && !known) { known = 1; note("this game version doesn't say what is owned"); }
        read_worn();
        if (fresh) {
            fresh = 0;
            if (keeping && st == ON && can_wear()) { /* a new ped has the game's own idea of what to wear */
                for (i = n = 0; i < count; i++) n += want[i] = swaps[i].who == lead && swaps[i].keep && !swaps[i].worn;
                if (n) {
                    int all = 1, k; /* all of an outfit, or only some pieces of it? */
                    for (i = 0; i < count; i++) if (want[i]) for (k = 0; k < count; k++) if (swaps[k].group == swaps[i].group && !swaps[k].keep) all = 0;
                    busy = 1, wear(want, all, "Back on"), busy = 0;
                    greeted = lead;
                }
            }
            if (greeted != lead) { greeted = lead; if (!st) first_words(); }
        } else {
            for (i = n = 0; i < count; i++) {
                n += want[i] = swaps[i].who == lead && swaps[i].worn && !last[i];
                if (swaps[i].who != lead || !swaps[i].keep) continue;
                if (swaps[i].worn) swaps[i].gone = 0;
                else if (++swaps[i].gone == 3) { swaps[i].keep = 0; remember(1); note("%s was changed for something else, so it is not kept on", swaps[i].piece); }
            }
            if (n && st == ON && names(list, sizeof list, want, 0)) tell("%s %s on", list, n == 1 ? "is" : "are");
        }
        for (i = 0; i < count; i++) last[i] = swaps[i].worn;
    }
}

/* --- being loaded --------------------------------------------------------------------------------------------------------- */

static int join_now(void) {
    wchar_t p[MAX_PATH];
    hook = GetModuleHandleW(L"ViceHook.dll");
    if (!hook) return 0;
    vh.reg = (void *)GetProcAddress(hook, "scriptRegister");
    vh.unreg = (void *)GetProcAddress(hook, "scriptUnregister");
    vh.wait = (void *)GetProcAddress(hook, "scriptWait");
    vh.init = (void *)GetProcAddress(hook, "nativeInit");
    vh.push = (void *)GetProcAddress(hook, "nativePush64");
    vh.call = (void *)GetProcAddress(hook, "nativeCall");
    vh.exists = (void *)GetProcAddress(hook, "nativeExists");
    vh.say = (void *)GetProcAddress(hook, "showNotification");
    if (!vh.reg || !vh.unreg || !vh.wait || !vh.init || !vh.push || !vh.call || !vh.exists || !vh.say || !folder_of(hook, folder)) return -1;
    vh.worn = (void *)GetProcAddress(hook, "pedWornKeys");
    vh.equip = (void *)GetProcAddress(hook, "pedWornEquip");
    vh.off = (void *)GetProcAddress(hook, "pedWornRemove");
    vh.works = (void *)GetProcAddress(hook, "getHookFeature");
    read_swaps();
    if (!count) return -1;
    remember(0);
    path_in(p, folder, L"JUNKYARD.log");
    logfile = CreateFileW(p, GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_DELETE, NULL, CREATE_ALWAYS, 0, NULL);
    vh.reg(me, script);
    return 1;
}

static int join(void) {
    int r = join_now();
    if (r) InterlockedExchange(&joined, r);
    return r;
}

static DWORD WINAPI wait_for_hook(void *x) { /* a launcher that loads .asi files itself may bring this one before ViceHook */
    int i;
    (void)x;
    for (i = 0; i < 240 && !join(); i++) Sleep(250);
    return 0;
}

BOOL WINAPI DllMain(HINSTANCE self, DWORD reason, void *ending) {
    if (reason == DLL_PROCESS_ATTACH) {
        me = self;
        DisableThreadLibraryCalls(self);
        if (!join()) {
            HMODULE pin;
            HANDLE t;
            GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_PIN | GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS, (LPCWSTR)(void *)DllMain, &pin);
            t = CreateThread(NULL, 0, wait_for_hook, NULL, 0, NULL);
            if (t) CloseHandle(t);
        }
    } else if (reason == DLL_PROCESS_DETACH && !ending) {
        if (hook && vh.unreg && count) vh.unreg(self);
        if (logfile != INVALID_HANDLE_VALUE) CloseHandle(logfile);
    }
    return TRUE;
}
