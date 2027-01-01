"""Everything that talks to Windows itself. The rest of Game-Shelf reaches it through system.py.

The names in __all__ are what a file for another system would have to offer too.
"""
import ctypes
import os
import re
import struct
import subprocess
import threading
import time
import uuid
import winreg
from ctypes import wintypes

__all__ = ["home_country", "number_style", "NAME", "LISTED_AS", "PROGRAMS", "SHORTCUTS", "KINDS_TEXT", "EXAMPLE_FOLDER", "EXAMPLE_PROGRAM", "EXAMPLE_LOADER", "Declined",
           "private_folder", "steam_folder", "epic_folder", "gog_folder", "gog_account", "battlenet_folder", "battlenet_places",
           "uninstall_commands", "save_places", "is_full_path", "is_on_drive",
           "drive_ready", "bytes_written", "can_open", "open_address", "start_program", "start_gog", "is_running", "bring_forward_program", "open_folder", "about_program", "browse", "show_problem"]

NAME = "Windows"
LISTED_AS = "windows"  # in the list of save locations
PROGRAMS = (".exe", ".bat", ".cmd")  # the usual kind first
SHORTCUTS = (".lnk",)
KINDS_TEXT = "a program (.exe), a script (.bat or .cmd) or a shortcut (.lnk)"
EXAMPLE_FOLDER = r"D:\Games\My Game"
EXAMPLE_PROGRAM = r"D:\Games\My Game\game.exe"
EXAMPLE_LOADER = r"D:\Games\Skyrim\skse64_loader.exe"


class Declined(OSError):
    """The user said no when Windows asked for permission to start a program."""


# ---------------------------------------------------------------- where things are

def reg_value(root, key, name):
    try:
        with winreg.OpenKey(root, key) as k:
            return winreg.QueryValueEx(k, name)[0]
    except (OSError, ValueError):  # ValueError: a name that only Windows itself could make
        return None


def reg_text(root, key, name):
    """A value that should be text, or None. Any program can write there, so it may be of another kind, or have what no text of ours can."""
    value = reg_value(root, key, name)
    if not isinstance(value, str):
        return None
    value = value.partition("\0")[0].strip()
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:  # half a character
        return None
    return value or None


def reg_folder(root, key, name):
    """A value that should be the full path of a folder, or None. Whether it's there is for the caller to see."""
    path = os.path.expandvars(reg_text(root, key, name) or "").strip('" ')
    return path if is_full_path(path) and not re.match(r"[\\/]{2}\.[\\/]", path) else None  # \\.\NUL is a device, where Windows says every file exists


def home_country():
    """The country Windows is set to, such as "DE", or "" if it doesn't say."""
    try:
        text = ctypes.create_unicode_buffer(16)
        return text.value if ctypes.windll.kernel32.GetUserDefaultGeoName(text, len(text)) else ""
    except (OSError, AttributeError):  # Windows from before 2017 doesn't have it
        return ""


def number_style():
    """(what Windows puts between the items of a list, its decimal sign), such as (";", ","). Spreadsheets read CSV files by these."""
    found = []
    for what, usual in ((0x0C, ","), (0x0E, ".")):  # LOCALE_SLIST, LOCALE_SDECIMAL
        text = ctypes.create_unicode_buffer(8)
        try:
            ctypes.windll.kernel32.GetLocaleInfoEx(None, what, text, len(text))
        except (OSError, AttributeError):
            pass
        found.append(text.value if len(text.value) == 1 and text.value not in '"\r\n' else usual)
    return (";" if found[1] == "," else ",", found[1]) if found[0] == found[1] else tuple(found)


def private_folder():
    """A folder only this Windows account can open, or None."""
    return os.environ.get("LOCALAPPDATA")


def steam_folder():
    return reg_folder(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath")


def epic_folder():
    return reg_folder(winreg.HKEY_CURRENT_USER, r"Software\Epic Games\EpicGamesLauncher", "AppDataPath")


def gog_folder():
    return os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "GOG.com", "Galaxy")


