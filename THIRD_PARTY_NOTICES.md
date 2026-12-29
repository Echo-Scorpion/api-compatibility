# Third-party software and example data

The source tree, Python wheel and source archive contain project code and
fictional examples. The examples are hand-authored inputs and deterministic
test variations. They contain no captured customer traffic. The code uses
the OpenAPI 3.1 and JSON Schema specifications. No copy of either specification
is bundled.

Dependencies are installed separately. Apache-2.0 covers this project's own
work. Each third-party component keeps its own license and notices.

| Component | Use | Upstream license |
| --- | --- | --- |
| [jsonschema](https://github.com/python-jsonschema/jsonschema) | Python schema evaluation | MIT |
| [openapi-core](https://github.com/python-openapi/openapi-core) | Optional HTTP checks | BSD-3-Clause |
| [Requests](https://github.com/psf/requests) | Prepared HTTP messages | Apache-2.0 |
| [setuptools](https://github.com/pypa/setuptools), [wheel](https://github.com/pypa/wheel) | Python builds | MIT |
| [Hey API](https://github.com/hey-api/openapi-ts), [Zod](https://github.com/colinhacks/zod) | Local SDK and decoder generation | MIT |
| [TypeScript](https://github.com/microsoft/TypeScript) | Generated code compilation | Apache-2.0 |
| [esbuild](https://github.com/evanw/esbuild), [React and React DOM](https://github.com/facebook/react) | Browser fixture | MIT |
| [Playwright Core](https://github.com/microsoft/playwright) | Browser driver | Apache-2.0 |
| [oasdiff](https://github.com/oasdiff/oasdiff/tree/v1.46.0) | Optional structural comparison | Apache-2.0 |

Exact versions and hashes are in `requirements.lock`, `tools/build.lock` and
`package-lock.json` in the repository. Consult the installed packages for
transitive license texts, including certifi's MPL-2.0 certificate bundle.
The browser is supplied separately under its distributor's terms. No browser,
oasdiff executable, installed package, compiled browser bundle or generated SDK
is included in the project distributions. Review the applicable upstream
notices before redistributing any of those outputs.
