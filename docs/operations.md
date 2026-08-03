# Operations and Verification

## Parse and Validate

```powershell
fix-parser vector --output vectors
python examples/parse_order.py
```

Both commands read at most 1 MiB. `validate` emits a compact result; `parse` emits ordered field metadata and a typed intent when the message type is supported. Success is exit code 0. Protocol, path, and I/O failures are one-line JSON on standard error with exit code 2.

## Reports

```powershell
New-Item -ItemType Directory -Force build | Out-Null
fix-parser report --input path/to/captured.fix --output build/new-order
```

The parent directory must already exist. The base name must be portable and conservative. The command refuses an input/output collision and writes `new-order.json` with `new-order.md` as one rollback-managed operation.

## Regenerate Hardware Vectors

```powershell
fix-parser vector --output vectors
git diff --exit-code -- vectors
```

Each `.hex` file contains one input byte per line. `manifest.json` records the length and expected event. CI fails if regeneration changes the tracked corpus.

## RTL Simulation and Synthesis

```sh
iverilog -g2012 -Wall -s tb_fix_order_entry_parser \
  -o build/fix_parser_tb rtl/fix_order_entry_parser.sv rtl/tb_fix_order_entry_parser.sv
vvp build/fix_parser_tb
yosys -p 'read_verilog -sv rtl/fix_order_entry_parser.sv; hierarchy -check -top fix_order_entry_parser; proc; opt; check; synth -top fix_order_entry_parser; check; stat'
```

The testbench intentionally backpressures every result and checks that output fields remain stable. Invalid-parameter simulation is expected to fail and is asserted as a negative CI gate.

## Release Gate

Run Ruff 0.16.1, warning-strict tests, `compileall`, a clean package build, Twine metadata checks, tests from an extracted source distribution, and the installed wheel console entrypoint. The GitHub workflow is the executable record of this gate.
