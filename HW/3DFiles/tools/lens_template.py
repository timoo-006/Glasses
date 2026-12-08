"""Build the 1:1 A4 cutting template for the plexiglass lenses.

Reads HW/3DFiles/lenses/Plexi_Lens_L.stl and Plexi_Lens_R.stl (written by
export_parts.py), takes the outline of each lens's front face and writes
HW/3DFiles/print/Glasses_Lens_Template_A4.pdf. The frame width in the footer is read
from HW/3DFiles/print/Glasses_Frame_Front.stl.

    python3 HW/3DFiles/tools/lens_template.py

Needs numpy and matplotlib. Print the PDF at 100 % ("Actual size").
"""
import os
import struct
from collections import defaultdict

import matplotlib
import numpy as np

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

CAD = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_stl(path):
    data = open(path, 'rb').read()
    n = struct.unpack('<I', data[80:84])[0]
    tri = np.frombuffer(b''.join(data[84 + i * 50 + 12:84 + i * 50 + 48] for i in range(n)), dtype='<f4')
    return tri.reshape(-1, 3, 3).astype(float)


def front_outline(path):
    """Outline (x, z) of the lens face that points to the front (smallest y)."""
    tri = read_stl(path)
    y0 = tri[:, :, 1].min()
    face = tri[np.all(np.abs(tri[:, :, 1] - y0) < 1e-3, axis=1)]
    key = lambda p: (round(p[0], 4), round(p[2], 4))  # noqa: E731
    count = defaultdict(int)
    for t in face:
        for a, b in ((0, 1), (1, 2), (2, 0)):
            count[tuple(sorted((key(t[a]), key(t[b]))))] += 1
    nxt = defaultdict(list)
    for (a, b), c in count.items():
        if c == 1:
            nxt[a].append(b)
            nxt[b].append(a)
    start = min(nxt)
    loop, prev, cur = [start], None, start
    while True:
        cand = [p for p in nxt[cur] if p != prev]
        if not cand or cand[0] == start:
            break
        prev, cur = cur, cand[0]
        loop.append(cur)
    return np.array(loop)


def main():
    loops = {s: front_outline(os.path.join(CAD, 'lenses', 'Plexi_Lens_%s.stl' % s)) for s in ('L', 'R')}
    frame = read_stl(os.path.join(CAD, 'print', 'Glasses_Frame_Front.stl'))
    frame_w = frame[:, :, 0].max() - frame[:, :, 0].min()

    W, H = 210, 297
    fig = plt.figure(figsize=(W / 25.4, H / 25.4))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(0, H)
    ax.axis('off')
    ax.set_aspect('equal')
    T = dict(family='DejaVu Sans', color='black')
    ax.text(15, 280, 'Glasses – plexiglass lens template', fontsize=15, weight='bold', **T)
    ax.text(15, 273, 'Print at 100 % / "Actual size" (no "Fit to page"). Check the 100 mm bar and 50 mm square below before cutting.', fontsize=7.5, **T)
    ax.text(15, 268.5, 'Cut on the outside of the line. Material: 1.0 mm plexiglass, 2 pieces. Shapes are viewed from the front of the glasses.', fontsize=7.5, **T)

    def lens(side, cx, cy, title):
        p = np.vstack([loops[side], loops[side][:1]])
        x0, x1 = p[:, 0].min(), p[:, 0].max()
        z0, z1 = p[:, 1].min(), p[:, 1].max()
        X = p[:, 0] + cx - (x0 + x1) / 2
        Y = p[:, 1] + cy - (z0 + z1) / 2
        ax.plot(X, Y, color='black', lw=0.5)
        w, h = x1 - x0, z1 - z0
        ax.plot([cx - 3, cx + 3], [cy, cy], color='0.5', lw=0.3)
        ax.plot([cx, cx], [cy - 3, cy + 3], color='0.5', lw=0.3)
        yb = cy - h / 2 - 6
        ax.annotate('', xy=(cx - w / 2, yb), xytext=(cx + w / 2, yb), arrowprops=dict(arrowstyle='<->', lw=0.4, color='0.3', shrinkA=0, shrinkB=0))
        ax.text(cx, yb - 3.5, f'{w:.1f} mm', ha='center', fontsize=7, **T)
        xr = cx + w / 2 + 6
        ax.annotate('', xy=(xr, cy - h / 2), xytext=(xr, cy + h / 2), arrowprops=dict(arrowstyle='<->', lw=0.4, color='0.3', shrinkA=0, shrinkB=0))
        ax.text(xr + 2, cy, f'{h:.1f} mm', va='center', rotation=90, fontsize=7, **T)
        ax.text(cx, cy + h / 2 + 4, title, ha='center', fontsize=10, weight='bold', **T)
        left, right = ('nose side', 'temple side') if side == 'R' else ('temple side', 'nose side')
        ax.text(cx - w / 2 - 4, cy, left, ha='right', va='center', fontsize=7, color='0.4')
        ax.text(xr + 7, cy, right, ha='left', va='center', fontsize=7, color='0.4')
        ax.text(cx, cy + h / 2 - 5, 'TOP', ha='center', fontsize=6.5, color='0.4')
        return w, h

    wl, hl = lens('L', W / 2, 212, 'Lens L (camera side)')
    wr, hr = lens('R', W / 2, 130, 'Lens R (battery side)')
    y = 45
    ax.plot([20, 120], [y, y], color='black', lw=0.6)
    for i in range(0, 101, 10):
        ax.plot([20 + i, 20 + i], [y, y + (3 if i % 50 == 0 else 1.8)], color='black', lw=0.4)
    ax.text(70, y - 5, '100 mm', ha='center', fontsize=8, **T)
    ax.add_patch(Rectangle((140, y - 10), 50, 50, fill=False, lw=0.6, ec='black'))
    ax.text(165, y + 15, '50 × 50 mm', ha='center', va='center', fontsize=8, **T)
    ax.text(15, 14, f'Outline from the Fusion model (Plexi_Lens_L / Plexi_Lens_R), frame {frame_w:.1f} mm wide. Each lens edge hides 1 mm inside the frame all round.', fontsize=6.5, color='0.35')
    out = os.path.join(CAD, 'print', 'Glasses_Lens_Template_A4.pdf')
    fig.savefig(out)
    print(f'{out}\n  lens L {wl:.2f} x {hl:.2f} mm, lens R {wr:.2f} x {hr:.2f} mm, frame {frame_w:.1f} mm')


if __name__ == '__main__':
    main()