def gog_account():
    """(id, name) of who is signed in to GOG Galaxy."""
    key = r"Software\GOG.com\Galaxy\settings"
    number = reg_value(winreg.HKEY_CURRENT_USER, key, "userId")
    return str(number) if type(number) is int and number else reg_text(winreg.HKEY_CURRENT_USER, key, "userId") or "", reg_text(winreg.HKEY_CURRENT_USER, key, "username") or ""


UNINSTALL = r"SOFTWARE\%sMicrosoft\Windows\CurrentVersion\Uninstall"


def battlenet_folder():
    return reg_folder(winreg.HKEY_LOCAL_MACHINE, UNINSTALL % "WOW6432Node\\" + r"\Battle.net", "InstallLocation")


def battlenet_places():
    """Where Battle.net keeps its files: its helper's folder, the one with its catalog and logs, and its settings file."""
    return {"agent": os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "Battle.net", "Agent"),
            "cache": os.path.join(os.environ.get("LOCALAPPDATA", ""), "Battle.net"),
            "settings": os.path.join(os.environ.get("APPDATA", ""), "Battle.net", "Battle.net.config")}


def uninstall_commands():
    """The command for each program in Windows' list of installed programs, for all users of the PC."""
    found = []
    for part in ("WOW6432Node\\", ""):
        names = []
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, UNINSTALL % part) as listed:
                for i in range(winreg.QueryInfoKey(listed)[0]):
                    names.append(winreg.EnumKey(listed, i))
        except OSError:  # not there, or a program was removed meanwhile: go on with what was listed
            pass
        found += [reg_text(winreg.HKEY_LOCAL_MACHINE, UNINSTALL % part + "\\" + n, "UninstallString") for n in names]
    return [command for command in found if command]


def known_folder(guid, fallback):
    """Ask Windows, because Documents and Saved Games can be moved, for example into OneDrive."""
    out = ctypes.c_wchar_p()
    raw = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le)
    try:
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(raw), 0, None, ctypes.byref(out)) == 0:
            return out.value
        return fallback
    finally:
        ctypes.windll.ole32.CoTaskMemFree(out)


def documents():
    return known_folder("FDD39AD0-238F-46AF-ADB4-6C85480369C7", os.path.join(os.path.expanduser("~"), "Documents"))


def save_places():
    """What the parts of a path like <winAppData> in the list of save locations stand for here."""
    home, env = os.path.expanduser("~"), os.environ.get
    ubisoft = reg_folder(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Ubisoft\Launcher", "InstallDir") or os.path.join(
        env("PROGRAMFILES(X86)", ""), "Ubisoft", "Ubisoft Game Launcher")
    return {
        "<osUserName>": env("USERNAME", ""), "<winAppData>": env("APPDATA"), "<winLocalAppData>": env("LOCALAPPDATA"),
        "<winDocuments>": documents(),
        "<winProgramData>": env("PROGRAMDATA"), "<winPublic>": env("PUBLIC"), "<winDir>": env("WINDIR"), "<ubisoft>": ubisoft,
        "<savedGames>": known_folder("4C5C32FF-BB9D-43B0-B5B4-2D72E54EAAA4", os.path.join(home, "Saved Games")),
    }


def is_full_path(path):
    return os.path.isabs(path) and bool(os.path.splitdrive(path)[0])


def is_on_drive(path):
    """Whether it's a full path on a drive with a letter, so not one on the network."""
    return bool(re.match(r"[A-Za-z]:[\\/]", path))


def drive_ready(path):
    """False if the drive the path is on isn't there, such as one that's unplugged."""
    return os.path.isdir(os.path.splitdrive(path)[0] + os.sep)


# ---------------------------------------------------------------- opening and starting things

def can_open(address):
    """Whether a program for links like this one is here. If not, Windows would offer to look for one in its store."""
    kind = address.partition(":")[0]
    if reg_value(winreg.HKEY_CLASSES_ROOT, kind, "URL Protocol") is None:
        return False
    command = os.path.expandvars(reg_text(winreg.HKEY_CLASSES_ROOT, kind + r"\shell\open\command", "") or "")
    program = re.match(r'"([^"]+)"', command)  # left behind by an uninstall, it names a program that's gone
    return not program or os.path.isfile(program[1])


