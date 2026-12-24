/* A stand-in for ViceHook.dll with a small pretend game: two leads, a wardrobe each. For tests/test_alert.py, under Wine or
   Windows. The environment says how it goes: FAKE_WEAR (what is worn, hex codes), FAKE_LATER (what is put on after a while),
   FAKE_OWN (what is owned), FAKE_LEAD (L or J), FAKE_OLD (a game without the wardrobe calls).
   FAKE_WHO: which question about who the player is has an answer (record, ped, itself, player, body; the first is what the real
   game does), FAKE_KNOWN: from which wait on.

   With FAKE_ON there is a look to change too, as in ViceHook 0.29.2: the pieces the lead has on, "code=place,...". A place holds
   one piece. FAKE_PLACE says where other codes go, FAKE_REFUSE what the game won't put on, FAKE_NOKEY what it gives no key for.
   And there is a pretend Kerosene: FAKE_DO is what the player does, "300:Wear Sol;500:Cap;700:respawn;..." (at which wait, and the
   row to press; "respawn", "wardrobe code=place", "lead J" and "see" are the game's own). */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <windows.h>
#include "../../tools/windows/alert/kerosene_addon.h"
#define API __declspec(dllexport)

static uint64_t args[16], ret[16], id;
static int n, waits;
static void (*run)(void);
static uint32_t own[2][3200]; /* 0 Jason, 1 Lucia */
static int owned[2];
typedef struct { uint64_t a, b; } Ped;
typedef struct { uint32_t item, category; uint8_t key[12]; uint32_t has; } Piece;
static Piece on[64], first_on[64];
static int on_n, first_n;
static uint64_t handle = 6;
static char who_plays;
static char wanted_steps[2000], *steps;

static int has(const char *var, uint32_t code) { char b[16]; const char *v = getenv(var); sprintf(b, "%08x", code); return v && strstr(v, b) != NULL; }
static void bad(const char *what) { printf("BAD: %s\n", what); fflush(stdout); }
/* guid.a: 1 root, 2 a character, 3 a wardrobe, 4 an item; guid.b: whose, and which */
static void rec(uint8_t *out, uint64_t a, uint64_t b, uint32_t item, uint64_t pa, uint64_t pb, uint32_t slot, int worn, uint32_t kids) {
    uint64_t p[2] = {pa, pb};
    if ((uintptr_t)out % 16) bad("a buffer that isn't aligned");
    memset(out, 0, 128);
    memcpy(out, &a, 8); memcpy(out + 8, &b, 8); memcpy(out + 0x10, &item, 4); memcpy(out + 0x14, p, 16);
    memcpy(out + 0x24, &slot, 4); out[0x28] = (uint8_t)worn; memcpy(out + 0x38, &kids, 4);
}
static int fill(uint8_t *out, uint64_t a, uint64_t b) {
    int who = (int)(b >> 32), i = (int)(b & 0xFFFFFFFF);
    if (a == 1) { rec(out, 1, 7, 0x48C58E62, 0, 0, 0, 0, 3); return 1; }
    if (a == 2) { rec(out, 2, b, 0x4F31C2D3, 1, 7, who ? 0xDEA71BFA : 0xD07C7F8D, 0, 2); return 1; }
    if (a == 3) { rec(out, 3, b, 0x350BCC77, 2, (uint64_t)who << 32, 0x3DABBFA7, 0, (uint32_t)owned[who]); return 1; }
    if (a == 4 && i < owned[who]) { uint32_t c = own[who][i]; rec(out, 4, b, c, 3, (uint64_t)who << 32, 0x11, has("FAKE_WEAR", c) || (waits > 260 && has("FAKE_LATER", c)), 0); return 1; }
    return 0;
}

