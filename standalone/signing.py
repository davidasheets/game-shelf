"""Make the two keys that updates are signed with, and sign a release.

    py standalone\\signing.py make-key main  <folder>     once: the key for every release
    py standalone\\signing.py make-key spare <folder>     once: for when the main one is lost or stolen, so keep it offline
    py standalone\\signing.py sign <Game-Shelf.exe> <key file>

The private keys stay in the folders you choose, never in this one, each locked with its own passphrase. The public halves go in
standalone\\keys, and build.py puts them in the exe, which accepts an update signed with either one (Signed.cs).
OpenSSL does the work. It comes with Git for Windows.
"""
import base64
import getpass
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
KEYS = os.path.join(HERE, "keys")
KINDS = ("main", "spare")
SHORTEST = 15  # characters in a passphrase
# How the public half of every RSA key of 3072 bits with the exponent 65537 starts and ends. Between them is its modulus.
HEAD, TAIL, SIZE = bytes.fromhex("308201a2300d06092a864886f70d01010105000382018f003082018a0282018100"), bytes.fromhex("0203010001"), 384
PSS = ("-sigopt", "rsa_padding_mode:pss", "-sigopt", "rsa_pss_saltlen:32")


class SigningError(Exception):
    """What went wrong, in words for the user."""


def openssl():
    git = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Git")
    for part in ("ucrt64", "mingw64", "usr"):
        path = os.path.join(git, part, "bin", "openssl.exe")
        if os.path.isfile(path):
            return path
    path = shutil.which("openssl")
    if not path:
        raise SigningError("OpenSSL wasn't found. It comes with Git for Windows.")
    return path


def run(*options, passphrase=None, data=None):
    """What OpenSSL answers. The passphrase goes along in its environment, so it isn't in the list of running programs."""
    env = {**os.environ, "SIGNING_PASSPHRASE": passphrase} if passphrase else None
    done = subprocess.run([openssl(), *options], input=data, env=env, capture_output=True)
    if done.returncode:
        raise SigningError("OpenSSL couldn't do that. Is the passphrase right?" if passphrase else "OpenSSL couldn't do that.")
    return done.stdout


def modulus(pem):
    """The part of a public key that differs from key to key, in base64, as the exe wants it."""
    found = re.fullmatch(rb"-----BEGIN PUBLIC KEY-----\s+([A-Za-z0-9+/=\s]+)-----END PUBLIC KEY-----\s*", pem)
    data = base64.b64decode(b"".join(found[1].split())) if found else b""
    number = data[len(HEAD):-len(TAIL)]
    if not (data.startswith(HEAD) and data.endswith(TAIL) and len(number) == SIZE and number[0] >= 128):
        raise SigningError("That isn't the public half of an RSA key of 3072 bits.")
    return base64.b64encode(number).decode()


def public_keys(folder=KEYS):
    """{"main": pem, "spare": pem} of the keys the exe accepts, or {} before they're made."""
    found = {}
    for kind in KINDS:
        path = os.path.join(folder, kind + ".pub.pem")
        if os.path.exists(path):
            with open(path, "rb") as f:
                found[kind] = f.read()
    if len(found) == 1:
        raise SigningError(f"Only the {[*found][0]} key is there. Make the other one too.")
    if len(found) == 2 and len({modulus(pem) for pem in found.values()}) == 1:
        raise SigningError("The main and the spare key are the same one.")
    return found


def in_repository(folder):
    while not os.path.exists(os.path.join(folder, ".git")):
        folder, before = os.path.dirname(folder), folder
        if folder == before:
            return False
    return True


def make_key(kind, folder, passphrase, public=KEYS):
    """Write the private key to folder and its public half to the other one. Gives the private key's path."""
    folder = os.path.realpath(folder)
    path, half = os.path.join(folder, f"game-shelf-{kind}.key"), os.path.join(public, kind + ".pub.pem")
    if kind not in KINDS:
        raise SigningError("A key is main or spare.")
    if not os.path.isdir(folder):
        raise SigningError(f"There's no folder {folder}.")
    if in_repository(folder):
        raise SigningError("That folder belongs to a Git repository, where a private key could be uploaded. Choose another one.")
    for there in (path, half):
        if os.path.exists(there):
            raise SigningError(f"{there} is already there. It's never replaced: losing it can mean that nobody gets updates any more.")
    if len(passphrase) < SHORTEST:
        raise SigningError(f"The passphrase needs at least {SHORTEST} characters. A few unrelated words are easy to remember.")
    plain = run("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:3072", "-pkeyopt", "rsa_keygen_pubexp:65537")
    locked = run("pkcs8", "-topk8", "-v2", "aes-256-cbc", "-v2prf", "hmacWithSHA256", "-iter", "1000000", "-passout", "env:SIGNING_PASSPHRASE",
                 passphrase=passphrase, data=plain)
    if not locked.startswith(b"-----BEGIN ENCRYPTED PRIVATE KEY-----"):
        raise SigningError("OpenSSL didn't lock the key, so it wasn't kept.")
    pem = run("pkey", "-passin", "env:SIGNING_PASSPHRASE", "-pubout", passphrase=passphrase, data=locked)  # from the locked one, so that's known to work
    modulus(pem)
    with open(path, "xb") as f:
        f.write(locked)
    os.makedirs(public, exist_ok=True)
    with open(half, "xb") as f:
        f.write(pem.replace(b"\r\n", b"\n"))
    return path


