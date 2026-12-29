"""The canonical decision is entirely independent of file paths and optional tools."""

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
import re
from typing import Any

from jsonschema import Draft202012Validator, validators
from jsonschema.exceptions import SchemaError

from .codec import PacketError, encode, loads

CHECKS = ("old_request", "new_request", "new_response", "old_response")
DIRECTIONS = (("new_request", "server_request"), ("old_response", "client_response"))


def _integer(checker, value):
    if isinstance(value, Decimal):
        return value == value.to_integral_value()
    return Draft202012Validator.TYPE_CHECKER.is_type(value, "integer")


Validator = validators.extend(
    Draft202012Validator,
    type_checker=Draft202012Validator.TYPE_CHECKER.redefine("integer", _integer),
)


@dataclass(frozen=True)
class Operation:
    path: str
    request: dict
    response: dict
    manual: bool
    deprecated: bool


@dataclass(frozen=True)
class Packet:
    previous: dict
    proposed: dict
    sample: dict

    def versions(self):
        sample = _object(self.sample, "sample")
        if set(sample) != {"operation", "request", "response"}:
            raise PacketError("sample needs exactly operation, request and response")
        name = _text(sample.get("operation"), "sample.operation")
        return (
            operation(self.previous, name, "previous"),
            operation(self.proposed, name, "proposed"),
        )

    def as_dict(self):
        return {"previous": self.previous, "proposed": self.proposed, "sample": self.sample}


def read_packet(directory):
    values = {}
    for name in ("previous", "proposed", "sample"):
        path = Path(directory) / f"{name}.json"
        try:
            if not path.is_file() or path.is_symlink():
                raise PacketError("Expected a regular input file")
            values[name] = loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise PacketError(f"{path.name}: {exc}") from exc
    return Packet(**values)


def _object(value, location):
    if not isinstance(value, dict):
        raise PacketError(f"{location} must be an object")
    return value


def _text(value, location):
    if not isinstance(value, str) or not value.strip():
        raise PacketError(f"{location} must be a nonempty string")
    return value


def _profile(schema, where):
    _object(schema, where)
    unsupported = set(schema) - {
        "type",
        "required",
        "properties",
        "additionalProperties",
        "minimum",
        "oneOf",
        "const",
        "description",
        "title",
        "default",
        "examples",
    }
    if unsupported:
        raise PacketError(f"{where}: unsupported schema keyword {sorted(unsupported)[0]!r}")
    if not isinstance(schema.get("additionalProperties", True), bool):
        raise PacketError(f"{where}: only boolean additionalProperties is supported")
    for key, child in schema.get("properties", {}).items():
        _profile(child, f"{where}/properties/{key}")
    for i, child in enumerate(schema.get("oneOf", [])):
        _profile(child, f"{where}/oneOf/{i}")


def _body(container, where):
    if "$ref" in _object(container, where):
        raise PacketError(f"{where}: body references are unsupported")
    content = _object(_object(container, where).get("content"), f"{where}.content")
    media = _object(content.get("application/json"), f"{where}.application/json")
    schema = _object(media.get("schema"), f"{where}.schema")
    try:
        Validator.check_schema(schema)
    except SchemaError as exc:
        raise PacketError(f"{where}: invalid schema: {exc.message}") from exc
    _profile(schema, where)
    return schema


