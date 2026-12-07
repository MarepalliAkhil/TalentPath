"""Brand config lives in shared/brand.json: rename the product in one line."""

import json
from functools import lru_cache

from django.conf import settings


@lru_cache(maxsize=1)
def get_brand() -> dict:
    with open(settings.BRAND_PATH, encoding="utf-8") as fh:
        return json.load(fh)


LOGO_FILES = ("logo.png", "logo.svg")


def logo_file() -> str:
    """The logo in frontend/public/brand/ (PNG first: most email apps do not show SVG), or ""."""
    folder = settings.SHARED_DIR.parent / "frontend" / "public" / "brand"
    for name in LOGO_FILES:
        if (folder / name).is_file():
            return name
    return ""


def email_logo_url() -> str:
    """Absolute URL of the PNG logo for emails, or "" to use the text logo."""
    return f"{settings.SITE_URL.rstrip('/')}/brand/logo.png" if logo_file() == "logo.png" else ""
