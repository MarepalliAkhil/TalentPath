"""Create a fresh, empty Postgres database for the Playwright suite.

    python e2e_database.py "postgres://talentpath:talentpath@127.0.0.1:55432/talentpath_e2e"

Drops the named database if it exists and creates it again (empty). It refuses any database whose name
does not end in "_e2e", so it can never touch the development database. Uses psycopg (already a
dependency); connects through the server's own "postgres" maintenance database.
"""

from __future__ import annotations

import sys
from urllib.parse import unquote, urlparse

import psycopg
from psycopg import sql


def main(url: str) -> int:
    parsed = urlparse(url)
    if parsed.scheme not in ("postgres", "postgresql"):
        print("E2E_DATABASE_URL must be a postgres:// URL.", file=sys.stderr)
        return 2
    name = unquote(parsed.path.lstrip("/"))
    if not name.endswith("_e2e"):
        print(f'Refusing to reset "{name}": the e2e database name must end in "_e2e".', file=sys.stderr)
        return 2
    with psycopg.connect(
        dbname="postgres",
        user=unquote(parsed.username or ""),
        password=unquote(parsed.password or ""),
        host=parsed.hostname or "127.0.0.1",
        port=parsed.port or 5432,
        autocommit=True,
        connect_timeout=10,
    ) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    print(f"e2e database {name!r} is empty and ready.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
