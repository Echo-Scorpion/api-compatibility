"""Producer-valid counterexamples, bounded reduction and jointly valid controls."""

from copy import deepcopy
from itertools import islice

from .packet import DIRECTIONS, Validator, cases


def pointer(path):
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in path)


def _ordered(value):
    """Use the same key order in diagnostics and repairs before and after saving."""
    if isinstance(value, dict):
        return {k: _ordered(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return [_ordered(v) for v in value]
    return value


def failures(schema, value):
    missing = set()
    for error in Validator(schema).iter_errors(value):
        path = tuple(error.absolute_path)
        rule = error.validator
        if rule == "required":
            for k in error.validator_value:
                if k not in error.instance and path + (k,) not in missing:
                    missing.add(path + (k,))
                    yield (rule, path + (k,), f"Missing required key {k!r}", ())
        elif rule == "additionalProperties":
            for k in sorted(set(error.instance) - set(error.schema.get("properties", {}))):
                yield (rule, path + (k,), f"Unrecognized key {k!r} in a closed object", ())
        elif rule == "oneOf":
            # Two matches and no matches have opposite fixes. Retain the exact
            # matching branches so minimization cannot substitute another failure.
            matches = tuple(
                i
                for i, branch in enumerate(error.validator_value)
                if Validator(branch).is_valid(error.instance)
            )
            reason = (
                f"Matches {len(matches)} alternatives in oneOf. Exactly one must match."
                if matches
                else error.message
            )
            yield (rule, path, reason, matches)
        else:
            yield (rule, path, error.message, ())


def _without_field(value):
    if isinstance(value, dict):
        for key in sorted(value):
            yield {k: v for k, v in value.items() if k != key}
            for candidate in _without_field(value[key]):
                yield {**value, key: candidate}
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield value[:i] + value[i + 1 :]
            for candidate in _without_field(v):
                yield value[:i] + [candidate] + value[i + 1 :]


def minimize(value, accepts, reproduces, *, limit=256):
    """Keep the same diagnostic on the receiving side. Never shrink an invalid source."""
    current = deepcopy(value)
    examined = 0
    while True:
        for candidate in _without_field(current):
            if examined >= limit:
                return current, False
            examined += 1
            if accepts(candidate) and reproduces(candidate):
                current = candidate
                break
        else:
            return current, True


def _values(schema):
    if "const" in schema:
        yield schema["const"]
    if "minimum" in schema:
        yield schema["minimum"]
    for sub in schema.get("oneOf", []):
        yield from _values(sub)
    yield from (None, "", 0, 1, False, True, {}, [])


def _edits(value, schema):
    """Try single, local repairs. A missing repair is never evidence of disjointness."""
    yield from _without_field(value)
    for branch in schema.get("oneOf", []):
        yield from _edits(value, branch)
    if isinstance(value, dict):
        for k, child in schema.get("properties", {}).items():
            for v in _values(child):
                yield {**value, k: v}
            if k in value and isinstance(value[k], dict):
                for v in _edits(value[k], child):
                    yield {**value, k: v}
    # A nullable object may have just one common representation, the literal
    # null. Try replacing the whole value after the smaller field edits.
    yield from _values(schema)


def migration(rule, path, direction, *, matches=()):
    target = pointer(path) or ("the response" if direction == "client_response" else "the request")
    if rule == "required":
        if direction == "client_response":
            return (
                f"Keep emitting {target} for readers that require it. Upgrade those readers "
                "before omitting the field. Send null only if both contracts permit it."
            )
        return f"Keep {target} optional during rollout. Migrate senders before requiring it. Use null only if explicitly permitted."
    if rule == "additionalProperties":
        if direction == "server_request":
            return f"Stop sending {target} to servers that reject it. Upgrade receivers before enabling this request property."
        return f"Withhold {target} from readers that reject it, or negotiate a version that includes it."
    if rule == "minimum":
        if direction == "client_response":
            return (
                f"Upgrade readers before returning lower values for {target}. Keep the "
                "existing range for older readers. Do not silently clamp values."
            )
        return f"Continue accepting the previous range of {target} while senders migrate. Do not silently clamp values."
    if rule == "oneOf":
        if matches:
            return (
                f"Keep the original value at {target}. Make the oneOf alternatives disjoint "
                "or remove the redundant branch. Replay the failing value and a neighboring "
                "control before upgrading readers."
            )
        return f"Keep a recognized variant of {target} available. Upgrade branch handling before emitting a new variant."
    if rule == "type":
        return f"Preserve the original wire type for {target} on the previous version. Check null and decimal semantics before conversion."
    return f"Keep the old representation of {target} until both peers pass a replay of the revised rule."


def diagnose(packet, versions, result):
    """Explain canonical checks without letting SDK behavior redefine the verdict."""
    samples = cases(packet, versions)
    invalid = []
    for key in ("old_request", "new_response"):
        if not result["checks"][key]:
            schema, value = samples[key]
            for rule, path, reason, _ in failures(_ordered(schema), _ordered(value)):
                invalid.append(
                    {"origin": key, "rule": rule, "path": pointer(path), "reason": reason}
                )
    wire = []
    for key, direction in DIRECTIONS:
        if direction not in result["affected"]:
            continue
        source = "old_request" if key == "new_request" else "new_response"
        receiver, value = map(_ordered, samples[key])
        producer = samples[source][0]
        origin = Validator(producer).is_valid
        accept = Validator(receiver).is_valid
        seen = set()
        for rule, path, reason, matches in failures(receiver, value):
            if (rule, path, matches) in seen:
                continue
            seen.add((rule, path, matches))

            def same(v):
                return any(
                    (r, p, m) == (rule, path, matches) for r, p, _, m in failures(receiver, v)
                )

            minimal, done = minimize(value, origin, same)
            edits = islice(_edits(minimal, receiver), 256)
            found, control = next(
                ((True, v) for v in edits if origin(v) and accept(v)), (False, None)
            )
            wire.append(
                {
                    "direction": direction,
                    "path": pointer(path),
                    "rule": rule,
                    "reason": reason,
                    "witness": minimal,
                    "reduction": "single deletions exhausted" if done else "bounded",
                    "control_found": found,
                    "control": control,
                    "migration": migration(rule, path, direction, matches=matches),
                }
            )
    return wire, invalid
