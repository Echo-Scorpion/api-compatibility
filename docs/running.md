# Running the checks

Start in a fresh checkout. The [quick start](../README.md#try-it) installs
the basic Python commands. The project also runs from source with only
`jsonschema==4.25.1` installed for the four-check decision.

```sh
python app.py examples/01-new-required-field
python -m api_review review examples/05-strict-old-client
python -m api_review audit examples --out work/wire
python -m api_review verify work/wire
```

The first command reports `server_request`. In
[case 11](../examples/11-present-null/) the key is present with a null
value, so the very same proposed request schema accepts it. Never infer a
default value or a business meaning for null from this pair.

## Install the optional tools

Use Python 3.13 or 3.14 in a new activated virtual environment with pip,
Node.js 22.18 or later and npm. The [Python runtime lock](../requirements.lock)
includes the HTTP adapters. The [builder lock](../tools/build.lock) is separate.
The [npm lock](../package-lock.json) includes the generator, compiler,
validators and browser harness. Run these commands from the checkout.

```sh
python -m pip install --require-hashes --only-binary=:all: -r requirements.lock -r tools/build.lock
python -m pip install --no-deps --no-build-isolation .
python -m pip check
npm ci --ignore-scripts --no-audit --no-fund
npm test
```

For structural comparisons install [oasdiff 1.46.0](https://github.com/oasdiff/oasdiff/releases/tag/v1.46.0)
on PATH or set `OASDIFF` to its absolute executable path. On Windows x64
`python tools/get_oasdiff.py` can fetch and verify the pinned archive into
`work/bin`. Use a new directory for downloads. The helper reuses an existing
local executable. Provision tools before disconnecting. No example is needed
during installation.

For browser runs, install Edge, Chrome or a Chromium build compatible with the
pinned Playwright Core. Set `REVIEW_BROWSER` to the executable's absolute path
if automatic discovery fails. This repository ships no browser.

## Capture and replay

```sh
api-review review examples/05-strict-old-client --with-tools --format json --require-evidence
api-review audit examples --with-tools --require-evidence --out work/observed
api-review verify work/observed --require-evidence
api-review replay --out work/stock.json
```

The first three commands use the HTTP adapter, oasdiff and both generated SDK
versions. Only the first two start the providers. Verification rebuilds the
reports from saved evidence. The last command runs the separate browser
exercise. Give each output a new name. When running from elsewhere, pass
`--tools-dir` pointing at the checkout containing the provisioned tools to
the commands that start them.

Keep `index.html`, `report.md`, `manifest.json` and `cases/` together.
Open the HTML file locally and search for `zone`. Compare the direct parser,
fetch response and strict reader. Use the linked inputs for reproduction.
[Reading a report](review.md) explains decisions, provider failures, reverse
rollouts, custom observers and the command exit codes.

A missing provider is a gap. Check versions and rerun into a fresh directory
before relying on required observations. In particular, plain `verify.py`
does not run the application. See [verification](verification.md) for tests,
package inspection and a full rehearsal.