static uint32_t joaat(const char *t) { uint32_t h = 0; for (; *t; t++) h += (unsigned char)*t, h += h << 10, h ^= h >> 6; h += h << 3, h ^= h >> 11; return h + (h << 15); }
static uint32_t place_of(const char *var, uint32_t code) { /* "0505c0fb=tanktops,..." */
    char b[16], name[40];
    const char *v = getenv(var), *at;
    sprintf(b, "%08x=", code);
    at = v ? strstr(v, b) : NULL;
    if (!at || sscanf(at + 9, "%39[a-z]", name) != 1) return 0;
    return joaat(name);
}
static char lead(void) { if (!who_plays) who_plays = getenv("FAKE_LEAD") ? getenv("FAKE_LEAD")[0] : 'L'; return who_plays; }
static int known(void) { return !getenv("FAKE_KNOWN") || waits >= atoi(getenv("FAKE_KNOWN")); }
static int answers(const char *q) { const char *w = getenv("FAKE_WHO"); return known() && !strcmp(w ? w : "record", q); }
static uint32_t hash_of_lead(void) { return lead() == 'L' ? 0xD058819F : lead() == 'J' ? 0x072B3FF4 : 0x89F3B0F2; }
static void put(uint32_t code, uint32_t place) {
    int i;
    for (i = 0; i < on_n && on[i].category != place; i++) ;
    if (i == on_n) on_n++;
    memset(&on[i], 0, sizeof on[i]);
    on[i].item = code, on[i].category = place;
    on[i].has = !has("FAKE_NOKEY", code);
    if (on[i].has) { static const uint8_t rest[8] = {0x90, 0x1C, 0xE2, 0x44, 0x11, 0, 3, 0xFF}; memcpy(on[i].key, &code, 4); memcpy(on[i].key + 4, rest, 8); if (lead() == 'J') on[i].key[8] = 1; }
}
static void dress(const char *v) {
    while (v && *v) { uint32_t c = (uint32_t)strtoul(v, NULL, 16); char b[40]; sscanf(v + 9, "%39[a-z]", b); put(c, joaat(b)); v = strchr(v, ','); if (v) v++; }
}
static int cmp(const void *a, const void *b) { uint32_t x = ((const Piece *)a)->item, y = ((const Piece *)b)->item; return x < y ? -1 : x > y; }
static void see(void) { Piece t[64]; int i; memcpy(t, on, sizeof t); qsort(t, (size_t)on_n, sizeof *t, cmp); printf("ON:"); for (i = 0; i < on_n; i++) printf(" %08x", t[i].item); printf("\n"); fflush(stdout); }

