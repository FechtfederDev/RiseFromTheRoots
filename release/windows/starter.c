/* Rise from the Roots launchers for Windows (GUI subsystem, no console window).
 *
 * One source file, two programs:
 *   -DRFR_SETUP  RiseFromTheRootsSetup.exe in the release folder: runs the bundled python\python.exe with
 *                setup\setup.py --oberflaeche --browser, or with the given command-line arguments instead.
 *   -DRFR_SPIEL  RiseFromTheRootsClient.exe in the game folder: creates userdata, checks DATA and GFX, adds --hd,
 *                --look and --overlay-font, writes a start log, imports savegames and presets from an existing
 *                Return to the Roots installation, then runs s25client.exe.
 *
 * DLL isolation: the child process gets a PATH made of its own folder and the Windows system folders only, and
 * PYTHONHOME, PYTHONPATH and PYTHONSTARTUP are removed, so DLLs of other software on the PATH cannot be loaded.
 * SEM_FAILCRITICALERRORS is inherited by the child, so the loader returns an error code for a broken DLL instead of
 * showing a dialog. There is no fallback to a system Python: only python\python.exe or the one named in RFR_PYTHON.
 *
 * Messages are shown in a message box, in German if Windows runs in German, otherwise in English. If
 * RFR_STARTER_MELDUNG names a file, they are appended to it instead (for headless tests).
 *
 * Build with MinGW-w64:
 *   x86_64-w64-mingw32-gcc -O2 -Wall -Wextra -Werror -municode -mwindows -D_WIN32_WINNT=0x0A00 -DRFR_SETUP \
 *       starter.c -o RiseFromTheRootsSetup.exe -s
 *   x86_64-w64-mingw32-gcc -O2 -Wall -Wextra -Werror -municode -mwindows -D_WIN32_WINNT=0x0A00 -DRFR_SPIEL \
 *       starter.c -o RiseFromTheRootsClient.exe -s
 * Release builds also link a resource object from x86_64-w64-mingw32-windres with the icon, version information and a
 * manifest (asInvoker, so Windows does not ask for administrator rights because of "Setup" in the name).
 * The programs import only kernel32, user32 and msvcrt.
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
#define WIN32_LEAN_AND_MEAN
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <wchar.h>

#if defined(RFR_SETUP) == defined(RFR_SPIEL)
#error "define exactly one of RFR_SETUP and RFR_SPIEL"
#endif

#ifdef RFR_SETUP
#define TITEL L"Rise from the Roots – Setup"
#else
#define TITEL L"Rise from the Roots"
#endif

#define LANG 32768
#define VIELLEICHT __attribute__((unused))   /* used by only one of the two programs */
#define TEXT2(en, de) (deutsch ? (de) : (en))   /* message in the display language of Windows */
#define ENTPACKEN_EN L"Please extract the whole zip first (right click → Extract All), then start “%ls” in the extracted folder."
#define ENTPACKEN_DE L"Bitte das zip zuerst vollständig entpacken (Rechtsklick → Alle extrahieren) und dann „%ls“ im entpackten Ordner starten."

static wchar_t hier[LANG];   /* folder of the executable, with trailing backslash */
static wchar_t name[MAX_PATH];
static BOOL deutsch;         /* display language of Windows is German */

static void utf8_anhaengen(const wchar_t *datei, const wchar_t *text) {
    HANDLE h = CreateFileW(datei, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_ALWAYS,
                           FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) return;
    int n = WideCharToMultiByte(CP_UTF8, 0, text, -1, NULL, 0, NULL, NULL);
    char *b = HeapAlloc(GetProcessHeap(), 0, (SIZE_T)n + 2);
    if (b) {
        WideCharToMultiByte(CP_UTF8, 0, text, -1, b, n, NULL, NULL);
        b[n - 1] = '\r'; b[n] = '\n';
        DWORD w;
        WriteFile(h, b, (DWORD)n + 1, &w, NULL);
        HeapFree(GetProcessHeap(), 0, b);
    }
    CloseHandle(h);
}

