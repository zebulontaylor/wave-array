# Find roots and compute corrections

`fec_eval` turns one key into 68 consecutive eight-symbol correction
masks. XOR each mask with the corresponding received beat after the
[receiver](../rx/fec_rx.sv) accepts the word's root count and syndromes.
The evaluator scans every position, including all 30 parity symbols.

## Key and stream contract

Use the common scale from the [key solver](../key/fec_key.sv).
`locator[10*j +: 10]` contains coefficient *j* of the degree-at-most-15
locator *C*. `evaluator[10*j +: 10]` contains coefficient *j* of Ω,
the low 15 coefficients of the product of *C* and the syndrome series.
Multiplying both polynomials by any common nonzero field element
preserves the root positions and correction values.

Present a key with `in_valid` on rising edge *n*. Leave at least 68 clocks
between key starts. There is no backpressure. Synchronous `rst` discards
all pending outputs. The two output windows below include both endpoints.

| `PIPELINED` | First valid edge | Last valid edge | Earliest next key |
| ---: | --- | --- | --- |
| 0 | *n* + 18 | *n* + 85 | *n* + 68 |
| 1 | *n* + 19 | *n* + 86 | *n* + 68 |

On valid beat *b*, `delta[10*k +: 10]` corresponds to received symbol
8*b* + *k*. Position zero has the highest polynomial exponent.
`root_count` reports zero to eight roots on this beat. `failed` flags
any root on the beat with zero denominator or zero magnitude. A mismatch
between total roots and locator degree, or a failed syndrome recheck,
requires the receiver's word-level checks.

## Datapath

For position *i*, use *x* = α^(*i*−543). The initial state weights each
coefficient *j* by α^(−543*j*). On every subsequent beat it multiplies
that coefficient by α^(8*j*). Lane *k* adds the remaining offset α^(*kj*).

The `fec_chien_wave` and `fec_chien_pipe` modules isolate this last
feed-forward map. Each takes `clk` and `data[309:0]` with the preweighted
locator in bits 159–0 and evaluator in bits 309–160. Each 30-bit field
of `result[239:0]` contains the even locator sum, the odd locator sum
and Ω(*x*), low field first. They capture one or two clocks after
launch. The pipeline inserts 1,040 intermediate bits into the same
6,804 binary XORs before synthesis. A replacement wave implementation
can set `WAVE_LATENCY` to its measured launch-to-capture latency *L*.
This aligns validity for the first result on *n* + 17 + *L*.

Equal even and odd sums identify roots. In characteristic two the odd
sum is *d* = *x C′(x)*. Each lane computes Ω(*x*) / *d* using five
products, each taking three clocks. Powers of two are linear field maps.

```text
d3   = d² × d
d15  = d3⁴ × d3
d255 = d15¹⁶ × d15
d511 = d255² × d
mask = d511² × Omega(x)    at a root, zero elsewhere
```

For nonzero *d*, *d*^1022 is its reciprocal in GF(1024). For zero
*d*, the chain returns zero and the failure flag identifies a repeated
root. The final register stores masks and counts. This fixed schedule
uses 40 field multipliers across eight lanes and accepts a new key
while the previous word's final positions are still in flight.

## Generate and verify

From `wave-array`, run

```sh
python3 -B surfing/fec/syndrome/generate.py
python3 -B surfing/fec/eval/generate.py
python3 -B surfing/fec/eval/generate.py --check
python3 -B surfing/fec/syndrome/prove.py --eval build/fec/eval
python3 -B surfing/fec/eval/test_eval.py
../wave-lab/scripts/cae.sh wave-fec-eval
```

The [generator](generate.py) writes `build/fec/eval/fec_chien.sv` and
`build/fec/eval/fec_eval.sv`. The [proof](../syndrome/prove.py) extracts
both Chien maps, initialization, advancement and each multiplier's
bilinear coefficients from Yosys. It compares these with field products
from the [reference](../reference/rs544.py), then composes the five
products to check the final exponents and register delays. SAT checks
cover both output schedules, root counts and failure flags.

The [test](run.py) constructs polynomials from prescribed error positions
and values. It checks the output against the injected corrections,
independently of the inversion chain. The vectors cover 0–15 errors,
all 544 positions and all 1,023 nonzero magnitudes. Three malformed
keys exercise a repeated root, a zero numerator and an all-zero locator.
Four additional resets interrupt evaluation at different stages.
The [fixture checks](test_eval.py) compare all 165 valid keys with the
[independent decoder](../decoder/__init__.py) and reject corrupt,
missing or reordered output records.

The expected CAE marker is `PASS fec_eval_tb frames=168`. The local
checker examines 11,510 wave beats and 11,508 pipeline beats in
`build/vcs/run.*/eval.log`. Two interrupted words return one extra
wave beat each before reset clears both pipelines.
