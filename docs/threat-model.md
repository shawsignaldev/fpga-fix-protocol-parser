# Threat Model

## Protected Properties

- Malformed or adversarial bytes do not become accepted order intents.
- Memory growth is bounded by configuration.
- Numeric conversion cannot silently wrap into a plausible quantity or price.
- Stream loss and sequence anomalies are visible in structured telemetry.
- A report update does not intentionally leave a mixed old/new JSON and Markdown pair.
- Markdown treats every payload value as untrusted text.

## Controls

The software parser validates bytes before semantic decoding, rejects controls and non-ASCII values, limits message/field/tag/value sizes, checks exact ordering and checksums, and defaults to duplicate rejection. Numeric parsers accept a narrow canonical grammar and check width before constructing an intent. Session state advances only after identity and exact-sequence acceptance.

Markdown escapes HTML, table delimiters, link delimiters, backslashes, and line breaks. JSON uses ASCII-safe deterministic serialization. Report files are prepared under unique exclusive temporary names, existing files are moved to unique backups, and failures trigger restoration.

The RTL applies compile-time bounds and produces a held failure event rather than partially asserting an intent. Input is stalled while an event awaits consumption.

## Out of Scope

FIX CheckSum is an accidental-corruption check, not authentication. This project does not provide TLS, message signatures, credential management, counterparty authorization, transport replay protection, durable sequence persistence, or exchange conformance. Those belong around this parser. Report replacement cannot make two independent filesystem directory entries physically atomic across power loss; transactional here means process-level rollback under ordinary filesystem errors.

## Residual Risks

The stream decoder uses a conservative `8=FIX` resynchronization marker after noise. An adversary can force repeated rejection work up to the configured byte bounds. The Python dictionary is intentionally limited, so strict unknown-tag mode is unsuitable for a venue dictionary without extension. Hardware verification in this repository is behavioral and synthesis-based; physical timing and metastability analysis are downstream responsibilities.
