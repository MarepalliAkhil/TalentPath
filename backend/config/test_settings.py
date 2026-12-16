"""Settings for pytest: fixed throwaway keys, fast hashing, local Postgres."""

import os

os.environ.setdefault("DJANGO_LOAD_DOTENV", "0")
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-not-for-production-0123456789")
os.environ.setdefault("DATABASE_URL", "postgres://talentpath:talentpath@127.0.0.1:55432/talentpath")
# 32 zero-ish bytes, base64: test-only keys.
os.environ.setdefault("FIELD_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
os.environ.setdefault("BLIND_INDEX_KEY", "ZmVkY2JhOTg3NjU0MzIxMGZlZGNiYTk4NzY1NDMyMTA=")
os.environ.setdefault("INTERNAL_TICK_SECRET", "test-internal-secret-0123456789")
os.environ.setdefault("ALLOWED_HOSTS", "testserver,localhost")
os.environ.setdefault("SITE_URL", "https://careers.test")
os.environ.setdefault("DEMO_MODE", "true")
# Tests never send real email, whatever the shell has set (D-86).
os.environ["EMAIL_PROVIDER"] = "console"
# Tests only ever use the fake AI provider and may never call out (Prompt 8).
os.environ["AI_PROVIDER"] = "fake"
os.environ["AI_EMBED_PROVIDER"] = "fake"
os.environ["AI_ALLOW_NETWORK"] = "false"
for _name in (
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "OPENAI_COMPAT_API_KEY",
    "EMAIL_HOST_USER",
    "EMAIL_HOST_PASSWORD",
    "EMAIL_API_KEY",
    "EMAIL_API_PROVIDER",
    "EMAIL_ALLOWLIST",
):
    os.environ.pop(_name, None)

from .settings import *  # noqa: E402,F403

# Argon2 is the production hasher (asserted in tests); MD5 keeps the suite fast.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
COOKIE_SECURE = False

# D-178: quiet hours depend on the time of day; tests switch them on where they test them.
QUIET_HOURS_ENABLED = False
