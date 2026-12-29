"""Strict JSON input. Keep exact numeric tokens until a real consumer decodes them."""

import json
import math
from decimal import Decimal


class PacketError(ValueError):
    """The inputs cannot be evaluated in the supported profile."""


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PacketError(f"Duplicate JSON key {key!r}")
        result[key] = value
    return result


def _bad_number(token):
    raise PacketError(f"Invalid JSON number {token}")


def loads(data):
    try:
        return json.loads(
            data, object_pairs_hook=_unique, parse_constant=_bad_number, parse_float=Decimal
        )
    except (ValueError, ArithmeticError, RecursionError) as exc:
        raise PacketError(f"Invalid JSON: {exc}") from exc


def encode(value):
    """Deterministic JSON without converting decimals or large integers to floats."""
    if isinstance(value, dict):
        if not all(isinstance(key, str) for key in value):
            raise PacketError("JSON property names must be strings")
        return "{" + ",".join(encode(k) + ":" + encode(v) for k, v in sorted(value.items())) + "}"
    if isinstance(value, list):
        return "[" + ",".join(map(encode, value)) + "]"
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise PacketError("Nonfinite decimal")
        return str(value)
    if isinstance(value, float) and not math.isfinite(value):
        raise PacketError("Nonfinite number")
    if not isinstance(value, (str, int, float, bool, type(None))):
        raise PacketError(f"Expected a JSON value, received {type(value).__name__}")
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeError as exc:
            raise PacketError("Invalid Unicode scalar in JSON") from exc
    return json.dumps(value, ensure_ascii=False, allow_nan=False)
