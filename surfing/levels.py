"""Group fast inputs by tap without changing any data connections."""


def levels(graph, by_output=False):
    """Return one list per level. Keep the transmitters in packed bit order."""
    banks = [graph["inputs"][:]] + [[] for _ in range(graph["depth"])]
    for gate in graph["nodes"]:
        banks[gate["level"]].append(gate["id"])
    if not by_output or graph["name"] != "tile":
        return banks

    # Only the transmitters are shared. Each subsequent cell must feed
    # just one dot product to keep that product on a single timing spine.
    owner = {pin: i // 10 for i, pin in enumerate(graph["outputs"])}
    for gate in reversed(graph["nodes"]):
        q = owner[gate["id"]]
        if gate["level"] > 1:
            for pin in gate["args"]:
                if owner.setdefault(pin, q) != q:
                    raise ValueError(f"cell {pin} feeds multiple dot products")
    for i in range(1, len(banks)):
        bank = banks[i]
        groups = [[pin for pin in bank if owner[pin] == q] for q in range(4)]
        if any(4 * len(group) != len(bank) for group in groups):
            raise ValueError(f"unequal timing tree loads at level {i}")
        banks[i] = [pin for group in groups for pin in group]
    return banks
