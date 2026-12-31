"""Build Game-Shelf.exe, the whole app in one file with its own window: py standalone\\build.py

It packs the app, the Python that runs this, and Microsoft's WebView2 files. Those last aren't kept with the code: the
first build downloads them from NuGet, Microsoft's package site, into webview2\\ and checks that they're the expected ones.
Only the files named here go in, so nothing from data\\ (your games, categories, favorites) is ever included.

The public keys in keys\\ go in too, and the exe only accepts updates signed with one of them (signing.py). Without them it can still be
built, but it refuses every update, so a release is built with --release, which insists on them. Any other exe says under About and in its
properties that it's a test build, and from which commit.
"""
import hashlib
import io
import os
import py_compile
import re
import json
import struct
import subprocess
import sys
import time
import urllib.request
import zipfile
import zlib

import signing

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
OUT = os.path.join(HERE, "build")
EXE = os.path.join(HERE, "Game-Shelf.exe")
PARTS = os.path.join(HERE, "webview2")
CSC = os.path.expandvars(r"%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe")  # the C# compiler that comes with Windows
FILES = ["addons.py", "app.py", "custom.py", "datafiles.py", "deals.py", "details.py", "export.py", "findgames.py", "gameinfo.py", "giveaways.py", "loaders.py", "logs.py", "online.py", "pace.py", "region.py", "reviews.py", "saves.py", "settings.py", "sizes.py",
         "store_common.py", "store_battlenet.py", "store_epic.py", "store_gog.py", "store_steam.py", "steam_tags.py", "stores.py", "system.py", "updates.py", "web.py", "windows.py", "wishlists.py", "gogshop.py", "page.html", "README.md", "LICENSE.txt"]
SKIP = {"test", "idlelib", "tkinter", "turtledemo", "ensurepip", "site-packages", "__pycache__", "pydoc_data", "venv"}  # of Python's library
PY = f"python{sys.version_info.major}{sys.version_info.minor}"
CORE, FORMS, LOADER = "Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll"
# To move to another version, change the number and all five SHA-256 fingerprints.
VERSION = "1.0.4443.33"
PACKAGE = f"https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/{VERSION}/microsoft.web.webview2.{VERSION}.nupkg"
WANTED = {  # {file: (where it is in the package, fingerprint)}
    CORE: ("lib/net462/" + CORE, "93698a7f03ad4eb61e011223bb705e3c1a2a8b8d0585208b0db3fb09c6367816"),
    FORMS: ("lib/net462/" + FORMS, "ef557532dbb4c668cb3a0d56b8aae45266ec7a2e175da6c20180abf9a97787e0"),
    LOADER: ("runtimes/win-x64/native/" + LOADER, "dd047a017443d2464760e48a135908e95a87d4b2a08e12e2b60ce54d94596044"),
    "LICENSE.txt": ("LICENSE.txt", "0af8f1b807512aae39c2ac1aa4d0cae65cabecb6fd554b8439a5162a0d6eca55"),
    "NOTICE.txt": ("NOTICE.txt", "106423785c5b7eba0a8e61d1837f2132e9c828e20ad530f565d981c1df60dd90")}


