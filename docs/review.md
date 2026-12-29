# Reading a compatibility report

## What actually failed?

Use the four checks to answer one question at a time. A client owns the example request. A server owns its proposed reply. Only a valid sender example establishes that its receiver breaks.

| Case | Evidence | What a reviewer can conclude |
| --- | --- | --- |
| 01 and 11 | `bin` is required and nullable | The previous request fails when the key is missing. Explicit null is accepted. Continue accepting omissions while senders migrate. |
| 03 | A sender still uses null | The receiving server narrowed the type. Establish what null means before changing its use. |
| 04 | `0` replaces `"0.00"` | The old closed type rejects the number. The unvalidated SDK delivers a number to a caller expecting a string. Preserve the original representation until that caller changes. |
| 05 and 12 | One additional response key | The previous strict reader rejects only the packet containing `zone`. Version its emission or wait until strict readers have upgraded. |
| 06 | A new minimum and an extra union branch | Changing `packs` to one repairs the request. The previous reader still rejects `paused`. Upgrade state handlers before emitting the new variant. |
| 08 and 09 | The old request or proposed response is invalid at the source | Repair the sample. A rejection on this input cannot establish a consumer regression. |
| 10 | The schema admits the packet but a policy remains unsettled | Ask the order owner whether zero packs should be accepted. Record a rule and test it against representative traffic before enforcement. |
| 13 | A plain SDK returns an altered integer | Use a tested exact representation at each boundary. Include the adjacent values. Validators reject a wider set than the numbers known to round. |
| 14 | A new client sends `lot` to an older server | The ordinary forward example is invalid. In reverse it is a valid request to a server that rejects it. Disable sending the field before rollback. |
| 15 | The operation is deprecated | Name an owner, replacement, support window and rollback plan. Obtain evidence that supported callers migrated before retirement. |

## Choosing an action

The packet command is the [exact JSON contract](../SPEC.md). The richer review has four advisory actions.

| Action | Reason | Next step |
| --- | --- | --- |
| `repair` | Invalid source example | Fix the origin before making a forward claim. Read the reverse result separately. |
| `hold` | Reproducible wire failure or an observed consumer rejection or alteration | Reproduce the named failure. Test a control and a migration path. |
| `review` | Policy, structural warning, evidence gap or mixed-version risk | Assign the remaining decision to a person or rerun a missing check. |
| `pass_example` | No outstanding concern found for this exchange in the observed profiles | Record the limited coverage. Test other supported histories separately. |

`complete` describes required tool observations. A complete report may contain a break or an unresolved policy. `--require-evidence` enforces observation coverage. It has no release authority.

The deployment table checks contracts only. Read client observations before making a rollout decision, even when every contract row passes. Search by a field such as `/lot` to include invalid origins and rollback failures. In the Markdown summary, **Forward** uses the previous client and proposed server. **Reverse** uses the proposed client and previous server.

To replay a single case from a saved collection, follow the command shown under **Evidence**. To reproduce linked controls and cross-packet warnings too, run `api-review verify . --require-evidence` in the collection directory. A single-packet command cannot establish that a smaller neighboring input passed in another capture.

### Commands and exit codes

| Command | Behavior |
| --- | --- |
| `python app.py PACKET` or `api-packet PACKET` | One compact object on stdout. Modeled outcomes return 0. Malformed inputs return 2 and a diagnostic on stderr. |
| `api-review review PACKET` | Markdown for one packet, or use `--format json`. Add `--with-tools` for fresh execution, or `--evidence FILE` to use saved observations. |
| `api-review audit COLLECTION --out NEW` | Process packet subdirectories in sorted order. Add `--with-tools` for live local tooling. The workspace output must be outside the packet collection. |
| `api-review verify HANDOFF` | Verify the file inventory, hashes, original decisions, coverage and recomputed reports. It reads recorded observations and does not start the original generators. |
| `api-review replay --out FILE` | Exercise browser controls and mutations. Optionally add `--peer FILE`. Omit `--out` to write the full trace to stdout. |

Review commands return 0 when the requested report was produced. Add `--require-evidence` to review, audit or verify to return 3 on gaps. Replay returns 1 on unexpected observations or 3 when a provider cannot run. Bad arguments or inputs and failed file checks return 2. A CI job can compare the JSON result to its own policy.

### What to share locally

Keep `manifest.json`, `report.md`, `index.html` and the numbered `cases` directories together. Inside each case are the three canonicalized input files, provider captures in `evidence.json` and the assembled `report.json`. A reviewer can reproduce the strict example from the handoff root.

```powershell
api-review verify . --require-evidence
api-review review cases/005 --evidence cases/005/evidence.json
```

Re-execute with `api-review review cases/005 --with-tools --tools-dir $toolRoot` using an absolute local tool root containing `node_modules` and `work/bin`. Compare the client source hashes, tool versions, actual transmitted request, returned response and errors. The original captures contain the exact canonical body presented to the replay and the SDK bodies observed. Canonicalization changes whitespace and object key order. It preserves missing keys, nulls, case and exact integer or decimal values. It does not preserve arbitrary original transport bytes.

Input hashes cover the two documents and the full sample. Structural results are reusable for the same document pair. HTTP and SDK results bind to the individual packet. File hashes detect changes relative to the saved manifest. They do not authenticate the author. Use trusted local artifacts. Recollect from source if provenance is uncertain.

## What tools establish

