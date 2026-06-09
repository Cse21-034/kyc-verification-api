# Phase 0 Setup Guide

## 1. Environment variables

```bash
cp .env.example .env
```

Open `.env` and set at minimum:

```
SECRET_KEY=<output of: python -c "import secrets; print(secrets.token_hex(32))">
```

Leave `DATABASE_URL` empty to use the default SQLite dev database.

---

## 2. Run the Alembic migration

The migration creates five new tables (`accounts`, `api_keys`,
`verification_sessions`, `verifications`, `audit_logs`) and adds
`users.account_id`.

```bash
# From the project root (where alembic.ini lives)
alembic upgrade head
```

Expected output:

```
INFO  [alembic.runtime.migration] Running upgrade  -> a3f82c91d470, KYC foundation tables and users.account_id
```

> **Note — existing SQLite database**  
> If `introspect.db` already exists with the old schema, the migration uses
> `render_as_batch=True` (SQLite-safe) and will add the new tables and the
> `users.account_id` column without touching existing data.

---

## 3. Start the server

```bash
uvicorn src.main:app --reload
```

---

## 4. Create an account + user (signup)

```bash
curl -s -X POST http://localhost:8000/api/accounts/signup \
  -H "Content-Type: application/json" \
  -d '{
    "account_name": "Acme Corp",
    "country": "US",
    "email": "admin@acme.com",
    "first_name": "Alice",
    "last_name": "Smith",
    "password": "hunter2"
  }' | python -m json.tool
```

---

## 5. Get a JWT token for that user

```bash
curl -s -X POST http://localhost:8000/auth/token \
  -F "username=admin@acme.com" \
  -F "password=hunter2"
```

Save the `access_token` value as `$TOKEN`.

---

## 6. Create an API key

```bash
curl -s -X POST http://localhost:8000/api/apikeys/ \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"mode": "test"}' | python -m json.tool
```

Save the returned `public_key` as `$PK` and `secret_key` as `$SK`.
**The secret is shown only once.**

---

## 7. Call `/v1/ping` with a correctly signed request

The signing protocol uses `sha256(secret)` as the HMAC key so the server
never needs to persist the raw secret.

### Python snippet

```python
import hashlib, hmac, time, requests

PUBLIC_KEY = "pk_test_..."   # from step 6
SECRET_KEY = "sk_test_..."   # from step 6 — store this safely

body = b""                   # GET request has no body
timestamp = str(int(time.time()))

# Derive signing key: sha256(raw_secret)
signing_key = hashlib.sha256(SECRET_KEY.encode()).digest()

# Compute HMAC-SHA256 signature
signature = hmac.new(signing_key, body, hashlib.sha256).hexdigest()

resp = requests.get(
    "http://localhost:8000/v1/ping",
    headers={
        "X-Api-Key":   PUBLIC_KEY,
        "X-Timestamp": timestamp,
        "X-Signature": signature,
    },
)
print(resp.json())
# → {"account": "Acme Corp", "mode": "test"}
```

### Signing rules summary

| Header | Value |
|--------|-------|
| `X-Api-Key` | Public key (`pk_live_...` or `pk_test_...`) |
| `X-Timestamp` | Unix timestamp (integer, string-encoded). Must be within ±5 minutes of server time. |
| `X-Signature` | `hex(HMAC-SHA256(request_body_bytes, sha256(secret_key).digest()))` |

For requests with a JSON body, `request_body_bytes` is the raw UTF-8 encoded
body exactly as sent on the wire (no normalisation).

---

## 8. Rollback migration (if needed)

```bash
alembic downgrade -1
```