static void melden(const wchar_t *text, BOOL fehler) {
    wchar_t ziel[LANG];
    if (GetEnvironmentVariableW(L"RFR_STARTER_MELDUNG", ziel, LANG) > 0) {
        utf8_anhaengen(ziel, text);
        return;
    }
    MessageBoxW(NULL, text, TITEL, MB_OK | MB_SETFOREGROUND | (fehler ? MB_ICONERROR : MB_ICONINFORMATION));
}

static BOOL datei_da(const wchar_t *p) {
    DWORD a = GetFileAttributesW(p);
    return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
}

static BOOL VIELLEICHT ordner_da(const wchar_t *p) {
    DWORD a = GetFileAttributesW(p);
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY);
}

static void pfad(wchar_t *aus, const wchar_t *rel) {   /* `aus` = `hier` + `rel` */
    wcscpy(aus, hier);
    wcsncat(aus, rel, LANG - wcslen(aus) - 1);
}

static void klein(wchar_t *s) { CharLowerW(s); }

/* Started from inside the zip? Explorer then extracts only this one file to %TEMP%\Temp1_<name>.zip\..., 7-Zip and
 * WinRAR also extract to the temp folder, and nothing else lies next to it. The temp path often comes as a short (8.3)
 * name, so both paths are compared in long form. */
static BOOL aus_zip(void) {
    wchar_t h[LANG], t[LANG], tl[LANG];
    wcscpy(h, hier);
    if (GetLongPathNameW(hier, h, LANG) == 0) wcscpy(h, hier);
    klein(h);
    if (wcsstr(h, L".zip\\")) return TRUE;
    DWORD n = GetTempPathW(LANG, t);
    if (n == 0 || n >= LANG) return FALSE;
    if (GetLongPathNameW(t, tl, LANG) == 0) wcscpy(tl, t);
    klein(tl);
    return wcsncmp(h, tl, wcslen(tl)) == 0;
}

/* PATH made of our own folders and the system folders only; Python environment variables removed. */
static void umgebung_saeubern(const wchar_t *extra) {
    wchar_t sys[MAX_PATH], win[MAX_PATH], p[LANG];
    GetSystemDirectoryW(sys, MAX_PATH);
    GetWindowsDirectoryW(win, MAX_PATH);
    wcscpy(p, hier);
    if (extra) { wcsncat(p, L";", LANG - wcslen(p) - 1); wcsncat(p, extra, LANG - wcslen(p) - 1); }
    wcsncat(p, L";", LANG - wcslen(p) - 1); wcsncat(p, sys, LANG - wcslen(p) - 1);
    wcsncat(p, L";", LANG - wcslen(p) - 1); wcsncat(p, win, LANG - wcslen(p) - 1);
    wcsncat(p, L";", LANG - wcslen(p) - 1); wcsncat(p, sys, LANG - wcslen(p) - 1);
    wcsncat(p, L"\\Wbem", LANG - wcslen(p) - 1);
    SetEnvironmentVariableW(L"PATH", p);
    SetEnvironmentVariableW(L"PYTHONHOME", NULL);
    SetEnvironmentVariableW(L"PYTHONPATH", NULL);
    SetEnvironmentVariableW(L"PYTHONSTARTUP", NULL);
}

/* Command-line arguments after the program name, unchanged (quotes are kept). */
static const wchar_t *restargumente(void) {
    const wchar_t *c = GetCommandLineW();
    if (*c == L'"') { c++; while (*c && *c != L'"') c++; if (*c) c++; }
    else while (*c && *c != L' ' && *c != L'\t') c++;
    while (*c == L' ' || *c == L'\t') c++;
    return c;
}

/* Runs the child with stdout and stderr redirected to `log` (appended or truncated) and waits for it. Returns the exit
 * code, or -1 if the process could not be started (message in `fehler`). */
