# Decode an Ethernet RS(544,514) word

[decode](__init__.py) accepts 544 ten-bit integers in transmission order.
It returns the complete corrected word, including the 30 parity symbols.
The first 514 symbols carry the message. The correction radius is 15
**symbols** per word, even when several bits change in each symbol.
See the [field and packing conventions](../reference/README.md#field-polynomial-and-transmission-order).

From `wave-array`, try an error at each end of the word.

```sh
PYTHONPATH=surfing/fec python3 -B - <<'PY'
from decoder import decode, inject
from reference.rs544 import encode

sent = encode(range(514))
received = inject(sent, [543, 0], [7, 1023])
result = decode(received)
assert not result.failed and result.word == tuple(sent)
assert result.corrected == 2
print(result.positions, result.magnitudes)
PY
```

The output is `(0, 543) (1023, 7)`. Positions start at zero and appear in
ascending order. Each magnitude is an XOR mask for the matching position.
`inject` requires unique positions and nonzero masks. A clean word has no
corrections. A detected failure returns the received word unchanged, sets
`failed`, reports zero corrections and gives the reason in `failure`.

## Stage interfaces

The [receiver](../rx/fec_rx.sv) uses 68 beats of eight symbols each.
Symbol `i` occupies bits `10*(i%8) +: 10` of beat `i//8`. The polynomial
buses below put coefficient `j` in bits `10*j +: 10`.

| Stage | Software value | RTL encoding |
| --- | --- | --- |
| Syndromes | `syndromes(word)[j]` for j = 0…29 | 300 bits, S₀ first |
| [Key equation](../key/fec_key.sv) | `key_equation(s)` returns `(locator, evaluator, degree)` | 160 bits, 150 bits and 5 bits, respectively |
| [Chien search and Forney evaluation](../eval/generate.py) | `positions` and `magnitudes` | 80-bit XOR mask per beat, zero at unselected positions, plus the root count and failure flag |
| Verified output | `word`, `corrected`, `failed` | 80-bit beats with a common 4-bit correction count and a failure bit |

An error at position i has point Xᵢ = α^(543−i). Berlekamp–Massey
computes the normalized locator Λ(z) = ∏(1 + Xᵢ z). Its constant
coefficient is one. The evaluator is Ω(z) = Λ(z) S(z) modulo z³⁰,
where S(z) starts at S₀. For a correctable word the coefficients of
Ω from degree 15 onward are zero. The RTL can multiply both polynomials
by the same nonzero scale without changing any root or correction.
Ignore the coefficient buses when `degree > 15`.

Only the 544 transmitted positions participate in the search. A root at
z = 1/Xᵢ yields the mask Xᵢ Ω(z) / Λ′(z). The factor Xᵢ is required
because the generator starts at α⁰. A zero derivative, zero magnitude
or root count different from the degree rejects the proposed correction.
Software verifies the candidate by re-encoding its message and comparing
all parity symbols. The receiver instead compares the syndrome vector
of the proposed mask with the input syndrome vector.

## Beyond fifteen symbol errors

`overload(sent)` changes sixteen symbols of a valid word so S₀ through
S₁₄ vanish and S₁₅ equals one. No set of fifteen or fewer distinct
nonzero errors has that syndrome prefix. The solver reports degree 16
and the receiver rejects the word.

A failure flag cannot identify every excessive error pattern. For example,
encoding a one in the last message position and zeros elsewhere gives
a neighbor of the all-zero codeword with 31 nonzero symbols. Starting
from all zeros, copy the first 16 nonzero symbols from that neighbor.
The decoder changes the remaining 15 and returns the neighbor with
`failed=False`. Copying all 31 produces a valid word with zero syndrome
and no reported corrections. Only a test that knows the sent word can
label these outcomes a miscorrection and an undetected substitution.

## Run the error-injection tests

From `wave-array`, use the [IEEE table cache](../reference/README.md#check-against-ieee-codewords)
and run the [decoder tests](test_decoder.py).

```sh
python3 -B surfing/fec/reference/annex.py --fetch
python3 -B -m unittest -v surfing.fec.decoder.test_decoder
```

Expect nine passing tests. A missing cache skips the IEEE case. Each of
the four Annex 172A words is tested at every weight from 0 through 15.
The separate seeded cases use eight new messages at each weight and
compare both polynomials with products formed from the injected errors.
A grouped sweep covers every position and every nonzero magnitude.
Other cases cover parity-only errors, omitted positions from shortening,
incorrect key outputs and all three beyond-limit outcomes above.
