/* A pretend game image: big, as the real one is, with the signature check that the real one has. check(0, record) is 1 when the
   signature of an archive would be looked at. TWICE has it two times, OTHER not at all (another version of the game). */
#include <windows.h>
#ifndef OTHER
#define HAS ".byte 0x8A,0x42,0x08,0xA8,0x01,0x0F,0x94,0xC2,0xE9\n"
#else
#define HAS ".byte 0x8A,0x42,0x08,0x90,0xA8,0x01,0x0F,0x94,0xC2,0xE9\n"
#endif
__asm__(".text\n.globl check\ncheck:\n" HAS ".long done - . - 4\n.byte 0xCC,0xCC\n"
#ifdef TWICE
        HAS ".long done - . - 4\n"
#endif
        "done: movzbl %dl,%eax\nret\n");
extern int check(void *, void *);
char big[70 << 20];
__declspec(dllexport) int needs_signature(void) { char record[16] = {0}; return check(big, record); }
BOOL WINAPI DllMain(HINSTANCE a, DWORD b, LPVOID c) { (void)a, (void)b, (void)c; return TRUE; }
