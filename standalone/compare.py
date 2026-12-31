"""Find out whether a Game-Shelf.exe was built from this code and nothing else, for when a virus scanner complains about it:

    py standalone\\compare.py <the exe> <a folder with the code of the same version>

It builds that code there, and reads the exe without starting it. The files packed in the exe have to be the same as in the new build.
Then the program is compiled again around the exe's own packed files. The compiler puts the time and a new random number in each, so it's
compiled a few times to see where those are. Every other byte has to be the same, or this ends with an error. A signature for Windows, which
is added to an exe later, is taken off first. The Python that runs this has to be the one the exe was built with.
"""
import hashlib
import io
import os
import subprocess
import sys
import zipfile

MOST_SIGNATURE = 40_000
TIMES = 5  # a byte of the random number that's the same in all of them would only give a false alarm


def read(path):
    with open(path, "rb") as f:
        return f.read()


def unsigned(data):
    """(the exe as it was before it was signed for Windows, the size of that signature)"""
    header = int.from_bytes(data[60:64], "little") + 24  # the optional header of a 64-bit program: a checksum at 64, and where the signature is at 144
    at, size = (int.from_bytes(data[header + n:header + n + 4], "little") for n in (144, 148))
    if not size:
        return data, 0
    if at + size != len(data) or size > MOST_SIGNATURE:
        sys.exit("The signature for Windows has something else with it.")
    plain = bytearray(data[:at])
    plain[header + 64:header + 68], plain[header + 144:header + 152] = bytes(4), bytes(8)
    return bytes(plain), size


def packed(data):
    """The zip in an exe, as it was before it was built in."""
    end = data.rfind(b"PK\5\6")  # its last record says how long its list of files is, and where that starts
    if end < 0:
        sys.exit("Nothing is packed in that exe.")
    size, at = (int.from_bytes(data[end + n:end + n + 4], "little") for n in (12, 16))
    return data[end - size - at:end + 22]


def files(data):
    found = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if len(z.namelist()) != len(set(z.namelist())):
            sys.exit("Two files with the same name are packed in that exe.")
        for name in z.namelist():
            found[name] = z.read(name)
            if name.startswith("runtime/python") and name.endswith(".zip"):  # Python's library, compiled. Bytes 8 to 16 of each part are its date
                with zipfile.ZipFile(io.BytesIO(found.pop(name))) as library:
                    for part in library.namelist():
                        code = library.read(part)
                        found[f"{name}/{part}"] = code[:8] + code[12:]
            elif name.endswith((".py", ".html", ".txt", ".md")):  # Git may have written other line ends
                found[name] = found[name].replace(b"\r\n", b"\n")
    return found


def main(exe, code):
    folder, whole = os.path.join(os.path.abspath(code), "standalone"), read(exe)
    data, signature = unsigned(whole)
    subprocess.run([sys.executable, "-B", os.path.join(folder, "build.py"), "--release"], check=True)
    ours, theirs = files(read(os.path.join(folder, "build", "payload.zip"))), files(packed(data))
    wrong = [f"{name}: {'missing' if name not in theirs else 'extra' if name not in ours else 'not the same'}" for name in sorted(ours.keys() | theirs.keys()) if ours.get(name) != theirs.get(name)]
    print(f"{hashlib.sha256(whole).hexdigest()}  {exe}\nSignature for Windows: {f'{signature:,} bytes' if signature else 'none'}\n{len(theirs)} packed files, {len(wrong)} of them wrong.", *wrong[:50], sep="\n")
    sys.path.insert(0, folder)
    import build
    import signing
    build.write("payload.zip", packed(data))
    with zipfile.ZipFile(io.BytesIO(packed(data))) as z:  # the same as in build.py: it has the dates of Python's library in it, so it isn't the new build's
        inside = "".join(f"{i.filename} {i.CRC} {i.file_size}\n" for i in sorted(z.infolist(), key=lambda i: i.filename))
    build.write("version.txt", hashlib.sha256(inside.encode()).hexdigest()[:16].encode())
    again, made = os.path.join(folder, "build", "Game-Shelf.exe"), []  # the same name, which the compiler puts in too
    for _ in range(TIMES):
        build.compile_exe(again, signing.public_keys())
        made.append(read(again))
    first, header = made[0], int.from_bytes(made[0][60:64], "little")
    free = {i for other in made[1:] for i, (a, b) in enumerate(zip(first, other)) if a != b} | set(range(header + 8, header + 12))  # the last four are the time
    differing = [i for i, (a, b) in enumerate(zip(data, first)) if a != b and i not in free]
    print(f"The program: {len(data):,} bytes, and {len(first):,} when compiled again. {len(free)} bytes are the compiler's own each time. {len(differing)} others differ.")
    if wrong or differing or len(data) != len(first) or len(free) > 60:
        sys.exit("That exe has something else in it than this code.")
    print("That exe was built from this code and nothing else.")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
