// Whether a new version comes from the maker of Game-Shelf: signed with the main key or the spare one, by signing.py.
// The private keys are never on GitHub, so someone who gets into the account there still can't send out an update.
using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

static class Signed
{
    // The first four lines are what's signed. The version is in them so that an old exe can't be passed off as a new one.
    static readonly Regex Form = new Regex(@"\A(Game-Shelf update\nversion: ([0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5})\nsha256: ([0-9a-f]{64})\nalgorithm: rsa-3072-pss-sha256\n)signature: ([A-Za-z0-9+/]{512})\n\z");

    // What's wrong with this exe, or null if it may be used. keys has the RSA modulus of each accepted key, in base64.
    public static string Problem(string exe, string signature, string current, string[] keys)
    {
        const string Unsigned = "The new version doesn't have a valid signature from the maker of Game-Shelf, so it wasn't used.";
        try
        {
            if (!File.Exists(signature) || new FileInfo(signature).Length > 4096) return Unsigned;
            var found = Form.Match(Encoding.ASCII.GetString(File.ReadAllBytes(signature)));
            if (!found.Success) return Unsigned;
            using (var sha = SHA256.Create())
            {
                byte[] text = sha.ComputeHash(Encoding.ASCII.GetBytes(found.Groups[1].Value)), sign = Convert.FromBase64String(found.Groups[4].Value);
                if (!Array.Exists(keys, key => Matches(key, text, sign))) return Unsigned;
                string print;
                using (var file = File.OpenRead(exe)) print = BitConverter.ToString(sha.ComputeHash(file)).Replace("-", "").ToLowerInvariant();
                if (print != found.Groups[3].Value) return "The new version isn't the file that was signed, so it wasn't used.";
            }
            if (new Version(found.Groups[2].Value) <= new Version(current)) return "The download isn't newer than the version you have, so it wasn't used.";
            return null;
        }
        catch (CryptographicException) { return Unsigned; }
    }

    static bool Matches(string key, byte[] hash, byte[] signature)
    {
        using (var rsa = new RSACng())
        {
            rsa.ImportParameters(new RSAParameters { Modulus = Convert.FromBase64String(key), Exponent = new byte[] { 1, 0, 1 } });
            return rsa.VerifyHash(hash, signature, HashAlgorithmName.SHA256, RSASignaturePadding.Pss);
        }
    }
}
