"""Optional evidence providers. A failed tool never changes the four packet checks."""

from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

from .codec import PacketError, encode, loads
from .packet import Packet, CHECKS, operation


def fingerprint(value):
    return sha256(encode(value).encode("utf-8")).hexdigest()


def unavailable(reason, status="unavailable"):
    return {"status": status, "reason": str(reason)[:450]}


def _inline(packet):
    """Reject indirect inputs before handing whole documents to external parsers."""

    def walk(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"$ref", "$dynamicRef", "externalValue", "operationRef", "$id"}:
                    raise PacketError(
                        f"{key} is unsupported. Supply a self-contained inline document."
                    )
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    for side, doc in [("previous", packet.previous), ("proposed", packet.proposed)]:
        walk(doc)
        for path, item in doc["paths"].items():
            for method, op in item.items():
                if method != "post":
                    raise PacketError(
                        f"Only inline POST operations are supported in evidence mode ({path})"
                    )
                operation(doc, op["operationId"], side)


def _tool_error(e):
    if isinstance(e, subprocess.TimeoutExpired):
        return unavailable(f"Timed out after {e.timeout} seconds. Rerun this evidence provider.")
    if isinstance(e, subprocess.CalledProcessError):
        detail = (e.stderr or e.stdout or b"").decode("utf8", "replace").strip()[-350:]
        return unavailable(f"Tool exited {e.returncode}: {detail}".replace(str(Path.cwd()), "."))
    if isinstance(e, FileNotFoundError):
        return unavailable(f"Missing local tool or output: {Path(e.filename or 'unknown').name}")
    return unavailable(str(e).replace(str(Path.cwd()), "."))


def http_checks(packet: Packet):
    """Validate prepared HTTP calls in memory. No request is sent."""
    try:
        versions = packet.versions()
        _inline(packet)
    except PacketError as e:
        return unavailable(e, "unsupported")
    try:
        from openapi_core import OpenAPI
        from openapi_core.contrib.requests import RequestsOpenAPIRequest, RequestsOpenAPIResponse
        from openapi_core.validation.request.exceptions import InvalidRequestBody
        from openapi_core.validation.response.exceptions import InvalidData
        from requests import Request, Response
    except ImportError:
        return unavailable("Install the http extra to run openapi-core.")
    try:
        checks = {}
        sample = packet.sample
        for index, (doc, op) in enumerate(
            zip((packet.previous, packet.proposed), versions, strict=True)
        ):
            api = OpenAPI.from_dict(doc)
            headers = {"Content-Type": "application/json"}
            prepared = Request(
                "POST",
                "https://fictional.invalid" + op.path,
                headers=headers,
                data=encode(sample["request"]).encode("utf-8"),
            ).prepare()
            request = RequestsOpenAPIRequest(prepared)
            response = Response()
            response.status_code = 200
            response.headers.update(headers)
            response._content = encode(sample["response"]).encode("utf-8")
            try:
                api.validate_request(request)
                checks[CHECKS[index]] = True
            except InvalidRequestBody:
                checks[CHECKS[index]] = False
            try:
                api.validate_response(request, RequestsOpenAPIResponse(response))
                checks[CHECKS[3 - index]] = True
            except InvalidData:
                checks[CHECKS[3 - index]] = False
        return {
            "status": "observed",
            "tool": "openapi-core",
            "input": fingerprint(packet.as_dict()),
            "version": version("openapi-core"),
            "request_library": version("requests"),
            "checks": checks,
            "paths": [op.path for op in versions],
            "transport": "prepared POST, independent 200 JSON replay",
        }
    except Exception as exc:
        # Distinguish provider/format failures from an observed schema rejection.
        return _tool_error(exc)