/* --- the pretend Kerosene --- */
typedef struct { int menu, kind, value, hidden, target; char label[97], text[600]; void *fn, *user; } Row;
static Row rows[400];
static int rows_n, menus_n;
static char menus[40][97];
static KeroTickFn on_tick;
static KeroseneApiV1 api;
static int inside; /* in a call to the addon: it must not wait there */
static KeroItem add(KeroMenu m, int kind, const char *label, const char *d, void *fn, void *user, int value) {
    Row *r = &rows[++rows_n];
    if (!m || (int)m > menus_n || strlen(label) > 96) bad("a row's page or label");
    r->menu = (int)m, r->kind = kind, r->value = value, r->fn = fn, r->user = user;
    strcpy(r->label, label), strcpy(r->text, d ? d : "");
    return (KeroItem)rows_n;
}
static int32_t KEROSENE_CALL k_tick(void *c, KeroTickFn f, void *u) { (void)u; if (c != &api) bad("the context"); on_tick = f; return 0; }
static KeroMenu KEROSENE_CALL k_menu(void *c, const char *t) { (void)c; strcpy(menus[++menus_n], t); return (KeroMenu)menus_n; }
static KeroItem KEROSENE_CALL k_action(void *c, KeroMenu m, const char *l, const char *d, KeroActionFn f, void *u) { (void)c; return add(m, 'a', l, d, (void *)f, u, 0); }
static KeroItem KEROSENE_CALL k_toggle(void *c, KeroMenu m, const char *l, const char *d, int32_t v, KeroToggleFn f, void *u) { (void)c; return add(m, 't', l, d, (void *)f, u, v); }
static KeroItem KEROSENE_CALL k_link(void *c, KeroMenu m, const char *l, const char *d, KeroMenu t) { KeroItem i = add(m, 'l', l, d, NULL, NULL, 0); (void)c; rows[i].target = (int)t; return i; }
static KeroItem KEROSENE_CALL k_info(void *c, KeroMenu m, const char *l, const char *d, KeroTextFn f, void *u) { (void)c; return add(m, 'i', l, d, (void *)f, u, 0); }
static KeroItem KEROSENE_CALL k_header(void *c, KeroMenu m, const char *l) { (void)c; return add(m, 'h', l, "", NULL, NULL, 0); }
static Row *row(KeroItem i) { if (!i || (int)i > rows_n) { bad("a row nobody knows"); i = 0; } return &rows[i]; }
static int32_t KEROSENE_CALL k_set_toggle(void *c, KeroItem i, int32_t v) { (void)c; if (row(i)->kind != 't') bad("not a switch"); row(i)->value = v; return 0; }
static int32_t KEROSENE_CALL k_visible(void *c, KeroItem i, int32_t v) { (void)c; row(i)->hidden = !v; return 0; }
static int32_t KEROSENE_CALL k_text(void *c, KeroItem i, const char *t) { (void)c; strcpy(row(i)->text, t); return 0; }
static void menu(void) { /* the menu as the player sees it */
    int i;
    for (i = 1; i <= rows_n; i++) if (!rows[i].hidden) {
        char t[100] = "";
        inside = 1;
        if (rows[i].kind == 'i') ((KeroTextFn)rows[i].fn)(rows[i].user, t, sizeof t);
        inside = 0;
        printf("ROW: %s > %s%s%s | %s\n", menus[rows[i].menu], rows[i].label, rows[i].kind == 't' ? rows[i].value ? " [on]" : " [off]" : *t ? ": " : rows[i].kind == 'l' ? " >" : "", t, rows[i].text);
    }
    fflush(stdout);
}
static void press(const char *what) {
    int i;
    for (i = 1; i <= rows_n; i++) if (!strcmp(rows[i].label, what) && !rows[i].hidden && rows[i].kind != 'l') {
        inside = 1;
        if (rows[i].kind == 'a') ((KeroActionFn)rows[i].fn)(rows[i].user);
        else if (rows[i].kind == 't') ((KeroToggleFn)rows[i].fn)(rows[i].user, rows[i].value = !rows[i].value);
        inside = 0;
        return;
    }
    printf("BAD: no row %s\n", what);
}
static void start_kerosene(void) {
    HMODULE m = GetModuleHandleW(L"JUNKYARD.asi");
    KeroseneAddonInfoFn info = (void *)GetProcAddress(m, "kerosene_addon_info");
    KeroseneAddonInitFn init = (void *)GetProcAddress(m, "kerosene_addon_init");
    const KeroseneAddonManifestV1 *man = (void *)GetProcAddress(m, "kerosene_addon_manifest");
    static KeroseneAddonInfoV1 i;
    int old = getenv("FAKE_KEROSENE") && !strcmp(getenv("FAKE_KEROSENE"), "old");
    i.size = sizeof i;
    if (!info || !init || !man || info(&i) || strcmp(i.id, man->id) || strcmp(i.version, man->version) || man->magic != KEROSENE_MANIFEST_MAGIC) { bad("who the addon is"); return; }
    api.size = old ? (uint32_t)offsetof(KeroseneApiV1, subscribe) : sizeof api;
    api.abi_major = 1, api.context = &api;
    api.register_tick = k_tick, api.menu_create = k_menu, api.add_action = k_action, api.add_toggle = k_toggle, api.add_link = k_link, api.add_info = k_info, api.item_set_toggle = k_set_toggle;
    if (!old) api.add_header = k_header, api.item_set_visible = k_visible, api.item_set_description = k_text;
    if (init(&api)) bad("the addon would not start");
}
static void frame(void) { /* what else happens in the game while the script waits */
    if (inside) bad("it waits in a call from Kerosene");
    if (!getenv("FAKE_DO")) return;
    if (waits == 40) start_kerosene();
    if (on_tick) { inside = 1; on_tick(NULL, 0.016); inside = 0; }
    if (!steps) steps = strcpy(wanted_steps, getenv("FAKE_DO"));
    while (*steps && atoi(steps) <= waits) {
        char *what = strchr(steps, ':') + 1, *end = strchr(what, ';');
        if (end) *end = 0;
        steps = end ? end + 1 : what + strlen(what);
        printf("DO: %s\n", what);
        if (!strcmp(what, "see")) see(), menu();
        else if (!strcmp(what, "respawn")) handle++, on_n = first_n, memcpy(on, first_on, sizeof on);
        else if (!strncmp(what, "wardrobe ", 9)) dress(what + 9);
        else if (!strncmp(what, "lead ", 5)) handle++, who_plays = what[5], on_n = 0;
        else press(what);
    }
}

