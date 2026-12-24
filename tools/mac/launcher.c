/* What JUNKYARD.app and ViceTools.app start with: it opens the app with the Python inside JUNKYARD.app, and ends. So a second click
 * opens a new start, which shows the window that is there already.
 *
 * Built twice, once with -DVICETOOLS. ViceTools.app is only this and an icon: the program itself is in JUNKYARD.app.
 */
#include <fcntl.h>
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#ifdef VICETOOLS
#define NAME "ViceTools"
#define SCRIPT "vicetools.pyw"
#else
#define NAME "JUNKYARD"
#define SCRIPT "start.pyw"
#endif

static int tell(const char *text) {
    execl("/usr/bin/osascript", "osascript", "-e", "on run argv", "-e",
          "display dialog (item 1 of argv) with title \"" NAME "\" buttons {\"OK\"} default button 1 with icon stop", "-e", "end run", text, (char *)NULL);
    return 1;
}

static int up(char *path) { /* the folder that holds it */
    char *s = strrchr(path, '/');
    if (!s || s == path) return 0;
    *s = 0;
    return 1;
}

int main(int argc, char **argv) {
    char raw[PATH_MAX], me[PATH_MAX], app[PATH_MAX], py[PATH_MAX], script[PATH_MAX], cache[PATH_MAX], place[4][PATH_MAX];
    uint32_t size = sizeof raw;
    const char *home = getenv("HOME");
    int i, found = 0;
    if (_NSGetExecutablePath(raw, &size) || !realpath(raw, me)) return tell("This app couldn't find itself.");
    up(me), up(me), up(me); /* X.app/Contents/MacOS/X -> X.app */
#ifdef VICETOOLS
    up(me);
    snprintf(place[0], PATH_MAX, "%.900s/JUNKYARD.app", me);
#else
    snprintf(place[0], PATH_MAX, "%.900s", me);
#endif
    snprintf(place[1], PATH_MAX, "/Applications/JUNKYARD.app");
    snprintf(place[2], PATH_MAX, "%.900s/Applications/JUNKYARD.app", home ? home : "");
    snprintf(place[3], PATH_MAX, "/Applications/JUNKYARD/JUNKYARD.app");
    for (i = 0; i < 4 && !found; i++) {
        snprintf(app, sizeof app, "%.900s/Contents/Resources/app", place[i]);
        snprintf(py, sizeof py, "%.950s/python/bin/python3.12", app);
        found = !access(py, X_OK);
    }
#ifdef VICETOOLS
    if (!found) return tell("ViceTools needs JUNKYARD.app. Put both apps in your Applications folder, then open it again.");
#else
    if (!found) return tell("A part of JUNKYARD is missing. Unpack the download again.");
#endif
    snprintf(script, sizeof script, "%.950s/" SCRIPT, app);
    snprintf(cache, sizeof cache, "pycache_prefix=%.900s/Library/Caches/JUNKYARD", home ? home : "/tmp");

    char *words[argc + 8];
    int n = 0;
    words[n++] = "python3.12", words[n++] = "-I", words[n++] = "-X", words[n++] = "utf8", words[n++] = "-X", words[n++] = cache, words[n++] = script;
    for (i = 1; i < argc; i++)
        if (strncmp(argv[i], "-psn_", 5)) words[n++] = argv[i];
    words[n] = NULL;
    if (n > 7) { /* started in Terminal with a command */
        execv(py, words);
        return 1;
    }
    pid_t child = fork();
    if (!child) {
        int none = open("/dev/null", O_RDWR);
        setsid();
        dup2(none, 0), dup2(none, 1), dup2(none, 2);
        execv(py, words);
        _exit(127);
    }
    for (i = 0; child > 0 && i < 30; i++) { /* macOS ends a program that it doesn't trust at once */
        int how;
        usleep(100000);
        if (waitpid(child, &how, WNOHANG) == child) {
            if ((WIFSIGNALED(how) && WTERMSIG(how) == SIGKILL) || (WIFEXITED(how) && WEXITSTATUS(how) == 127))
                return tell("macOS stopped " NAME ", because it is a download without an Apple signature. \"READ ME FIRST\", beside the apps, says how to allow it.");
            break;
        }
    }
    return child < 0;
}