def text_for(version, sha256):
    """What's signed. Signed.cs and updates.py know this form too."""
    return f"Game-Shelf update\nversion: {version}\nsha256: {sha256}\nalgorithm: rsa-3072-pss-sha256\n".encode("ascii")


def signature(version, exe, key, passphrase, public):
    """The contents of the .sig file for this exe (its bytes). public has the keys the exe accepts, see public_keys."""
    text = text_for(version, hashlib.sha256(exe).hexdigest())
    pem = run("pkey", "-in", key, "-passin", "env:SIGNING_PASSPHRASE", "-pubout", passphrase=passphrase)
    if modulus(pem) not in {modulus(p) for p in public.values()}:
        raise SigningError("Game-Shelf doesn't accept that key: it's neither the main nor the spare one in standalone\\keys.")
    signed = run("dgst", "-sha256", *PSS, "-sign", key, "-passin", "env:SIGNING_PASSPHRASE", passphrase=passphrase, data=text)
    with tempfile.TemporaryDirectory() as folder:
        for name, data in (("pem", pem), ("signed", signed)):
            with open(os.path.join(folder, name), "wb") as f:
                f.write(data)
        run("dgst", "-sha256", *PSS, "-verify", os.path.join(folder, "pem"), "-signature", os.path.join(folder, "signed"), data=text)
    return text + b"signature: " + base64.b64encode(signed) + b"\n"


def version_of(exe):
    script = "(Get-Item -LiteralPath $env:SIGNING_EXE).VersionInfo.ProductVersion"
    return subprocess.run(["powershell", "-NoProfile", "-Command", script], env={**os.environ, "SIGNING_EXE": os.path.abspath(exe)}, capture_output=True, text=True).stdout.strip()


def check_key_file(path):
    """Before the passphrase is asked for, or that would seem to be what's wrong."""
    if not os.path.isfile(path):
        raise SigningError(f"There's no key file {path}. Give the place where make-key put it.")
    with open(path, "rb") as f:
        if not f.read(100).startswith(b"-----BEGIN ENCRYPTED PRIVATE KEY-----"):
            raise SigningError(f"{path} isn't a private key made by make-key. That's a file such as game-shelf-main.key.")


def sign(exe, key):
    check_key_file(key)
    public = public_keys()
    if not public:
        raise SigningError("Make the main and the spare key first.")
    with open(exe, "rb") as f:
        data = f.read()
    version, sha256 = version_of(exe), hashlib.sha256(data).hexdigest()
    if not re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", version, re.A):
        raise SigningError("That exe doesn't say which version it is.")
    if not all(modulus(pem).encode() in data for pem in public.values()):
        raise SigningError("That exe doesn't have both keys of standalone\\keys in it, so it couldn't be updated later. Build it again with them.")
    if os.path.exists(exe + ".sha256"):
        with open(exe + ".sha256", encoding="ascii") as f:
            if f.read().split()[0] != sha256:
                raise SigningError("The exe isn't the one that Game-Shelf.exe.sha256 beside it is for.")
    print(f"Game-Shelf {version}\nSHA-256 {sha256}\nCompare that with the draft release on GitHub before you go on.")
    made = signature(version, data, key, getpass.getpass("Passphrase of the key: "), public)
    with open(exe + ".sig", "wb") as f:
        f.write(made)
    print(f"Signed. Add this file to the draft release, then publish it:\n{exe}.sig")


def ask_for_new():
    first = getpass.getpass(f"New passphrase, at least {SHORTEST} characters: ")
    if getpass.getpass("The same again: ") != first:
        raise SigningError("Those weren't the same.")
    return first


def main(options):
    if len(options) == 3 and options[0] == "make-key":
        path = make_key(options[1], options[2], ask_for_new())
        print(f"Made. Keep this file and its passphrase safe, with a copy somewhere else:\n{path}\nIts public half is in standalone\\keys, for Git.")
    elif len(options) == 3 and options[0] == "sign":
        sign(options[1], options[2])
    else:
        raise SigningError(__doc__)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (SigningError, OSError) as e:
        sys.exit(str(e))
