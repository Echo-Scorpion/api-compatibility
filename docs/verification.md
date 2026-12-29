# Verification and release rehearsal

Run the commands from a clean checkout with the [locked tools](running.md)
installed in an activated Python environment. No test calls a live API.

## Everyday checks

```sh
python verify.py
python verify.py --run python app.py
python -m unittest discover -s tests -v
npm test
```

The first command checks the example and answer inventory and JSON readability.
The second copies each packet into a temporary directory, limits each run to
30 seconds and compares the exact JSON result, including value types, key
presence and array order. It checks that the input files stay unchanged.

The unit suite covers invalid examples, staged deployments, rollback,
report integrity, evidence gaps, consumer adapters and replay invariants.
The npm test generates, compiles and calls SDKs over local mock fetch.
Run it from the checkout, with the Python environment still active.

## What to expect

The expected answers are an independent target. Derive them by checking
each sender first, then its receiver, following the [specification](../SPEC.md).
The frozen [mutation list](../tests/fixtures/heldout.json) adds 24 directional
checks. Two have intentionally invalid schemas. Those must be diagnosed
before invoking external tools. The remaining 22, the 15 example packets
and 11 [boundary controls](../tools/challenge.py) form the 48-packet full run.

The [qualification checks](../tools/qualification.py) separately compare
runtime evidence against hand-derived expectations.

- The old decimal-string and held-integer readers reject the opposite types.
  An unsupported order state fails the old union. These are validator failures.
- A closed reader rejects the extra `zone` key. A permissive SDK can accept
  it. Changing only the payload tests which behavior the client actually has.
- A plain JavaScript number loses one at 9007199254740993. The adjacent
  9007199254740992 is exactly representable, but still outside the validators'
  safe-integer range. Compare those two values before classifying a warning.
- The structural comparison groups warnings by packet and direction. A
  warning without a break on this input can concern a different input.
  A missing signal can conceal a break. Neither count measures developer
  time, review quality or a general false-positive rate.

The [stock replay](review.md#inventory-replay) checks two independent
controls and 20 seeded faults, including a valid reply delivered to the
wrong read and a malformed payload delivered to the current read. These are
deterministic fictional challenges. No human time savings are claimed.

## Inspect the packages

Use an empty destination. The build uses the exact versions in
[the build lock](../tools/build.lock). These shell examples select the
Python executable from the active environment.

```sh
python -m tools.pack --builder "$(command -v python)" --out dist
npm pack --offline --ignore-scripts --pack-destination dist
python -m tools.pack --check-node dist/api-packet-review-local-tools-0.1.0.tgz
```

In PowerShell the first command can also be written as
`python -m tools.pack --builder (Get-Command python).Source --out dist`.

The builder starts from an explicit list of files. It compares two normalized
source archives and two wheels, building the second wheel from the source
archive. It refuses differing bytes on the same toolchain, unexpected files,
a changed Apache license or missing notices. Review the reported SHA-256
digests. The Node archive is a private tooling inventory check. Its scripts
are used from the checkout. It is not a standalone TypeScript distribution.

## Full offline rehearsal

In addition to the [tool setup](running.md#install-the-optional-tools),
install [uv](https://docs.astral.sh/uv/) and populate its wheel cache for the
same Python version and platform. Use a fresh virtual environment. The npm
install warms npm's cache. Keep oasdiff and a supported browser available.

```sh
uv pip install --require-hashes --only-binary :all: -r requirements.lock -r tools/build.lock
npm ci --ignore-scripts --no-audit --no-fund
python -B -m tools.rehearse --out work/rehearsal
```

Use uv for the first installation in this environment so its cache contains
the locked wheels. When using a pre-provisioned builder, pass
`--builder /path/to/venv/python`. The runtime cache is still required.
The rehearsal refuses network installs, skipped unit tests and existing
output directories. It installs the wheel in an empty environment, runs
the installed commands, collects live local provider evidence, verifies
the reports, runs a custom caller and checks the browser and replay.
The installed packet checks also time the entire invocation including copy,
comparison and cleanup. Each must take at most 30 seconds.

Read `acceptance.json` for per-group results and `ci.json` for versions,
durations and artifact hashes. A failed run leaves no passing summary.
Correct the first failure and choose a new directory for the next run.

## Before any release

1. Review the exact Git tree and history, dependency changes, attribution,
   [license](../LICENSE) and [notices](../NOTICE). Check the version in
   both manifests and the lock. Keep real traffic and generated reports out.
2. Repeat all checks in a new checkout. Test the wheel from outside the
   source tree. Compare the archives and inspect their complete membership.
3. Confirm the supported platforms, client versions, limitations, security
   contact route and release notes. Record the commit and artifact hashes.
4. Obtain a separate release and distribution decision. There is no automatic
   publishing, tagging or release job.

[CI](../.github/workflows/ci.yml) checks Python 3.13 and 3.14 sequentially
with Node 24 on Linux. It covers the everyday checks, package comparisons
and installed CLI. Full browser and oasdiff qualification is a separate
local step. On a private repository the hosted jobs are manual only. Check
the available runner allowance before dispatching. On a public repository
the jobs also run on pushes to main and pull requests targeting main.
