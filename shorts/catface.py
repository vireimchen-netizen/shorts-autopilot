"""Realistisch gemalter Katzenkopf (rote Tigerkatze) für die Kugel-Musik.

Der Kopf (Fell aus tausenden Haar-Strichen, Tabby-Streifen, Licht von oben links, weiche Fellkante) wird einmal
vorberechnet. Pro Bild kommen nur Augen (Iris mit Schlitzpupille, folgt dem Ziel, Blinzeln, Zukneifen), Maul
(singt mit Zunge) und eine leichte Kopfneigung dazu – schnell genug für 60 fps.
Alles in doppelter Auflösung gezeichnet und dann verkleinert (glatte Kanten).
"""
from __future__ import annotations

import math

import cv2
import numpy as np

K = 2  # Überabtastung

FURS = {  # Grundfarbe, Streifen, Creme (BGR)
    "ginger": ((58, 128, 214), (28, 72, 150), (178, 212, 242)),
    "grey": ((150, 150, 152), (80, 80, 84), (222, 225, 230)),
    "brown": ((70, 100, 135), (30, 45, 65), (170, 196, 220)),
}
IRIS = {  # innen, außen (BGR)
    "green": ((40, 175, 225), (70, 175, 95)),
    "amber": ((30, 150, 240), (20, 110, 200)),
    "blue": ((230, 200, 140), (170, 120, 60)),
}


def _smooth_mask(m, r):
    m = cv2.GaussianBlur(m.astype(np.float32), (0, 0), r)
    return (m > 0.5).astype(np.uint8)


