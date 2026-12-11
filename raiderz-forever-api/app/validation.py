import re
from fastapi import HTTPException

from app.bnet_service import VALID_REGIONS

# Character names: letters (any script), apostrophes and hyphens, nothing that can
# change the meaning of a URL path.
_NAME_RE = re.compile(r"^[^\W\d_](?:[^\W\d_]|['\-]){0,23}$", re.UNICODE)
_SLUG_RE = re.compile(r"^[^\W_](?:[^\W_]|['\-]){0,63}$", re.UNICODE)
_TEXT_FILTER_MAX = 48


def clean_region(region: str) -> str:
    reg = (region or "").strip().lower()
    if reg not in VALID_REGIONS:
        raise HTTPException(status_code=400, detail="Invalid region")
    return reg


def clean_name(value: str, field: str) -> str:
    name = (value or "").strip()
    if not _NAME_RE.match(name):
        raise HTTPException(status_code=400, detail=f"Invalid {field}")
    return name.lower()


def clean_slug(value: str | None, field: str) -> str | None:
    if value is None or not value.strip():
        return None
    slug = value.strip().lower()
    if not _SLUG_RE.match(slug):
        raise HTTPException(status_code=400, detail=f"Invalid {field}")
    return slug


def require_slug(value: str | None, field: str) -> str:
    slug = clean_slug(value, field)
    if not slug:
        raise HTTPException(status_code=400, detail=f"Missing {field}")
    return slug


def clean_text_filter(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    text = value.strip().lower()
    if len(text) > _TEXT_FILTER_MAX:
        raise HTTPException(status_code=400, detail="Filter value too long")
    return text
