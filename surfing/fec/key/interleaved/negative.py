"""Require concrete Yosys counterexamples for damaged key4 timing and arithmetic."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SOURCE = HERE / "fec_key4.sv"
BAD = {
    "arrival": ("launch <= 4'b0001 << offset", "launch <= 4'b0010 << offset"),
    "tag": ("pending_tag <= in_tag", "pending_tag <= ~in_tag"),
    "admission": ("available <= occupied[66] || (available && !in_valid)", "available <= occupied[66] || available"),
    "degree": ("deg2 <= promote1 ? spare1 : deg1", "deg2 <= deg1"),
    "product": ("assign p[j] = ^terms", "assign p[j] = ~^terms"),
}


def reject(folder, name, old, new):
    code = SOURCE.read_text()
    if code.count(old) != 1:
        raise ValueError(f"mutation {name} does not select exactly one expression")
    rtl = folder/(name+".sv")
    rtl.write_text(code.replace(old, new))
    test = "product" if name == "product" else "schedule"
    script = (HERE/(test+".ys")).read_text().replace(str(SOURCE.relative_to(ROOT)), str(rtl))
    if test == "schedule":
        script = script.replace("-seq 1 -tempinduct -maxsteps 3", "-seq 8")
    script = script.replace("-verify", "-falsify")
    path = folder/(name+".ys")
    path.write_text(script)
    result = subprocess.run(["yosys","-Q","-s",str(path)], cwd=ROOT,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode or "SAT proof finished - model found: FAIL!" not in result.stdout:
        raise ValueError(f"missing {name} counterexample\n{result.stdout[-600:]}")
    print(f"PASS counterexample for {name}")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for fault, replacements in BAD.items():
            reject(Path(tmp), fault, *replacements)