class Cat:
    def __init__(self, s, fur="ginger", eyes="green", seed=0):
        self.s = s
        self.u = u = s * K
        self.N = N = int(2.9 * u) // 2 * 2
        self.C = np.array([N / 2, N * 0.56])
        self.rng = np.random.default_rng(seed)
        self.base_c, self.dark_c, self.cream_c = (np.array(c, np.float32) for c in FURS.get(fur, FURS["ginger"]))
        self.iris_c = IRIS.get(eyes, IRIS["green"])
        self.eyes = [(-0.37, -0.06, 1), (0.37, -0.06, -1)]  # x, y, Seite (für Neigung)
        self.ea, self.eb, self.tilt = 0.215, 0.165, 9.0  # halbe Augenbreite/-höhe, Schrägstellung (Grad)
        self.tilt_now = 0.0
        self._build()

    # ------------------------------------------------------------ Hilfen
    def P(self, x, y):
        return (self.C[0] + x * self.u, self.C[1] + y * self.u)

    def pts(self, xy):
        return np.array([self.P(x, y) for x, y in xy], np.float32)

    def _almond(self, ex, ey, side, open_=1.0, n=40):
        """Augenumriss (mandelförmig, außen höher), oben ggf. vom Lid abgeschnitten. Pixelpunkte."""
        a, b = self.ea, self.eb
        t = np.linspace(0, 2 * np.pi, n, endpoint=False)
        x = a * np.cos(t)
        y = np.where(np.sin(t) < 0, -b * np.abs(np.sin(t)) ** 0.85, b * 0.82 * np.abs(np.sin(t)) ** 0.9)
        lid = -b + (1 - open_) * b * 1.78
        y = np.maximum(y, lid)
        xr = x
        yr = y + x * side * math.tan(math.radians(self.tilt))  # außen höher
        return self.pts(np.stack([ex + xr, ey + yr], 1)).astype(np.int32)

    # ------------------------------------------------------------ einmalig: Kopf
    def _build(self):
        N, u, rng = self.N, self.u, self.rng
        yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
        X, Y = (xx - self.C[0]) / u, (yy - self.C[1]) / u

        # Form: Schädel + Wangen + Ohren, Ecken gerundet
        m = np.zeros((N, N), np.uint8)
        cv2.ellipse(m, tuple(int(v) for v in self.P(0, -0.06)), (int(0.9 * u), int(0.78 * u)), 0, 0, 360, 1, -1)
        cv2.ellipse(m, tuple(int(v) for v in self.P(0, 0.17)), (int(1.0 * u), int(0.6 * u)), 0, 0, 360, 1, -1)
        self.ears = []
        for sx in (-1, 1):
            tri = [(sx * 0.9, -0.28), (sx * 0.74, -1.22), (sx * 0.16, -0.74)]
            self.ears.append(tri)
            cv2.fillPoly(m, [self.pts(tri).astype(np.int32)], 1)
        m = _smooth_mask(m, 0.05 * u)
        self.mask = m

        # Farbe: Grundton, Tabby-Streifen, Creme an Maul/Kinn
        wd = np.clip((-Y - 0.22) / 0.2, 0, 1) * np.clip(1 - np.abs(X) / 0.5, 0, 1) \
            * np.clip((0.5 + 0.5 * np.cos(X * np.pi / 0.115) - 0.5) * 3, 0, 1) * 0.85
        cheek = np.clip((np.abs(X) - 0.52) / 0.15, 0, 1) * np.clip(1 - np.abs(Y - 0.12) / 0.26, 0, 1)
        wd += cheek * np.clip((0.5 + 0.5 * np.cos((Y - 0.28 * np.abs(X)) * np.pi / 0.085) - 0.45) * 3, 0, 1) * 0.75
        wd += np.clip(-Y - 0.45, 0, 0.35)
        wd = np.clip(wd, 0, 1)[..., None]
        e = (X / 0.5) ** 2 + ((Y - 0.4) / 0.36) ** 2
        wc = np.clip(1.25 - e, 0, 1)[..., None]
        eyes_light = sum(np.clip(1.2 - (((X - ex) / 0.3) ** 2 + ((Y - ey) / 0.24) ** 2), 0, 1) for ex, ey, _ in self.eyes)
        wc = np.maximum(wc, (eyes_light * 0.45)[..., None])
        col = self.base_c * (1 - wd) + self.dark_c * wd
        col = col * (1 - wc) + self.cream_c * wc

        # Licht (Kugel-Normalen, Licht von oben links) + Umgebungsverdeckung am Rand
        nx, ny = X / 0.95, (Y - 0.05) / 0.85
        nz = np.sqrt(np.clip(1 - nx ** 2 - ny ** 2, 0.02, 1))
        ln = np.sqrt(nx ** 2 + ny ** 2 + nz ** 2)
        d = (-0.35 * nx - 0.55 * ny + 0.76 * nz) / ln
        shade = 0.5 + 0.62 * np.clip(d, 0, 1)
        dist = cv2.distanceTransform(m, cv2.DIST_L2, 5)
        shade *= 0.72 + 0.28 * np.clip(dist / (0.14 * u), 0, 1)
        col = col * shade[..., None]

        # Innenohren
        for tri in self.ears:
            cx = sum(p[0] for p in tri) / 3
            cy = sum(p[1] for p in tri) / 3 + 0.05
            inner = [(cx + (px - cx) * 0.62, cy + (py - cy) * 0.62) for px, py in tri]
            em = np.zeros((N, N), np.uint8)
            cv2.fillPoly(em, [self.pts(inner).astype(np.int32)], 1)
            em = cv2.GaussianBlur(em.astype(np.float32), (0, 0), 0.03 * u)[..., None]
            depth = np.clip((Y + 0.75) / 0.45, 0, 1)[..., None]  # unten dunkler
            pink = np.array((135, 125, 215), np.float32) * (1 - 0.4 * depth)
            col = col * (1 - em) + pink * em

        img = np.clip(col, 0, 255).astype(np.uint8)
        alpha = m * 255

        # Fell: Haar-Striche entlang eines Fließfelds (von der Nase nach außen)
        nose = np.array([0.0, 0.2])
        ys, xs = np.nonzero(m)
        k = min(len(xs), int(16000 * (u / 300) ** 2))
        sel = rng.choice(len(xs), k, replace=False)
        src = img.copy()
        for i in sel:
            px, py = xs[i], ys[i]
            p = np.array([(px - self.C[0]) / u, (py - self.C[1]) / u])
            v = p - nose
            if p[1] < -0.55 and abs(p[0]) > 0.3:  # Ohren: Haare nach oben
                v = np.array([0.15 * np.sign(p[0]), -1.0])
            v = v / (np.linalg.norm(v) + 1e-6)
            v = v + rng.normal(0, 0.25, 2)
            v = v / (np.linalg.norm(v) + 1e-6)
            L = rng.uniform(0.035, 0.085) * u
            c = src[py, px].astype(np.float32) * rng.uniform(0.82, 1.18)
            q = (int(px + v[0] * L), int(py + v[1] * L))
            cv2.line(img, (int(px), int(py)), q, tuple(float(x) for x in np.clip(c, 0, 255)),
                     1 + int(rng.random() < 0.4), cv2.LINE_AA)
        # weiche Fellkante: Haare ragen über den Umriss
        cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        edge = max(cnts, key=len)[:, 0, :]
        for j in rng.choice(len(edge), min(len(edge), int(2600 * u / 300)), replace=True):
            px, py = edge[j]
            p = np.array([(px - self.C[0]) / u, (py - self.C[1]) / u])
            v = p - np.array([0, 0.05])
            v = v / (np.linalg.norm(v) + 1e-6) + rng.normal(0, 0.3, 2)
            v = v / (np.linalg.norm(v) + 1e-6)
            L = rng.uniform(0.03, 0.08) * u
            a = (int(px - v[0] * 0.02 * u), int(py - v[1] * 0.02 * u))
            b = (int(px + v[0] * L), int(py + v[1] * L))
            c = src[min(N - 1, max(0, a[1])), min(N - 1, max(0, a[0]))].astype(np.float32) * rng.uniform(0.85, 1.15)
            cv2.line(img, a, b, tuple(float(x) for x in np.clip(c, 0, 255)), 1, cv2.LINE_AA)
            cv2.line(alpha, a, b, 230, 1, cv2.LINE_AA)
        # Ohr-Innenhaare (hell, halbtransparent)
        hair = img.copy()
        for tri in self.ears:
            bx, by = (tri[0][0] + tri[2][0]) / 2, (tri[0][1] + tri[2][1]) / 2
            for _ in range(int(55 * u / 300)):
                t0 = rng.uniform(-0.2, 0.2)
                a = self.P(bx + t0, by - 0.02)
                b = self.P(bx + t0 * 0.4 + (tri[1][0] - bx) * rng.uniform(0.25, 0.6),
                           by + (tri[1][1] - by) * rng.uniform(0.3, 0.65))
                cv2.line(hair, tuple(int(v) for v in a), tuple(int(v) for v in b), (205, 215, 240), 1, cv2.LINE_AA)
        img = cv2.addWeighted(img, 0.55, hair, 0.45, 0)

        img = cv2.GaussianBlur(img, (0, 0), 0.5)
        self.base = img
        self.alpha = alpha
        self.shadow = cv2.GaussianBlur(alpha.astype(np.float32) / 255, (0, 0), 0.08 * u)
        edge_f = alpha.astype(np.float32) / 255 - cv2.erode(alpha, np.ones((5, 5), np.uint8),
                                                             iterations=int(0.012 * u) + 1).astype(np.float32) / 255
        self.rim = cv2.GaussianBlur(np.clip(edge_f, 0, 1), (0, 0), 0.01 * u)
        self.rim *= np.clip((-X * 0.4 + Y * 0.6 + 0.3), 0, 1)  # Gegenlicht unten/rechts
        self.lid_col = [tuple(float(v) for v in img[int(self.P(ex, ey - 0.2)[1]), int(self.P(ex, ey - 0.2)[0])])
                        for ex, ey, _ in self.eyes]
        self._build_top()
        self._build_iris()

    def _build_top(self):
        """Obere Ebene: Maul-Polster, Nase, Mundlinie, Schnurrhaare (liegt über dem Maul)."""
        N, u, rng = self.N, self.u, self.rng
        top = np.zeros((N, N, 3), np.uint8)
        a = np.zeros((N, N), np.uint8)
        pm = np.zeros((N, N), np.uint8)
        for sx in (-1, 1):
            cv2.ellipse(pm, tuple(int(v) for v in self.P(sx * 0.105, 0.305)), (int(0.135 * u), int(0.095 * u)),
                        sx * 8, 0, 360, 1, -1, cv2.LINE_AA)
        cream = self.cream_c
        yy = np.arange(N, dtype=np.float32)[:, None]
        grad = np.clip(1.08 - (yy - self.P(0, 0.22)[1]) / (0.25 * u) * 0.25, 0.75, 1.08)
        top[:] = np.clip(cream[None, None, :] * grad[..., None], 0, 255).astype(np.uint8)
        ys, xs = np.nonzero(pm)
        for i in rng.choice(len(xs), min(len(xs), int(2500 * (u / 300) ** 2)), replace=False):
            px, py = xs[i], ys[i]
            v = np.array([np.sign(px - self.C[0]) * 1.0, 0.35]) + rng.normal(0, 0.3, 2)
            v /= np.linalg.norm(v) + 1e-6
            L = rng.uniform(0.025, 0.05) * u
            c = top[py, px].astype(np.float32) * rng.uniform(0.85, 1.12)
            cv2.line(top, (int(px), int(py)), (int(px + v[0] * L), int(py + v[1] * L)),
                     tuple(float(x) for x in np.clip(c, 0, 255)), 1, cv2.LINE_AA)
        a = (pm * 255).astype(np.uint8)
        a = cv2.GaussianBlur(a, (0, 0), 0.008 * u)
        # Schnurrhaar-Punkte
        for sx in (-1, 1):
            for r in range(3):
                for k in range(4):
                    p = self.P(sx * (0.07 + 0.045 * k + 0.015 * r), 0.275 + 0.035 * r)
                    cv2.circle(top, (int(p[0]), int(p[1])), max(1, int(0.008 * u)), (95, 105, 125), -1, cv2.LINE_AA)
        # Nase (rosa, abgerundetes Dreieck) + Glanz
        nose = self.pts([(-0.095, 0.155), (0.095, 0.155), (0.0, 0.245)]).astype(np.int32)
        nm = np.zeros((N, N), np.uint8)
        cv2.fillPoly(nm, [nose], 255, cv2.LINE_AA)
        nm = cv2.dilate(nm, np.ones((3, 3), np.uint8), iterations=int(0.012 * u))
        nm = cv2.GaussianBlur(nm, (0, 0), 0.01 * u)
        nf = (nm.astype(np.float32) / 255)[..., None]
        ny0 = self.P(0, 0.15)[1]
        ng = np.clip((yy - ny0) / (0.1 * u), 0, 1)[..., None]
        nose_col = np.array((150, 135, 220), np.float32) * (1 - 0.35 * ng)
        top = (top * (1 - nf) + nose_col * nf).astype(np.uint8)
        a = np.maximum(a, nm)
        h = self.P(-0.03, 0.175)
        cv2.ellipse(top, (int(h[0]), int(h[1])), (int(0.03 * u), int(0.012 * u)), -10, 0, 360, (235, 225, 250), -1,
                    cv2.LINE_AA)
        dark = (45, 40, 70)
        lw = max(2, int(0.012 * u))
        p0, p1 = self.P(0, 0.235), self.P(0, 0.3)
        cv2.line(top, tuple(int(v) for v in p0), tuple(int(v) for v in p1), dark, lw, cv2.LINE_AA)
        cv2.line(a, tuple(int(v) for v in p0), tuple(int(v) for v in p1), 255, lw, cv2.LINE_AA)
        for sx in (-1, 1):
            curve = self.pts([(sx * t, 0.3 + 0.06 * math.sin(t / 0.14 * math.pi * 0.9)) for t in np.linspace(0, 0.14, 8)])
            cv2.polylines(top, [curve.astype(np.int32)], False, dark, lw, cv2.LINE_AA)
            cv2.polylines(a, [curve.astype(np.int32)], False, 255, lw, cv2.LINE_AA)
        # Schnurrhaare: lang, leicht gebogen, halbtransparent
        wl = np.zeros((N, N), np.uint8)
        for sx in (-1, 1):
            for k in range(4):
                y0 = 0.28 + 0.035 * k
                end = (sx * rng.uniform(1.15, 1.35), y0 - 0.12 + 0.11 * k + rng.uniform(-0.03, 0.03))
                ctrl = (sx * 0.65, y0 - 0.06 + 0.03 * k)
                pts = [((1 - t) ** 2 * sx * 0.2 + 2 * (1 - t) * t * ctrl[0] + t * t * end[0],
                        (1 - t) ** 2 * y0 + 2 * (1 - t) * t * ctrl[1] + t * t * end[1]) for t in np.linspace(0, 1, 24)]
                cv2.polylines(wl, [self.pts(pts).astype(np.int32)], False, 255, max(1, int(0.006 * u)), cv2.LINE_AA)
            for k in range(3):  # über den Augen
                ex = sx * (0.3 + 0.07 * k)
                pts = [(ex + sx * 0.25 * t, -0.27 - 0.35 * t + 0.12 * t * t) for t in np.linspace(0, 1, 12)]
                cv2.polylines(wl, [self.pts(pts).astype(np.int32)], False, 200, max(1, int(0.004 * u)), cv2.LINE_AA)
        wf = (wl.astype(np.float32) / 255 * 0.85)[..., None]
        top = (top * (1 - wf) + np.array((245, 245, 248), np.float32) * wf).astype(np.uint8)
        a = np.maximum(a, (wf[..., 0] * 255).astype(np.uint8))
        ys, xs = np.nonzero(a)
        self.top_box = (ys.min(), ys.max() + 1, xs.min(), xs.max() + 1)
        y0, y1, x0, x1 = self.top_box
        self.top = top[y0:y1, x0:x1].astype(np.float32)
        self.top_a = (a[y0:y1, x0:x1].astype(np.float32) / 255)[..., None]

    def _build_iris(self):
        u = self.u
        ri = int(self.ea * 0.95 * u)
        n = 2 * ri + 1
        yy, xx = np.mgrid[0:n, 0:n].astype(np.float32) - ri
        r = np.sqrt(xx ** 2 + yy ** 2) / ri
        th = np.arctan2(yy, xx)
        inner, outer = (np.array(c, np.float32) for c in self.iris_c)
        t = np.clip((r - 0.15) / 0.8, 0, 1)[..., None]
        col = inner * (1 - t) + outer * t
        streak = sum(np.sin(th * f + self.rng.uniform(0, 6)) * w for f, w in ((23, .5), (41, .35), (67, .25), (97, .2)))
        col *= (1 + 0.09 * streak * np.clip(r, 0.2, 1))[..., None]
        ring = np.clip((r - 0.82) / 0.18, 0, 1)[..., None]
        col = col * (1 - ring * 0.75)
        self.ri = ri
        self.iris = np.clip(col, 0, 255).astype(np.uint8)
        self.iris_m = (r <= 1.0).astype(np.float32)

    # ------------------------------------------------------------ pro Bild
    def _eye(self, img, k, look, open_, pupil):
        ex, ey, side = self.eyes[k]
        u = self.u
        poly = self._almond(ex, ey, side, open_)
        x0, y0 = poly.min(0) - 6
        x1, y1 = poly.max(0) + 6
        if open_ < 0.12:  # geschlossen: dunkle Lidlinie, leicht nach unten gebogen
            pts = self.pts([(ex + t * self.ea, ey + 0.02 + 0.05 * (1 - (t * t))) for t in np.linspace(-1, 1, 16)])
            pts[:, 1] += (pts[:, 0] - self.P(ex, 0)[0]) * side * math.tan(math.radians(self.tilt))
            cv2.polylines(img, [pts.astype(np.int32)], False, (30, 25, 35), max(3, int(0.022 * u)), cv2.LINE_AA)
            return
        h, w = y1 - y0, x1 - x0
        m = np.zeros((h, w), np.uint8)
        cv2.fillPoly(m, [poly - (x0, y0)], 255, cv2.LINE_AA)
        mf = (m.astype(np.float32) / 255)[..., None]
        patch = np.zeros((h, w, 3), np.float32)
        patch[:] = (25, 30, 30)
        cx, cy = self.P(ex, ey)
        ix = int(cx + look[0] * self.ea * 0.32 * u - x0)
        iy = int(cy + look[1] * self.eb * 0.25 * u - y0 + 0.02 * u)
        ri = self.ri
        ya, yb = max(0, iy - ri), min(h, iy + ri + 1)
        xa, xb = max(0, ix - ri), min(w, ix + ri + 1)
        if ya < yb and xa < xb:
            sub = self.iris[ya - iy + ri:yb - iy + ri, xa - ix + ri:xb - ix + ri].astype(np.float32)
            sm = self.iris_m[ya - iy + ri:yb - iy + ri, xa - ix + ri:xb - ix + ri][..., None]
            patch[ya:yb, xa:xb] = patch[ya:yb, xa:xb] * (1 - sm) + sub * sm
        pupil_c = (8, 8, 10)
        cv2.ellipse(patch, (ix, iy), (max(2, int(ri * pupil)), int(ri * 0.86)), 0, 0, 360, pupil_c, -1, cv2.LINE_AA)
        # Lidschatten oben
        lid_top = poly[:, 1].min() - y0
        g = np.clip((np.arange(h, dtype=np.float32) - lid_top) / (0.09 * u), 0, 1)[:, None, None]
        patch *= 0.55 + 0.45 * g
        # Glanzlichter (bleiben fest wie eine Spiegelung)
        hx, hy = int(cx - x0 - 0.06 * u), int(cy - y0 - 0.055 * u)
        glint = np.zeros((h, w), np.float32)
        cv2.ellipse(glint, (hx, hy), (int(0.035 * u), int(0.028 * u)), -20, 0, 360, 1.0, -1, cv2.LINE_AA)
        cv2.circle(glint, (int(cx - x0 + 0.06 * u), int(cy - y0 + 0.05 * u)), max(2, int(0.012 * u)), 0.7, -1,
                   cv2.LINE_AA)
        glint = cv2.GaussianBlur(glint, (0, 0), 0.004 * u + 0.5)[..., None]
        patch = patch * (1 - glint * 0.9) + 255 * glint * 0.9
        roi = img[y0:y1, x0:x1].astype(np.float32)
        img[y0:y1, x0:x1] = np.clip(roi * (1 - mf) + patch * mf, 0, 255).astype(np.uint8)
        cv2.polylines(img, [poly], True, (25, 22, 30), max(3, int(0.018 * u)), cv2.LINE_AA)

    def _jaw(self, img, alpha, m):
        """Unterkiefer klappt nach unten: Kinnbereich wird weich nach unten verschoben (mit Fellkante)."""
        if m < 0.04:
            return
        u = self.u
        jd = 0.22 * m * u
        y0, y1 = int(self.P(0, 0.3)[1]), min(self.N, int(self.P(0, 0.95)[1]))
        x0, x1 = int(self.P(-0.42, 0)[0]), int(self.P(0.42, 0)[0])
        if not hasattr(self, "_jaw_w"):
            hh, ww = y1 - y0, x1 - x0
            yy, xx = np.mgrid[0:hh, 0:ww].astype(np.float32)
            cx, cy = ww / 2, self.P(0, 0.5)[1] - y0
            e = ((xx - cx) / (0.3 * u)) ** 2 + ((yy - cy) / (0.32 * u)) ** 2
            wgt = np.exp(-e * 1.6)  # glatt, ohne Kanten (sonst Streifen im Fell)
            wgt *= np.clip((yy - (self.P(0, 0.33)[1] - y0)) / (0.06 * u), 0, 1)  # oberhalb des Mauls fest
            self._jaw_w = cv2.GaussianBlur(wgt.astype(np.float32), (0, 0), 0.03 * u)  # wie stark jeder Punkt mitgeht
            self._jaw_y, self._jaw_x = yy, xx
        w = self._jaw_w
        mapy = (self._jaw_y - jd * w).astype(np.float32)
        mapx = self._jaw_x.astype(np.float32)
        img[y0:y1, x0:x1] = cv2.remap(img[y0:y1, x0:x1].copy(), mapx, mapy, cv2.INTER_LINEAR,
                                      borderMode=cv2.BORDER_REPLICATE)
        alpha[y0:y1, x0:x1] = cv2.remap(alpha[y0:y1, x0:x1].copy(), mapx, mapy, cv2.INTER_LINEAR,
                                        borderMode=cv2.BORDER_REPLICATE)

    def _mouth(self, img, m):
        """Offenes Maul: dunkler Rachen mit Verlauf, Zunge, Eckzähne oben, kleine Schneidezähne unten, Lippenrand."""
        if m < 0.06:
            return
        u = self.u
        jd = 0.22 * m
        top, bot = 0.3, 0.37 + jd
        w = 0.11 + 0.05 * m
        cx = self.P(0, 0)[0]
        ys = np.linspace(0, 1, 24)
        right = [(w * math.sin(math.pi * (0.15 + 0.85 * s) / 2 + 0.3) * (1 - 0.35 * s * s), top + (bot - top) * s)
                 for s in ys]
        poly = self.pts(right + [(-x, y) for x, y in reversed(right)]).astype(np.int32)
        h0, h1 = int(self.P(0, top)[1]) - 2, int(self.P(0, bot)[1]) + 4
        x0, x1 = int(cx - (w + 0.05) * u), int(cx + (w + 0.05) * u)
        mk = np.zeros(img.shape[:2], np.uint8)
        cv2.fillPoly(mk, [poly], 255, cv2.LINE_AA)
        sub = mk[h0:h1, x0:x1].astype(np.float32)[..., None] / 255
        g = np.linspace(0, 1, h1 - h0, dtype=np.float32)[:, None, None]
        throat = np.array((22, 12, 38), np.float32) * (1 - g) + np.array((62, 42, 110), np.float32) * g
        roi = img[h0:h1, x0:x1].astype(np.float32)
        img[h0:h1, x0:x1] = (roi * (1 - sub) + throat * sub).astype(np.uint8)
        # Zunge (unten, mit Mittelfurche und Glanz)
        tc = self.P(0, bot - 0.012)
        tax, tay = int(w * 0.6 * u), int((0.018 + 0.04 * m) * u)
        tongue = np.zeros_like(mk)
        cv2.ellipse(tongue, (int(tc[0]), int(tc[1])), (tax, tay), 0, 0, 360, 255, -1, cv2.LINE_AA)
        tongue = cv2.bitwise_and(tongue, mk)
        tf = tongue[h0:h1, x0:x1].astype(np.float32)[..., None] / 255
        tcol = np.array((115, 105, 215), np.float32) * (0.8 + 0.25 * g)
        roi = img[h0:h1, x0:x1].astype(np.float32)
        img[h0:h1, x0:x1] = (roi * (1 - tf) + tcol * tf).astype(np.uint8)
        cv2.line(img, (int(tc[0]), int(tc[1] - tay * 0.6)), (int(tc[0]), int(tc[1] + tay * 0.3)), (90, 80, 175),
                 max(1, int(0.006 * u)), cv2.LINE_AA)
        cv2.ellipse(img, (int(tc[0] - tax * 0.35), int(tc[1] - tay * 0.35)), (max(1, tax // 5), max(1, tay // 6)),
                    -15, 0, 360, (175, 170, 245), -1, cv2.LINE_AA)
        # Eckzähne oben (unter den Lippenpolstern hervor), kleine Zähne unten
        for sx in (-1, 1):
            p = self.P(sx * w * 0.55, top + 0.085)
            L = (0.03 + 0.03 * m) * u
            tooth = np.array([[p[0] - 0.014 * u, p[1]], [p[0] + 0.014 * u, p[1]], [p[0] + sx * 0.003 * u, p[1] + L]],
                             np.int32)
            cv2.fillPoly(img, [tooth], (232, 238, 242), cv2.LINE_AA)
            for k in range(3):
                q = self.P(sx * (0.012 + 0.018 * k) * (0.8 + m * 0.4), bot - 0.012)
                cv2.circle(img, (int(q[0]), int(q[1])), max(1, int(0.007 * u)), (220, 228, 235), -1, cv2.LINE_AA)
        cv2.polylines(img, [poly], True, (40, 32, 52), max(2, int(0.009 * u)), cv2.LINE_AA)

    def draw(self, frame, x, y, target, mouth=0.0, ouch=0.0, blink=1.0, rim=(255, 255, 255), spin=0.0):
        """Katze mit Mittelpunkt (x, y) in frame (BGR, uint8) zeichnen; Augen schauen zu target."""
        N = self.N
        y = y + 0.06 * self.s * ouch
        d = np.array(target, float) - (x, y)
        dist = np.linalg.norm(d)
        look = d / max(dist, 1e-6) * min(1.0, dist / (self.s * 2.5))
        self.tilt_now += (np.clip(look[0], -1, 1) * 5 - self.tilt_now) * 0.06  # Kopf neigt sich sanft zur Kugel
        img = self.base.copy()
        alpha = self.alpha.copy()
        self._jaw(img, alpha, mouth)
        self._mouth(img, mouth)
        y0, y1, x0, x1 = self.top_box
        roi = img[y0:y1, x0:x1].astype(np.float32)
        img[y0:y1, x0:x1] = (roi * (1 - self.top_a) + self.top * self.top_a).astype(np.uint8)
        open_ = 0.0 if ouch > 0.35 else blink
        for k in range(2):
            self._eye(img, k, look, open_, 0.16 + 0.16 * mouth)
        # Randlicht in Ringfarbe
        rimc = np.array(rim, np.float32)
        img = np.clip(img + self.rim[..., None] * rimc * 0.45, 0, 255).astype(np.uint8)
        rgba = np.dstack([img, alpha])
        M = cv2.getRotationMatrix2D(tuple(self.C), self.tilt_now - 3 * ouch * math.sin(ouch * 9) + spin, 1.0)
        rgba = cv2.warpAffine(rgba, M, (N, N), flags=cv2.INTER_LINEAR, borderValue=0)
        rgba = cv2.resize(rgba, (N // K, N // K), interpolation=cv2.INTER_AREA)
        sh = cv2.resize(self.shadow, (N // K, N // K), interpolation=cv2.INTER_AREA)
        cx, cy = self.C / K
        ox, oy = int(round(x - cx)), int(round(y - cy))
        H, W = frame.shape[:2]
        # Schatten (leicht versetzt) und Katze
        for layer, dx, dy in ((None, 0, int(0.1 * self.s)), (rgba, 0, 0)):
            fx0, fy0 = ox + dx, oy + dy
            fx1, fy1 = fx0 + N // K, fy0 + N // K
            cx0, cy0, cx1, cy1 = max(0, fx0), max(0, fy0), min(W, fx1), min(H, fy1)
            if cx0 >= cx1 or cy0 >= cy1:
                continue
            reg = frame[cy0:cy1, cx0:cx1].astype(np.float32)
            if layer is None:
                a = sh[cy0 - fy0:cy1 - fy0, cx0 - fx0:cx1 - fx0][..., None] * 0.45
                frame[cy0:cy1, cx0:cx1] = (reg * (1 - a)).astype(np.uint8)
            else:
                part = layer[cy0 - fy0:cy1 - fy0, cx0 - fx0:cx1 - fx0].astype(np.float32)
                a = part[..., 3:4] / 255
                frame[cy0:cy1, cx0:cx1] = (reg * (1 - a) + part[..., :3] * a).astype(np.uint8)
        return frame
