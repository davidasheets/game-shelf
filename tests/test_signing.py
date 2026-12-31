"""Signing a release and checking that in the exe, with keys that are made here and thrown away."""
import base64
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "standalone"))
import signing

CSC = os.path.expandvars(r"%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
WORDS = "correct horse battery"
NEW = b"MZ the new version"
TRY = """static class Try { static void Main(string[] a) { string line; while ((line = System.Console.ReadLine()) != null) { var p = line.Split('|');
 System.Console.WriteLine(Signed.Problem(p[0], p[1], p[2], p[3].Split(new[] { ',' }, System.StringSplitOptions.RemoveEmptyEntries)) ?? "fine"); } } }"""


class Signing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        made = tempfile.TemporaryDirectory()
        cls.addClassCleanup(made.cleanup)
        cls.folder = made.name
        cls.keys, cls.public = {}, {}
        for place in ("ours", "theirs"):
            private, public = cls.path(place), cls.path(place + "-public")
            os.mkdir(private)
            for kind in signing.KINDS if place == "ours" else ("main",):
                cls.keys[place, kind] = signing.make_key(kind, private, WORDS, public)
                with open(os.path.join(public, kind + ".pub.pem"), "rb") as f:
                    cls.public[place, kind] = f.read()
        cls.ours = signing.public_keys(cls.path("ours-public"))
        cls.program = cls.path("try.exe")
        source = cls.write("try.cs", TRY.encode())
        done = subprocess.run([CSC, "/nologo", "/platform:x64", f"/out:{cls.program}", source, os.path.join(signing.HERE, "Signed.cs")], capture_output=True, text=True)
        if done.returncode:
            raise AssertionError(done.stdout)

    @classmethod
    def path(cls, name):
        return os.path.join(cls.folder, name)

    @classmethod
    def write(cls, name, data):
        with open(cls.path(name), "wb") as f:
            f.write(data)
        return cls.path(name)

    def sign(self, kind="main", version="1.3.0", exe=NEW):
        return signing.signature(version, exe, self.keys["ours", kind], WORDS, self.ours)

    def says(self, cases):
        """What the exe says about each (signature, exe, its own version, accepted keys)."""
        lines = []
        for i, (signed, exe, current, keys) in enumerate(cases):
            at = self.path(f"{i}.sig")
            if signed is not None:
                self.write(f"{i}.sig", signed)
            lines.append("|".join((self.write(f"{i}.exe", exe), at, current, ",".join(map(signing.modulus, keys)))))
        done = subprocess.run([self.program], input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.splitlines()

    def test_the_exe_accepts_either_key_and_nothing_else(self):
        ours, theirs = list(self.ours.values()), [self.public["theirs", "main"]]
        good = self.sign()
        foreign = signing.signature("1.3.0", NEW, self.keys["theirs", "main"], WORDS, {"main": theirs[0]})
        text, sign = good.split(b"signature: ")
        older = signing.run("dgst", "-sha256", "-sign", self.keys["ours", "main"], "-passin", "env:SIGNING_PASSPHRASE", passphrase=WORDS, data=text)  # PKCS #1 v1.5
        cases = {
            "main": ((good, NEW, "1.2.0", ours), "fine"),
            "spare": ((self.sign("spare"), NEW, "1.2.0", ours), "fine"),
            "compared as numbers": ((self.sign(version="1.10.0"), NEW, "1.9.9", ours), "fine"),
            "someone else's key": ((foreign, NEW, "1.2.0", ours), "signature"),
            "a key that's no longer accepted": ((good, NEW, "1.2.0", ours[1:]), "signature"),
            "no keys in the exe": ((good, NEW, "1.2.0", []), "signature"),
            "no signature": ((None, NEW, "1.2.0", ours), "signature"),
            "an empty one": ((b"", NEW, "1.2.0", ours), "signature"),
            "another exe": ((good, NEW + b"!", "1.2.0", ours), "isn't the file"),
            "another exe, with its fingerprint filled in": ((good.replace(hashlib.sha256(NEW).hexdigest().encode(), hashlib.sha256(NEW + b"!").hexdigest().encode()), NEW + b"!", "1.2.0", ours), "signature"),
            "an old exe called newer": ((good.replace(b"1.3.0", b"9.9.9"), NEW, "1.3.0", ours), "signature"),
            "the same version": ((good, NEW, "1.3.0", ours), "newer"),
            "an older version": ((good, NEW, "1.10.0", ours), "newer"),
            "another algorithm": ((good.replace(b"pss", b"abc"), NEW, "1.2.0", ours), "signature"),
            "another padding": ((text + b"signature: " + base64.b64encode(older) + b"\n", NEW, "1.2.0", ours), "signature"),
            "zeros": ((text + b"signature: " + b"A" * 512 + b"\n", NEW, "1.2.0", ours), "signature"),
            "more after it": ((good + b"\n", NEW, "1.2.0", ours), "signature"),
            "Windows' line ends": ((good.replace(b"\n", b"\r\n"), NEW, "1.2.0", ours), "signature"),
            "far too long": ((good * 9, NEW, "1.2.0", ours), "signature")}
        for (name, (_, wanted)), said in zip(cases.items(), self.says([case for case, _ in cases.values()]), strict=True):
            with self.subTest(name):
                self.assertTrue(said == wanted if wanted == "fine" else wanted in said, said)

    def test_the_download_understands_the_same_form(self):
        import updates
        found = updates.SIGNED.fullmatch(self.sign())
        self.assertEqual((found[1], found[2].decode()), (b"1.3.0", hashlib.sha256(NEW).hexdigest()))

    def test_private_keys_are_locked(self):
        for path in self.keys.values():
            with open(path, "rb") as f:
                self.assertTrue(f.read().startswith(b"-----BEGIN ENCRYPTED PRIVATE KEY-----"))
        with self.assertRaisesRegex(signing.SigningError, "passphrase"):
            signing.signature("1.3.0", NEW, self.keys["ours", "main"], WORDS + "x", self.ours)

    def test_a_wrong_key_file_is_named_before_the_passphrase_is_asked_for(self):
        def asked(prompt):
            raise AssertionError("It asked for the passphrase")
        change = mock.patch.object(signing.getpass, "getpass", asked)
        change.start()
        self.addCleanup(change.stop)
        for words, path in (("no key file", self.path("gone.key")), ("no key file", self.folder), ("isn't a private key", os.path.join(self.path("ours-public"), "main.pub.pem"))):
            with self.subTest(path), self.assertRaisesRegex(signing.SigningError, words):
                signing.sign(self.path("any.exe"), path)
        signing.check_key_file(self.keys["ours", "main"])

    def test_only_an_accepted_key_signs(self):
        with self.assertRaisesRegex(signing.SigningError, "doesn't accept"):
            signing.signature("1.3.0", NEW, self.keys["theirs", "main"], WORDS, self.ours)

    def test_where_and_how_keys_are_made(self):
        new = self.path("new-public")
        for words, kind, folder, passphrase, public in (("already there", "main", self.path("ours"), WORDS, new), ("already there", "main", self.folder, WORDS, self.path("ours-public")),
                                                       ("Git repository", "main", signing.HERE, WORDS, new), ("no folder", "main", self.path("nowhere"), WORDS, new),
                                                       ("at least 15", "main", self.folder, "short", new), ("main or spare", "third", self.folder, WORDS, new)):
            with self.subTest(words), self.assertRaisesRegex(signing.SigningError, words):
                signing.make_key(kind, folder, passphrase, public)
        self.assertFalse(os.path.exists(new))

    def test_both_keys_are_needed_and_differ(self):
        self.assertEqual(signing.public_keys(self.path("nowhere")), {})
        folder = self.path("one")
        os.mkdir(folder)
        self.write(os.path.join("one", "main.pub.pem"), self.ours["main"])
        with self.assertRaisesRegex(signing.SigningError, "Only the main"):
            signing.public_keys(folder)
        self.write(os.path.join("one", "spare.pub.pem"), self.ours["main"].replace(b"\n", b"\r\n"))
        with self.assertRaisesRegex(signing.SigningError, "same one"):
            signing.public_keys(folder)
        with self.assertRaisesRegex(signing.SigningError, "3072"):
            signing.modulus(b"-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----\n")
