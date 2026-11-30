"""The logo, constructed exactly (prints the SVG path and viewBox).

Unit = the bottom square's side. Top square side sqrt(2); side hexagons: slanted edges 1,
long edges sqrt(2); every gap between pieces 1/8. The two diagonals through the centre split
the pieces; each piece sits 1/16 from them, so neighbours are 1/8 apart.
"""
from math import sqrt

S = 64            # SVG units per unit length
r2 = sqrt(2)
o = r2 / 16       # distance from the centre to each piece's inner vertex along an axis

def hexagon(sign):
    a = r2 / 2    # a unit slanted edge spans 1/sqrt(2) across and up
    pts = [(o, 0), (o + a, -a), (o + a + r2, -a), (o + 2 * r2, 0), (o + a + r2, a), (o + a, a)]
    return [(sign * x, y) for x, y in pts]

top = [(0, -o), (1, -o - 1), (0, -o - 2), (-1, -o - 1)]                 # side sqrt(2): half-diagonal 1
bottom = [(0, o), (r2 / 2, o + r2 / 2), (0, o + r2), (-r2 / 2, o + r2 / 2)]   # side 1: half-diagonal 1/sqrt(2)
pieces = [hexagon(1), hexagon(-1), top, bottom]

fmt = lambda v: f"{v * S:.2f}".rstrip("0").rstrip(".")
path = "".join("M" + " ".join(f"{fmt(x)} {fmt(y)}" for x, y in p) + "Z" for p in pieces)
xs = [x for p in pieces for x, _ in p]; ys = [y for p in pieces for _, y in p]
pad = 0.05
vb = [min(xs) - pad, min(ys) - pad, max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad]
if __name__ == "__main__":
    print(" ".join(fmt(v) for v in vb))
    print(path)
