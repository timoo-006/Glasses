"""Gemeinsame Ausschnitt-Funktion fuer den Art-Pruefer (Fussgaenger- vs Fahrzeugampel)."""
from PIL import Image

CROP_PX = 64

def crop_light(im: Image.Image, x1, y1, x2, y2, shrink_to=None):
    """Quadratischer Ausschnitt um die Ampel (Seite = 1.3 x laengere Kante), auf 64x64.
    shrink_to: Breite in px, auf die der Ausschnitt vorher verkleinert wird (Unschaerfe angleichen)."""
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    s = max(x2 - x1, y2 - y1) * 1.3 / 2
    c = im.crop((int(cx - s), int(cy - s), int(cx + s), int(cy + s)))
    if shrink_to and shrink_to < c.width:
        c = c.resize((max(2, int(shrink_to)), max(2, int(shrink_to))), Image.BILINEAR)
    return c.resize((CROP_PX, CROP_PX), Image.BILINEAR)


def lamp_center(im: Image.Image, x1, y1, x2, y2):
    """Mittelpunkt der leuchtenden Lampe im Kasten: Zeilenband (Hoehe = Kastenbreite) mit der
    hoechsten 'Leuchtkraft' V*(0.3+0.7*S), nur mittlere Haelfte der Spalten. None, wenn nichts leuchtet."""
    import numpy as np
    w = max(1.0, x2 - x1)
    box = im.crop((int(x1), int(y1), int(round(x2)), int(round(y2)))).convert("HSV")
    a = np.asarray(box, dtype=np.float32) / 255.0
    if a.size == 0:
        return None
    s, v = a[..., 1], a[..., 2]
    score = v * (0.3 + 0.7 * s)
    cw = a.shape[1]; score = score[:, cw // 4: max(cw // 4 + 1, 3 * cw // 4)]
    rows = score.mean(axis=1)
    k = max(1, int(round(w)))
    if len(rows) > k:
        rows = np.convolve(rows, np.ones(k) / k, mode="valid"); off = k / 2
    else:
        off = len(rows) / 2; rows = np.array([rows.mean()])
    j = int(rows.argmax())
    full = score.mean(axis=1)
    # leuchtet etwas deutlich heller als der Rest des Kastens?
    if rows[j] < 0.10 or rows[j] < 1.4 * float(np.median(full)):
        return None
    return (x1 + x2) / 2, y1 + j + off


def crop_lamp(im: Image.Image, x1, y1, x2, y2, shrink_to=None):
    """Nur die leuchtende Lampe (Quadrat 1.15 x Kastenbreite), in Graustufen (Form statt Farbe), 64x64.
    None, wenn keine leuchtende Lampe gefunden wird (z. B. Ampel aus)."""
    c = lamp_center(im, x1, y1, x2, y2)
    if c is None:
        return None
    cx, cy = c; s = (x2 - x1) * 1.15 / 2
    cr = im.crop((int(cx - s), int(cy - s), int(cx + s), int(cy + s)))
    if shrink_to and shrink_to < cr.width:
        cr = cr.resize((max(2, int(shrink_to)), max(2, int(shrink_to))), Image.BILINEAR)
    return cr.convert("L").resize((CROP_PX, CROP_PX), Image.BILINEAR).convert("RGB")
