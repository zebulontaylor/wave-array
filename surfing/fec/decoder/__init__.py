"""Bounded-distance RS(544,514) decoding and symbol-error injection."""

from dataclasses import dataclass

if __package__ == "decoder":
    from reference.rs544 import K, N, NSYM, ORDER, T, alpha, encode, mul, syndromes
else:
    from ..reference.rs544 import K, N, NSYM, ORDER, T, alpha, encode, mul, syndromes


_INVERSE = {alpha(i): alpha(-i) for i in range(ORDER)}
_POINTS = tuple(alpha(N - 1 - i) for i in range(N))


@dataclass(frozen=True)
class Result:
    """Positions are in transmission order. A failure leaves the received word intact."""

    word: tuple[int, ...]
    locator: tuple[int, ...]
    evaluator: tuple[int, ...]
    degree: int
    positions: tuple[int, ...] = ()
    magnitudes: tuple[int, ...] = ()
    failure: str | None = None

    @property
    def corrected(self):
        return len(self.positions)

    @property
    def failed(self):
        return self.failure is not None


def _check(values, length):
    if len(values) != length or any(type(v) is not int or not 0 <= v <= ORDER for v in values):
        raise ValueError(f"expected {length} ten-bit symbols")


def _positions(indices):
    positions = tuple(indices)
    seen = set()
    for pos in positions:
        if type(pos) is not int or not 0 <= pos < N or pos in seen:
            raise ValueError("positions must be distinct integers in 0..543")
        seen.add(pos)
    return positions


def inject(word, positions, magnitudes):
    """XOR one nonzero magnitude into each distinct zero-based symbol position."""
    result = list(word)
    _check(result, N)
    for pos, magnitude in zip(_positions(positions), magnitudes, strict=True):
        if type(magnitude) is not int or not 1 <= magnitude <= ORDER:
            raise ValueError("expected a nonzero ten-bit error magnitude")
        result[pos] ^= magnitude
    return tuple(result)


def overload(word, positions=range(T + 1)):
    """Force S0..S14 = 0 and S15 = 1 on a clean word by changing sixteen symbols."""
    positions = _positions(positions)
    if len(positions) != T + 1:
        raise ValueError("expected sixteen positions")
    # Lagrange interpolation weights extract the leading coefficient of x^j
    # for j <= 15. Each weight is the inverse product of point differences.
    points = [_POINTS[i] for i in positions]
    weights = []
    for x in points:
        product = 1
        for y in points:
            if x != y:
                product = mul(product, x ^ y)
        weights.append(_INVERSE[product])
    return inject(word, positions, weights)


def key_equation(samples):
    """Return ascending normalized locator, evaluator and linear complexity.

    A degree greater than 15 invalidates both coefficient buses.
    """
    s = tuple(samples)
    _check(s, NSYM)
    # Berlekamp–Massey. The auxiliary polynomial carries the shift since
    # the last degree increase and is normalized by that discrepancy.
    locator = [1] + [0] * NSYM
    auxiliary = [0, 1]
    degree = 0
    for n in range(NSYM):
        discrepancy = s[n]
        for j in range(1, degree + 1):
            discrepancy ^= mul(locator[j], s[n-j])
        if discrepancy:
            old = locator[:degree+1]
            for j, value in enumerate(auxiliary):
                locator[j] ^= mul(discrepancy, value)
            if 2 * degree <= n:
                degree = n + 1 - degree
                auxiliary = [mul(x, _INVERSE[discrepancy]) for x in old]
        auxiliary.insert(0, 0)

    evaluator = [0] * T
    for i in range(T):
        for j in range(i + 1):
            evaluator[i] ^= mul(locator[j], s[i-j])
    return tuple(locator[:T+1]), tuple(evaluator), degree


def _evaluate(coeffs, x):
    value = 0
    for coefficient in reversed(coeffs):
        value = mul(value, x) ^ coefficient
    return value


def decode(word):
    """Correct up to fifteen symbol errors, including errors in the parity tail."""
    received = tuple(word)
    locator, evaluator, degree = key_equation(syndromes(received))

    def reject(reason):
        return Result(received, locator, evaluator, degree, failure=reason)

    if degree > T:
        return reject("degree")
    if not locator[0]:
        return reject("locator")
    positions, magnitudes = [], []
    if degree:
        # Chien search visits only transmitted positions. An omitted leading
        # symbol in the full-length code cannot absorb a correction here.
        active = locator[:degree+1]
        derivative = locator[1::2]
        for pos, point in enumerate(_POINTS):
            z = _INVERSE[point]
            if _evaluate(active, z):
                continue
            # In characteristic two, only odd powers survive differentiation.
            # The first syndrome is S0, so Forney's formula includes X_i.
            denominator = _evaluate(derivative, mul(z, z))
            if not denominator:
                return reject("repeated root")
            value = mul(mul(point, _evaluate(evaluator, z)), _INVERSE[denominator])
            if not value:
                return reject("zero magnitude")
            positions.append(pos)
            magnitudes.append(value)
    if len(positions) != degree:
        return reject("root count")
    corrected = inject(received, positions, magnitudes)
    # Verify by systematic re-encoding independently of the RTL delta syndrome.
    if tuple(encode(corrected[:K])) != corrected:
        return reject("parity")
    return Result(corrected, locator, evaluator, degree, tuple(positions), tuple(magnitudes))
