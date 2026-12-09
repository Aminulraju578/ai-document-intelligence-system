import hashlib
import hmac
import uuid
from pathlib import Path

from fastapi import Header, HTTPException, Request, status
from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from app.core.config import settings

limiter = Limiter(key_func=get_remote_address)

_MAGIC_SIGNATURES: dict[str, tuple[str, tuple[bytes, ...]]] = {
    ".pdf": ("pdf", (b"%PDF-",)),
    ".png": ("png", (b"\x89PNG\r\n\x1a\n",)),
    ".jpg": ("jpg", (b"\xff\xd8\xff",)),
    ".jpeg": ("jpg", (b"\xff\xd8\xff",)),
    ".tif": ("tiff", (b"II*\x00", b"MM\x00*")),
    ".tiff": ("tiff", (b"II*\x00", b"MM\x00*")),
    ".xlsx": ("xlsx", (b"PK\x03\x04",)),
    ".xls": ("xls", (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",)),
}

_CSV_DELIMITERS = (",", ";", "\t", "|")


def verify_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> str:
    token: str | None = None
    if x_api_key:
        token = x_api_key.strip()
    elif authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()

    expected = settings.API_SECRET_KEY
    if (
        not expected
        or not token
        or not hmac.compare_digest(token.encode("utf-8"), expected.encode("utf-8"))
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized",
        )
    return token


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response.headers["Cache-Control"] = "no-store"
        return response


def validate_file_upload(file_bytes: bytes, original_filename: str) -> str:
    if not file_bytes:
        raise ValueError("Uploaded file is empty.")

    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if len(file_bytes) > max_bytes:
        raise ValueError(f"Uploaded file exceeds maximum allowed size of {settings.MAX_UPLOAD_MB} MB.")

    ext = Path(original_filename).suffix.lower()
    if not ext:
        raise ValueError("Uploaded file must have a valid extension.")

    if ext in _MAGIC_SIGNATURES:
        normalized_type, signatures = _MAGIC_SIGNATURES[ext]
        if not any(file_bytes.startswith(sig) for sig in signatures):
            raise ValueError(f"File content does not match expected {normalized_type.upper()} signature.")
        return normalized_type

    if ext == ".csv":
        sample = file_bytes[:8192]
        if b"\x00" in sample:
            raise ValueError("CSV file contains null bytes and appears to be binary.")

        decoded: str | None = None
        for encoding in ("utf-8-sig", "utf-8", "latin-1"):
            try:
                decoded = sample.decode(encoding)
                break
            except UnicodeDecodeError:
                continue

        if decoded is None or not decoded.strip():
            raise ValueError("CSV file is empty or cannot be decoded as text.")

        if any(ord(ch) < 32 and ch not in ("\r", "\n", "\t") for ch in decoded):
            raise ValueError("CSV file contains non-printable control characters.")

        has_printable = any(ch.isprintable() and not ch.isspace() for ch in decoded)
        has_delimiter_or_rows = any(d in decoded for d in _CSV_DELIMITERS) or "\n" in decoded
        if not (has_printable and has_delimiter_or_rows):
            raise ValueError("CSV file does not contain valid printable tabular text.")

        return "csv"

    raise ValueError(f"Unsupported file extension: {ext}")


def safe_storage_path(extension: str) -> tuple[str, Path]:
    clean_ext = extension.lstrip(".").lower()
    if not clean_ext or not clean_ext.isalnum():
        raise ValueError("Invalid file extension for storage.")

    base_dir = settings.upload_path.resolve()
    stored_name = f"{uuid.uuid4().hex}.{clean_ext}"
    target = (base_dir / stored_name).resolve()
    if not target.is_relative_to(base_dir):
        raise ValueError("Resolved storage path escapes upload directory.")

    return stored_name, target


def compute_sha256(file_bytes: bytes) -> str:
    return hashlib.sha256(file_bytes).hexdigest()
