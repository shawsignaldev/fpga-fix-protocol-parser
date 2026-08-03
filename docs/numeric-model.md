# Numeric Model

## Python Prices

Python prices are parsed directly from canonical ASCII decimal notation. The parser does not call `float` or `Decimal`. It separates whole and fractional digits, right-pads to eight places, and stores the result as positive signed-64-bit atoms:

```text
atoms = whole * 100,000,000 + fractional_digits_right_padded_to_8
```

The maximum accepted value is `92233720368.54775807`. More than eight fractional digits, a sign, exponent notation, leading zero, nonpositive value, or overflow is rejected. `FixedPrice.to_wire()` emits a canonical decimal without insignificant trailing zeros.

## Integer Fields

Quantity and sequence fields use canonical positive ASCII integers. Quantity is bounded to unsigned 32 bits. Session sequence is bounded to signed 31-bit positive values by default. Leading zeros, whitespace, plus signs, decimal points, and exponent notation are invalid.

## RTL Prices

The hardware subset uses four decimal places and emits `price_atoms = price * 10,000` in a 64-bit port. The accepted magnitude is intentionally limited to 48 unsigned bits (`281,474,976,710,655` atoms) so growth and comparison remain explicit. Inputs with more than four fractional digits, a noncanonical leading zero, a whole component above `28,147,497,671`, or a fractional component above `.0655` at that maximum whole component are rejected.

The Python and RTL scales differ by design. The vector manifest records expected hardware atoms; integrations must not compare raw atom integers across the two domains without rescaling.
