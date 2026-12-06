import asyncio
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from typing import Any

from fastapi import HTTPException
import httpx

_service_logger = logging.getLogger(__name__)

from app.core.log_safety import log_safe, mask_email, mask_phone
from app.config import get_settings
from app.core.auth.registration_policy import resolve_self_service_tenant_id
from app.core.auth.security import create_access_token, create_refresh_token, decode_token, verify_password
from app.core.tenants.context import get_app_key, resolve_app_key
from app.core.tenants.service import ensure_tenant_is_active, get_tenant
from app.core.users.service import (
    create_user_from_google,
    create_user_from_mobile,
    ensure_demo_mitrabooks_user,
    get_user_by_email,
    get_user_by_mobile,
)
from app.db.mongo import get_collection

REFRESH_TOKENS_COLLECTION = "core_auth_refresh_tokens"
MOBILE_OTP_COLLECTION = "core_auth_mobile_otp"
_REFRESH_INDEXES_READY = False
_MOBILE_OTP_INDEXES_READY = False


def _demo_mitrabooks_admin_emails(settings) -> set[str]:
    emails: set[str] = set()
    for email in [settings.DEMO_MITRABOOKS_ADMIN_EMAIL, *settings.DEMO_MITRABOOKS_ADMIN_ALIAS_EMAILS]:
        normalized = str(email or "").strip().lower()
        if normalized:
            emails.add(normalized)
    return emails


async def _repair_demo_mitrabooks_login(email: str, password: str) -> dict | None:
    settings = get_settings()
    normalized_email = str(email or "").strip().lower()
    normalized_password = str(password or "")
    configured_password = str(settings.DEMO_MITRABOOKS_ADMIN_PASSWORD or "").strip()
    password_configured = bool(configured_password)
    allowed_emails = _demo_mitrabooks_admin_emails(settings)

    _service_logger.info(
        "MitraBooks demo login repair check: bootstrap=%s password_configured=%s email=%s allowed_email=%s",
        bool(settings.DEMO_MITRABOOKS_BOOTSTRAP),
        password_configured,
        mask_email(normalized_email),
        normalized_email in allowed_emails,
    )

    if not password_configured:
        return None
    if normalized_password != configured_password:
        return None
    if normalized_email not in allowed_emails:
        return None

    user = await ensure_demo_mitrabooks_user(
        email=normalized_email,
        password=normalized_password,
        full_name=settings.DEMO_MITRABOOKS_ADMIN_FULL_NAME,
        tenant_id=settings.DEMO_MITRABOOKS_TENANT_ID,
    )
    resolved_user = await get_user_by_email(normalized_email)
    _service_logger.info(
        "MitraBooks demo login repair applied: email=%s tenant_id=%s resolved=%s",
        mask_email(normalized_email),
        settings.DEMO_MITRABOOKS_TENANT_ID,
        bool(resolved_user or user),
    )
    return resolved_user or user


def _user_app_keys(user: dict) -> set[str]:
    keys: set[str] = set()
    primary = str(user.get("app_key") or "").strip()
    if primary:
        keys.add(resolve_app_key(primary))
    raw_keys = user.get("app_keys") or []
    if isinstance(raw_keys, str):
        raw_keys = [raw_keys]
    for item in raw_keys:
        value = str(item or "").strip()
        if value:
            keys.add(resolve_app_key(value))
    return keys


async def _tenant_allows_app_key(tenant_id: str | None, app_key: str) -> bool:
    """Return True when the tenant is entitled to use the requested product app key."""
    scoped_tenant = str(tenant_id or "").strip()
    requested = resolve_app_key(app_key)
    if not scoped_tenant or not requested:
        return False
    tenant = await get_tenant(scoped_tenant)
    if not tenant:
        return False
    tenant_keys = {
        resolve_app_key(item)
        for item in (tenant.get("app_keys") or [])
        if str(item or "").strip()
    }
    if requested in tenant_keys:
        return True
    # LegalMitra subscribers are often LEGAL org / legal-module tenants even when
    # the admin user record was first provisioned under another product app_key.
    if requested == "legalmitra":
        org = str(tenant.get("organization_type") or "").strip().upper()
        modules = {str(item or "").strip().lower() for item in (tenant.get("enabled_modules") or [])}
        if org == "LEGAL" or "legal" in modules:
            return True
    return False


