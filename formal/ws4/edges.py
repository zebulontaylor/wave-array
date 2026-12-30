"""Check register placement before mapping can rewrite the MAC arithmetic."""

import json
from pathlib import Path
import sys


def check(module, group):
    nets = module["netnames"]
    cells = list(module["cells"].values())

    def bits(name):
        return nets["dut." + name]["bits"]

    def live(bus):
        # Yosys can trim leading zeroes from operands and partial sums.
        while bus and bus[-1] == "0":
            bus = bus[:-1]
        return bus

    def operators(kind):
        return {cell["connections"]["Y"][0]: cell["connections"]
                for cell in cells if cell["type"] == kind}

    add, mul = operators("$add"), operators("$mul")
    flop = {q: d for cell in cells if cell["type"] == "$dff"
            for q, d in zip(cell["connections"]["Q"], cell["connections"]["D"])}
    for c in range(4):
        col = f"gen_column[{c}]."
        for r in range(4):
            pe = col + f"gen_row[{r}]."
            product = bits(pe + "product")
            result = bits(col + f"sum[{r+1}]")
            inputs = mul[product[0]]
            adder = add[result[0]]
            if inputs["Y"] != product or live(adder["Y"]) != live(result):
                raise ValueError(f"{pe}unexpected register on a product or sum bit")
            # One launch register, then one hop for each group to the south or east.
            activation = inputs["A"]
            for _ in range(1 + r // group + c // group):
                activation = [flop[q] for q in activation]
            if activation != bits("a")[4*r:4*r+4] or inputs["B"] != bits(col + f"w[{r}]"):
                raise ValueError(f"{pe}wrong launch or weight")
            north = live(bits(col + f"sum[{r}]"))
            incoming = live(adder["A"])
            if r and r % group == 0:
                incoming = live([flop[q] for q in incoming])
            if incoming != north or live(adder["B"]) != product:
                raise ValueError(f"{pe}wrong register boundary in the MAC chain")


if __name__ == "__main__":
    data = json.loads(Path(sys.argv[1]).read_text())
    check(data["modules"]["ws4_mesh_check"], int(sys.argv[2]))