def operation(doc, name, side):
    _object(doc, side)
    if doc.get("openapi") != "3.1.0":
        raise PacketError(f"{side}: this profile requires OpenAPI 3.1.0")
    if (
        "jsonSchemaDialect" in doc
        and doc["jsonSchemaDialect"] != "https://spec.openapis.org/oas/3.1/dialect/base"
    ):
        raise PacketError(f"{side}: unsupported schema dialect")
    info = _object(doc.get("info"), f"{side}.info")
    for k in ("version", "title"):
        _text(info.get(k), f"{side}.info.{k}")
    paths = _object(doc.get("paths"), f"{side}.paths")
    found = {}
    for path, item in paths.items():
        if (
            not re.fullmatch(r"/[a-zA-Z0-9._~/\-]*", path)
            or "//" in path
            or set(path.split("/")) & {".", ".."}
        ):
            raise PacketError(f"{side}: invalid path {path!r}")
        _object(item, f"{side} {path}")
        if "$ref" in item:
            raise PacketError(f"{side} {path}: path references are unsupported")
        for method in ("post", "get", "put", "patch", "delete", "head", "options", "trace"):
            if method not in item:
                continue
            op = _object(item[method], f"{side} {method} {path}")
            op_id = _text(op.get("operationId"), f"{side} {method} {path}.operationId")
            if op_id in found:
                raise PacketError(f"{side}: duplicate operationId {op_id!r}")
            found[op_id] = (method, path, op)
    if name not in found:
        raise PacketError(f"{side}: operationId {name!r} not found")
    method, path, op = found[name]
    where = f"{side} {name}"
    if method != "post":
        raise PacketError(f"{where}: only POST operations are supported")
    if op.get("parameters") or paths[path].get("parameters") or "{" in path:
        raise PacketError(f"{where}: parameters are unsupported in the body-only profile")
    manual = op.get("x-manual-review", False)
    if not isinstance(manual, bool):
        raise PacketError(f"{where}: x-manual-review must be boolean")
    deprecated = op.get("deprecated", False)
    if not isinstance(deprecated, bool):
        raise PacketError(f"{where}: deprecated must be boolean")
    req = _object(op.get("requestBody"), f"{where}.requestBody")
    if not isinstance(req.get("required", False), bool):
        raise PacketError(f"{where}: requestBody.required must be boolean")
    responses = _object(op.get("responses"), f"{where}.responses")
    if "$ref" in responses:
        raise PacketError(f"{where}: response references are unsupported")
    reply = _object(responses.get("200"), f"{where}.responses.200")
    if not isinstance(reply.get("description"), str):
        raise PacketError(f"{where}: response 200 needs description")
    return Operation(
        path, _body(req, f"{where} request"), _body(reply, f"{where} response"), manual, deprecated
    )


def cases(packet, versions):
    old, new = versions
    request, response = packet.sample["request"], packet.sample["response"]
    return dict(
        zip(
            CHECKS,
            [
                (old.request, request),
                (new.request, request),
                (new.response, response),
                (old.response, response),
            ],
            strict=True,
        )
    )


def decision(operation_id: str, checks: dict[str, bool], manual: bool) -> dict[str, Any]:
    affected = []
    if not checks["old_request"] or not checks["new_response"]:
        status = "invalid_example"
    else:
        affected = [direction for key, direction in DIRECTIONS if not checks[key]]
        status = "breaking_example" if affected else "unknown" if manual else "compatible_example"
    return {"operation": operation_id, "status": status, "checks": checks, "affected": affected}


def evaluate(packet):
    """Resolve and check both schemas exactly once for a review."""
    encode(packet.as_dict())
    versions = packet.versions()
    checks = {
        k: Validator(schema).is_valid(value)
        for k, (schema, value) in cases(packet, versions).items()
    }
    return versions, decision(packet.sample["operation"], checks, versions[1].manual)


def assess(previous: dict, proposed: dict, sample: dict) -> dict:
    """Check one old request and one proposed response, without I/O or coercion."""
    return evaluate(Packet(previous, proposed, sample))[1]


def _deployment_row(result, client, server):
    checks = result["checks"]
    return {
        "client": client,
        "server": server,
        **result,
        "checks": dict(
            zip(
                ("client_request", "server_request", "server_response", "client_response"),
                (checks[key] for key in CHECKS),
                strict=True,
            )
        ),
    }


def deployment_matrix(result, versions):
    """Reuse the four check values. Only the sender, receiver and server policy change."""
    values = result["checks"]
    names = ("previous", "proposed")
    req = values["old_request"], values["new_request"]
    res = values["old_response"], values["new_response"]
    rows = []
    for client in (0, 1):
        for server in (0, 1):
            checks = dict(
                zip(CHECKS, (req[client], req[server], res[server], res[client]), strict=True)
            )
            outcome = decision(result["operation"], checks, versions[server].manual)
            if client == 1 and server == 0:
                reverse = outcome
            rows.append(_deployment_row(outcome, names[client], names[server]))
    return rows, reverse


def deployment(packet: Packet, *, client: str, server: str) -> dict:
    """Client owns the example request and server owns the example reply."""
    sources = {"previous": packet.previous, "proposed": packet.proposed}
    if client not in sources or server not in sources:
        raise PacketError("Choose previous or proposed for each version")
    result = assess(sources[client], sources[server], packet.sample)
    return _deployment_row(result, client, server)