async def _token_payload_from_user(user: dict, app_key: str | None = None) -> dict:
    requested_app_key = resolve_app_key(app_key or get_app_key())
    user_keys = _user_app_keys(user)
    role = str(user.get("role") or "").strip()

    if role == "super_admin":
        resolved_app_key = requested_app_key
    elif not user_keys or requested_app_key in user_keys:
        # Legacy users with no app_key, or explicit match on primary/app_keys list.
        resolved_app_key = requested_app_key
    elif await _tenant_allows_app_key(user.get("tenant_id"), requested_app_key):
        # Subscribed product tenants can sign into that product even if the user
        # record still carries a different primary app_key from first provisioning.
        resolved_app_key = requested_app_key
    else:
        raise HTTPException(status_code=403, detail="App key mismatch for this account")

    payload = {
        "sub": user["user_id"],
        "email": user["email"],
        "role": user["role"],
        "tenant_id": user["tenant_id"],
        "app_key": resolved_app_key,
        "accounting_entity_ids": user.get("accounting_entity_ids") or ["primary"],
    }
    if user.get("must_change_password"):
        payload["must_change_password"] = True
    return payload


def _refresh_collection():
    try:
        return get_collection(REFRESH_TOKENS_COLLECTION)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _otp_collection():
    try:
        return get_collection(MOBILE_OTP_COLLECTION)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _hash_token(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def _otp_hash(mobile: str, otp: str) -> str:
    settings = get_settings()
    # Use a dedicated OTP_PEPPER env var to keep OTP hashing independent of JWT signing.
    # Fall back to JWT_SECRET only if OTP_PEPPER is not configured (dev/test convenience).
    # Production validate() already requires a distinct OTP_PEPPER; never reuse JWT_SECRET there.
    is_prod = str(settings.ENVIRONMENT or "").strip().lower() in {"production", "prod"}
    pepper = settings.OTP_PEPPER
    if not pepper:
        if is_prod:
            raise HTTPException(status_code=503, detail="OTP hashing is not configured")
        pepper = settings.JWT_SECRET
    if not pepper:
        # Last-resort fallback so local environments without any secrets still work.
        # Settings.validate() warns about this path and production refuses to boot.
        pepper = "sanmitra-dev-pepper"
    return sha256(f"{mobile}|{otp}|{pepper}".encode("utf-8")).hexdigest()


def _exp_from_payload(payload: dict[str, Any]) -> datetime:
    exp = payload.get("exp")
    if isinstance(exp, (int, float)):
        return datetime.fromtimestamp(exp, tz=timezone.utc)
    if isinstance(exp, str) and exp.isdigit():
        return datetime.fromtimestamp(int(exp), tz=timezone.utc)
    raise HTTPException(status_code=401, detail="Invalid refresh token payload")


def _as_utc(dt: datetime) -> datetime:
    # PyMongo may deserialize datetimes as naive UTC depending on client options.
    # Normalize before comparison to avoid naive-vs-aware TypeError.
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_mobile(mobile: str) -> str:
    value = (mobile or "").strip()
    if not value:
        raise HTTPException(status_code=400, detail="Mobile number is required")

    cleaned = re.sub(r"[\s\-()]+", "", value)
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]

    if cleaned.startswith("+"):
        digits = "+" + re.sub(r"\D", "", cleaned[1:])
    else:
        digits_only = re.sub(r"\D", "", cleaned)
        if len(digits_only) == 10:
            digits = "+91" + digits_only
        elif 8 <= len(digits_only) <= 15:
            digits = "+" + digits_only
        else:
            raise HTTPException(status_code=400, detail="Invalid mobile number format")

    total_digits = len(digits) - 1
    if total_digits < 8 or total_digits > 15:
        raise HTTPException(status_code=400, detail="Invalid mobile number length")

    return digits


def _otp_digits(length: int) -> str:
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


