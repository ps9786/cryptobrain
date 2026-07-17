#!/usr/bin/env python3
"""CryptoBrain build tool.

Encrypts your recovery payload with a key derived from a memorized passphrase
(Argon2id -> AES-256-GCM) and bakes the salt, IV, and ciphertext into a single,
fully self-contained recovery page at docs/index.html.

Nothing secret is ever written to disk or committed: the passphrase is entered
interactively (never stored) and the plaintext payload comes from payload.txt,
which is gitignored.

Usage:
    python encrypt.py

Non-interactive (testing/CI-of-your-own — still local only):
    CRYPTOBRAIN_PASSPHRASE=... CRYPTOBRAIN_PAYLOAD=... python encrypt.py
"""

import os
import sys
import getpass
from pathlib import Path

from argon2 import low_level
from Crypto.Cipher import AES

# --- ARGON2ID PARAMETERS ---------------------------------------------------
# These are the SINGLE SOURCE OF TRUTH. They are injected into the HTML so the
# Python (encryption) side and the JS (decryption) side can never drift apart.
TIME_COST = 3          # iterations (t)
MEMORY_COST = 262144   # KiB -> 256 MiB (m)
PARALLELISM = 1        # threads (p)
KEY_LEN = 32           # 256-bit key for AES-256
# ---------------------------------------------------------------------------

# Reject trivially weak passphrases at build time. This is a floor, not a
# substitute for a strong Diceware passphrase (see README).
MIN_PASSPHRASE_LENGTH = 10

ROOT = Path(__file__).resolve().parent
TEMPLATE_PATH = ROOT / "src" / "template.html"
VENDOR_LIB_PATH = ROOT / "src" / "vendor" / "argon2.umd.min.js"
PAYLOAD_PATH = ROOT / "payload.txt"
OUTPUT_PATH = ROOT / "docs" / "index.html"


def js_uint8_array(data: bytes) -> str:
    """Format bytes as a JavaScript `new Uint8Array([...])` literal."""
    return f"new Uint8Array([{', '.join(str(b) for b in data)}])"


def derive_key(passphrase: bytes, salt: bytes) -> bytes:
    return low_level.hash_secret_raw(
        secret=passphrase,
        salt=salt,
        time_cost=TIME_COST,
        memory_cost=MEMORY_COST,
        parallelism=PARALLELISM,
        hash_len=KEY_LEN,
        type=low_level.Type.ID,  # Argon2id
    )


def get_passphrase() -> bytes:
    """Interactive getpass (with confirmation); env-var fallback when not a TTY.

    Passphrases shorter than MIN_PASSPHRASE_LENGTH characters are refused so that
    lazy, easy-to-guess passwords can't be used.
    """
    if sys.stdin.isatty():
        while True:
            first = getpass.getpass("Enter your recovery passphrase: ")
            if len(first) < MIN_PASSPHRASE_LENGTH:
                print(f"[!] Passphrase must be at least {MIN_PASSPHRASE_LENGTH} "
                      f"characters (got {len(first)}). Try again.")
                continue
            second = getpass.getpass("Confirm passphrase: ")
            if first != second:
                print("[!] Passphrases do not match. Try again.")
                continue
            return first.encode("utf-8")
    env = os.environ.get("CRYPTOBRAIN_PASSPHRASE")
    if not env:
        sys.exit("[!] No TTY and CRYPTOBRAIN_PASSPHRASE is not set. Aborting.")
    if len(env) < MIN_PASSPHRASE_LENGTH:
        sys.exit(f"[!] CRYPTOBRAIN_PASSPHRASE must be at least "
                 f"{MIN_PASSPHRASE_LENGTH} characters (got {len(env)}). Aborting.")
    return env.encode("utf-8")


def get_payload() -> str:
    """Read plaintext from payload.txt, falling back to CRYPTOBRAIN_PAYLOAD."""
    if PAYLOAD_PATH.exists():
        text = PAYLOAD_PATH.read_text(encoding="utf-8").strip()
        if text:
            return text
        sys.exit(f"[!] {PAYLOAD_PATH.name} is empty. Aborting.")
    env = os.environ.get("CRYPTOBRAIN_PAYLOAD")
    if env:
        return env.strip()
    sys.exit(
        "[!] No payload found. Copy payload.example.txt to payload.txt and add your "
        "recovery data (payload.txt is gitignored)."
    )


def build_page(salt: bytes, iv: bytes, combined_ciphertext: bytes) -> str:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    lib = VENDOR_LIB_PATH.read_text(encoding="utf-8")

    # An embedded "</script>" would prematurely close our inline block. The minified
    # hash-wasm bundle contains none, but guard anyway rather than ship a broken page.
    if "</script" in lib.lower():
        sys.exit("[!] Vendored library contains '</script>'; cannot safely inline.")

    replacements = {
        "/*{{ARGON2_LIB}}*/": lib,
        "{{SALT}}": js_uint8_array(salt),
        "{{IV}}": js_uint8_array(iv),
        "{{CIPHERTEXT}}": js_uint8_array(combined_ciphertext),
        "{{ARGON2_TIME}}": str(TIME_COST),
        "{{ARGON2_MEMORY}}": str(MEMORY_COST),
        "{{ARGON2_PARALLELISM}}": str(PARALLELISM),
        "{{KEY_LEN}}": str(KEY_LEN),
    }
    for token, value in replacements.items():
        if token not in template:
            sys.exit(f"[!] Template is missing token: {token}")
        template = template.replace(token, value)
    return template


def self_test(passphrase: bytes, salt: bytes, iv: bytes,
              combined_ciphertext: bytes, expected: str) -> None:
    """Round-trip decrypt what we just produced, exactly as the browser will."""
    key = derive_key(passphrase, salt)
    ciphertext, tag = combined_ciphertext[:-16], combined_ciphertext[-16:]
    cipher = AES.new(key, AES.MODE_GCM, nonce=iv)
    recovered = cipher.decrypt_and_verify(ciphertext, tag).decode("utf-8")
    if recovered != expected:
        sys.exit("[!] Self-test FAILED: decrypted payload does not match. Aborting.")
    print("[*] Self-test passed (decrypted payload matches original).")


def main() -> None:
    if not TEMPLATE_PATH.exists():
        sys.exit(f"[!] Missing template: {TEMPLATE_PATH}")
    if not VENDOR_LIB_PATH.exists():
        sys.exit(f"[!] Missing vendored library: {VENDOR_LIB_PATH}")

    payload = get_payload()
    passphrase = get_passphrase()

    print(f"[*] Deriving 256-bit key via Argon2id (m={MEMORY_COST // 1024} MiB, "
          f"t={TIME_COST}, p={PARALLELISM})…")
    salt = os.urandom(16)  # standard Argon2 salt length
    iv = os.urandom(12)    # standard/optimal AES-GCM nonce length
    key = derive_key(passphrase, salt)

    print("[*] Encrypting payload via AES-256-GCM…")
    cipher = AES.new(key, AES.MODE_GCM, nonce=iv)
    ciphertext, auth_tag = cipher.encrypt_and_digest(payload.encode("utf-8"))
    # WebCrypto expects the 16-byte GCM tag appended to the ciphertext.
    combined = ciphertext + auth_tag

    self_test(passphrase, salt, iv, combined, payload)

    print("[*] Building self-contained page…")
    html = build_page(salt, iv, combined)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(html, encoding="utf-8")

    print(f"[*] Done. Wrote {OUTPUT_PATH.relative_to(ROOT)} "
          f"({len(html):,} bytes, no external dependencies).")
    print("[*] Next: git add docs/index.html && git commit && git push")


if __name__ == "__main__":
    main()
