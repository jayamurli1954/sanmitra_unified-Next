# Cryptography Inventory & Quantum Readiness

_Last reviewed: 2026-12-03_

This lists every place SanMitra products use cryptography, who controls it, and
whether it is safe against a future quantum computer. Quantum attacks break
**public-key** algorithms (RSA, elliptic-curve key exchange, ECDSA, Ed25519).
**Symmetric** algorithms (AES-256, SHA-256, HMAC) and password hashes (bcrypt)
stay safe as long as keys are at least 256 bits.

NIST replacements (final since Aug 2024): **ML-KEM** (FIPS 203) for key
exchange, **ML-DSA** (FIPS 204) and **SLH-DSA** (FIPS 205) for signatures.

Status key: ✅ quantum-safe · ⚠️ action planned · 🏢 vendor-controlled

## 1. Data in transit (HTTPS)

| Domain | Host | Key exchange | Status |
|---|---|---|---|
| www.sanmitratech.in | — | X25519MLKEM768 | ✅ |
| mitrabooks.sanmitratech.in / www. (prod app + `/api`) | Vercel → Render | X25519MLKEM768 | ✅ |
| mandirmitra.sanmitratech.in | Vercel | X25519MLKEM768 | ✅ |
| gruhamitra.sanmitratech.in | Vercel | X25519MLKEM768 | ✅ |
| legalmitra.sanmitratech.in | Vercel | X25519MLKEM768 | ✅ |
| sanmitra-unified-next-staging-sg.onrender.com | Render | X25519MLKEM768 | ✅ |
| mitrabooks-erp.vercel.app, legalmitra.vercel.app | Vercel | X25519MLKEM768 | ✅ |

Checked 2026-12-03 with `bash scripts/check_pq_tls.sh` (needs OpenSSL 3.5+).
This covers browser ↔ edge. Vercel and Render both already offer hybrid
post-quantum key exchange, so "harvest now, decrypt later" on user traffic is
covered as long as browsers keep offering it (Chrome, Edge, Firefox and Safari do).
Re-run the script after any DNS or hosting change.

| Link | Status | Notes |
|---|---|---|
| Render backend → MongoDB / Postgres | 🏢 | Depends on the database provider and the OpenSSL in Render's Python image. Ask the provider for its post-quantum TLS timeline. |
| Backend → Razorpay, Anthropic API, email/SMS gateways | 🏢 | Outbound TLS; post-quantum only once both sides support it. |
| Vercel edge → Render origin (`/api` rewrite) | 🏢 | Internal to the vendors. |

## 2. Authentication & signing (unified backend, `app/`)

| Use | Algorithm | Where | Status |
|---|---|---|---|
| Login access/refresh tokens | JWT **HS256** (HMAC-SHA256) | `app/core/auth/security.py`, `JWT_SECRET` | ✅ symmetric. **Do not move to RS256/ES256** — that would add a quantum-breakable signature. |
| Passwords | bcrypt, cost 12 | `app/core/auth/security.py` | ✅ |
| OTP hashing | HMAC with `OTP_PEPPER` | `app/config.py` | ✅ (prod already enforces pepper ≠ JWT secret) |
| Visitor-pass links | HMAC, `VISITOR_PASS_SIGNING_SECRET` | `app/config.py` | ✅ |
| Razorpay webhooks | HMAC-SHA256, `RAZORPAY_WEBHOOK_SECRET` | billing | ✅ |
| MitraBooks MCP tokens (`mbk_`) | random bearer tokens, stored hashed | `/api/v1/mcp` | ✅ |
| Web Push (VAPID) | ECDSA P-256 | `app/config.py` | 🏢 Web Push standard; low impact (forged pushes only). Follow the standard when it changes. |

**Guard:** `Settings.validate()` logs a warning when `JWT_SECRET`, `OTP_PEPPER`
or `VISITOR_PASS_SIGNING_SECRET` is shorter than 32 bytes (256 bits). It warns
instead of refusing to start so a short secret already live on Render cannot
take production down. Once the Render values are confirmed ≥ 32 bytes, this can
become a hard failure in production.

## 3. Data at rest

| Data | Protection | Status |
|---|---|---|
| MongoDB / Postgres storage and backups | Provider-managed AES encryption | 🏢 Confirm AES-256 (not AES-128) with each provider. |
| LegalMitra case documents | Provider disk encryption only | ⚠️ Planned: per-document AES-256-GCM encryption in the app (longest confidentiality need — client privilege). |
| MitraBooks records, MandirMitra donor PAN / 80G data, GruhaMitra resident data | Provider disk encryption | ✅ for now; revisit after LegalMitra. |

## 4. OfficeMitra (desktop, repo `D:\SSDV`)

| Use | Algorithm | Status |
|---|---|---|
| Licence files (schema v2) | **Ed25519** signature; public key embedded in `src/ssdv/licensing/signing.py` | ⚠️ A quantum attacker could derive the private key from the embedded public key and forge licences. Plan: licence v3 signed with Ed25519 **and** ML-DSA-65; app accepts v2 or v3 during the changeover; `alg` field for future swaps. |
| App's outbound HTTPS | OpenSSL bundled with the frozen Python | ⚠️ Build on a Python bundling OpenSSL 3.5+ to get hybrid PQ TLS on the client side. |
| Windows installer signing (if/when Authenticode-signed) | RSA, from the code-signing CA | 🏢 CA-controlled. |

## 5. Government / third-party interfaces

| Interface | Algorithm | Status |
|---|---|---|
| GSTN / IRP e-invoicing API (future client) | RSA-encrypted app key, per GSTN spec | 🏢 Keep the RSA step behind its own interface so it can be swapped when GSTN migrates. |
| Razorpay checkout | Vendor TLS + HMAC | 🏢 / ✅ |

## Rules for new code

1. Prefer symmetric primitives (HMAC-SHA256, AES-256-GCM) when both sides are ours.
2. Secrets and keys: at least 256 bits (`secrets.token_hex(32)` or longer).
3. Any new public-key signature or encryption must carry an algorithm identifier
   so it can be replaced without a format break.
4. Don't hand-roll post-quantum crypto: use `cryptography` (when it exposes
   ML-KEM / ML-DSA for our build) or `liboqs-python`.
5. Re-run `scripts/check_pq_tls.sh` after hosting or DNS changes, and update this file.