static long ausfuehren(const wchar_t *exe, wchar_t *zeile, const wchar_t *log, BOOL anhaengen, wchar_t *fehler) {
    SECURITY_ATTRIBUTES sa = {sizeof sa, NULL, TRUE};
    HANDLE out = CreateFileW(log, anhaengen ? FILE_APPEND_DATA : GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, &sa,
                             anhaengen ? OPEN_ALWAYS : CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    HANDLE nul = CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, &sa, OPEN_EXISTING, 0, NULL);
    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof si);
    si.cb = sizeof si;
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdInput = nul;
    si.hStdOutput = out;
    si.hStdError = out;
    BOOL ok = CreateProcessW(exe, zeile, NULL, NULL, TRUE, CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT, NULL, hier,
                             &si, &pi);
    DWORD fc = GetLastError();
    if (out != INVALID_HANDLE_VALUE) CloseHandle(out);
    if (nul != INVALID_HANDLE_VALUE) CloseHandle(nul);
    if (!ok) {
        wchar_t m[512] = L"";
        FormatMessageW(FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS, NULL, fc, 0, m, 512, NULL);
        _snwprintf(fehler, 2048, TEXT2(L"%ls could not be started (error %lu: %ls)",
                                       L"%ls konnte nicht starten (Fehler %lu: %ls)"), exe, fc, m);
        return -1;
    }
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD rc = 0;
    GetExitCodeProcess(pi.hProcess, &rc);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return (long)rc;
}

/* Last lines of a UTF-8 text file, for error messages. */
static void VIELLEICHT schluss(const wchar_t *datei, wchar_t *aus, int max) {
    aus[0] = 0;
    HANDLE h = CreateFileW(datei, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, 0, NULL);
    if (h == INVALID_HANDLE_VALUE) return;
    LARGE_INTEGER g;
    GetFileSizeEx(h, &g);
    DWORD n = g.QuadPart > 1500 ? 1500 : (DWORD)g.QuadPart, r = 0;
    LARGE_INTEGER pos;
    pos.QuadPart = g.QuadPart - n;
    SetFilePointerEx(h, pos, NULL, FILE_BEGIN);
    char b[1501];
    ReadFile(h, b, n, &r, NULL);
    CloseHandle(h);
    b[r] = 0;
    char *s = b;
    if (r == 1500) { while (*s && *s != '\n') s++; if (*s) s++; }   /* drop the first, truncated line */
    MultiByteToWideChar(CP_UTF8, 0, s, -1, aus, max);
}

#ifdef RFR_SETUP
static int starten(void) {
    wchar_t py[LANG], skript[LANG], log[LANG], zeile[LANG * 2], fehler[2048], text[LANG];
    if (GetEnvironmentVariableW(L"RFR_PYTHON", py, LANG) == 0) {
        pfad(py, L"python\\python.exe");
        if (!datei_da(py)) {
            _snwprintf(text, LANG, TEXT2(ENTPACKEN_EN L"\n\n(Missing: %ls)", ENTPACKEN_DE L"\n\n(Es fehlt: %ls)"), name, py);
            melden(text, TRUE);
            return 1;
        }
    }
    pfad(skript, L"setup\\setup.py");
    if (!datei_da(skript)) {
        _snwprintf(text, LANG, TEXT2(ENTPACKEN_EN L"\n\n(Missing: %ls)", ENTPACKEN_DE L"\n\n(Es fehlt: %ls)"), name, skript);
        melden(text, TRUE);
        return 1;
    }
    wchar_t py_ordner[LANG];
    pfad(py_ordner, L"python");
    umgebung_saeubern(py_ordner);
    SetEnvironmentVariableW(L"PYTHONUTF8", L"1");
    SetEnvironmentVariableW(L"PYTHONIOENCODING", L"utf-8");
    pfad(log, L"arbeit");
    CreateDirectoryW(log, NULL);
    pfad(log, L"arbeit\\setup-log.txt");
    const wchar_t *rest = restargumente();
    _snwprintf(zeile, LANG * 2, L"\"%ls\" \"%ls\" %ls", py, skript, *rest ? rest : L"--oberflaeche --browser");
    long rc = ausfuehren(py, zeile, log, FALSE, fehler);
    if (rc == -1) {   /* folder not writable (e.g. read-only USB drive): log to the temp folder */
        GetTempPathW(LANG, log);
        wcsncat(log, L"rfr-setup-log.txt", LANG - wcslen(log) - 1);
        rc = ausfuehren(py, zeile, log, FALSE, fehler);
    }
    if (rc == -1) {
        melden(fehler, TRUE);
        return 1;
    }
    if (rc != 0) {
        wchar_t s[1600];
        schluss(log, s, 1600);
        _snwprintf(text, LANG, TEXT2(L"The setup ended with error %ld (0x%08lX).\n\nLog: %ls\n\n%ls",
                                     L"Das Setup wurde mit Fehler %ld (0x%08lX) beendet.\n\nProtokoll: %ls\n\n%ls"),
                   rc, (unsigned long)rc, log, s);
        melden(text, TRUE);
    }
    return (int)rc;
}
#else
static void startlog(const wchar_t *sl, const wchar_t *text) { utf8_anhaengen(sl, text); }

