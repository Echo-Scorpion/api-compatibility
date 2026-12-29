# Contributing to API Compatibility

Start with the [decision rules](SPEC.md) and the [two directions](docs/review.md).
Try to reproduce the change using the smallest fictional packet that can fail.
For sensitive reports follow [SECURITY.md](SECURITY.md).

The [code of conduct](https://github.com/Echo-Scorpion/api-compatibility/blob/main/CODE_OF_CONDUCT.md) applies to case discussions and code review.

## A useful regression

1. Pick a unique directory under `examples/` with `previous.json`,
   `proposed.json` and `sample.json`. Keep operation IDs stable. Use only
   inline schemas in the supported subset.
2. Write the matching `expected/<directory>.json` by hand. Establish the
   sender's validity first. Explain which receiver rejects which value and
   add a nearby passing control. Cases 05 and 12 are a useful pair.
3. Add a focused test under `tests/`. For a new policy or rule, explain its
   scope and update the written derivation. Preserve distinctions between
   missing, null, zero and a decimal string.
4. For a runtime claim, name the client and version, capture the observed
   request or response and propose a safe way to migrate or roll back.
   A missing observation stays visible as a gap.

## Before submitting

Follow the [tool setup](docs/running.md) in a fresh checkout, then run the
[verification commands](docs/verification.md). Include your platforms,
commands and any skipped checks in the pull request. For packaging changes,
inspect both Python outputs and the private Node tooling archive. If a
dependency changes, update its manifest, lock and attribution together.

Keep generated SDKs, captures, credentials, private paths and local build
products out of the patch. Do not send production payloads, even in
screenshots. Start from invented records. Make one change per pull request
where practical and include the before and after results.

The project uses [Apache-2.0](LICENSE). Submit only work you have the right
to contribute and preserve all applicable third-party notices. Identify any
material with different terms for review before inclusion.