def structural_diff(packet: Packet, *, binary=None, tools_dir="."):
    """Ask oasdiff for all severities, including changes outside the chosen operation."""
    try:
        packet.versions()
        _inline(packet)
    except PacketError as e:
        return unavailable(e, "unsupported")
    local = Path(tools_dir) / "work/bin" / ("oasdiff.exe" if os.name == "nt" else "oasdiff")
    exe = binary or os.environ.get("OASDIFF") or (local if local.is_file() else "oasdiff")
    if Path(exe).is_file():
        exe = str(Path(exe).resolve())
    try:
        with tempfile.TemporaryDirectory(prefix="packet-diff-") as tmp:
            folder = Path(tmp)
            for side, doc in (("previous", packet.previous), ("proposed", packet.proposed)):
                (folder / (side + ".json")).write_text(encode(doc), encoding="utf-8")

            def run(*args):
                return subprocess.run(
                    [exe, *args], cwd=folder, capture_output=True, check=True, timeout=90
                ).stdout

            info = run("--version").decode("utf-8").strip()
            args = [
                "changelog",
                "previous.json",
                "proposed.json",
                "-f",
                "json",
                "--allow-external-refs=false",
            ]
            raw = loads(run(*args))
            rows = [] if raw is None else raw
            if not isinstance(rows, list):
                raise PacketError("Unexpected oasdiff output")
            for row in rows:
                if (
                    not isinstance(row, dict)
                    or not row.get("id")
                    or row.get("level") not in (1, 2, 3)
                ):
                    raise PacketError("Unrecognized oasdiff change")
            return {
                "status": "observed",
                "tool": "oasdiff",
                "pair": fingerprint([packet.previous, packet.proposed]),
                "version": info,
                "command": ["oasdiff", *args],
                "changes": rows,
            }
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return _tool_error(e)


def run_node(script, payload, *, node="node", tools_dir=".", timeout=240):
    """Stage the bundled adapter under a local tool directory for normal ESM resolution."""
    root = Path(tools_dir).resolve()
    work = root / "work"
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="review-", dir=work) as scratch:
        d = Path(scratch)
        shutil.copyfile(Path(__file__).parent / "js" / script, d / "run.mjs")
        env = dict(os.environ, HEY_API_TELEMETRY_DISABLED="1", DO_NOT_TRACK="1", NO_COLOR="1")
        subprocess.run(
            [node, "run.mjs"],
            cwd=d,
            input=encode(payload).encode("utf-8"),
            capture_output=True,
            check=True,
            env=env,
            timeout=timeout,
        )
        return loads((d / "observed.json").read_bytes())


def sdk_checks(packets, *, node="node", tools_dir="."):
    """Generate once per unique spec. Always give every input a result."""
    packets = list(packets)
    results = [None] * len(packets)
    docs = {}
    todo = []
    for i, p in enumerate(packets):
        try:
            p.versions()
            _inline(p)
        except PacketError as e:
            results[i] = unavailable(e, "unsupported")
            continue
        ids = []
        for doc in (p.previous, p.proposed):
            key = fingerprint(doc)
            docs[key] = encode(doc)
            ids.append(key)
        sample = p.sample
        todo.append(
            {
                "i": i,
                "input": fingerprint(p.as_dict()),
                "documents": ids,
                "operation": sample["operation"],
                "request": encode(sample["request"]),
                "response": encode(sample["response"]),
            }
        )
    if not todo:
        return results
    try:
        output = run_node(
            "sdk.mjs", {"docs": docs, "tasks": todo}, node=node, tools_dir=tools_dir, timeout=600
        )
        if len(output["cases"]) != len(todo):
            raise PacketError("Incomplete SDK batch")
        for task, case in zip(todo, output["cases"], strict=True):
            if (
                case["i"] != task["i"]
                or case["documents"] != task["documents"]
                or case.get("input") != task["input"]
            ):
                raise PacketError("SDK result belongs to a different input")
            results[task["i"]] = {
                "tool": "@hey-api/openapi-ts",
                "adapter": sha256((Path(__file__).parent / "js/sdk.mjs").read_bytes()).hexdigest(),
                "profiles": {
                    "plain": "Default fetch client without runtime validation",
                    "validated": "Generated Zod validators on the fetch SDK",
                    "strict": "Generated validators with top-level strict response override",
                },
                "transport": "In-memory fetch · POST application/json · independent 200 reply",
                "versions": output["versions"],
                **case,
            }
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as e:
        for task in todo:
            results[task["i"]] = _tool_error(e)
    return results


CHANNELS = ("diff", "http", "sdk")


def bundle(packet, **observations):
    """Bind saved tool observations to this exact input, including its sample."""
    return {
        "input": fingerprint(packet.as_dict()),
        **{k: observations.get(k, unavailable(f"{k} was not run")) for k in CHANNELS},
    }


def collect(packets, *, tools_dir=".", node="node", binary=None):
    """Batch generation while keeping each example and its evidence independent."""
    packets = list(packets)
    clients = sdk_checks(packets, node=node, tools_dir=tools_dir)
    diffs = {}
    result = []
    for p, c in zip(packets, clients, strict=True):
        key = fingerprint([p.previous, p.proposed])
        if key not in diffs:
            diffs[key] = structural_diff(p, binary=binary, tools_dir=tools_dir)
        c.pop("i", None)
        result.append(bundle(p, diff=diffs[key], http=http_checks(p), sdk=c))
    return result
