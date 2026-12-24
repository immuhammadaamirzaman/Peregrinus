"""Safe rendering of structured row filters.

A filter is a list of ``{column, op, value}`` conditions (AND-combined). We
NEVER accept or execute raw SQL/Mongo predicates. Identifiers are validated
against a strict allowlist and values are always passed as bound parameters,
so user-supplied filters cannot inject SQL or Mongo operators.

Three render targets:
* ``render_native_sql``  — for psycopg2/pymysql/sqlite COUNT queries.
* ``render_engine_sql``  — for the Redpanda Connect ``sql_select`` ``where`` + args.
* ``render_mongo``       — a plain dict for ``count_documents`` / the engine query.
"""

from __future__ import annotations

import re
from typing import Any

from app.models.enums import DBType

SAFE_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_$.]*\Z")

# Comparison operators → SQL / Mongo.
_SQL_CMP = {"eq": "=", "ne": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "like": "LIKE"}
_SQL_LIST = {"in": "IN", "nin": "NOT IN"}
_MONGO = {
    "eq": "$eq", "ne": "$ne", "gt": "$gt", "gte": "$gte", "lt": "$lt",
    "lte": "$lte", "like": "$regex", "in": "$in", "nin": "$nin",
}

VALID_OPS = set(_SQL_CMP) | set(_SQL_LIST)

# Cap on a Mongo "like" pattern length (defence against pathological inputs).
MAX_LIKE_LENGTH = 200


def _like_to_safe_regex(value: Any) -> str:
    """Translate a SQL-style LIKE value into a *safe*, anchored Mongo regex.

    The whole value is regex-escaped first (so no user metacharacter — and thus
    no catastrophic-backtracking construct like ``(a+)+`` — survives), then the
    SQL wildcards ``%`` → ``.*`` and ``_`` → ``.`` are applied and the pattern
    is anchored. This removes the ReDoS / regex-injection surface of passing a
    raw user string as ``$regex``.
    """
    if not isinstance(value, str):
        raise ValueError("The 'like' operator requires a string value.")
    if len(value) > MAX_LIKE_LENGTH:
        raise ValueError(f"'like' value exceeds {MAX_LIKE_LENGTH} characters.")
    escaped = re.escape(value)
    pattern = escaped.replace("%", ".*").replace("_", ".")
    return f"^{pattern}$"


def _column(raw: str) -> str:
    if not SAFE_IDENT.match(raw):
        raise ValueError(f"Unsupported table or column name: {raw!r}")
    return raw


def quote_identifier(name: str, db_type: DBType) -> str:
    """Validate one identifier and quote it for ``db_type``.

    Quoting keeps mixed-case (``"userId"``) and reserved (``"order"``) names
    working. SQLite uses backticks because it silently reads a double-quoted
    name that matches no column as a *string literal*, which would copy the
    column's name into every row instead of failing.
    """
    col = _column(name)
    if db_type in (DBType.MYSQL, DBType.SQLITE):
        return f"`{col}`"
    if db_type == DBType.SNOWFLAKE:
        # Unquoted on purpose: Snowflake folds unquoted identifiers to upper
        # case, so `"id"` would look for a lower-case column that a normally
        # created table does not have. ``_column`` already restricted the name
        # to a safe alphabet, so this cannot inject.
        return col
    return f'"{col}"'


def _as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, (list, tuple)) else [value]


def _render_sql(conditions: list[dict], db_type: DBType, placeholder: str) -> tuple[str | None, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    for cond in conditions:
        op = cond.get("op", "eq")
        if op not in VALID_OPS:
            raise ValueError(f"Unsupported filter operator: {op!r}")
        quoted = quote_identifier(cond["column"], db_type)
        if op in _SQL_LIST:
            values = _as_list(cond.get("value"))
            if not values:
                raise ValueError(f"Operator {op!r} requires a non-empty list value.")
            placeholders = ", ".join([placeholder] * len(values))
            clauses.append(f"{quoted} {_SQL_LIST[op]} ({placeholders})")
            params.extend(values)
        else:
            clauses.append(f"{quoted} {_SQL_CMP[op]} {placeholder}")
            params.append(cond.get("value"))
    if not clauses:
        return None, []
    return " AND ".join(clauses), params


def render_native_sql(conditions: list[dict] | None, db_type: DBType) -> tuple[str | None, list[Any]]:
    """For native drivers. psycopg2/pymysql/snowflake use ``%s``; sqlite ``?``.

    The Snowflake connector's default ``paramstyle`` is ``pyformat`` (``%s``),
    which :func:`schema_discovery._connect_snowflake` pins explicitly.
    """
    if not conditions:
        return None, []
    pyformat = (DBType.POSTGRES, DBType.MYSQL, DBType.SNOWFLAKE)
    placeholder = "%s" if db_type in pyformat else "?"
    return _render_sql(conditions, db_type, placeholder)


def render_engine_sql(conditions: list[dict] | None, db_type: DBType) -> tuple[str | None, list[Any]]:
    """For Redpanda Connect ``sql_select``: ``?`` placeholders + ordered args."""
    if not conditions:
        return None, []
    return _render_sql(conditions, db_type, "?")


def render_mongo(conditions: list[dict] | None) -> dict[str, Any]:
    """Build a MongoDB query document programmatically (no string interpolation)."""
    query: dict[str, Any] = {}
    for cond in conditions or []:
        op = cond.get("op", "eq")
        if op not in VALID_OPS:
            raise ValueError(f"Unsupported filter operator: {op!r}")
        column = _column(cond["column"])
        value = cond.get("value")
        expr = (
            {"$regex": _like_to_safe_regex(value)}
            if op == "like"
            else {_MONGO[op]: value}
        )
        query.setdefault(column, {}).update(expr)
    return query