def open_address(address):
    """Open a link such as steam://open/main with the program it belongs to."""
    os.startfile(address)


def start_program(program, args):
    """Start it from its own folder, because script extenders look for the game beside them."""
    try:
        os.startfile(program, "open", args, os.path.dirname(program))
    except OSError as e:
        if getattr(e, "winerror", 0) == 1223:
            raise Declined(*e.args) from e
        raise


def start_gog(number, folder):
    """Have GOG Galaxy start an installed game. False if Galaxy isn't there."""
    place = reg_folder(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\GOG.com\GalaxyClient\paths", "client")
    client = os.path.join(place or "", "GalaxyClient.exe")
    if not os.path.isfile(client):
        return False
    subprocess.Popen(f'"{client}" /command=runGame /gameId={number} /path="{folder}"', cwd=place)
    return True


class ProcessEntry(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("id", wintypes.DWORD), ("heap", ctypes.c_size_t), ("module", wintypes.DWORD),
                ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
                ("name", wintypes.WCHAR * 260)]


kernel32 = ctypes.WinDLL("kernel32")
kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                     ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
for name in ("Process32FirstW", "Process32NextW"):
    getattr(kernel32, name).argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]


def bytes_written(path):
    """How much of a file has been written, for one that was given its full size first. 0 if the drive can't tell.

    It only asks for the file's attributes and shares everything, so it can't get in the way of the program writing it.
    """
    file = kernel32.CreateFileW(path, 0x80, 7, None, 3, 0, None)
    if file == wintypes.HANDLE(-1).value:
        return 0
    try:
        out, got = ctypes.create_string_buffer(16 + 24 * 64), wintypes.DWORD()
        if not kernel32.DeviceIoControl(file, 0x90284, None, 0, out, len(out), ctypes.byref(got), None):  # FSCTL_QUERY_FILE_REGIONS
            return 0
        count = struct.unpack_from("<I", out, 8)[0]
        regions = [struct.unpack_from("<qqI", out, 16 + 24 * i) for i in range(min(count, 64))]
        return sum(length for _, length, kind in regions if kind & 1)  # 1: holds real data
    finally:
        kernel32.CloseHandle(file)


def is_running(program):
    """Whether a program with this file name is running."""
    return bool(processes_of(program))


def processes_of(program):
    """The numbers of the running processes with this file name."""
    found = set()
    processes, entry = kernel32.CreateToolhelp32Snapshot(2, 0), ProcessEntry()  # 2 = the list of processes
    entry.size = ctypes.sizeof(entry)
    try:
        more = kernel32.Process32FirstW(processes, ctypes.byref(entry))
        while more:
            if entry.name.casefold() == program.casefold():
                found.add(entry.id)
            more = kernel32.Process32NextW(processes, ctypes.byref(entry))
        return found
    finally:
        kernel32.CloseHandle(processes)


# ---------------------------------------------------------------- opening a folder in File Explorer, on top of the browser
#
# Windows doesn't let a background program take the focus, so a folder it opens can land behind
# the browser. Raising the window is allowed, so find the Explorer window and do that.

user32 = ctypes.WinDLL("user32")
VISITOR = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [VISITOR, wintypes.LPARAM]
user32.GetClassNameW.argtypes = user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
for name in ("IsWindowVisible", "IsIconic", "SetForegroundWindow"):
    getattr(user32, name).argtypes = [wintypes.HWND]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]

RESTORE = 9
TOPMOST, NOT_TOPMOST = wintypes.HWND(-1), wintypes.HWND(-2)
KEEP_SIZE_AND_PLACE = 0x0001 | 0x0002


def explorer_windows():
    """{window handle: title} for open File Explorer windows, topmost first."""
    found = {}

    def visit(window, _):
        text = ctypes.create_unicode_buffer(512)
        user32.GetClassNameW(window, text, 512)
        if text.value == "CabinetWClass" and user32.IsWindowVisible(window):
            user32.GetWindowTextW(window, text, 512)
            found[window] = text.value
        return True

    user32.EnumWindows(VISITOR(visit), 0)
    return found


