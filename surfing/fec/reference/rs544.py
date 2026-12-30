"""Systematic Ethernet RS(544,514) over GF(2^10), highest codeword coefficient first."""

from collections.abc import Iterable

N = 544
K = 514
NSYM = N - K
T = NSYM // 2
M = 10
ORDER = (1 << M) - 1
POLY = 0x409  # x^10 + x^3 + 1
FIRST_ROOT = 0
SHORTEN = ORDER - N


def _tables():
    # Multiplying by alpha shifts the polynomial basis one place left.
    powers = []
    logs = [0] * (ORDER + 1)
    value = 1
    for i in range(ORDER):
        powers.append(value)
        logs[value] = i
        value <<= 1
        if value > ORDER:
            value ^= POLY
    if value != 1 or len(set(powers)) != ORDER:
        raise ValueError("alpha does not generate the nonzero field elements")
    return tuple(powers * 2), tuple(logs)


_EXP, _LOG = _tables()


def alpha(i: int) -> int:
    """Return alpha^i, with alpha represented by 2. Negative exponents wrap."""
    return _EXP[i % ORDER]


def _check(value: int) -> None:
    if type(value) is not int or not 0 <= value <= ORDER:
        raise ValueError(f"expected a 10-bit integer, got {value!r}")


def mul(a: int, b: int) -> int:
    """Multiply two field elements. Bit j is the coefficient of alpha^j."""
    _check(a)
    _check(b)
    return _EXP[_LOG[a] + _LOG[b]] if a and b else 0


def _generator():
    coeffs = [1]
    for i in range(FIRST_ROOT, FIRST_ROOT + NSYM):
        root = alpha(i)
        # Multiply by z + root. The first coefficient is always one.
        coeffs = [1] + [b ^ mul(a, root) for a, b in zip(coeffs, coeffs[1:] + [0])]
    return tuple(coeffs)


GENERATOR = _generator()  # g30, g29, ..., g0


def _symbols(values: Iterable[int], count: int) -> list[int]:
    result = list(values)
    if len(result) != count:
        raise ValueError(f"expected {count} symbols, got {len(result)}")
    for value in result:
        _check(value)
    return result


def encode(data: Iterable[int]) -> list[int]:
    """Append parity p29 through p0 to 514 symbols m513 through m0."""
    message = _symbols(data, K)
    remainder = message + [0] * NSYM
    for i in range(K):
        lead = remainder[i]
        if lead:
            # The leading one cancels the current coefficient, which no
            # later step reads. Update only the remaining 30 coefficients.
            for j, factor in enumerate(GENERATOR[1:], 1):
                remainder[i + j] ^= mul(lead, factor)
    return message + remainder[K:]


def syndromes(word: Iterable[int]) -> list[int]:
    """Return C(alpha^j) for j = 0 through 29, where word[0] multiplies z^543."""
    symbols = _symbols(word, N)
    result = []
    for j in range(FIRST_ROOT, FIRST_ROOT + NSYM):
        root = alpha(j)
        value = 0
        for symbol in symbols:
            value = mul(value, root) ^ symbol
        result.append(value)
    return result
