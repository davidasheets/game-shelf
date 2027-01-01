"""Check that the built Game-Shelf.exe works: py standalone\\check.py

It starts a copy in an empty temporary folder, so your own data isn't touched, looks at the window and the local server,
and closes it again. It ends with an error if anything is wrong, which stops a release on GitHub.

All of that happens on a desktop of its own that's never shown, so no windows appear while you work. To see them, add --show.
"""
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import winreg
from ctypes import wintypes

import build
import signing

HERE = os.path.dirname(os.path.abspath(__file__))
KEY = "key-for-this-check"
user32 = ctypes.WinDLL("user32")
VISITOR = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [VISITOR, wintypes.LPARAM]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]


def check(what, good, more=""):
    print(("ok    " if good else "WRONG ") + what + (f": {more}" if more and not good else ""), flush=True)
    if not good:
        raise SystemExit(1)


def wait(seconds, look):
    """The first true answer from look, or its last one when the time is up."""
    end = time.monotonic() + seconds
    while True:
        found = look()
        if found or time.monotonic() > end:
            return found
        time.sleep(.25)


def ask(url, body=None, **headers):
    data = None if body is None else json.dumps(body).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=20) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")
    except OSError:
        return 0, ""


def windows(process):
    """{title: handle} of the visible windows of a process."""
    found = {}

    def visit(window, _):
        owner, text = wintypes.DWORD(), ctypes.create_unicode_buffer(200)
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == process.pid and user32.IsWindowVisible(window):
            user32.GetWindowTextW(window, text, 200)
            found[text.value] = window
        return True

    user32.EnumWindows(VISITOR(visit), 0)
    return found


