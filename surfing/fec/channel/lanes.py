"""Aligned RS(544,514) lane streams. Integer bit 0 is earliest in time."""

from functools import lru_cache

from reference.rs544 import M, N, ORDER


# Each tuple lists PCS lanes in temporal order on one output lane.
PCS = tuple((i,) for i in range(32))
PAIRED = tuple((i, i+1, i+16, i+17) for i in range(0, 16, 2))
SAME_PARITY = tuple((i, i+2, i+16, i+18) for i in (0, 1, 4, 5, 8, 9, 12, 13))
PCS_BITS = N // 8 * M


def _validate(mux):
    if (len(mux) not in (8, 32) or any(len(p) != 32 // len(mux) for p in mux)
            or sorted(v for p in mux for v in p) != list(range(32))):
        raise ValueError("expected a permutation of 32 PCS lanes in equal groups of 1 or 4")


@lru_cache(maxsize=64)
def addresses(inputs):
    """Resolve each serial bit of one lane to (word, symbol, bit) before interleaving."""
    return tuple((2*(lane//16) + ((lane ^ k) & 1), 8*k + (lane % 16)//2, bit)
                 for k in range(N//8) for bit in range(M) for lane in inputs)


def serialize(words, mux=PAIRED):
    """Distribute four codewords in 0A, 0B, 1A, 1B order and bit-multiplex each group."""
    _validate(mux)
    if len(words) != 4 or any(len(word) != N for word in words):
        raise ValueError("expected four 544-symbol words")
    pcs = [0] * 32
    for c, word in enumerate(words):
        for pos, value in enumerate(word):
            if type(value) is not int or not 0 <= value <= ORDER:
                raise ValueError("expected ten-bit integers")
            k, j = divmod(pos, 8)
            lane = 16*(c//2) + 2*j + ((c ^ k) & 1)
            pcs[lane] |= value << (M*k)
    if len(mux) == 32:
        return [pcs[i] for i, in mux]
    return [sum(((pcs[lane] >> bit) & 1) << (4*bit + slot)
                for bit in range(PCS_BITS) for slot, lane in enumerate(inputs))
            for inputs in mux]


def deserialize(lanes, mux=PAIRED):
    """Recover codewords or XOR masks from aligned, hard-decision serial streams."""
    _validate(mux)
    if len(lanes) != len(mux):
        raise ValueError("wrong number of lanes")
    words = [[0] * N for _ in range(4)]
    for bits, inputs in zip(lanes, mux):
        if type(bits) is not int or bits < 0 or bits.bit_length() > PCS_BITS*len(inputs):
            raise ValueError("lane bits outside the codeword group")
        table = addresses(inputs)
        while bits:
            bit = bits & -bits
            c, pos, shift = table[bit.bit_length()-1]
            words[c][pos] |= 1 << shift
            bits ^= bit
    return words


def burst(start, length, *, stride=1):
    """Flip every stride-th decision in a window of length bits starting at start."""
    if start < 0 or length < 1 or stride < 1:
        raise ValueError("expected nonnegative start and positive length and stride")
    if stride == 1:
        return ((1 << length) - 1) << start
    return sum(1 << bit for bit in range(start, start+length, stride))
