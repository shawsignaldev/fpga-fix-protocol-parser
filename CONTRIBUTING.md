# Contributing

Changes should preserve byte-level determinism and the documented compatibility shims. Add a failing regression first, keep protocol failures machine-readable, regenerate tracked vectors when the hardware contract changes, and avoid performance or deployment claims without reproducible evidence.

Before submitting a change, run the Python, package, and available RTL commands in `docs/operations.md`. A protocol behavior change also requires a wire-format or numeric-model documentation update.