async def _ensure_refresh_indexes() -> None:
    global _REFRESH_INDEXES_READY
    if _REFRESH_INDEXES_READY:
        return

    tokens = _refresh_collection()
    await tokens.create_index("jti", unique=True)
    await tokens.create_index("token_hash", unique=True)
    await tokens.create_index([("user_id", 1), ("revoked", 1)])
    await tokens.create_index([("family_id", 1), ("revoked", 1)])
    await tokens.create_index("expires_at", expireAfterSeconds=0)
    _REFRESH_INDEXES_READY = True


async def _ensure_mobile_otp_indexes() -> None:
    global _MOBILE_OTP_INDEXES_READY
    if _MOBILE_OTP_INDEXES_READY:
        return

    otps = _otp_collection()
    await otps.create_index([("mobile", 1), ("created_at", -1)])
    await otps.create_index("expires_at", expireAfterSeconds=0)
    await otps.create_index([("mobile", 1), ("consumed", 1)])
    _MOBILE_OTP_INDEXES_READY = True


async def _store_refresh_token(
    refresh_token: str, payload: dict[str, Any], *, family_id: str | None = None
) -> None:
    """Persist a refresh token. Tokens rotated from the same login share a family_id,
    so reuse of an old one can sign out the whole login (see rotate_refresh_token)."""
    if payload.get("type") != "refresh" or not payload.get("jti"):
        raise HTTPException(status_code=401, detail="Invalid refresh token payload")

    await _ensure_refresh_indexes()

    tokens = _refresh_collection()
    now = datetime.now(timezone.utc)
    await tokens.insert_one(
        {
            "jti": payload["jti"],
            "token_hash": _hash_token(refresh_token),
            "user_id": payload.get("sub"),
            "tenant_id": payload.get("tenant_id"),
            "role": payload.get("role"),
            "email": payload.get("email"),
            "app_key": payload.get("app_key"),
            "accounting_entity_ids": payload.get("accounting_entity_ids") or ["primary"],
            "issued_at": now,
            "expires_at": _exp_from_payload(payload),
            "revoked": False,
            "revoked_at": None,
            "replaced_by": None,
            "family_id": family_id or payload["jti"],
        }
    )


# A client that refreshes twice at once (two tabs) legitimately presents a just-rotated
# token; only treat reuse as theft once this window has passed.
REFRESH_REUSE_GRACE_SECONDS = 30


async def _revoke_refresh_family(tokens, record: dict[str, Any], now: datetime) -> int:
    family_id = record.get("family_id")
    if family_id:
        query: dict[str, Any] = {"family_id": family_id, "revoked": False}
    else:
        # Tokens issued before families existed: follow the rotation chain forward.
        chain: list[str] = []
        next_jti = record.get("replaced_by")
        while next_jti and next_jti not in chain and len(chain) < 1000:
            chain.append(next_jti)
            child = await tokens.find_one({"jti": next_jti}, {"replaced_by": 1})
            next_jti = (child or {}).get("replaced_by")
        if not chain:
            return 0
        query = {"jti": {"$in": chain}, "revoked": False}
    result = await tokens.update_many(
        query,
        {"$set": {"revoked": True, "revoked_at": now, "revoked_reason": "refresh_token_reuse"}},
    )
    return int(getattr(result, "modified_count", 0) or 0)