- **Wire.** JSON Schema 2020-12 checks the selected bodies without coercion, defaults or field removal. Exact numeric comparison uses Python integers and decimals. The packet semantics and precedence are fixed.
- **HTTP.** The OpenAPI adapter prepares a POST request and an independent 200 JSON response in memory. It validates the selected path, body and media type. It emulates neither authentication nor a provider's business logic.
- **Structure.** The full oasdiff changelog is retained. The assembled review highlights levels 2 and 3 for the selected operation. A structural signal on a passing sample is a request for more evidence. Related witnesses require the same documents, operation and signal identifier.
- **Compiler.** Each literal request is compiled against both generated APIs. A missing field can be a TypeScript diagnostic. A numeric minimum may still need a runtime check.
- **SDK.** Hey API generates a default fetch build and a build with generated Zod validators. The third profile adds an explicitly strict top-level response object check to the validated build. It is an intentionally stricter consumer. It does not impose deep strictness or prove that a production reader uses it. Direct parser results are recorded separately from the SDK's returned values.
- **Isolation.** A request that fails preflight never reached a server. An independent reply probe bypasses request validation only for that second invocation. The report marks it as isolated. Rejecting an obsolete request on the regenerated client is migration evidence. It does not imply that the old client refused to send it.
- **Wire reduction.** The library tries individual object field and array item deletions while preserving producer validity, receiving rule and JSON pointer. It stops at 256 attempts and marks the bound when reached. A passing control is a nearby edit validated against both schemas. Read `control_found` before `control`. When it is true, a literal `null` can be the passing body. When it is false, the bounded search found no control.
- **Client reduction.** The failing example is the recorded SDK input. Each possible single deletion that the producer accepts needs its own run. Reports link controls only for matching documents, operation, build, profile and accompanying exchange. A missing result leaves reduction open. The client check stops at 256 deletions. It cannot prove a global minimum over all possible values.
- **Deployment.** All four client and server pairings are evaluated against the same sample. An invalid reverse origin means another sample is needed. The proposed route, a deprecation or a business policy can require review even with four accepted bodies.

### Supported inputs

Use OpenAPI 3.1.0 with the default dialect, unique exact operation IDs, literal POST paths, inline JSON requests and JSON 200 responses. This profile supports `type`, `required`, `properties`, boolean `additionalProperties`, `minimum`, `oneOf`, `const` and the annotations `description`, `title`, `default`, `examples`. Unknown schema keywords produce diagnostics. URL references, templates, parameters, richer unions, format checks, non-JSON transports, implicit conversions and full-service conformance are outside the profile. Tool collection checks the complete documents for indirect inputs before invoking external parsers. Use only trusted fictional sources, including for custom observers.

## Integrating another reader

The public entry points are in [api_review](../api_review/__init__.py). `assess(previous, proposed, sample)` has no file I/O. `deployment(packet, client="proposed", server="previous")` checks a rollback pairing. `collect(packets)` groups generation by document hash. `review(packet, evidence=..., policies=...)` joins the observations without changing the canonical result.

```python
from api_review import collect, observe_client, read_packet, review
from callers.local import display_observer, preview_policy

p = read_packet("examples/04-decimal-string-lost")
ev = collect([p])[0]
extra = observe_client(
    p, display_observer(ev), evidence=ev, name="balance-display",
    versions={"previous": "1.0", "proposed": "2.0"},
)
report = review(p, evidence=extra, policies=[preview_policy])
assert any(f["profile"] == "balance-display" for f in report["runtime"])
```

The [Python example](../callers/local.py) calls a [small Node reader](../callers/decimal.mjs). An observer receives a side and a private packet copy. Return a source SHA-256 and observations of the request and response in the shapes shown in [the adapter tests](../tests/test_consumers.py). A failed observer leaves a gap. Each unique name identifies an additional profile. Built-in profiles stay separate.

To use another generator or validator, capture its behavior in a named observer or supply the matching versioned provider data with `api_review.evidence.bundle`. Include the exact input fingerprint, versions, document identities and observed bodies. Use `api_review.codec.encode` for decimal-safe output. A policy callback takes a packet copy and returns a review note or `None`. Repeat that same policy at verification time via `api_review.workflow.verify_review(..., policies=[...])`. Store custom code outside saved reports. Treat JSON and output formats as local v1 interfaces until a release decision.

## Inventory replay

`stock-replay/1` has an independent literal expectation for each step. Part 0007 starts with 316.00 on hand and 22 held, then changes to 323.00 with 22 held. The available values are 294 and 301. The revisions are decimal strings 9007199254740992 and 9007199254740993. An absent bin, explicit null and a supplied value have distinct identities.

The browser harness renders React in a fresh headless browser with a locally intercepted fictional origin. The test switches A → B → A. It delivers late cleanup, a stale reply for the same key, late results for B, an incompatible current response, the wrong item, recovery and revocation. It records the committed DOM in a layout effect and reads it at the next animation frame. A stage writes a pending record separately from a committed record. Two page navigations verify the interrupted state, reapplication and recovered revision **and** quantity. This models a browser reload during staging. It does not establish physical disk durability or the behavior of a live application.

The independent JSON and tagged column controls work without a peer library. The optional local clients send stock snapshots and an incremental update using exact integer revisions. The checker compares every reader to the fictional input and requires duplicate updates to be rejected. Decoded rows then pass through the same UI and recovery checks.

In `stock-results/2`, check the first commit and frame after a reload twice. With access still revoked both must hide stock. After the simulated grant both must show 301 at revision 9007199254740993. An older trace without these observations cannot establish this result. Each of the 20 deliberate faults on the JSON route must produce the specified first wrong value at the specified step. Inspect `runs[name].first_difference` for the expected and observed values and `versions` for the runtime identities.

Release decisions remain with the teams responsible for the supported clients and servers.
