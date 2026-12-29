r"""Build Game-Shelf and put it in a folder you choose: Install.bat, or py install.py "D:\Games\Game-Shelf"

Only Game-Shelf.exe goes there. It keeps your games data in "Game-Shelf-data" beside it, which an update never touches.
If that data is still in this folder, from when the program was run from here, you're asked whether to move it along.
Options: --move or --keep answers that question beforehand, --no-build installs the exe that was built last.
"""
import hashlib
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BUILT = os.path.join(HERE, "standalone", "Game-Shelf.exe")
DATA = "Game-Shelf-data"
OLD_DATA = os.path.join(HERE, "standalone", DATA)
LAST = os.path.join(HERE, "install-folder.txt")  # where it was installed last; Git skips it


class Stop(Exception):
    pass


def ask(question):
    try:
        return input(question).strip()
    except EOFError:
        raise Stop("Nothing was chosen, so nothing was installed.") from None


def last_folder():
    try:
        with open(LAST, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def choose(given):
    if not given:
        last = last_folder()
        given = ask(f"Install to which folder? [Enter for {last}] " if last else r"Install to which folder? For example D:\Games\Game-Shelf: ") or last
    folder = os.path.expandvars(given.strip().strip('"').strip())
    if not os.path.isabs(folder) or not os.path.splitdrive(folder)[0]:
        raise Stop(r"Use a full path, such as D:\Games\Game-Shelf.")
    folder = os.path.normpath(folder)
    if os.path.dirname(folder) == folder:
        raise Stop("Choose a folder, not a whole drive.")
    real, here = (os.path.normcase(os.path.realpath(p)) for p in (folder, HERE))
    if (real + os.sep).startswith(here + os.sep):
        raise Stop("Choose a folder outside this one, which only holds the code.")
    if os.path.isfile(folder):
        raise Stop("That's a file, not a folder.")
    if os.path.exists(os.path.join(folder, "app.py")):
        raise Stop("That folder has the code of Game-Shelf in it. Choose another one.")
    return folder


def closed(exe):
    """Windows doesn't let a running program's file be opened for writing."""
    try:
        with open(exe, "r+b"):
            return True
    except FileNotFoundError:
        return True
    except PermissionError:
        return False


def files_in(folder):
    """{relative path: hash}. "program" is left out, because the exe unpacks that again by itself."""
    def failed(e):
        raise e

    found = {}
    for where, dirs, files in os.walk(folder, onerror=failed):
        if where == folder:
            dirs[:] = [d for d in dirs if d.lower() not in ("program", "program.new")]
        for name in files:
            path = os.path.join(where, name)
            with open(path, "rb") as f:
                found[os.path.relpath(path, folder)] = hashlib.file_digest(f, "sha256").hexdigest()
    return found


def move_data(target):
    """Copy the data, compare every file, and only then remove it here."""
    new, fresh = os.path.join(target, DATA), os.path.join(target, DATA + ".new")
    if os.path.exists(fresh):
        raise Stop(f"{fresh} is left from an attempt that didn't finish. Remove it, then try again.")
    before = files_in(OLD_DATA)
    try:
        for name in before:
            to = os.path.join(fresh, name)
            os.makedirs(os.path.dirname(to), exist_ok=True)
            shutil.copy2(os.path.join(OLD_DATA, name), to)
        if files_in(fresh) != before or files_in(OLD_DATA) != before:
            raise Stop("The copy of your data didn't match, so the original was left where it is.")
        os.rename(fresh, new)
    except BaseException:
        shutil.rmtree(fresh, ignore_errors=True)
        raise
    print(f"Copied your data ({len(before):,} files) and checked every file.")
    try:
        shutil.rmtree(OLD_DATA)
        print("Removed it from this folder.")
    except OSError as e:
        print(f"Some of it couldn't be removed from {OLD_DATA} ({e.strerror}). Your data is safely in its new place, so you can delete that folder.")


def main(args):
    options = {a for a in args if a.startswith("--")}
    given = [a for a in args if not a.startswith("--")]
    if options - {"--move", "--keep", "--no-build"} or len(given) > 1 or {"--move", "--keep"} <= options:
        raise Stop(__doc__)
    target = choose(given[0] if given else "")
    exe, new_data = os.path.join(target, "Game-Shelf.exe"), os.path.join(target, DATA)
    for program in (exe, BUILT):
        if not closed(program):
            raise Stop(f"{program} is open or can't be changed. Close Game-Shelf, then try again.")

    move = False
    if os.path.isdir(OLD_DATA):
        if os.path.exists(new_data):
            print(f"{target} already has its own data, so that is kept. The older data in {OLD_DATA} is left alone.")
        elif not options & {"--move", "--keep"}:
            print("Your games data (categories, favorites, wishlist and so on) is still in this folder.")
            answer = ask("Move it to the new folder? It's copied and checked first, then removed from here. [Y/n] ").lower()
            if answer not in ("", "y", "yes", "n", "no"):
                raise Stop("Answer y or n. Nothing was installed.")
            move = answer in ("", "y", "yes")
        else:
            move = "--move" in options

    if "--no-build" not in options:
        print("Building...", flush=True)
        if subprocess.run([sys.executable, "-B", os.path.join(HERE, "standalone", "build.py")]).returncode:
            raise Stop("The build failed, so nothing was installed.")
    if not os.path.isfile(BUILT):
        raise Stop("There's no built program yet. Run this without --no-build.")

    try:
        os.makedirs(target, exist_ok=True)
        shutil.copyfile(BUILT, exe + ".new")  # first, so a folder that can't be written to is noticed before the data moves
        if move:
            move_data(target)
        os.replace(exe + ".new", exe)
    except PermissionError as e:
        raise Stop(f"Windows didn't allow a change to {e.filename}. Close Game-Shelf, or choose a folder of your own rather than "
                   "one such as Program Files, then try again.") from e
    finally:
        if os.path.exists(exe + ".new"):
            os.remove(exe + ".new")
    with open(LAST, "w", encoding="utf-8") as f:
        f.write(target)
    print(f"\nInstalled. Start it with {exe}")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Stop as e:
        sys.exit(str(e))
    except OSError as e:
        sys.exit(f"It couldn't be finished: {e}")
