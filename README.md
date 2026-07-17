# CryptoBrain

A single-page **disaster-recovery vault** for the one thing you can't afford to lose access
to: your 1Password (or any other critical) recovery data.

**The scenario:** you're evacuated from a plane with *only your clothes* — no phone, no
laptop, none of your 2FA devices. On a stranger's browser, you visit a URL you've
memorized, type a passphrase you've memorized, and read back your recovery codes. Nothing
else is required.

## How it works

```
                 you memorize                        published to the web
        ┌──────────────────────────┐        ┌──────────────────────────────────┐
        │  passphrase (in your head)│        │  salt + IV + ciphertext (public) │
        └────────────┬─────────────┘        └────────────────┬─────────────────┘
                     │                                        │
                     ▼         all client-side, in-browser    ▼
        Argon2id (slow, memory-hard) ───► 256-bit key ───► AES-256-GCM decrypt ───► plaintext
```

1. **`encrypt.py`** (run locally, once) stretches your memorized passphrase with
   **Argon2id** into a 256-bit key and encrypts your payload with **AES-256-GCM**.
2. It bakes the random salt, IV, and ciphertext into **`docs/index.html`** — a single,
   fully self-contained page (the Argon2 WebAssembly is inlined, so it needs **no network**).
3. You host that page on **GitHub Pages**. To recover, open the URL, type the passphrase,
   and the decryption happens entirely in the browser.

## Why not face / fingerprint / a passkey?

Biometrics and WebAuthn/passkeys are **bound to a specific device's secure enclave**. On a
borrowed phone there is nothing to match your face or finger against, and your passkeys
don't exist there. The only credential that survives "just my clothes" is one carried in
your memory. That's the whole design.

## Security model

- **What is public:** only the random salt, IV, and ciphertext (embedded in the page).
  Publishing these is safe by design — they reveal nothing without the passphrase.
- **What protects you:** brute-force cost = *passphrase entropy* × *Argon2id cost*. Every
  guess must run Argon2id (256 MiB, 3 iterations here), which makes mass guessing wildly
  expensive even though the ciphertext is public.
- **Use a strong passphrase.** A **6+ word Diceware** passphrase (~77 bits) is the
  recommended floor. Do **not** use a human-chosen sentence. The whole scheme rests on this.
- **Store only what you can't reproduce from memory — never your Master Password.** Encrypt
  the Secret Key and emergency-kit info, but keep your 1Password Master Password *out* of the
  payload. This gives you **two independent memorized secrets**: the recovery passphrase that
  decrypts this page, and the Master Password needed to actually sign in. Cracking the
  published ciphertext still wouldn't grant access, and knowing the Master Password alone
  wouldn't either. Defense in depth from a single design choice.
- **Wrong passphrase fails cleanly:** AES-GCM's authentication tag means a bad guess yields
  an error, never garbage that looks plausible.
- **Residual risk — a compromised host.** Because decryption runs in JavaScript served from
  a host, whoever controls the host could serve malicious JS that steals your passphrase as
  you type it. Mitigations: you control the repo, GitHub Pages is HTTPS, and — critically —
  **keep a known-good offline copy** (see below). If in doubt, only ever enter the passphrase
  into a copy you trust.

## Redundancy: email yourself a copy

Because `docs/index.html` is completely self-contained, it works from `file://` with no
internet at all. **Email the built `index.html` to yourself** (and/or save it to any account
you can reach). If GitHub Pages is ever down, blocked, or you don't trust the network, you
can open the attachment and recover offline. This is your belt-and-suspenders backup.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Build your recovery page

```bash
cp payload.example.txt payload.txt        # payload.txt is gitignored — never committed
$EDITOR payload.txt                       # paste your REAL recovery data
python encrypt.py                          # prompts for your passphrase (twice, hidden)
```

`encrypt.py`:
- asks for your passphrase interactively via `getpass` — it is **never written to disk**;
- reads the plaintext from `payload.txt`;
- runs a **self-test** (decrypts what it just encrypted) before writing anything;
- writes `docs/index.html`.

## Deploy to GitHub Pages

The build must run **locally** (it needs your secret passphrase), so CI never sees it.
GitHub Pages simply serves the already-built, public file.

```bash
git add docs/index.html
git commit -m "Update recovery page"
git push
```

Then, one time: **repo → Settings → Pages → Source: `main` branch, `/docs` folder.** Your
page goes live at `https://<username>.github.io/<repo>/` (or a custom domain). **Memorize
that URL** — it's the second half of what you need to recover.

## Recovery drill (rehearse this!)

1. On a device you've never used for this, open your Pages URL (or the emailed copy).
2. Type your passphrase from memory.
3. Confirm your data appears.

Do this occasionally so both the URL and the passphrase stay in muscle memory.

## Tuning Argon2 (optional)

Parameters live in **one place** — the constants at the top of `encrypt.py` — and are
injected into the page at build time, so the Python and browser sides can never drift.
Defaults: `TIME_COST=3`, `MEMORY_COST=262144` (256 MiB), `PARALLELISM=1`. Higher = more
brute-force resistant but slower, and a very high memory cost may fail on a modest borrowed
phone. 256 MiB is a good balance. **If you change these, rebuild.**

## Project layout

| Path | Purpose |
|------|---------|
| `encrypt.py` | Interactive build tool (encrypt + inject + self-test). |
| `src/template.html` | The recovery page UI with `{{...}}` placeholders. |
| `src/vendor/argon2.umd.min.js` | Vendored hash-wasm Argon2 (WASM embedded) — makes the page offline-capable. |
| `payload.example.txt` | Example payload format. Copy to `payload.txt` (gitignored). |
| `docs/index.html` | **Built artifact** served by GitHub Pages. Contains only public ciphertext. |

> ⚠️ Never commit `payload.txt` or your passphrase. `.gitignore` already excludes
> `payload.txt`, `.env`, and secrets.
