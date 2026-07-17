# CLAUDE.md

Guidance for Claude Code (and other agents) working in this repo.

## What this project is

CryptoBrain is a personal **disaster-recovery vault**. A memorized passphrase is stretched
with **Argon2id** into a 256-bit key that **AES-256-GCM**-encrypts a small recovery payload
(e.g. 1Password recovery data). The salt, IV, and ciphertext are baked into a single,
self-contained static page (`docs/index.html`) hosted on GitHub Pages. Recovery = open the
URL on any borrowed device, type the passphrase, decrypt entirely client-side.

The threat model assumes the user has **nothing but their memory** — so no device-bound
factor (biometrics, passkeys, TOTP) can be part of recovery. Keep it that way.

## Golden rules

1. **Never commit or print secrets.** The passphrase and the plaintext `payload.txt` must
   never enter git, logs, or output. `.gitignore` excludes `payload.txt`, `.env`, `*.secret`.
   Only salt + IV + ciphertext (all public-safe) belong in `docs/index.html`.
2. **Argon2 params are single-source-of-truth.** They are defined once as constants in
   `encrypt.py` and *injected* into the page at build time (`{{ARGON2_TIME}}` etc.). Never
   hardcode them separately in `src/template.html` — drift between the Python (encrypt) and
   JS (decrypt) sides silently breaks recovery. If you change a param, nothing else needs
   editing; just rebuild.
3. **The build stays local.** It requires the secret passphrase, so it must never run in CI.
   GitHub Pages only *serves* the pre-built file.
4. **Keep the page self-contained.** The Argon2 library (`src/vendor/argon2.umd.min.js`,
   WASM embedded as base64) is inlined into `docs/index.html`. Do not reintroduce CDN/network
   dependencies — offline capability is a core requirement.

## Architecture

- `encrypt.py` — interactive build tool. Reads passphrase via `getpass` (env-var fallback
  only when not a TTY), reads plaintext from `payload.txt` (or `CRYPTOBRAIN_PAYLOAD`),
  derives the key, encrypts, **self-tests by decrypting its own output**, then injects
  values + the vendored lib into `src/template.html` → writes `docs/index.html`.
- `src/template.html` — UI + logic with `{{...}}` placeholder tokens. The GCM tag is
  appended to the ciphertext (WebCrypto's expected layout). Wrong passphrase → GCM auth
  failure → caught → "Invalid passphrase".
- `src/vendor/argon2.umd.min.js` — pinned hash-wasm build, committed so the page is offline.

## Common commands

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
python encrypt.py                      # interactive build (prompts for passphrase)
# Non-interactive local build/test:
CRYPTOBRAIN_PASSPHRASE=... CRYPTOBRAIN_PAYLOAD=... python encrypt.py
```

## Verifying changes

- `encrypt.py` self-test must pass on every build (it decrypts what it encrypted).
- The Python (`argon2-cffi`) and JS (`hash-wasm`) sides must derive **identical keys**. To
  cross-check after crypto/param changes, decrypt the injected values from `docs/index.html`
  using the vendored lib under Node with `node:crypto` `webcrypto` and confirm the plaintext
  matches. Also confirm a *wrong* passphrase errors rather than returning data.
- Placeholder tokens: `build_page()` in `encrypt.py` asserts every `{{TOKEN}}` is present;
  if you rename one in the template, update the other side.
