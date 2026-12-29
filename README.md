# API Compatibility

[![Compatibility checks on main](https://github.com/Echo-Scorpion/api-compatibility/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Echo-Scorpion/api-compatibility/actions/workflows/ci.yml) · [Apache-2.0](LICENSE)

Find the request or reply that breaks a client. Compare two OpenAPI 3.1
documents against one concrete exchange, then run generated TypeScript clients
against the same exchange using local mock responses.

The Python library and command line tools work with fictional JSON examples.
They produce a small machine-readable decision and, optionally, a review with
reproduction steps, rollout risks, migration suggestions and missing evidence.

## Try it

From a checkout of this repository, create an environment using Python 3.13
or 3.14. Activate it with `source .venv/bin/activate` on macOS or Linux,
or `.venv\Scripts\Activate.ps1` in PowerShell, after the first command.

```sh
python -m venv .venv
# Activate the environment, then install from the checkout.
python -m pip install .
api-packet examples/05-strict-old-client
```

The stock lookup still accepts `{"part":"0007"}`. A server adds an optional
`zone` to an otherwise unchanged reply.

```json
{"held":0,"on_hand":"0.00","zone":"red"}
```

That reply is valid under the proposed schema. The old client expects a
closed object, so the **response breaks**. The command exits successfully
after reporting the modeled failure.

```json
{
  "affected": ["client_response"],
  "checks": {
    "new_request": true,
    "new_response": true,
    "old_request": true,
    "old_response": false
  },
  "operation": "lookupStock",
  "status": "breaking_example"
}
```

Run `api-packet examples/12-zone-absent` to remove only `zone`. The result
is `compatible_example`. To migrate, keep omitting the field for old readers,
upgrade or version the readers, then enable the field and rerun both cases.
[Case 01](examples/01-new-required-field/) shows the opposite direction.
The proposed server now requires a key the old sender omits.

## Run the client

With Python active and Node.js 22.18 or newer installed, run these in a
fresh checkout. The first command replaces the local `node_modules`.

```sh
npm ci --ignore-scripts --no-audit --no-fund
npm test
```

The [client test](tools/check_sdk.py) compiles both SDK versions and runs
three profiles per version against local mock replies. It prints one PASS
line per case when the clients behave as expected, including expected rejections.

| Reply | Python packet decision | What the generated clients do |
| --- | --- | --- |
| [05 · Add `zone`](examples/05-strict-old-client/) | [Breaking](expected/05-strict-old-client.json) | The old strict reader rejects `zone`. The old direct Zod parser drops it, while the validated fetch call returns it. |
| [12 · Omit `zone`](examples/12-zone-absent/) | [Compatible](expected/12-zone-absent.json) | All six profiles accept the reply. |
| [13 · Large integer](examples/13-js-integer-loss/) | [Compatible](expected/13-js-integer-loss.json) | Plain JavaScript rounds `9007199254740993` to `9007199254740992`. The validated and strict profiles reject `held` in both versions. |

Strictness is an explicit top-level override. Case 13 shows why a passing
schema check alone cannot establish what value a caller receives.

## Make a review

```sh
api-review audit examples --out work/example-review
api-review verify work/example-review
```

Open `work/example-review/index.html` or read `report.md`. Use a fresh
output directory for each run. The default review lists unobserved tools.
For the full HTTP, structural and client evidence, follow the
[tool setup](docs/running.md) and add `--with-tools --require-evidence`
to `audit`. The browser replay exercises stale reads, interrupted updates
and revoked access with fictional stock data. The [CI checks](docs/verification.md)
run the SDK test with Node 24. Browser replay and oasdiff run separately.

## What the result covers

- One packet tests one operation in each direction. An invalid sender sample
  cannot establish a regression. The supported inline schemas, JSON POST
  bodies and 200 responses are described in the [specification](SPEC.md).
- A verified report checks the supplied examples and recorded observations.
  It cannot prove authorship, exercise every client, infer business policy,
  certify a live service or authorize a release. An observed break may be
  part of a completely verified report.
- Use trusted, self-contained, fictional inputs. Generation executes local
  code. Reports include input values. Dependency setup may use the network.
  Packet checks and generated client requests run locally.

See [how to read a report](docs/review.md), [test and build instructions](docs/verification.md),
[contributing](CONTRIBUTING.md) and [private security reporting](SECURITY.md).

## License

Apache-2.0 © 2026 Echo-Scorpion. See [LICENSE](LICENSE), [NOTICE](NOTICE)
and [third-party notices](THIRD_PARTY_NOTICES.md). The Node package supplies
tools for this checkout. Install the Python package from source.