#ifndef NO_LOOK /* ViceHook before 0.29.2 */
API int pedWornKeys(Ped p, Piece *out, int cap) { if (p.a != 5 || p.b != handle) return -1; memcpy(out, on, sizeof *on * (size_t)(on_n < cap ? on_n : cap)); return on_n; }
API BOOL pedWornEquip(Ped p, const uint8_t *key) {
    uint32_t code, at, pack;
    int i;
    memcpy(&code, key, 4), memcpy(&pack, key + 4, 4);
    if (inside) bad("putting on in a call from Kerosene");
    if (p.a != 5 || p.b != handle || key[11] != 0xFF || pack != 0x44E21C90 || key[8] != (lead() == 'L' ? 0x11 : 1) || key[9]) bad("a key");
    for (i = 0; i < on_n; i++) if (on[i].item == code) return TRUE;
    if (has("FAKE_REFUSE", code)) return FALSE;
    at = place_of("FAKE_ON", code);
    if (!at) at = place_of("FAKE_PLACE", code);
    put(code, at ? at : joaat("tshirts"));
    return TRUE;
}
API BOOL pedWornRemove(Ped p, uint32_t code) {
    int i;
    if (inside || p.b != handle) bad("taking off");
    for (i = 0; i < on_n; i++) if (on[i].item == code) { on[i] = on[--on_n]; return TRUE; }
    bad("taking off what isn't worn");
    return FALSE;
}
API int getHookFeature(const char *name) { return strcmp(name, "pedWornEquip") ? -1 : !getenv("FAKE_NEWGAME"); }
#endif

