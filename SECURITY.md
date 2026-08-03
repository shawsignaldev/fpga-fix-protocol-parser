# Security Policy

## Supported Versions

Security fixes are applied to the latest revision of the default branch.

## Reporting a Vulnerability

Use GitHub's private vulnerability reporting feature for this repository. Do not include production credentials, counterparty identifiers, proprietary FIX traffic, or account data in a report. Include a minimal synthetic frame, affected version, observed failure telemetry, and expected behavior when possible.

## Scope

Relevant issues include acceptance of malformed frames, checksum or BodyLength bypass, numeric overflow, unbounded resource consumption, session-state corruption, Markdown injection, report rollback failures, and ready/valid data loss. FIX CheckSum is not a cryptographic control, and the repository does not claim authentication, encryption, exchange certification, or production gateway completeness.