def raise_window(window):
    if user32.IsIconic(window):
        user32.ShowWindow(window, RESTORE)
    # Topmost for an instant: this moves it above the browser without leaving it pinned there.
    user32.SetWindowPos(window, TOPMOST, 0, 0, 0, 0, KEEP_SIZE_AND_PLACE)
    user32.SetWindowPos(window, NOT_TOPMOST, 0, 0, 0, 0, KEEP_SIZE_AND_PLACE)
    user32.SetForegroundWindow(window)  # Windows may refuse the focus; the window is on top anyway


def main_window(program):
    """The biggest window with a title that this program shows, or None if it has none, for example while it's only beside the clock."""
    processes, found = processes_of(program), []

    def visit(window, _):
        owner, place = wintypes.DWORD(), wintypes.RECT()
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        text = ctypes.create_unicode_buffer(8)
        if owner.value in processes and user32.IsWindowVisible(window) and user32.GetWindowTextW(window, text, 8):
            user32.GetWindowRect(window, ctypes.byref(place))
            found.append(((place.right - place.left) * (place.bottom - place.top), window))
        return True

    user32.EnumWindows(VISITOR(visit), 0)
    return max(found)[1] if found else None


def bring_forward_program(program):
    """Put a running program's window on top. False if it shows none."""
    window = main_window(program)
    if window:
        raise_window(window)
    return bool(window)


# Prints the handle of the window showing exactly this folder. Titles aren't enough: "Quest" and
# "quest-old" look alike, and folders in different places can share a name.
FIND_BY_PATH = """
$want = $env:GAME_SHELF_FOLDER.TrimEnd('\\')
foreach ($w in (New-Object -ComObject Shell.Application).Windows()) {
  try { if ($w.Document.Folder.Self.Path.TrimEnd('\\') -eq $want) { $w.HWND; break } } catch {}
}
"""


def window_showing(path):
    try:
        found = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", FIND_BY_PATH],
            env={**os.environ, "GAME_SHELF_FOLDER": os.path.normpath(path)}, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return None
    return int(found[0]) if found and found[0].isdigit() else None


def bring_forward(before, path):
    # Explorer either opens a new window or reuses one already showing this folder. Look for
    # both at once, and never settle for a window that merely looks similar.
    reused = []
    lookup = threading.Thread(target=lambda: reused.append(window_showing(path)), daemon=True)
    lookup.start()
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        time.sleep(0.1)
        new = [w for w in explorer_windows() if w not in before]
        if new:
            time.sleep(0.15)  # let Explorer finish placing it
            return raise_window(new[0])
        if reused and reused[0]:
            return raise_window(reused[0])
    window = window_showing(path)  # a slow Explorer may have reused a window after the first look
    if window:
        raise_window(window)


def open_folder(path):
    before = explorer_windows()
    os.startfile(path)
    threading.Thread(target=bring_forward, args=(before, path), daemon=True).start()


# ---------------------------------------------------------------- programs and Windows' own windows

def about_program(program):
    """(product name, company) that a program states about itself."""
    try:
        version = ctypes.WinDLL("version")
        size = version.GetFileVersionInfoSizeW(program, None)
        block = ctypes.create_string_buffer(size)
        if not size or not version.GetFileVersionInfoW(program, 0, size, block):
            return "", ""
        text = block.raw.decode("utf-16-le", "replace")
    except OSError:
        return "", ""
    return tuple((m[1].strip()[:200] if (m := re.search(name + r"\0+([^\0\x01-\x1f]+)\0", text)) else "")
                 for name in ("ProductName", "CompanyName"))


def show_problem(title, text):
    ctypes.windll.user32.MessageBoxW(None, text, title, 0x10030)