async def _deliver_otp_via_twilio(*, mobile: str, code: str, expires_in: int) -> dict[str, Any]:
    settings = get_settings()
    sid = settings.TWILIO_ACCOUNT_SID
    token = settings.TWILIO_AUTH_TOKEN
    from_number = settings.TWILIO_FROM_NUMBER

    if not sid or not token or not from_number:
        raise HTTPException(
            status_code=503,
            detail="Twilio OTP delivery is not configured. Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_FROM_NUMBER.",
        )

    ttl_minutes = max(1, int(expires_in // 60))
    body = str(settings.MOBILE_OTP_MESSAGE_TEMPLATE or "Your OTP is {otp}.")
    body = body.replace("{otp}", code).replace("{ttl_minutes}", str(ttl_minutes))

    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            response = await client.post(
                url,
                data={"To": mobile, "From": from_number, "Body": body},
                auth=(sid, token),
            )
    except Exception as exc:
        _service_logger.error("Twilio HTTP request failed for %s: %s", mask_phone(mobile), exc, exc_info=True)
        raise HTTPException(status_code=502, detail="OTP delivery failed. Please try again.") from exc

    if response.status_code >= 400:
        # Log full Twilio response server-side; return a generic error to the client.
        try:
            twilio_msg = response.json().get("message", "")
        except Exception:
            twilio_msg = response.text
        _service_logger.error(
            "Twilio OTP delivery failed for %s: status=%d message=%s",
            mask_phone(mobile), response.status_code, log_safe(twilio_msg),
        )
        raise HTTPException(status_code=502, detail="OTP delivery failed. Please try again.")

    message_sid = ""
    try:
        message_sid = str(response.json().get("sid") or "")
    except Exception:
        message_sid = ""
    return {"provider": "twilio", "delivery_id": message_sid}


async def _deliver_mobile_otp(*, mobile: str, code: str, expires_in: int) -> dict[str, Any]:
    settings = get_settings()
    provider = str(settings.MOBILE_OTP_PROVIDER or "none").strip().lower()

    if provider in {"", "none", "disabled", "noop"}:
        if settings.MOBILE_OTP_DEBUG_RETURN_CODE:
            return {"provider": "debug"}
        raise HTTPException(
            status_code=503,
            detail="OTP delivery provider is not configured. Set MOBILE_OTP_PROVIDER=twilio and Twilio credentials, or enable MOBILE_OTP_DEBUG_RETURN_CODE=true for staging testing.",
        )

    if provider == "twilio":
        return await _deliver_otp_via_twilio(mobile=mobile, code=code, expires_in=expires_in)

    raise HTTPException(status_code=503, detail=f"Unsupported MOBILE_OTP_PROVIDER: {provider}")


async def send_mobile_otp(mobile: str) -> dict[str, Any]:
    settings = get_settings()
    if not settings.MOBILE_OTP_ENABLED:
        raise HTTPException(status_code=503, detail="Mobile OTP login is disabled")

    normalized_mobile = _normalize_mobile(mobile)
    await _ensure_mobile_otp_indexes()

    otps = _otp_collection()
    now = datetime.now(timezone.utc)

    latest_pending = await otps.find_one(
        {"mobile": normalized_mobile, "consumed": False},
        sort=[("created_at", -1)],
    )

    cooldown = max(0, int(settings.MOBILE_OTP_RESEND_COOLDOWN_SECONDS))
    if latest_pending and isinstance(latest_pending.get("created_at"), datetime):
        elapsed = int((now - _as_utc(latest_pending["created_at"]).astimezone(timezone.utc)).total_seconds())
        wait_seconds = max(0, cooldown - elapsed)
        if wait_seconds > 0:
            raise HTTPException(
                status_code=429,
                detail=f"Please wait {wait_seconds} seconds before requesting a new OTP",
            )

    otp_len = min(8, max(4, int(settings.MOBILE_OTP_LENGTH)))
    code = _otp_digits(otp_len)
    expires_in = max(60, int(settings.MOBILE_OTP_TTL_SECONDS))
    expires_at = now + timedelta(seconds=expires_in)

    delivery_meta = await _deliver_mobile_otp(
        mobile=normalized_mobile,
        code=code,
        expires_in=expires_in,
    )

    await otps.insert_one(
        {
            "mobile": normalized_mobile,
            "otp_hash": _otp_hash(normalized_mobile, code),
            "expires_at": expires_at,
            "attempts": 0,
            "max_attempts": max(1, int(settings.MOBILE_OTP_MAX_ATTEMPTS)),
            "consumed": False,
            "created_at": now,
            "updated_at": now,
        }
    )

    payload: dict[str, Any] = {
        "status": "sent",
        "expires_in_seconds": expires_in,
        "resend_after_seconds": cooldown,
    }
    if settings.MOBILE_OTP_DEBUG_RETURN_CODE:
        payload["otp_debug"] = code

    provider = str(delivery_meta.get("provider") or "").strip()
    delivery_id = str(delivery_meta.get("delivery_id") or "").strip()
    if provider:
        payload["provider"] = provider
    if delivery_id:
        payload["delivery_id"] = delivery_id

    return payload

async def verify_mobile_otp(
    mobile: str,
    otp: str,
    tenant_id: str | None = None,
    full_name: str | None = None,
    onboarding_request_id: str | None = None,
    app_key: str | None = None,
):
    settings = get_settings()
    if not settings.MOBILE_OTP_ENABLED:
        raise HTTPException(status_code=503, detail="Mobile OTP login is disabled")

    normalized_mobile = _normalize_mobile(mobile)
    otp_value = re.sub(r"\D", "", otp or "")
    if len(otp_value) < 4:
        raise HTTPException(status_code=400, detail="Invalid OTP format")

    await _ensure_mobile_otp_indexes()
    otps = _otp_collection()

    record = await otps.find_one(
        {"mobile": normalized_mobile, "consumed": False},
        sort=[("created_at", -1)],
    )

    if not record:
        raise HTTPException(status_code=401, detail="OTP not found or already used")

    now = datetime.now(timezone.utc)
    expires_at = record.get("expires_at")
    if isinstance(expires_at, datetime) and _as_utc(expires_at) <= now:
        await otps.update_one(
            {"_id": record["_id"]},
            {"$set": {"consumed": True, "updated_at": now, "failed_reason": "expired"}},
        )
        raise HTTPException(status_code=401, detail="OTP has expired")

    expected_hash = str(record.get("otp_hash") or "")
    incoming_hash = _otp_hash(normalized_mobile, otp_value)
    max_attempts = int(record.get("max_attempts") or settings.MOBILE_OTP_MAX_ATTEMPTS or 5)
    attempts = int(record.get("attempts") or 0)

    if incoming_hash != expected_hash:
        attempts += 1
        update_doc: dict[str, Any] = {"attempts": attempts, "updated_at": now}
        if attempts >= max_attempts:
            update_doc["consumed"] = True
            update_doc["failed_reason"] = "max_attempts_reached"
        await otps.update_one({"_id": record["_id"]}, {"$set": update_doc})
        raise HTTPException(status_code=401, detail="Invalid OTP")

    await otps.update_one(
        {"_id": record["_id"]},
        {"$set": {"consumed": True, "verified_at": now, "updated_at": now}},
    )

    try:
        user = await get_user_by_mobile(normalized_mobile)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    requested_tenant_id = str(tenant_id or "").strip()
    if user is not None:
        if requested_tenant_id and requested_tenant_id != str(user.get("tenant_id") or ""):
            raise HTTPException(status_code=403, detail="Tenant mismatch for this account")
        return await _issue_tokens_with_context(user, app_key)

    resolved_tenant = await resolve_self_service_tenant_id(
        requested_tenant_id=requested_tenant_id or None,
        onboarding_request_id=onboarding_request_id,
        app_key=app_key,
    )
    await ensure_tenant_is_active(resolved_tenant)

    clean_name = str(full_name or "").strip() or f"Mobile User {normalized_mobile[-4:]}"
    try:
        created_user = await create_user_from_mobile(
            mobile=normalized_mobile,
            full_name=clean_name,
            tenant_id=resolved_tenant,
            role="operator",
            app_key=app_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return await _issue_tokens_with_context(created_user, app_key)


def _google_client_ids() -> set[str]:
    settings = get_settings()
    return {client_id.strip() for client_id in settings.GOOGLE_OAUTH_CLIENT_IDS if client_id.strip()}


def _verify_google_id_token(id_token: str) -> dict[str, Any]:
    client_ids = _google_client_ids()
    if not client_ids:
        raise HTTPException(status_code=503, detail="Google login is not configured")

    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token as google_id_token
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"google-auth not installed: {exc}")

    try:
        payload = google_id_token.verify_oauth2_token(id_token, google_requests.Request(), audience=None)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid Google ID token")

    issuer = payload.get("iss")
    if issuer not in {"accounts.google.com", "https://accounts.google.com"}:
        raise HTTPException(status_code=401, detail="Invalid Google token issuer")

    audience = str(payload.get("aud") or "")
    if audience not in client_ids:
        raise HTTPException(status_code=401, detail="Google token audience mismatch")

    if not payload.get("email"):
        raise HTTPException(status_code=401, detail="Google account email missing")
    if not payload.get("email_verified"):
        raise HTTPException(status_code=401, detail="Google account email is not verified")

    return payload


async def _verify_google_access_token(access_token: str) -> dict[str, Any]:
    """Resolve Google profile claims from an OAuth access token (account-chooser flow)."""
    client_ids = _google_client_ids()
    if not client_ids:
        raise HTTPException(status_code=503, detail="Google login is not configured")

    token = str(access_token or "").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Invalid Google access token")

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            tokeninfo_resp = await client.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"access_token": token},
            )
            if tokeninfo_resp.status_code >= 400:
                raise HTTPException(status_code=401, detail="Invalid Google access token")
            tokeninfo = tokeninfo_resp.json()

            audience = str(tokeninfo.get("aud") or tokeninfo.get("azp") or "").strip()
            if audience and audience not in client_ids:
                raise HTTPException(status_code=401, detail="Google token audience mismatch")

            userinfo_resp = await client.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {token}"},
            )
            if userinfo_resp.status_code >= 400:
                raise HTTPException(status_code=401, detail="Invalid Google access token")
            payload = userinfo_resp.json()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid Google access token")

    if not payload.get("email"):
        raise HTTPException(status_code=401, detail="Google account email missing")
    email_verified = payload.get("email_verified")
    if email_verified in (False, "false", "False", 0, "0"):
        raise HTTPException(status_code=401, detail="Google account email is not verified")

    return {
        "email": payload.get("email"),
        "email_verified": True,
        "sub": str(payload.get("sub") or tokeninfo.get("sub") or "").strip(),
        "name": payload.get("name") or "",
    }


