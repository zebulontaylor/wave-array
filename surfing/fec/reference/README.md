# Ethernet RS(544,514) reference

Use [rs544.py](rs544.py) to encode one message or check a received word.
Each entry is an integer from 0 through 1023. From `wave-array`, run

```sh
PYTHONPATH=surfing/fec python3 -B - <<'PY'
from reference.rs544 import encode, syndromes
word = encode(range(514))
assert len(word) == 544 and not any(syndromes(word))
word[-1] ^= 7
assert syndromes(word) == [7]*30
PY
```

The last symbol multiplies the constant term, so changing it by 7 adds
7 to every evaluation. For more fixtures, `reference.vectors.vectors()`
yields `(name, clean, received, expected_syndromes)` without downloading
any tables.

## Field, polynomial and transmission order

* `alpha(i)` returns the field element αⁱ, with α represented by 2.
  Bit *j* has weight αʲ. Addition is XOR. `mul(a, b)` reduces modulo
  x¹⁰ + x³ + 1 (`0x409`). Exponents wrap modulo 1023.
* The generator is g(z) = ∏(z + αʲ) for j = 0 through 29. The message
  polynomial M(z) has coefficients m₅₁₃ through m₀. Divide z³⁰ M(z)
  by g(z) to obtain the remainder P(z). The systematic word contains
  those 514 message symbols followed by p₂₉ through p₀. Equivalently,
  shorten RS(1023,993) by prepending 479 zero message symbols and omitting
  them at transmission. The zero prefix leaves the divider in its initial
  state. See [IEEE P802.3bs D1.4, §119.2.4.6, equations 119–1 through 119–3](https://grouper.ieee.org/groups/802/3/bs/public/16_05/ofelt_3bs_03_0516.pdf#page=16).
* `syndromes(word)[j]` equals R(αʲ), where `word[0]` multiplies z⁵⁴³.
  A change of e at zero-based position i contributes e αʲ⁽⁵⁴³⁻ⁱ⁾.
  The code corrects up to 15 erroneous **symbols**. Beyond 15, the
  received word can be closer to a different codeword.
* Each Python list describes one codeword before PCS lane distribution.
  In the [draft's PCS mapping, §§119.2.4.7–8](https://grouper.ieee.org/groups/802/3/bs/public/16_05/ofelt_3bs_03_0516.pdf#page=18),
  bit 0 of a symbol goes first. The RTL fixtures put the first symbol of
  each beat in its low 10 bits. Lane assignment and A/B interleaving are
  separate from this numerical packing.

## Check against IEEE codewords

From `wave-array`, run

```sh
python3 -B surfing/fec/reference/annex.py --fetch
python3 -B surfing/fec/reference/test_rs544.py -v
```

[annex.py](annex.py) pins the SHA-256 digest of both files from the
[IEEE 802.3 publication page](https://ieee802.org/3/publication/index.html).
It caches the originals in `build/fec/reference/`. Omit `--fetch` to require
an existing cache. A missing cache skips the IEEE case in the unit tests.
A changed digest stops the comparison.

The [Annex 172A input tables 1–2](https://ieee802.org/3/publication/df/Annex_172A_Table_172A-1_and_Table_172A-2.txt)
contain forty 257-bit rows per flow. Keep 257 bits from each row, concatenate
the rows, then take 10 bits per symbol. The first bit has weight 1. Alternate
whole symbols between A and B. The [output tables 3–6](https://ieee802.org/3/publication/df/Annex_172A_Table_172A-3_to_Table_172A-6.txt)
already contain numerical symbols in hexadecimal, with each symbol printed
high bit first. Reading both files as the same type of bit stream changes
the field elements.

Expect four passing codewords, each with 514 matching data symbols,
30 matching parity symbols and 30 zero syndromes. The unit tests also
check a fixed impulse response, independent shift/XOR field arithmetic,
a feedback divider, a 479-symbol zero prefix, injected errors, wrong
root and order controls, and modified-table rejection.