API void scriptRegister(HMODULE m, void (*f)(void)) { (void)m; run = f; }
API void scriptUnregister(HMODULE m) { (void)m; }
API void scriptWait(DWORD ms) { waits++; if (ms > 30000) { printf("resting\n"); fflush(stdout); ExitThread(0); } frame(); if (waits > (getenv("FAKE_WAITS") ? atoi(getenv("FAKE_WAITS")) : 420)) { printf("time is up\n"); fflush(stdout); ExitThread(0); } }
API void nativeInit(uint64_t x) { id = x; n = 0; }
API void nativePush64(uint64_t v) { if (n < 16) args[n++] = v; }
API BOOL nativeExists(uint64_t x) { return !(getenv("FAKE_OLD") && x == 0xD4C7C4BB3265B7A0ull); }
API void showNotification(const char *s) { printf("SAY: %s\n", s); fflush(stdout); }
API uint64_t *nativeCall(void) {
    uint64_t *g;
    memset(ret, 0, sizeof ret);
    switch (id) {
    case 0x6471F11FF69D8A77ull: if (waits > 5) ret[0] = 5, ret[1] = handle; break;
    case 0xD1F0E9882BD42914ull: ret[0] = 1; break;
    case 0x20D007B80AB8D37Full: ret[0] = waits < 12; break;
    case 0x6F9A64F38E2B40A7ull: break;
    case 0xCFF4391AEED220A9ull: if (n != 1 || (args[0] != 0xD058819F && args[0] != 0x072B3FF4)) bad("a character"); ret[0] = args[0] == 0xD058819F ? 70 : 71, ret[1] = 1; break;
    case 0x9351E011CE38F58Eull: if (n != 2 || args[1] != 1) bad("a record"); if (answers("record") && args[0] == (lead() == 'L' ? 70 : lead() == 'J' ? 71 : 0)) ret[0] = 5, ret[1] = handle; else if (args[0] == 71) ret[0] = 5, ret[1] = 999; break;
    case 0xC2AFEF69CD5E1C47ull: if (n != 2 || args[0] != 5) bad("the ped"); if (answers("ped")) ret[0] = lead() == 'L' ? 70 : lead() == 'J' ? 71 : 72, ret[1] = 1; break;
    case 0xE14D40F7F7B2B95Dull: if (n != 2 || (args[0] != 5 && args[1] != 1)) bad("the ped or the record"); ret[0] = args[0] == 70 ? 0xD058819F : args[0] == 71 ? 0x072B3FF4 : args[0] == 72 ? 0x89F3B0F2 : answers("itself") ? hash_of_lead() : 0; break;
    case 0x6BB683FC651CCE47ull: if (n != 1 || args[0]) bad("the player"); ret[0] = answers("player") ? hash_of_lead() : 0; break;
    case 0x8B7745B99260A055ull: if (n != 2 || args[0] != 5) bad("the ped"); ret[0] = lead() != 'L'; break;
    case 0x5C09919CEC2DCB5Dull: ret[0] = (uint32_t)(lead() == 'X' || !known() ? -1 : -12); break;
    case 0xE7A37576779202C1ull: g = (uint64_t *)(uintptr_t)args[4]; if ((int)args[0] != -12 || args[2] != 0x350BCC77 || args[3] != 0x3DABBFA7 || (uintptr_t)g % 16) bad("the wardrobe's call"); g[0] = 3; g[1] = 0; ret[0] = 1; break;
    case 0x3B546F7668FF1710ull: g = (uint64_t *)(uintptr_t)args[1]; if (n != 4 || (uintptr_t)g % 16) bad("an item's call"); ret[0] = (uint64_t)fill((uint8_t *)(uintptr_t)args[2], g[0], g[1]); break;
    case 0xD4C7C4BB3265B7A0ull: {
        uint8_t *out = (uint8_t *)(uintptr_t)args[3];
        uint64_t i = args[2];
        g = (uint64_t *)(uintptr_t)args[1];
        if (n != 4) bad("a child's call");
        if (g[0] == 1) { if (i == 0) rec(out, 9, 9, 0xB0B67F6B, 1, 7, 0, 0, 0); else fill(out, 2, (i - 1) << 32); ret[0] = i < 3; }
        else if (g[0] == 2) { if (i == 0) rec(out, 8, 8, 0x7A2BBA25, 2, g[1], 0, 0, 0); else fill(out, 3, g[1]); ret[0] = i < 2; }
        else if (g[0] == 3) ret[0] = (uint64_t)fill(out, 4, g[1] | i);
        break; }
    default: bad("a call nobody knows");
    }
    return ret;
}
API void fake_run(void) { if (run) run(); }

BOOL WINAPI DllMain(HINSTANCE self, DWORD why, void *x) {
    (void)self; (void)x;
    if (why == DLL_PROCESS_ATTACH) {
        dress(getenv("FAKE_ON"));
        first_n = on_n, memcpy(first_on, on, sizeof on);
        int w, i;
        for (w = 0; w < 2; w++) {
            const char *v = getenv("FAKE_OWN");
            own[w][owned[w]++] = w ? 0xF31883A7 : 0x28B9713F;
            for (i = 0; i < (getenv("FAKE_ON") ? 60 : 3000); i++) own[w][owned[w]++] = 0x10000000u + (uint32_t)i;
            while (v && *v) { own[w][owned[w]++] = (uint32_t)strtoul(v, NULL, 16); v = strchr(v, ','); if (v) v++; }
        }
    }
    return TRUE;
}
