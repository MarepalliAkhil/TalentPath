"""A pgvector column on PostgreSQL (text elsewhere, for the SQLite test sandbox).

No extra Python package: values travel as pgvector's text form "[0.1,0.2,...]" and are cast with
`::vector` on PostgreSQL. The column has no fixed dimension, so different embedding models can live
side by side; search always filters by model first.
"""

from django.db import models


def to_text(values) -> str:
    return "[" + ",".join(f"{float(v):.6f}" for v in values) + "]"


def from_text(value) -> list[float] | None:
    if value is None or value == "":
        return None
    if isinstance(value, list | tuple):
        return [float(v) for v in value]
    text = str(value).strip().lstrip("[").rstrip("]")
    return [float(v) for v in text.split(",") if v.strip()] if text else []


class VectorField(models.Field):
    description = "Embedding vector (pgvector)"

    def db_type(self, connection):
        return "vector" if connection.vendor == "postgresql" else "text"

    def get_placeholder(self, value, compiler, connection):
        return "%s::vector" if connection.vendor == "postgresql" else "%s"

    def from_db_value(self, value, expression, connection):
        return from_text(value)

    def to_python(self, value):
        return from_text(value)

    def get_prep_value(self, value):
        if value is None:
            return None
        return to_text(value)