async def _issue_tokens_for_user(user: dict, app_key: str | None = None) -> tuple[str, str]:
    role = str(user.get("role") or "").strip()
    if role != "super_admin":
        await ensure_tenant_is_active(user.get("tenant_id"))

    payload = await _token_payload_from_user(user, app_key=app_key)
    access_token = create_access_token(payload)
    refresh_token = create_refresh_token(payload)
    refresh_payload = decode_token(refresh_token)
    await _store_refresh_token(refresh_token, refresh_payload)
    return access_token, refresh_token


async def _issue_tokens_with_context(user: dict, app_key: str | None):
    if app_key is None:
        return await _issue_tokens_for_user(user)
    return await _issue_tokens_for_user(user, app_key=app_key)


async def login_user(email: str, password: str, app_key: str | None = None):
    repaired_demo_user = False
    try:
        user = await get_user_by_email(email)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if not user:
        user = await _repair_demo_mitrabooks_login(email, password)
        if not user:
            raise HTTPException(status_code=401, detail="Invalid credentials")
        repaired_demo_user = True

    if user.get("auth_provider") == "google":
        raise HTTPException(status_code=401, detail="Use Google login for this account")

    if not user.get("hashed_password"):
        user = await _repair_demo_mitrabooks_login(email, password)
        if not user or not user.get("hashed_password"):
            raise HTTPException(status_code=401, detail="Invalid credentials")
        repaired_demo_user = True

    if not repaired_demo_user and not await asyncio.to_thread(verify_password, password, user["hashed_password"]):
        user = await _repair_demo_mitrabooks_login(email, password)
        if not user or not user.get("hashed_password"):
            raise HTTPException(status_code=401, detail="Invalid credentials")
        repaired_demo_user = True

    if not repaired_demo_user and not await asyncio.to_thread(verify_password, password, user["hashed_password"]):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    return await _issue_tokens_with_context(user, app_key)