def icon():
    """A shelf of game boxes, drawn here so there's no picture file to keep."""
    boxes = [(.17, .30, .13, (95, 208, 176)), (.32, .20, .12, (255, 84, 112)), (.46, .34, .14, (240, 190, 80)), (.62, .24, .11, (110, 160, 255))]

    def colour(x, y):
        r = .18
        dx, dy = max(r - x, x - 1 + r, 0), max(r - y, y - 1 + r, 0)
        if dx * dx + dy * dy > r * r:
            return 0, 0, 0, 0
        if .76 < y < .82 and .12 < x < .88:
            return 230, 235, 233, 255
        for left, top, width, rgb in boxes:
            if left < x < left + width and top < y < .76:
                return (*rgb, 255)
        return 31, 41, 43, 255

    def pixels(size):
        steps = [(i + .5) / 4 for i in range(4)]
        for y in range(size):
            row = []
            for x in range(size):
                got = [colour((x + a) / size, (y + b) / size) for a in steps for b in steps]
                alpha = sum(g[3] for g in got)
                row.append(tuple(sum(g[i] * g[3] for g in got) // alpha if alpha else 0 for i in range(3)) + (alpha // 16,))
            yield row

    images = []
    for size in (16, 24, 32, 48, 256):
        rows = list(pixels(size))
        if size == 256:
            raw = b"".join(b"\0" + bytes(v for p in row for v in p) for row in rows)
            chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
            data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", size, size, 8, 6, 0, 0, 0))
                    + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
        else:
            data = struct.pack("<3I2H6I", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
            data += b"".join(bytes((p[2], p[1], p[0], p[3])) for row in reversed(rows) for p in row)
            data += bytes(((size + 31) // 32) * 4 * size)
        images.append((size, data))
    out, at = struct.pack("<3H", 0, 1, len(images)), 6 + 16 * len(images)
    for size, data in images:
        out += struct.pack("<4B2H2I", size % 256, size % 256, 0, 0, 1, 32, len(data), at)
        at += len(data)
    return out + b"".join(d for _, d in images)


def library():
    """The parts of Python's own library that aren't for tests or tools, compiled, as one zip."""
    top, buffer = os.path.join(sys.base_prefix, "Lib"), io.BytesIO()
    temp = os.path.join(OUT, "one.pyc")
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as z:  # the payload is compressed as a whole
        for where, dirs, files in os.walk(top):
            dirs[:] = sorted(d for d in dirs if d not in SKIP)
            for name in sorted(files):
                if name.endswith(".py"):
                    full = os.path.join(where, name)
                    inside = os.path.relpath(full, top).replace("\\", "/")
                    py_compile.compile(full, temp, dfile=inside, doraise=True, optimize=0)
                    z.write(temp, inside + "c")
    os.remove(temp)
    return buffer.getvalue()


def right(name, data):
    return hashlib.sha256(data).hexdigest() == WANTED[name][1]


def fetch_parts():
    """Make sure Microsoft's files are in webview2\\, and are exactly the ones named above."""
    try:
        if all(right(name, open(os.path.join(PARTS, name), "rb").read()) for name in WANTED):
            return
    except OSError:
        pass
    print(f"Downloading Microsoft's WebView2 files, version {VERSION}...", flush=True)
    try:
        with urllib.request.urlopen(urllib.request.Request(PACKAGE, headers={"User-Agent": "Game-Shelf/1.0"}), timeout=60) as r:
            package = r.read(100_000_000)
        with zipfile.ZipFile(io.BytesIO(package)) as z:
            files = {name: z.read(where) for name, (where, _) in WANTED.items()}
    except (OSError, KeyError, zipfile.BadZipFile) as e:
        sys.exit(f"Microsoft's WebView2 files couldn't be downloaded ({e}). Check your internet connection and try again.")
    wrong = [name for name, data in files.items() if not right(name, data)]
    if wrong:
        sys.exit(f"The download isn't what was expected, so it wasn't used: {', '.join(wrong)}")
    os.makedirs(PARTS, exist_ok=True)
    for name, data in files.items():
        with open(os.path.join(PARTS, name), "wb") as f:
            f.write(data)


def read(*path):
    with open(os.path.join(*path), "rb") as f:
        return f.read()


def about_build(release):
    """What build.txt in the exe says about it: nothing for a release, otherwise the commit, whether the code was changed since, and when."""
    if release:
        return {}

    def git(*command):
        try:
            done = subprocess.run(["git", "-C", APP, *command], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            return ""  # built from a downloaded copy of the code, or without Git
        return done.stdout.strip() if done.returncode == 0 else ""

    commit = git("rev-parse", "--short", "HEAD")
    return {"commit": commit, "changed": bool(commit and git("status", "--porcelain", "--", "standalone", *FILES)), "built": int(time.time())}


def payload(about):
    found = {name: read(APP, name) for name in FILES}
    found["build.txt"] = json.dumps(about).encode()
    base = sys.base_prefix
    for name in ("python.exe", "pythonw.exe", "python3.dll", PY + ".dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        found["runtime/" + name] = read(base, name)
    for name in os.listdir(os.path.join(base, "DLLs")):
        if name.endswith((".pyd", ".dll")) and not re.search("tkinter|tcl|tommath|_test|_remote_debug", name):
            found["runtime/" + name] = read(base, "DLLs", name)
    found[f"runtime/{PY}.zip"] = library()
    found[f"runtime/{PY}._pth"] = f"{PY}.zip\n.\n..\n".encode()  # ".." is where app.py is
    for name in WANTED:
        found["webview2/" + name] = read(PARTS, name)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, data in found.items():
            z.writestr(name, data)
    return buffer.getvalue()


def write(name, data):
    path = os.path.join(OUT, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


def app_version():
    """VERSION in app.py, such as 1.0.0."""
    with open(os.path.join(APP, "app.py"), encoding="utf-8") as f:
        return re.search(r'^VERSION = "(\d+\.\d+\.\d+)"', f.read(), re.M)[1]


def compile_exe(exe, keys):
    """Make the exe from the parts in build\\, accepting updates signed with these keys: {"main": pem, "spare": pem}."""
    moduli = "".join(signing.modulus(pem) + "\n" for pem in keys.values())
    command = [CSC, "/nologo", "/target:winexe", "/optimize", "/platform:x64", f"/out:{exe}",
               f"/win32icon:{os.path.join(OUT, 'app.ico')}", f"/win32manifest:{os.path.join(HERE, 'app.manifest')}",
               "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "/r:System.IO.Compression.dll",
               f"/r:{os.path.join(PARTS, CORE)}", f"/r:{os.path.join(PARTS, FORMS)}",
               f"/resource:{os.path.join(OUT, 'payload.zip')},payload.zip", f"/resource:{os.path.join(OUT, 'version.txt')},version.txt",
               f"/resource:{write('update-keys.txt', moduli.encode())},update-keys.txt",
               os.path.join(OUT, "version.cs"), os.path.join(HERE, "Main.cs"), os.path.join(HERE, "Signed.cs")]
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode:
        sys.exit(done.stdout + done.stderr)
    return done.stdout


def main():
    try:
        keys = signing.public_keys()
    except signing.SigningError as e:
        sys.exit(str(e))
    if not keys and "--release" in sys.argv:
        sys.exit("There are no keys in standalone\\keys, so this version could never be updated. Make them with signing.py first.")
    fetch_parts()
    os.makedirs(OUT, exist_ok=True)
    built = about_build("--release" in sys.argv)
    packed = payload(built)
    with zipfile.ZipFile(io.BytesIO(packed)) as z:  # what's inside decides the version, not when it was packed
        inside = "".join(f"{i.filename} {i.CRC} {i.file_size}\n" for i in sorted(z.infolist(), key=lambda i: i.filename))
    version = hashlib.sha256(inside.encode()).hexdigest()[:16]
    number = app_version()
    title = "Game-Shelf" + (f" (test build {built['commit']}{'+' if built['changed'] else ''}".rstrip() + ")" if built else "")
    about = (f'[assembly: System.Reflection.AssemblyVersion("{number}.0")]\n[assembly: System.Reflection.AssemblyFileVersion("{number}.0")]\n'
             f'[assembly: System.Reflection.AssemblyInformationalVersion("{number}")]\n'  # only a number: Main.cs compares it with an update's
             f'[assembly: System.Reflection.AssemblyTitle("{title}")]\n')
    write("app.ico", icon())
    write("payload.zip", packed)
    write("version.txt", version.encode())
    write("version.cs", about.encode())
    said = compile_exe(EXE, keys)
    if not keys:
        print("There are no keys in standalone\\keys yet, so this exe refuses every update.")
    print(said + f"Built {EXE}, {title} {number} ({os.path.getsize(EXE) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
