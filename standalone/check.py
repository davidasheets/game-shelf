"""Check that the built Game-Shelf.exe works: py standalone\\check.py

It starts a copy in an empty temporary folder, so your own data isn't touched, looks at the window and the local server,
and closes it again. It ends with an error if anything is wrong, which stops a release on GitHub.
"""
import ctypes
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


def check_update(exe, home):
    """Put another version in place of this one, the way the server asks for it: by ending with the code 5."""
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

    def replace(app, new):
        server = wait(30, lambda: processes(f"$_.ParentProcessId -eq {app.pid} -and $_.Name -eq 'pythonw.exe'"))
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "Game-Shelf.exe"), "wb") as f:
            f.write(new)
        end_with(server[0], 5)

    def cleared():  # which it does once its page is open
        return wait(40, lambda: not os.path.exists(folder))

    first = subprocess.Popen([exe], cwd=os.path.dirname(exe))
    app = first
    try:
        wait(40, lambda: "Game-Shelf" in windows(first) and drawing(home))
        time.sleep(2)
        replace(first, b"This isn't a program.")
        told = wait(40, lambda: next((w for title, w in windows(first).items() if title == "Game-Shelf"), None) if not drawing(home) else None)
        check("an update that doesn't work is undone, and says so", told)
        with open(exe, "rb") as f:
            check("the version from before is back", f.read() == before)
        user32.PostMessageW(told, 0x0010, 0, 0)
        app = wait(40, lambda: opened(first.pid))
        check("and it opens again", app)
        check("it shows the page", wait(40, lambda: drawing(home)) and cleared())
        time.sleep(2)
        old = app.pid
        replace(app, after)
        app = wait(60, lambda: opened(old))
        check("an update opens the new version", app)
        with open(exe, "rb") as f:
            check("the new version is in place of the old one", f.read() == after)
        check("nothing is left of the update", cleared())
        user32.PostMessageW(windows(app)["Game-Shelf"], 0x0010, 0, 0)
        check("the new version closes", wait(20, lambda: not running()))
    finally:
        for pid in processes(f"$_.ExecutablePath -eq '{path}'"):
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)


def check_window(exe, home):
    process = subprocess.Popen([exe], cwd=os.path.dirname(exe))
    try:
        unpacked = os.path.join(home, "program", "version.txt")
        check("the exe starts and unpacks itself", wait(60, lambda: os.path.exists(unpacked)))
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
        check("the page keeps what it shows for next time", wait(20, lambda: os.path.exists(os.path.join(home, "last-view.json"))))
        time.sleep(3)
        check("it's still running", process.poll() is None)
        user32.PostMessageW(windows(process)["Game-Shelf"], 0x0010, 0, 0)  # the same as pressing its X
        check("closing the window ends it", wait(20, lambda: process.poll() is not None) and process.returncode == 0, str(process.returncode))
        check("the server stops with it", wait(10, lambda: ask(url + "api/hello")[0] == 0))
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def start(folder, name):
    with open(os.path.join(folder, name), encoding="utf-8") as f:
        return f.read(100)


def exe_version(exe):
    script = "(Get-Item -LiteralPath $env:CHECK_EXE).VersionInfo.ProductVersion"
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
        check("the exe's properties say the same", exe_version(exe) == number, exe_version(exe))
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


def main():
    built = os.path.join(HERE, "Game-Shelf.exe")
    check("the exe was built", os.path.isfile(built) and os.path.getsize(built) > 5_000_000)
    folder = os.path.realpath(tempfile.mkdtemp(prefix="Game-Shelf-check-"))
    try:
        exe = shutil.copy(built, folder)
        home = os.path.join(folder, "Game-Shelf-data")
        check_window(exe, home)
        if has_webview():
            check_update(exe, home)
        check_server(exe, home, os.path.join(folder, "data"))
    finally:
        wait(10, lambda: shutil.rmtree(folder, ignore_errors=True) or not os.path.exists(folder))
    print("Game-Shelf.exe works.")


if __name__ == "__main__":
    sys.exit(main())