async def login_google_user(
    id_token: str | None = None,
    tenant_id: str | None = None,
    onboarding_request_id: str | None = None,
    app_key: str | None = None,
    access_token: str | None = None,
):
    credential_id = str(id_token or "").strip()
    credential_access = str(access_token or "").strip()
    if credential_id:
        claims = _verify_google_id_token(credential_id)
    elif credential_access:
        claims = await _verify_google_access_token(credential_access)
    else:
        raise HTTPException(status_code=400, detail="id_token or access_token is required")

    email = str(claims.get("email") or "").strip().lower()
    provider_subject = str(claims.get("sub") or "").strip()
    requested_tenant_id = str(tenant_id or "").strip()

    try:
        user = await get_user_by_email(email)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if user is not None:
        # Returning users: tenant is always taken from the account record.
        # Ignore client-supplied tenant_id so product shells that still send a
        # default/demo tenant (e.g. seed-tenant-1) do not block Google login
        # for users on other LegalMitra client tenants.
        if user.get("auth_provider") == "google":
            existing_subject = str(user.get("provider_subject") or "")
            if existing_subject and existing_subject != provider_subject:
                raise HTTPException(status_code=401, detail="Google account mismatch")

        return await _issue_tokens_with_context(user, app_key)

    resolved_tenant = await resolve_self_service_tenant_id(
        requested_tenant_id=requested_tenant_id or None,
        onboarding_request_id=onboarding_request_id,
        email=email,
        app_key=app_key,
    )
    await ensure_tenant_is_active(resolved_tenant)

    full_name = str(claims.get("name") or email.split("@")[0]).strip()

    try:
        user = await create_user_from_google(
            email=email,
            full_name=full_name,
            tenant_id=resolved_tenant,
            role="operator",
            provider_subject=provider_subject,
            app_key=app_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return await _issue_tokens_with_context(user, app_key)


async def rotate_refresh_token(refresh_token: str, app_key: str | None = None):
    payload = decode_token(refresh_token)
    if payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    jti = payload.get("jti")
    if not jti:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    tokens = _refresh_collection()
    record = await tokens.find_one({"jti": jti, "token_hash": _hash_token(refresh_token)})
    if not record:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    now = datetime.now(timezone.utc)
    if record.get("revoked"):
        revoked_at = record.get("revoked_at")
        rotated = bool(record.get("replaced_by"))
        past_grace = not isinstance(revoked_at, datetime) or (
            now - _as_utc(revoked_at)
        ).total_seconds() > REFRESH_REUSE_GRACE_SECONDS
        if rotated and past_grace:
            # A rotated token came back: someone else holds a copy. End the whole login.
            revoked = await _revoke_refresh_family(tokens, record, now)
            _service_logger.warning(
                "Refresh token reuse detected for user %s; revoked %d active token(s) in its login",
                record.get("user_id"),
                revoked,
            )
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    expires_at = record.get("expires_at")
    if isinstance(expires_at, datetime) and _as_utc(expires_at) <= now:
        await tokens.update_one({"_id": record["_id"]}, {"$set": {"revoked": True, "revoked_at": now}})
        raise HTTPException(status_code=401, detail="Refresh token expired")

    resolved_app_key = resolve_app_key(record.get("app_key") or payload.get("app_key") or app_key)
    requested_app_key = resolve_app_key(app_key) if app_key else None
    if requested_app_key and requested_app_key != resolved_app_key and str(record.get("role") or payload.get("role") or "").strip() != "super_admin":
        raise HTTPException(status_code=403, detail="App key mismatch for this refresh token")
    user_payload = {
        "sub": record.get("user_id") or payload.get("sub"),
        "email": record.get("email") or payload.get("email"),
        "role": record.get("role") or payload.get("role"),
        "tenant_id": record.get("tenant_id") or payload.get("tenant_id"),
        "app_key": resolved_app_key,
        "accounting_entity_ids": record.get("accounting_entity_ids") or payload.get("accounting_entity_ids") or ["primary"],
    }

    if str(user_payload.get("role") or "").strip() != "super_admin":
        await ensure_tenant_is_active(user_payload.get("tenant_id"))

    access_token = create_access_token(user_payload)
    new_refresh_token = create_refresh_token(user_payload)
    new_refresh_payload = decode_token(new_refresh_token)

    await _store_refresh_token(
        new_refresh_token,
        new_refresh_payload,
        family_id=record.get("family_id") or record.get("jti"),
    )
    await tokens.update_one(
        {"_id": record["_id"]},
        {
            "$set": {
                "revoked": True,
                "revoked_at": now,
                "replaced_by": new_refresh_payload.get("jti"),
            }
        },
    )

    return access_token, new_refresh_token


async def logout_refresh_token(refresh_token: str) -> None:
    try:
        payload = decode_token(refresh_token)
    except HTTPException:
        return

    if payload.get("type") != "refresh" or not payload.get("jti"):
        return

    try:
        tokens = _refresh_collection()
    except HTTPException:
        return

    await tokens.update_one(
        {"jti": payload["jti"], "token_hash": _hash_token(refresh_token)},
        {"$set": {"revoked": True, "revoked_at": datetime.now(timezone.utc)}},
    )
