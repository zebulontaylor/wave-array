"""Deterministic lane faults for the four-codeword Ethernet link testbench."""

from dataclasses import dataclass
from random import Random

from channel.lanes import PCS, PAIRED, SAME_PARITY, PCS_BITS, burst, deserialize, serialize
from decoder import decode
from gearbox.vectors import Group, ROWS, pack
from reference.rs544 import K, M, N, T, encode


SEED = 0x800172
LANE_BITS = 4*PCS_BITS


@dataclass(frozen=True)
class Case:
    name: str
    mux: tuple
    windows: dict[int, int]
    drop: bool = False

    def masks(self, tx):
        """A low dropout only changes transmitted ones. Inversion changes every selected bit."""
        masks = [0] * len(self.mux)
        sent = serialize(tx, self.mux) if self.drop else None
        for lane, bits in self.windows.items():
            if not 0 <= lane < len(masks) or not 0 < bits < 1 << (len(self.mux[lane])*PCS_BITS):
                raise ValueError("fault outside lane or frame")
            masks[lane] = bits & sent[lane] if self.drop else bits
        return deserialize(masks, self.mux)


def cases():
    yield Case("clean", PAIRED, {})
    yield Case("first", PAIRED, {0: 1})
    yield Case("last", PAIRED, {7: 1 << (LANE_BITS-1)})
    yield Case("pcs-limit", PCS, {31: burst(9, 291)})
    yield Case("pcs-over", PCS, {31: burst(9, 292)})
    yield Case("paired-limit", PAIRED, {0: burst(37, 563)})
    yield Case("paired-over", PAIRED, {0: burst(37, 564)})
    yield Case("same-limit", SAME_PARITY, {0: burst(36, 525)})
    yield Case("same-over", SAME_PARITY, {0: burst(36, 526)})
    yield Case("paired-526", PAIRED, {0: burst(36, 526)})
    yield Case("paired-aligned", PAIRED, {7: burst(0, 600)})
    yield Case("paired-offset", PAIRED, {7: burst(1, 600)})
    yield Case("parity-boundary", PAIRED, {2: burst(2557, 121)})
    yield Case("two-lanes", PAIRED, {0: burst(6, 280), 1: burst(6, 280)})
    yield Case("all-lanes", PAIRED, dict.fromkeys(range(8), burst(0, 41)))
    yield Case("one-bit-per-pair", PAIRED, {6: burst(0, 600, stride=2)})
    yield Case("short-drop", PAIRED, {1: burst(129, 500)}, True)
    yield Case("full-drop", PAIRED, {1: burst(0, LANE_BITS)}, True)
    # One uninterrupted burst spanning the final 400 and initial 400 bits
    # of adjacent groups on the same physical lane.
    yield Case("cross-tail", PAIRED, {3: burst(LANE_BITS-400, 400)})
    yield Case("cross-head", PAIRED, {3: burst(0, 400)})
    yield Case("clustered-60", PAIRED, {4: burst(480, 60)})
    rng = Random(SEED)
    for weight in (32, 60, 80):
        masks = {}
        for offset in rng.sample(range(8*LANE_BITS), weight):
            lane, time = divmod(offset, LANE_BITS)
            masks[lane] = masks.get(lane, 0) | (1 << time)
        yield Case(f"dispersed-{weight}", PAIRED, masks)


def evaluate(tx, masks):
    """Compare bounded-distance decoding with the transmitted symbols, including parity."""
    rx, corrected, failed, weights = [], 0, 0, []
    for c, (word, mask) in enumerate(zip(tx, masks, strict=True)):
        received = tuple(x ^ y for x, y in zip(word, mask, strict=True))
        weight = sum(x != 0 for x in mask)
        result = decode(received)
        if weight <= T:
            if result.failed or result.corrected != weight or result.word != tuple(word):
                raise ValueError(f"wrong correction for word {c} with {weight} symbol errors")
        elif result.failed:
            if result.corrected or result.word != received:
                raise ValueError(f"failure changed word {c}")
        else:
            raise ValueError(f"unflagged change to word {c} with {weight} symbol errors")
        weights.append(weight)
        rx.append(result.word)
        corrected |= result.corrected << (4*c)
        failed |= result.failed << c
    return rx, corrected, failed, weights


def groups():
    rng = Random(SEED)
    for case in cases():
        data = [[rng.getrandbits(M) for _ in range(N)] for _ in range(4)]
        tx = [encode(word[:K]) for word in data]
        masks = case.masks(tx)
        rx, corrected, failed, weights = evaluate(tx, masks)
        rows = [[pack(words, i) for i in range(ROWS)] for words in (data, tx, masks, rx)]
        group = Group(*rows, corrected, failed)
        yield case.name, group, weights
