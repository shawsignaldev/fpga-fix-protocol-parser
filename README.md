# FPGA FIX Protocol Parser

A hardware-oriented FIX message parser model. The Python golden model extracts tag-value fields, validates required order-entry tags, and emits compact order intents that can be mapped to RTL parser pipelines.

## Evidence

- SOH and pipe-delimited FIX parsing.
- Required field validation for order-entry messages.
- Side and quantity normalization.
- Minimal Verilog module boundary for hardware review.

No timing-closure or board-deployment claims are made.