def has_webview():
    """Whether Windows' WebView2 part, which draws the page, is on this PC."""
    place = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for root, key in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + place), (winreg.HKEY_CURRENT_USER, "Software\\" + place)):
        try:
            with winreg.OpenKey(root, key) as k:
                if winreg.QueryValueEx(k, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            pass
    return False


def drawing(folder, option=""):
    """Whether WebView2 is running for the copy in this folder, and with this option."""
    script = "@(Get-CimInstance Win32_Process -Filter \"Name='msedgewebview2.exe'\" | Where-Object { $_.CommandLine.Contains($env:CHECK_FOLDER) -and $_.CommandLine.Contains($env:CHECK_OPTION) }).Count"
    done = subprocess.run(["powershell", "-NoProfile", "-Command", script], env={**os.environ, "CHECK_FOLDER": folder, "CHECK_OPTION": option}, capture_output=True, text=True)
    return done.stdout.strip() not in ("", "0")


class Running:
    """A process that something else started."""
    def __init__(self, pid):
        self.pid = pid


def processes(where):
    """Ids of the processes for which this PowerShell condition is true."""
    done = subprocess.run(["powershell", "-NoProfile", "-Command", f"Get-CimInstance Win32_Process | Where-Object {{ {where} }} | ForEach-Object ProcessId"],
                          capture_output=True, text=True)
    return [int(n) for n in done.stdout.split()]


def end_with(pid, code):
    """End a process with this exit code."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(1, False, pid)
    kernel.TerminateProcess(handle, code)
    kernel.CloseHandle(handle)


def check_update(built, place, plain):
    """plain: a folder for the keys made here, since OpenSSL can't open a path in another alphabet. The exe itself can.

    Put another version in place of this one, the way the server asks for it: by ending with the code 5.

    The built exe has to refuse one that's signed with keys made here. A copy that differs only in accepting those keys shows the rest.
    """
    words = "only for this check"
    for name in ("keys", "public", "ours"):
        os.makedirs(os.path.join(place if name == "ours" else plain, name))
    keys = {kind: signing.make_key(kind, os.path.join(plain, "keys"), words, os.path.join(plain, "public")) for kind in signing.KINDS}
    public = signing.public_keys(os.path.join(plain, "public"))
    exe = os.path.join(place, "ours", "Game-Shelf.exe")
    build.compile_exe(exe, public)
    signed = lambda kind, data: signing.signature("99.0.0", data, keys[kind], words, public)
    try_update(built, lambda data: signed("main", data), None)
    try_update(exe, lambda data: signed("main", data), lambda data: signed("spare", data))


# Goes into the unpacked web.py of a copy made here: GitHub's answers come from a folder, and once a file called "go" is there,
# the server is asked to install the update, with the same request that the button on the page sends.
MADE_UP = """

import json, os, threading, time
RELEASE = %r


def made_up(request, timeout):
    return open(os.path.join(RELEASE, request.full_url.rpartition("/")[2]), "rb")


def press():
    while not os.path.exists(os.path.join(RELEASE, "go")):
        time.sleep(.1)
    import __main__ as app
    body = json.dumps({"action": "install", "version": "99.0.0"}).encode()
    with urllib.request.urlopen(urllib.request.Request(app.URL + "api/updates", body, {"X-Token": app.TOKEN}), timeout=60) as reply:
        reply.read()


opener.open = made_up
threading.Thread(target=press, daemon=True).start()
"""


def release(folder, new, signature):
    """Version 99.0.0 as GitHub would describe it."""
    assets = []
    os.makedirs(folder)
    for name, data in (("Game-Shelf.exe", new), ("Game-Shelf.exe.sig", signature)):
        with open(os.path.join(folder, name), "wb") as f:
            f.write(data)
        assets.append({"name": name, "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
                       "browser_download_url": f"https://github.com/davidasheets/game-shelf/releases/download/v99.0.0/{name}"})
    with open(os.path.join(folder, "latest"), "w", encoding="utf-8") as f:
        json.dump({"tag_name": "v99.0.0", "assets": assets}, f)


def try_update(exe, first_signature, second_signature):
    """Without a second signature, the exe shouldn't accept the first. With one, the first is for a file that's no program."""
    home = os.path.join(os.path.dirname(exe), "Game-Shelf-data")
    folder, path = os.path.join(home, "update"), exe.replace("'", "''")
    with open(exe, "rb") as f:
        before = f.read()
    after = before + b"another version"  # Windows ignores what's added at the end

    def running():
        found = processes(f"$_.ExecutablePath -eq '{path}'")
        return Running(found[0]) if len(found) == 1 else None

    def opened(but):
        app = running()
        return app if app and app.pid != but and "Game-Shelf" in windows(app) else None

    def replace(app, new, sign):
        server = wait(30, lambda: processes(f"$_.ParentProcessId -eq {app.pid} -and $_.Name -eq 'pythonw.exe'"))
        if not server:
            sys.exit(f"Its server wasn't found. Still running: {bool(processes(f'$_.ProcessId -eq {app.pid}'))}. Its windows: {list(windows(app))}")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "Game-Shelf.exe"), "wb") as f:
            f.write(new)
        with open(os.path.join(folder, "Game-Shelf.exe.sig"), "wb") as f:
            f.write(sign(new))
        end_with(server[0], 5)

    def cleared():  # which it does once its page is open
        return wait(40, lambda: not os.path.exists(folder))

    first = subprocess.Popen([exe], cwd=os.path.dirname(exe))
    app = first
    try:
        wait(40, lambda: "Game-Shelf" in windows(first) and drawing(home))
        time.sleep(2)
        if second_signature:  # for the copy that opens next: it's only unpacked again for another version
            made = os.path.join(os.path.dirname(exe), "release")
            release(made, after, second_signature(after))
            with open(os.path.join(home, "program", "web.py"), "a", encoding="utf-8") as f:
                f.write(MADE_UP % made)
        replace(first, b"This isn't a program." if second_signature else after, first_signature)
        told = wait(40, lambda: next((w for title, w in windows(first).items() if title == "Game-Shelf"), None) if not drawing(home) else None)
        check("an update that doesn't work is undone, and says so" if second_signature else "an update signed by someone else is refused, and says so", told)
        with open(exe, "rb") as f:
            check("the version from before is back" if second_signature else "the exe is still the same", f.read() == before)
        user32.PostMessageW(told, 0x0010, 0, 0)
        app = wait(40, lambda: opened(first.pid))
        check("and it opens again", app)
        check("it shows the page", wait(40, lambda: drawing(home)) and cleared())
        if not second_signature:
            return
        time.sleep(2)
        old = app.pid
        with open(os.path.join(made, "go"), "w"):
            pass
        app = wait(60, lambda: opened(old))
        check("an update signed with the spare key is downloaded, put in place and opened", app)
        with open(exe, "rb") as f:
            check("the new version is in place of the old one", f.read() == after)
        check("nothing is left of the update", cleared())
        user32.PostMessageW(windows(app)["Game-Shelf"], 0x0010, 0, 0)
        check("the new version closes", wait(20, lambda: not running()))
    finally:
        for pid in processes(f"$_.ExecutablePath -eq '{path}'"):
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)


def said(process):
    """The texts in its window. Asking for them by message works for another program's window too."""
    texts, window = [], windows(process).get("Game-Shelf")

    def visit(part, _):
        text = ctypes.create_unicode_buffer(200)
        if user32.SendMessageTimeoutW(part, 0x000D, 200, text, 2, 1000, None) and text.value:  # WM_GETTEXT
            texts.append(text.value)
        return True

    if window:
        user32.EnumChildWindows(window, VISITOR(visit), 0)
    return texts


def check_notes(exe, folder):
    """What the window says while it starts."""
    home = os.path.join(folder, "Game-Shelf-data")
    os.makedirs(home)
    exe = shutil.copy(exe, folder)
    with open(os.path.join(home, "categories.json"), "w", encoding="utf-8") as f:
        f.write('{"version": 1, "data": {"Mine": []}}')
    for when, words in (("over a version from before", "Updating Game-Shelf. Your games and settings stay as they are."), ("after that", "Opening your games...")):
        process = subprocess.Popen([exe], cwd=folder)
        try:
            check(f"the window says what it does {when}", wait(30, lambda: words in said(process)), str(said(process)))
            wait(30, lambda: os.path.exists(os.path.join(home, "program", "version.txt")) and not os.path.exists(os.path.join(home, "program.new")))
        finally:
            process.kill()
            process.wait()


def check_window(exe, home):
    program = os.path.join(home, "program")
    unpacked = os.path.join(program, "version.txt")
    os.makedirs(os.path.join(program, "runtime"))
    for name in ("version.txt", "old.py", os.path.join("runtime", "old.dll")):
        with open(os.path.join(program, name), "w", encoding="utf-8") as f:
            f.write("old")
    holder = subprocess.Popen([sys.executable, "-c", "input()"], cwd=program, stdin=subprocess.PIPE)  # like a launcher opened by an older version
    process = subprocess.Popen([exe], cwd=os.path.dirname(exe))
    try:
        check("the window says it's being set up", wait(30, lambda: "Setting up Game-Shelf. This takes a few seconds the first time..." in said(process)), str(said(process)))
        done = wait(60, lambda: os.path.exists(unpacked) and start(program, "version.txt") != "old" and not os.path.exists(program + ".new"))
        check("the exe starts and unpacks itself, also over an older version whose folder is in use", done and holder.poll() is None, f"windows: {list(windows(process))}")
        check("nothing of the older version stays", not os.path.exists(os.path.join(program, "old.py")) and not os.path.exists(os.path.join(program, "runtime", "old.dll")))
        if not has_webview():
            print("::warning::WebView2 isn't on this PC, so the window wasn't checked.")
            return
        log = os.path.join(home, "log.txt")

        def address():
            try:
                with open(log, encoding="utf-8") as f:
                    return re.search(r"http://127\.0\.0\.1:\d+/", f.read())
            except OSError:
                return None

        found = wait(60, address)
        check("its server starts", found, f"windows: {list(windows(process))}")
        url = found[0]
        check("the server answers", wait(20, lambda: "game-shelf" in ask(url + "api/hello")[1]))
        check("it keeps the page from others", ask(url)[0] == 403)
        check("the window is there", wait(20, lambda: "Game-Shelf" in windows(process)), str(list(windows(process))))
        check("the window shows the page", wait(40, lambda: drawing(home)))
        check("the window's stored files have a limit", drawing(home, "--disk-cache-size=314572800"))
        kept = wait(60, lambda: os.path.exists(os.path.join(home, "last-view.json")))
        check("the page keeps what it shows for next time", kept, "" if kept else found_instead(home, process))
        check("a first start offers the quick start", '"quickStart": true' in start(home, "store-settings.json", 5000))
        time.sleep(3)
        check("it's still running", process.poll() is None)
        user32.PostMessageW(windows(process)["Game-Shelf"], 0x0010, 0, 0)  # the same as pressing its X
        check("closing the window ends it", wait(20, lambda: process.poll() is not None) and process.returncode == 0, str(process.returncode))
        check("the server stops with it", wait(10, lambda: ask(url + "api/hello")[0] == 0))
    finally:
        holder.kill()
        holder.wait()
        if process.poll() is None:
            process.kill()
            process.wait()


def found_instead(home, process):
    """What there is when the page doesn't do its part, for whoever reads this on GitHub, where it can't be looked at."""
    script = "Get-CimInstance Win32_Process -Filter \"Name='msedgewebview2.exe'\" | Where-Object { $_.CommandLine.Contains($env:CHECK_FOLDER) } | ForEach-Object { if ($_.CommandLine -match '--type=([a-z-]+)') { $Matches[1] } else { 'main' } }"
    parts = subprocess.run(["powershell", "-NoProfile", "-Command", script], env={**os.environ, "CHECK_FOLDER": home}, capture_output=True, text=True).stdout.split()
    try:
        log = start(home, "log.txt", 5000)
    except OSError as e:
        log = str(e)
    return f"\nfiles: {sorted(os.listdir(home))}\nwindows: {list(windows(process))}\nparts of WebView2: {parts}\nlog:\n{log}"


def start(folder, name, most=100):
    with open(os.path.join(folder, name), encoding="utf-8") as f:
        return f.read(most)


def exe_property(exe, name):
    script = f"(Get-Item -LiteralPath $env:CHECK_EXE).VersionInfo.{name}"
    return subprocess.run(["powershell", "-NoProfile", "-Command", script], env={**os.environ, "CHECK_EXE": exe}, capture_output=True, text=True).stdout.strip()


def check_server(exe, home, data):
    """Look closer at the unpacked server, with a key known here."""
    program, port = os.path.join(home, "program"), "47839"
    url = f"http://127.0.0.1:{port}/"
    check("no one's data is packed in it", not [f for _, _, files in os.walk(program) for f in files if f.endswith((".json", ".db"))])
    command = [os.path.join(program, "runtime", "python.exe"), os.path.join(program, "app.py"), "--no-browser"]
    settings = {**os.environ, "GAME_SHELF_KEY": KEY, "GAME_SHELF_PORT": port, "GAME_SHELF_DATA": data}
    os.makedirs(data)
    with open(os.path.join(data, "categories.json"), "w", encoding="utf-8") as f:
        f.write('{"From before": []}')  # the form without a version
    server = subprocess.Popen(command, cwd=program, env=settings)
    try:
        check("the packed Python runs the server", wait(60, lambda: "game-shelf" in ask(url + "api/hello")[1]))
        status, page = ask(url + "?key=" + KEY)
        token = re.search(r'TOKEN="([\w-]{20,})"', page)
        check("the page opens with its key", status == 200 and token, str(status))
        check("commands without the token are refused", ask(url + "api/ping", {})[0] == 403)
        status, text = ask(url + "api/library", **{"X-Token": token[1]})
        check("the list of games can be read", status == 200 and isinstance(json.loads(text)["games"], list), text[:200])
        status, text = ask(url + "api/licenses", {}, **{"X-Token": token[1]})
        texts = json.loads(text).get("licenses", [])
        number = json.loads(text).get("version")
        check("About shows a version", re.fullmatch(r"\d+\.\d+\.\d+", number or ""), str(number))
        kind = json.loads(text).get("build", "missing")  # None for a release
        check("the exe's properties say the same", exe_property(exe, "ProductVersion") == number, exe_property(exe, "ProductVersion"))
        said = "Game-Shelf" if kind is None else f"Game-Shelf (test build {kind.get('commit')}{'+' if kind.get('changed') else ''}".rstrip() + ")" if isinstance(kind, dict) else ""
        check("and both say whether it's a release", exe_property(exe, "FileDescription") == said, f"{exe_property(exe, 'FileDescription')} / {kind}")
        check("all four licenses are in it", status == 200 and len(texts) == 4 and all(len(x["text"]) > 500 for x in texts), text[:200])
        status, text = ask(url + "api/custom", {"action": "save", "title": "Check"}, **{"X-Token": token[1]})
        check("a game can be added and is saved", status == 200 and os.path.exists(os.path.join(data, "custom-games.json")), text[:200])
        status, text = ask(url + "api/library", **{"X-Token": token[1]})
        check("older data is upgraded", "From before" in json.loads(text)["categories"], text[:200])
        check("the old files are kept", any("categories.json" in files for _, _, files in os.walk(os.path.join(data, "backup"))))
        files = [name for name in os.listdir(data) if name.endswith(".json")]
        check("every data file starts with its version", files and all(re.match(r'{\s*"version":\s*[1-9]', start(data, name)) for name in files), str(files))
    finally:
        server.kill()
        server.wait()
    newer = '{"version": 999, "data": {}}'
    with open(os.path.join(data, "favorites.json"), "w", encoding="utf-8") as f:
        f.write(newer)
    done = subprocess.run(command, cwd=program, env=settings, capture_output=True, text=True, timeout=60)
    check("data from a newer version is left alone", done.returncode == 3 and "newer version" in done.stderr and start(data, "favorites.json") == newer, done.stderr[-300:])


class Startup(ctypes.Structure):
    """Windows' STARTUPINFOW. Python's own version of it has no place for the desktop."""
    _fields_ = [("size", wintypes.DWORD), ("reserved", wintypes.LPWSTR), ("desktop", wintypes.LPWSTR), ("title", wintypes.LPWSTR),
                *((name, wintypes.DWORD) for name in ("x", "y", "width", "height", "columns", "rows", "fill", "flags")),
                ("show", wintypes.WORD), ("more", wintypes.WORD), ("data", ctypes.c_void_p), ("input", wintypes.HANDLE), ("output", wintypes.HANDLE), ("errors", wintypes.HANDLE)]


class Started(ctypes.Structure):
    _fields_ = [("process", wintypes.HANDLE), ("thread", wintypes.HANDLE), ("pid", wintypes.DWORD), ("tid", wintypes.DWORD)]


def out_of_sight():
    """Run this check on another desktop, which everything it starts then opens on too. Its exit code, or None if Windows won't make one."""
    kernel, handle = ctypes.WinDLL("kernel32", use_last_error=True), wintypes.HANDLE
    user32.CreateDesktopW.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    user32.CreateDesktopW.restype = kernel.GetStdHandle.restype = kernel.CreateJobObjectW.restype = handle
    kernel.SetHandleInformation.argtypes = [handle, wintypes.DWORD, wintypes.DWORD]
    kernel.SetInformationJobObject.argtypes = [handle, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [handle, handle]
    kernel.WaitForSingleObject.argtypes = [handle, wintypes.DWORD]
    kernel.GetExitCodeProcess.argtypes = [handle, ctypes.POINTER(wintypes.DWORD)]
    name = f"Game-Shelf-check-{os.getpid()}"
    if not user32.CreateDesktopW(name, None, None, 0, 0x10000000, None):  # with all rights. It's gone when the last program on it ends
        return None
    # Whatever is left there ends with this process, however that ends, since no one could see it to close it.
    job, limits = kernel.CreateJobObjectW(None, None), (wintypes.DWORD * 36)()  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    limits[4] = 0x2000  # its LimitFlags: end everything in the job when the job's handle closes
    if not kernel.SetInformationJobObject(job, 9, limits, ctypes.sizeof(limits)):
        raise ctypes.WinError(ctypes.get_last_error())
    streams = [kernel.GetStdHandle(n) for n in (-10, -11, -12)]
    for stream in streams:
        kernel.SetHandleInformation(stream, 1, 1)  # so what it writes comes out here
    startup, started = Startup(ctypes.sizeof(Startup), desktop=name, flags=0x100, input=streams[0], output=streams[1], errors=streams[2]), Started()
    command = ctypes.create_unicode_buffer(subprocess.list2cmdline([sys.executable, "-B", os.path.abspath(__file__), "--show"]))
    if not kernel.CreateProcessW(None, command, None, None, True, 0, None, None, ctypes.byref(startup), ctypes.byref(started)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not kernel.AssignProcessToJobObject(job, started.process):
        raise ctypes.WinError(ctypes.get_last_error())
    while kernel.WaitForSingleObject(started.process, 200) == 258:  # in short waits, so Ctrl+C works
        pass
    code = wintypes.DWORD()
    kernel.GetExitCodeProcess(started.process, ctypes.byref(code))
    return code.value


def main():
    if "--show" not in sys.argv[1:]:
        code = out_of_sight()
        if code is not None:
            return code
        print("Windows gave no other desktop, so the windows of this check will show.", flush=True)
    built = os.path.join(HERE, "Game-Shelf.exe")
    check("the exe was built", os.path.isfile(built) and os.path.getsize(built) > 5_000_000)
    folder = os.path.realpath(tempfile.mkdtemp(prefix="Game-Shelf-check-Игры-游戏-é-"))  # as with a user name in another alphabet
    try:
        exe = shutil.copy(built, folder)
        home = os.path.join(folder, "Game-Shelf-data")
        check_window(exe, home)
        check_notes(exe, os.path.join(folder, "notes"))
        if has_webview():
            with tempfile.TemporaryDirectory(prefix="Game-Shelf-check-") as plain:
                check_update(exe, os.path.join(folder, "update"), plain)
        check_server(exe, home, os.path.join(folder, "data"))
    finally:
        wait(10, lambda: shutil.rmtree(folder, ignore_errors=True) or not os.path.exists(folder))
    print("Game-Shelf.exe works.")


if __name__ == "__main__":
    sys.exit(main())
