# API compatibility examples

What happens when an existing client sends its request to a proposed server and reads that server’s reply? Test the two directions separately with a local example. No live requests are involved.

## Files and scope

Each example has two complete fictional [OpenAPI 3.1.0](https://spec.openapis.org/oas/v3.1.0.html) documents named `previous.json` and `proposed.json`, plus a `sample.json` containing `operation`, `request` and `response`. The documents have two POST operations, `lookupStock` and `previewOrder`. Find the one matching `operationId` exactly in each document. Do not infer the operation from path order.

For that operation use `requestBody.content["application/json"].schema` and `responses["200"].content["application/json"].schema`. The supplied inline schemas use a [JSON Schema 2020-12](https://json-schema.org/draft/2020-12/json-schema-validation) subset. Objects can reject additional fields. Pay attention to `required`, type alternatives, `minimum`, `oneOf` and `const`. Use a maintained local validator. Do not coerce strings to numbers, drop extra keys, fill defaults or equate missing keys with null.

## Four checks

| Output key | Instance | Schema | Meaning |
| --- | --- | --- | --- |
| `old_request` | request | previous request | Was the existing client’s example valid? |
| `new_request` | request | proposed request | Can the proposed server receive it? |
| `new_response` | response | proposed response | Is the proposed reply valid for its producer? |
| `old_response` | response | previous response | Can the previous contract accept the reply? |

Always emit `operation`, `status`, `checks` with all four booleans, and `affected`. Evaluate in this order.

1. If `old_request` or `new_response` fails, return `invalid_example` with an empty affected list. A bad sample cannot establish a consumer regression.
2. Otherwise append `server_request` if `new_request` fails, then `client_response` if `old_response` fails. A nonempty list gives `breaking_example`.
3. If the selected proposed operation carries the local extension `x-manual-review = true`, choose `unknown` with no affected directions. This flags a business policy the schemas cannot resolve.
4. Otherwise return `compatible_example` with no affected directions.

Treat malformed documents, missing operations or unsupported schema features outside this profile as diagnostics. Never claim compatibility because a check was skipped. The extension above is a project-specific policy.

## Walkthrough

[Case 01](examples/01-new-required-field/sample.json) omits `bin`. The old schema allows this. The new one requires the key, while still permitting its value to be null. The request direction breaks. [Case 11](examples/11-present-null/sample.json) passes with explicit null. In case 04 a new numeric zero is valid for the server while the old response expects a string. In case 06 both directions break.

## Client and diff evidence

Keep example validation separate from a structural change report. Compare an established local diff tool, and use a generated TypeScript client against local fixtures. Demonstrate a real consumer parsing or runtime validation step. Static TypeScript types by themselves do not exercise a received payload. Record which server and client artifacts, versions and commands ran. Keep separate evidence for unavailable tools and for findings outside the worked examples. The JSON decision stays deterministic.

A passing example covers one packet. It cannot prove compatibility for all requests or all consumers.

## CLI and acceptance checks

The command `python app.py` takes one directory argument, which may be an absolute path containing spaces. Read only that packet’s input files. The directory name is arbitrary. Preserve its contents and send exactly one UTF-8 JSON object to stdout. Send ordinary diagnostics to stderr. Return zero for every specified outcome, including review findings, failures within a simulated system and modeled invalid inputs. Use a nonzero status with a clear message for structural or runtime errors outside the profile.

From the library root, `python verify.py --run python app.py` will run the implementation on fresh copies of all checked-in packets. The checker compares key presence, JSON types, values and array order. Object key order and whitespace do not matter. Each tiny example has a 30-second timeout. `python verify.py` by itself checks readability only. See the [verification guide](docs/verification.md) for the full checks.

A separate paired test covers the optional field. In [05](examples/05-strict-old-client/) the old closed response object rejects `zone`. In [12](examples/12-zone-absent/) the reply omits that one field and both schemas accept it. The documents are identical across those cases. [Review reports](docs/review.md) carry advisory, deployment and consumer evidence outside the four-check result.