/* Import of player data from a regular Return to the Roots installation, as the Linux start script does. RttR stores it
 * in <Saved Games>\Return To The Roots, otherwise in <Documents>\My Games\..., or in %APPDATA%\... (getHomePath in
 * System_Win32.cpp). Known folders are resolved through shell32, loaded at runtime from System32, so the executable
 * imports only core Windows DLLs. */
static const GUID ORDNER_SAVEDGAMES = {0x4C5C32FF, 0xBB9D, 0x43B0, {0xB5, 0xB4, 0x2D, 0x72, 0xE5, 0x4E, 0xAA, 0xA4}};
static const GUID ORDNER_DOKUMENTE = {0xFDD39AD0, 0x238F, 0x46AF, {0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7}};

static BOOL bekannter_ordner(const GUID *id, wchar_t *aus) {
    typedef HRESULT(WINAPI * Suche)(const GUID *, DWORD, HANDLE, PWSTR *);
    typedef void(WINAPI * Frei)(LPVOID);
    HMODULE sh = LoadLibraryExW(L"shell32.dll", NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
    HMODULE ole = LoadLibraryExW(L"ole32.dll", NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
    Suche suche = sh ? (Suche)(void (*)(void))GetProcAddress(sh, "SHGetKnownFolderPath") : NULL;
    Frei frei = ole ? (Frei)(void (*)(void))GetProcAddress(ole, "CoTaskMemFree") : NULL;
    PWSTR p = NULL;
    BOOL ok = suche && suche(id, 0, NULL, &p) == S_OK && p;
    if (ok) { wcsncpy(aus, p, MAX_PATH); aus[MAX_PATH] = 0; }   /* `aus` holds MAX_PATH + 1 characters */
    if (p && frei) frei(p);
    if (ole) FreeLibrary(ole);
    if (sh) FreeLibrary(sh);
    return ok;
}

/* First existing RttR folder: returns TRUE and its path in `aus` (without trailing backslash). */
static BOOL rttr_ordner(wchar_t *aus) {
    wchar_t basis[MAX_PATH + 1];
    DWORD n;
    if (bekannter_ordner(&ORDNER_SAVEDGAMES, basis)) {
        _snwprintf(aus, LANG, L"%ls\\Return To The Roots", basis);
        if (ordner_da(aus)) return TRUE;
    }
    if ((n = GetEnvironmentVariableW(L"USERPROFILE", basis, MAX_PATH)) > 0 && n < MAX_PATH) {
        _snwprintf(aus, LANG, L"%ls\\Saved Games\\Return To The Roots", basis);
        if (ordner_da(aus)) return TRUE;
    }
    if (bekannter_ordner(&ORDNER_DOKUMENTE, basis)) {
        _snwprintf(aus, LANG, L"%ls\\My Games\\Return To The Roots", basis);
        if (ordner_da(aus)) return TRUE;
    }
    if ((n = GetEnvironmentVariableW(L"APPDATA", basis, MAX_PATH)) > 0 && n < MAX_PATH) {
        _snwprintf(aus, LANG, L"%ls\\Return To The Roots", basis);
        if (ordner_da(aus)) return TRUE;
    }
    return FALSE;
}

static BOOL endet_auf(const wchar_t *name, const wchar_t *endungen) {   /* endungen: L".sav\0" or L".swd\0.wld\0.lua\0" */
    size_t n = wcslen(name);
    for (const wchar_t *e = endungen; *e; e += wcslen(e) + 1)
        if (n > wcslen(e) && _wcsicmp(name + n - wcslen(e), e) == 0) return TRUE;
    return FALSE;
}

/* Copies rttr\unter\* with a matching extension to userdata\unter\ where the file is missing or older. The RttR folder
 * is only read, never modified. Returns the number of copied files. */
static int uebernehmen(const wchar_t *rttr, const wchar_t *unter, const wchar_t *endungen) {
    wchar_t such[LANG], q[LANG], z[LANG], ziel[LANG];
    _snwprintf(such, LANG, L"%ls\\%ls\\*", rttr, unter);
    WIN32_FIND_DATAW f;
    HANDLE s = FindFirstFileW(such, &f);
    if (s == INVALID_HANDLE_VALUE) return 0;
    _snwprintf(ziel, LANG, L"%lsuserdata\\%ls", hier, unter);
    CreateDirectoryW(ziel, NULL);
    int n = 0;
    do {
        if ((f.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) || !endet_auf(f.cFileName, endungen)) continue;
        _snwprintf(q, LANG, L"%ls\\%ls\\%ls", rttr, unter, f.cFileName);
        _snwprintf(z, LANG, L"%ls\\%ls", ziel, f.cFileName);
        WIN32_FILE_ATTRIBUTE_DATA d;
        if (GetFileAttributesExW(z, GetFileExInfoStandard, &d) && CompareFileTime(&f.ftLastWriteTime, &d.ftLastWriteTime) <= 0)
            continue;
        if (CopyFileW(q, z, FALSE)) n++;   /* CopyFileW keeps the modification time: nothing is copied twice */
    } while (FindNextFileW(s, &f));
    FindClose(s);
    return n;
}

static void rttr_uebernehmen(const wchar_t *sl) {
    wchar_t rttr[LANG], q[LANG], z[LANG], text[LANG];
    if (!rttr_ordner(rttr)) {
        startlog(sl, L"RttR savegames: 0 imported (no RttR installation found)");
        return;
    }
    static const wchar_t *const erster_start[] = {L"CONFIG.INI", L"IngameOptions.ini"};
    for (int i = 0; i < 2; i++) {   /* only if userdata\ lacks them (the package ships its own CONFIG.INI) */
        _snwprintf(q, LANG, L"%ls\\%ls", rttr, erster_start[i]);
        _snwprintf(z, LANG, L"%lsuserdata\\%ls", hier, erster_start[i]);
        if (datei_da(q) && !datei_da(z)) CopyFileW(q, z, TRUE);
    }
    int sav = uebernehmen(rttr, L"SAVE", L".sav\0");
    int rpl = uebernehmen(rttr, L"REPLAYS", L".rpl\0");
    int pre = uebernehmen(rttr, L"PRESETS", L".ini\0");
    int kar = uebernehmen(rttr, L"MAPS", L".swd\0.wld\0.lua\0") + uebernehmen(rttr, L"WORLDS", L".swd\0.wld\0.lua\0");
    _snwprintf(text, LANG, L"RttR savegames: %d imported from %ls (replays %d, presets %d, maps %d)", sav, rttr, rpl,
               pre, kar);
    startlog(sl, text);
}

static int starten(void) {
    wchar_t p[LANG], sl[LANG], text[LANG], args[LANG] = L"", zeile[LANG * 2], fehler[2048], exe[LANG], log[LANG];
    SetCurrentDirectoryW(hier);
    pfad(p, L"userdata"); CreateDirectoryW(p, NULL);
    pfad(p, L"userdata\\SAVE"); CreateDirectoryW(p, NULL);
    pfad(p, L"userdata\\LOGS"); CreateDirectoryW(p, NULL);
    pfad(sl, L"userdata\\LOGS\\startlog.txt");
    pfad(exe, L"s25client.exe");
    if (!datei_da(exe)) {
        _snwprintf(text, LANG, TEXT2(ENTPACKEN_EN L"\n\n(s25client.exe is missing in %ls)",
                                     ENTPACKEN_DE L"\n\n(s25client.exe fehlt in %ls)"), name, hier);
        melden(text, TRUE);
        return 1;
    }
    pfad(p, L"S2\\DATA");
    if (ordner_da(p)) {
        _snwprintf(text, LANG, TEXT2(L"The folders DATA and GFX are one level too deep, in the subfolder S2.\n\nPlease move DATA "
                                     L"and GFX out of S2 directly into this folder, next to “%ls”:\n%ls",
                                     L"Die Ordner DATA und GFX liegen eine Ebene zu tief, im Unterordner S2.\n\nBitte DATA und "
                                     L"GFX aus S2 heraus direkt in diesen Ordner verschieben, neben „%ls“:\n%ls"), name, hier);
        startlog(sl, L"DATA and GFX are in S2\\ instead of the game folder");
        melden(text, TRUE);
        return 1;
    }
    wchar_t data[LANG], gfx[LANG];
    pfad(data, L"DATA"); pfad(gfx, L"GFX");
    if (!ordner_da(data) || !ordner_da(gfx)) {
        pfad(p, L"README.txt");
        const wchar_t *anleitung = datei_da(p) ? L"README.txt" : L"LIESMICH.txt";
        _snwprintf(text, LANG, TEXT2(L"The folders DATA and GFX of The Settlers II are missing.\n\nPlease run the setup "
                                     L"(RiseFromTheRootsSetup.exe), or copy the two folders DATA and GFX from your own installation "
                                     L"of The Settlers II Gold (e.g. GOG) into this folder, next to “%ls”:\n%ls\n\n"
                                     L"See %ls for details.",
                                     L"Die Ordner DATA und GFX von Die Siedler 2 fehlen.\n\nBitte das Setup "
                                     L"(RiseFromTheRootsSetup.exe) ausführen oder aus der eigenen Installation von Die Siedler 2 "
                                     L"Gold (z. B. GOG) die beiden Ordner DATA und GFX in diesen Ordner kopieren, direkt neben "
                                     L"„%ls“:\n%ls\n\nGenaueres steht in %ls."), name, hier, anleitung);
        startlog(sl, L"DATA or GFX missing");
        melden(text, TRUE);
        return 1;
    }
    wchar_t io[LANG], pal[LANG];
    pfad(io, L"DATA\\IO\\IO.DAT"); pfad(pal, L"GFX\\PALETTE\\PAL5.BBM");
    if (!datei_da(io) || !datei_da(pal)) {
        melden(TEXT2(L"The folders DATA and GFX are there, but incomplete (DATA\\IO\\IO.DAT or GFX\\PALETTE\\PAL5.BBM is "
                     L"missing).\n\nPlease copy DATA and GFX completely from your installation of The Settlers II again. If DATA "
                     L"contains another folder DATA, it was one level too deep.",
                     L"Die Ordner DATA und GFX sind da, aber unvollständig (es fehlt DATA\\IO\\IO.DAT oder "
                     L"GFX\\PALETTE\\PAL5.BBM).\n\nBitte DATA und GFX noch einmal vollständig aus der Siedler-2-Installation "
                     L"kopieren. Liegt in DATA ein weiterer Ordner DATA, war es eine Ebene zu tief."), TRUE);
        startlog(sl, L"DATA or GFX incomplete");
        return 1;
    }
    BOOL hd = FALSE, look, font;
    pfad(p, L"hd\\hd.json");
    hd = datei_da(p);
    if (!hd) {   /* texture packages hd\<id>\hd.json */
        WIN32_FIND_DATAW f;
        pfad(p, L"hd\\*");
        HANDLE s = FindFirstFileW(p, &f);
        if (s != INVALID_HANDLE_VALUE) {
            do {
                if ((f.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) && f.cFileName[0] != L'.') {
                    wchar_t q[LANG];
                    _snwprintf(q, LANG, L"%lshd\\%ls\\hd.json", hier, f.cFileName);
                    if (datei_da(q)) { hd = TRUE; break; }
                }
            } while (FindNextFileW(s, &f));
            FindClose(s);
        }
    }
    pfad(p, L"look\\look.json"); look = datei_da(p);
    pfad(p, L"overlayfont\\overlay_font.txt"); font = datei_da(p);
    /* Without a loadable graphics set the game shows the original graphics without look and shaders; --hd names the
     * folder for the hint in the main menu */
    wcscat(args, L" --look-needs-hd --hd hd");
    if (look) wcscat(args, L" --look look");
    if (font) wcscat(args, L" --overlay-font overlayfont");
    const wchar_t *rest = restargumente();
    umgebung_saeubern(NULL);
    SetEnvironmentVariableW(L"RTTR_USERDATA_DIR", L"userdata");

    SYSTEMTIME t;
    GetLocalTime(&t);
    DeleteFileW(sl);
    _snwprintf(text, LANG, L"Rise from the Roots start log %04d-%02d-%02d %02d:%02d:%02d (%ls)", t.wYear, t.wMonth,
               t.wDay, t.wHour, t.wMinute, t.wSecond, name);
    startlog(sl, text);
    _snwprintf(text, LANG, L"Folder: %ls", hier); startlog(sl, text);
    _snwprintf(text, LANG, L"Arguments:%ls %ls", args, rest); startlog(sl, text);
    startlog(sl, L"RTTR_USERDATA_DIR=userdata");
    startlog(sl, L"s25client.exe: yes");
    startlog(sl, L"DATA: yes");
    startlog(sl, L"GFX: yes");
    _snwprintf(text, LANG, L"HD packages hd\\*\\hd.json: %ls", hd ? L"yes" : L"no"); startlog(sl, text);
    _snwprintf(text, LANG, L"Look look\\look.json: %ls", look ? L"yes" : L"no"); startlog(sl, text);
    _snwprintf(text, LANG, L"Overlay font: %ls", font ? L"yes" : L"no"); startlog(sl, text);
    startlog(sl, L"Console output of the game: userdata\\LOGS\\console.txt");
    rttr_uebernehmen(sl);

    _snwprintf(zeile, LANG * 2, L"\"%ls\"%ls %ls", exe, args, rest);
    pfad(log, L"userdata\\LOGS\\console.txt");
    long rc = ausfuehren(exe, zeile, log, TRUE, fehler);
    if (rc == -1) {
        startlog(sl, fehler);
        melden(fehler, TRUE);
        return 1;
    }
    _snwprintf(text, LANG, L"Game ended with code %ld", rc);
    startlog(sl, text);
    if (rc != 0) {
        _snwprintf(text, LANG, TEXT2(L"The game ended with error %ld (0x%08lX).\n\nLogs: %lsuserdata\\LOGS (startlog.txt, console.txt)",
                                     L"Das Spiel wurde mit Fehler %ld (0x%08lX) beendet.\n\nProtokolle: %lsuserdata\\LOGS "
                                     L"(startlog.txt, console.txt)"), rc, (unsigned long)rc, hier);
        melden(text, TRUE);
    }
    return (int)rc;
}
#endif

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmd, int show) {
    (void)inst; (void)prev; (void)cmd; (void)show;
    SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32);    /* the launcher itself loads DLLs from System32 only */
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOOPENFILEERRORBOX);   /* inherited: no loader dialogs in the child */
    deutsch = PRIMARYLANGID(GetUserDefaultUILanguage()) == LANG_GERMAN;
    wchar_t exe[LANG];
    DWORD n = GetModuleFileNameW(NULL, exe, LANG);
    if (n == 0 || n >= LANG) return 1;
    wchar_t *s = wcsrchr(exe, L'\\');
    wcsncpy(name, s ? s + 1 : exe, MAX_PATH - 1);
    if (s) s[1] = 0;
    wcscpy(hier, exe);
    if (aus_zip()) {
        wchar_t text[LANG];
        _snwprintf(text, LANG, TEXT2(ENTPACKEN_EN, ENTPACKEN_DE), name);
        melden(text, TRUE);
        return 1;
    }
    return starten();
}