class OpenFile(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("owner", wintypes.HWND), ("instance", wintypes.HINSTANCE), ("filter", wintypes.LPCWSTR),
                ("customFilter", wintypes.LPWSTR), ("maxCustomFilter", wintypes.DWORD), ("filterIndex", wintypes.DWORD),
                ("file", ctypes.c_void_p), ("maxFile", wintypes.DWORD), ("fileTitle", wintypes.LPWSTR), ("maxFileTitle", wintypes.DWORD),
                ("initialDir", wintypes.LPCWSTR), ("title", wintypes.LPCWSTR), ("flags", wintypes.DWORD), ("fileOffset", wintypes.WORD),
                ("fileExtension", wintypes.WORD), ("defExt", wintypes.LPCWSTR), ("custData", wintypes.LPARAM), ("hook", ctypes.c_void_p),
                ("template", wintypes.LPCWSTR), ("reserved", ctypes.c_void_p), ("reserved2", wintypes.DWORD), ("flagsEx", wintypes.DWORD)]


class BrowseInfo(ctypes.Structure):
    _fields_ = [("owner", wintypes.HWND), ("root", ctypes.c_void_p), ("name", ctypes.c_void_p), ("title", wintypes.LPCWSTR),
                ("flags", wintypes.UINT), ("callback", ctypes.c_void_p), ("param", wintypes.LPARAM), ("image", ctypes.c_int)]


FILTERS = {"program": "Programs\0*.exe;*.bat;*.cmd;*.lnk\0All files\0*.*\0\0", "picture": "Pictures\0*.png;*.jpg;*.jpeg;*.webp;*.gif\0\0",
           "table": "CSV files\0*.csv\0\0"}


def browse(what, start):
    """Let the user pick a "program", "picture" or "folder", or the folder their "games" are in. Returns its path, or "" if they cancelled.

    start is the folder to begin in. For a "table", which is saved instead of opened, it's the suggested name.
    """
    user32, ole32 = ctypes.WinDLL("user32"), ctypes.WinDLL("ole32")
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4,
                                       wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.DestroyWindow.argtypes = user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    ole32.CoInitialize.argtypes = [ctypes.c_void_p]
    begun = ole32.CoInitialize(None) >= 0
    # An unseen window that stays on top, so the one it opens isn't lost behind the browser.
    owner = user32.CreateWindowExW(0x8 | 0x80, "STATIC", "Game-Shelf", 0x80000000, 300, 200, 0, 0, None, None, None, None)
    try:
        user32.SetForegroundWindow(owner)
        if what in ("folder", "games"):
            shell32 = ctypes.WinDLL("shell32")
            shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
            shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(BrowseInfo)]
            shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
            ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
            info = BrowseInfo(owner=owner, title="Choose the folder that your games are in" if what == "games" else "Choose the game's folder", flags=0x1 | 0x10 | 0x40 | 0x200)
            item = shell32.SHBrowseForFolderW(ctypes.byref(info))
            if not item:
                return ""
            path = ctypes.create_unicode_buffer(1024)
            shell32.SHGetPathFromIDListW(item, path)
            ole32.CoTaskMemFree(item)
            return path.value
        saving = what == "table"
        path = ctypes.create_unicode_buffer(start if saving else "", 4096)
        titles = {"program": "Choose the game's program", "picture": "Choose a cover picture", "table": "Export games"}
        ask = OpenFile(owner=owner, filter=FILTERS[what], filterIndex=1, file=ctypes.addressof(path), maxFile=4096,
                       initialDir=documents() if saving else start or None, title=titles[what], defExt="csv" if saving else None,
                       flags=0x80000 | 0x800 | 0x8 | 0x4 | (0x2 if saving else 0x1000))  # 2: ask before replacing a file
        ask.size = ctypes.sizeof(ask)
        comdlg32 = ctypes.WinDLL("comdlg32")
        dialog = comdlg32.GetSaveFileNameW if saving else comdlg32.GetOpenFileNameW
        dialog.argtypes = [ctypes.POINTER(OpenFile)]
        return path.value if dialog(ctypes.byref(ask)) else ""
    finally:
        user32.DestroyWindow(owner)
        if begun:
            ole32.CoUninitialize()
