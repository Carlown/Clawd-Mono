"""CJK ideographs for Clawd Mono, written with the same pen as the Latin.

Skeletons come from Make Me a Hanzi's stroke medians (derived from Arphic PL
KaitiM GB / UKai, Arphic Public License).  For each stroke we
  1. drop the kaiti entry/exit ticks (tiny pen-landing hooks),
  2. re-extend both ends by ray-casting against the original stroke outline,
     so that the round pen tip lands exactly where the brush stroke ended
     (depends on the master's pen radius -> outer extents stay constant),
  3. split at real corners (zhe) and over-tight turns, smooth the rest with
     a chord-scaled Catmull-Rom spline,
  4. draw with the Latin pen, with optical relief for dense characters.
"""
import json
import math
import os
import re
import numpy as np
from glyphlib import Sk

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(os.path.dirname(HERE), 'data', 'mmah', 'graphics.txt')

ADV = 1100
SCALE = 0.995          # Slightly enlarge the ink within the unchanged 1100-unit cell.
CX, CY = 550, 352      # where MMAH's em centre (512, 388) lands
CORNER_DEG = 54
TIGHT_R = 44           # MMAH units: turns tighter than this become corners

_DATA = None


def data():
    global _DATA
    if _DATA is None:
        _DATA = {}
        with open(DATA_PATH, encoding='utf-8') as f:
            for line in f:
                d = json.loads(line)
                _DATA[d['character']] = d
    return _DATA


# ------------------------------------------------------------------ svg outline
_tok = re.compile(r'[MLQCZ]|-?\d+(?:\.\d+)?')


def parse_outline(path, steps=6):
    toks = _tok.findall(path)
    pts = []
    i = 0
    cur = None
    start = None
    while i < len(toks):
        t = toks[i]
        i += 1
        if t == 'M':
            cur = np.array([float(toks[i]), float(toks[i + 1])])
            i += 2
            start = cur
            pts.append(cur)
        elif t == 'L':
            cur = np.array([float(toks[i]), float(toks[i + 1])])
            i += 2
            pts.append(cur)
        elif t == 'Q':
            c1 = np.array([float(toks[i]), float(toks[i + 1])])
            p = np.array([float(toks[i + 2]), float(toks[i + 3])])
            i += 4
            for k in range(1, steps + 1):
                u = k / steps
                pts.append((1 - u) ** 2 * cur + 2 * u * (1 - u) * c1 + u * u * p)
            cur = p
        elif t == 'C':
            c1 = np.array([float(toks[i]), float(toks[i + 1])])
            c2 = np.array([float(toks[i + 2]), float(toks[i + 3])])
            p = np.array([float(toks[i + 4]), float(toks[i + 5])])
            i += 6
            for k in range(1, steps + 1):
                u = k / steps
                pts.append((1 - u) ** 3 * cur + 3 * u * (1 - u) ** 2 * c1 + 3 * u * u * (1 - u) * c2 + u ** 3 * p)
            cur = p
        elif t == 'Z':
            pass
    return np.array(pts)


_OUT = {}


def _outline_cached(ch, path):
    k = (ch, path)
    if k not in _OUT:
        if len(_OUT) > 4000:
            _OUT.clear()
        _OUT[k] = parse_outline(path)
    return _OUT[k]


def point_in_poly(p, poly):
    x, y = p
    xs, ys = poly[:, 0], poly[:, 1]
    xj, yj = np.roll(xs, 1), np.roll(ys, 1)
    cond = ((ys > y) != (yj > y))
    with np.errstate(divide='ignore', invalid='ignore'):
        xint = (xj - xs) * (y - ys) / (yj - ys) + xs
    return bool(np.sum(cond & (x < xint)) % 2)


def ray_exit(E, d, poly):
    """Distance along unit d from E to the polygon boundary (first hit)."""
    A = poly
    B = np.roll(poly, -1, axis=0)
    e = B - A
    # solve E + t d = A + s e
    den = d[0] * e[:, 1] - d[1] * e[:, 0]
    with np.errstate(divide='ignore', invalid='ignore'):
        w = A - E
        t = (w[:, 0] * e[:, 1] - w[:, 1] * e[:, 0]) / den
        s = (w[:, 0] * d[1] - w[:, 1] * d[0]) / den
    ok = (np.abs(den) > 1e-9) & (s >= 0) & (s <= 1) & (t > 1e-6)
    if not np.any(ok):
        return None
    return float(np.min(t[ok]))


# ------------------------------------------------------------------ cleanup
def _ang(v):
    return math.atan2(v[1], v[0])


def _turn(a, b):
    t = math.degrees(_ang(b) - _ang(a))
    return (t + 180) % 360 - 180


def clean(m):
    m = [np.array(p, float) for p in m]
    out = [m[0]]
    for p in m[1:]:
        if np.hypot(*(p - out[-1])) > 3:
            out.append(p)
    m = out
    if len(m) >= 3:
        d0, d1 = m[1] - m[0], m[2] - m[1]
        if np.hypot(*d0) < 42 and abs(_turn(d0, d1)) > 14:
            m = m[1:]
    if len(m) >= 3:
        d0, d1 = m[-2] - m[-3], m[-1] - m[-2]
        L = np.hypot(*d1)
        if L < 34 and abs(_turn(d0, d1)) > 18:
            m = m[:-1]
    return m


def split_corners(m):
    """Return list of index lists (pieces); corners shared between pieces."""
    n = len(m)
    cuts = [0]
    for i in range(1, n - 1):
        a, b = m[i] - m[i - 1], m[i + 1] - m[i]
        t = abs(_turn(a, b))
        corner = t > CORNER_DEG
        if not corner and t > 25:
            # circle through three points: tight turn?
            la, lb, lc = np.hypot(*a), np.hypot(*b), np.hypot(*(m[i + 1] - m[i - 1]))
            area = abs(a[0] * b[1] - a[1] * b[0]) / 2
            if area > 1e-6:
                R = la * lb * lc / (4 * area)
                corner = R < TIGHT_R
        if corner:
            cuts.append(i)
    cuts.append(n - 1)
    return [list(range(cuts[k], cuts[k + 1] + 1)) for k in range(len(cuts) - 1)]


def smooth_sk(pts):
    """Chord-scaled Catmull-Rom through pts -> Sk."""
    P = [np.asarray(p, float) for p in pts]
    n = len(P)
    sk = Sk(*P[0])
    if n == 2:
        return sk.L(*P[1])
    d = [P[i + 1] - P[i] for i in range(n - 1)]
    L = [max(np.hypot(*v), 1e-6) for v in d]
    u = [d[i] / L[i] for i in range(n - 1)]
    T = [None] * n
    for i in range(1, n - 1):
        v = u[i - 1] * L[i] + u[i] * L[i - 1]       # weight toward the shorter side
        T[i] = v / max(np.hypot(*v), 1e-9)
    # natural ends: reflect neighbour tangent about the end chord
    T[0] = 2 * np.dot(u[0], T[1]) * u[0] - T[1]
    T[-1] = 2 * np.dot(u[-1], T[-2]) * u[-1] - T[-2]
    for i in range(n - 1):
        h = L[i] / 3
        c1 = P[i] + T[i] * h
        c2 = P[i + 1] - T[i + 1] * h
        sk.C(c1[0], c1[1], c2[0], c2[1], P[i + 1][0], P[i + 1][1])
    return sk


def to_font(p):
    return np.array([(p[0] - 512) * SCALE + CX, (p[1] - 388) * SCALE + CY])


def strokes_for(ch, r_mmah):
    """(cleaned median, end-corrected median) pairs in MMAH units."""
    d = data()[ch]
    out = []
    for path, med in zip(d['strokes'], d['medians']):
        m = clean(med)
        if len(m) < 2:
            m = [np.array(med[0], float), np.array(med[-1], float)]
        poly = _outline_cached(ch, path)
        m0 = [p.copy() for p in m]
        m = [p.copy() for p in m]
        orig_len = sum(np.hypot(*(m[i + 1] - m[i])) for i in range(len(m) - 1))
        for end in (0, -1):
            E = m[end]
            nb = m[1] if end == 0 else m[-2]
            dvec = E - nb
            dl = np.hypot(*dvec)
            if dl < 1e-6:
                continue
            dvec = dvec / dl
            if not point_in_poly(E, poly):
                # pull inside first
                continue
            t = ray_exit(E, dvec, poly)
            if t is None:
                continue
            ext = t - r_mmah
            # never shrink a segment below 30% of its length
            ext = max(ext, -0.7 * dl)
            m[end] = E + dvec * ext
        out.append((m0, m))
    return out


def _thin(m, min_gap=26.0):
    """Drop interior points crowding their predecessor (keeps ends)."""
    out = [m[0]]
    for p in m[1:-1]:
        if np.hypot(*(p - out[-1])) >= min_gap:
            out.append(p)
    out.append(m[-1])
    return out


_DENS = {}
_LOCAL = {}
WC_REG, HC_REG = 78, 67
WC_XB, HC_XB = 138, 116
GAP_REG = 20.0         # minimum white counter gap preserved at Regular
GAP_XB = 28.0          # minimum white counter gap preserved at ExtraBold


def density_factor(ch):
    """1.0 for open characters, down to 0.2 for the densest: how much of the
    heavy master's extra stroke width this character can take."""
    if ch not in _DENS:
        t = 0.0
        for m in data()[ch]['medians']:
            m = np.array(m, float)
            t += float(np.sum(np.hypot(*np.diff(m, axis=0).T)))
        s = 860.0 ** 2 / max(t, 1.0)
        _DENS[ch] = min(1.0, max(0.2, (s - 105.0) / (190.0 - 105.0)))
    return _DENS[ch]


def _sample_piece_dense(ctrl, step=28.0):
    """Uniformly sample a quadratic B-spline control polygon in MMAH units."""
    P = [np.asarray(p, float) for p in ctrl]
    if len(P) == 2:
        L = float(np.hypot(*(P[1] - P[0])))
        n = max(2, int(math.ceil(L / step)))
        t = np.linspace(0.0, 1.0, n + 1)[:, None]
        return (1.0 - t) * P[0] + t * P[1]
    out = [P[0]]
    for i in range(1, len(P) - 1):
        a = P[0] if i == 1 else 0.5 * (P[i - 1] + P[i])
        b = P[-1] if i == len(P) - 2 else 0.5 * (P[i] + P[i + 1])
        chord = float(np.hypot(*(P[i] - a)) + np.hypot(*(b - P[i])))
        n = max(3, int(math.ceil(chord / step)))
        t = np.linspace(0.0, 1.0, n + 1)[1:, None]
        pts = (1.0 - t) ** 2 * a + 2.0 * t * (1.0 - t) * P[i] + t * t * b
        out.extend(pts)
    return np.asarray(out, float)


def local_relief(ch):
    """Per-piece optical relief combining global density, local Gaussian ink
    density, and facing parallel stroke clearance.

    Returns (factors, stroke_piece_indices) where factors[pid] = (k_reg, f_xb):
      - k_reg: Regular stroke-width multiplier (in [0.76, 1.0])
      - f_xb:  fraction of (ExtraBold - Regular) weight increase (in [0.08, 1.0])
    """
    cached = _LOCAL.get(ch)
    if cached is not None:
        return cached
    if len(_LOCAL) > 4000:
        _LOCAL.clear()

    d = data()[ch]
    pieces = []
    stroke_piece_indices = []
    for si, med in enumerate(d['medians']):
        m = clean(med)
        if len(m) < 2:
            m = [np.array(med[0], float), np.array(med[-1], float)]
        keep = _thin_idx(m)
        m0 = [m[i] for i in keep]
        sp = []
        for piece in split_corners(m0):
            ctrl0 = [m0[i] for i in piece]
            pts = _sample_piece_dense(ctrl0, step=28.0)
            diffs = np.diff(pts, axis=0)
            seg_lens = np.hypot(diffs[:, 0], diffs[:, 1])
            tot_len = float(np.sum(seg_lens))
            mids = 0.5 * (pts[:-1] + pts[1:])
            tans = diffs / np.maximum(seg_lens[:, None], 1e-9)
            cum = np.concatenate([[0.0], np.cumsum(seg_lens)])
            frac = 0.5 * (cum[:-1] + cum[1:]) / max(tot_len, 1e-6)
            pid = len(pieces)
            pieces.append((si, mids, tans, seg_lens, frac, tot_len))
            sp.append(pid)
        stroke_piece_indices.append(sp)

    if not pieces:
        res = ([], stroke_piece_indices)
        _LOCAL[ch] = res
        return res

    total_len = sum(pc[5] for pc in pieces)
    s_glob = 860.0 ** 2 / max(total_len, 1.0)
    f_glob = min(1.0, max(0.18, (s_glob - 105.0) / (190.0 - 105.0)))

    all_p = np.vstack([pc[1] for pc in pieces])
    all_t = np.vstack([pc[2] for pc in pieces])
    all_w = np.concatenate([pc[3] for pc in pieces])
    all_pid = np.concatenate([np.full(len(pc[1]), pid, dtype=np.int32) for pid, pc in enumerate(pieces)])
    all_sid = np.concatenate([np.full(len(pc[1]), pc[0], dtype=np.int32) for pc in pieces])
    all_frac = np.concatenate([pc[4] for pc in pieces])

    diff = all_p[None, :, :] - all_p[:, None, :]
    dist = np.hypot(diff[:, :, 0], diff[:, :, 1])

    # Local Gaussian stroke-length density (catches tight non-parallel clusters).
    loc_dens = np.exp(-0.5 * (dist / 150.0) ** 2) @ all_w

    # Facing parallel clearance between distinct pieces (ignores perpendicular
    # crossings, collinear strokes, and same-stroke tight bends).
    dot_t = np.abs(all_t @ all_t.T)
    inv_d = np.where(dist > 1e-6, 1.0 / np.maximum(dist, 1e-6), 0.0)
    ux = diff[:, :, 0] * inv_d
    uy = diff[:, :, 1] * inv_d
    cross_a = np.abs(ux * all_t[:, 1:2] - uy * all_t[:, 0:1])
    cross_b = np.abs(ux * all_t[None, :, 1] - uy * all_t[None, :, 0])

    valid = ((all_pid[:, None] != all_pid[None, :])
             & (dot_t >= 0.70)
             & (cross_a >= 0.60)
             & (cross_b >= 0.60)
             & (dist >= 24.0)
             & ~((all_sid[:, None] == all_sid[None, :]) & (dist < 70.0)))
    min_d = np.min(np.where(valid, dist, 1e6), axis=1)

    raw_reg_k = []
    raw_xb_f = []
    for pid, pc in enumerate(pieces):
        idx = np.where(all_pid == pid)[0]
        if pc[5] > 95.0:
            interior = idx[(all_frac[idx] >= 0.14) & (all_frac[idx] <= 0.86)]
            if len(interior) > 0:
                idx = interior
        clr = float(np.percentile(min_d[idx], 25))
        ld = float(np.percentile(loc_dens[idx], 75))

        tx = float(np.mean(np.abs(pc[2][:, 0])))
        ty = float(np.mean(np.abs(pc[2][:, 1])))
        nrm = math.hypot(tx, ty)
        cos_a, sin_a = (tx / nrm, ty / nrm) if nrm > 1e-6 else (1.0, 0.0)
        t_reg_base = math.hypot(WC_REG * sin_a, HC_REG * cos_a)
        t_xb_base = math.hypot(WC_XB * sin_a, HC_XB * cos_a)

        d_font = clr * SCALE
        k_reg_clr = min(1.0, max(0.76, (d_font - GAP_REG) / t_reg_base))
        t_xb_target = d_font - GAP_XB
        f_ld = min(1.0, max(0.18, (1600.0 - ld) / (1600.0 - 960.0)))

        f_dens = min(f_glob, f_ld)
        k_reg = min(0.89 + 0.11 * f_dens, k_reg_clr)
        t_reg_eff = t_reg_base * k_reg

        # Preserve monotonic weight growth from Regular to ExtraBold.
        t_xb_clr = max(t_reg_eff * 1.08, min(t_xb_base, t_xb_target))
        f_clr = (t_xb_clr - t_reg_eff) / max(t_xb_base - t_reg_base, 1e-6)
        f_clr = min(1.0, max(0.08, f_clr))

        raw_reg_k.append(k_reg)
        raw_xb_f.append(min(f_glob, f_ld, f_clr))

    # Character-level harmony: gently temper open strokes when other parts of
    # the same glyph are locally crowded so intra-glyph contrast stays natural.
    weights = np.array([max(pc[5], 30.0) for pc in pieces], float)
    order_idx = np.argsort(raw_xb_f)
    cum_w = np.cumsum(weights[order_idx]) / np.sum(weights)
    p25_pos = int(np.searchsorted(cum_w, 0.25))
    f_p25 = raw_xb_f[order_idx[min(p25_pos, len(order_idx) - 1)]]
    f_cap = min(f_glob, 0.32 * f_p25 + 0.68)

    centroids = np.array([np.mean(pc[1], axis=0) for pc in pieces], float)
    cdist = np.hypot(centroids[:, None, 0] - centroids[None, :, 0],
                     centroids[:, None, 1] - centroids[None, :, 1])

    factors = []
    for pid in range(len(pieces)):
        f_xb = min(raw_xb_f[pid], f_cap)
        nb_min = float(np.min(np.where(cdist[pid] < 170.0, raw_xb_f, 1.0)))
        f_xb = min(f_xb, 0.80 * f_xb + 0.20 * (0.50 * nb_min + 0.50 * f_xb))
        k_reg = min(raw_reg_k[pid], 0.90 + 0.10 * f_xb)
        factors.append((k_reg, f_xb))

    res = (factors, stroke_piece_indices)
    _LOCAL[ch] = res
    return res


def pen_for_piece(c, k_reg, f_xb):
    if c.Wc <= WC_REG:
        blend = min(1.0, max(0.0, (c.Wc - 22.0) / (WC_REG - 22.0)))
        k = 1.0 - blend * (1.0 - k_reg)
        return c.Wc * k, c.Hc * k
    return (WC_REG * k_reg + (c.Wc - WC_REG) * f_xb,
            HC_REG * k_reg + (c.Hc - HC_REG) * f_xb)


def pen_for(c, ch):
    f = density_factor(ch)
    relief = 0.90 + 0.10 * f
    if c.Wc <= WC_REG:
        blend = min(1.0, max(0.0, (c.Wc - 22) / (WC_REG - 22)))
        k = 1.0 - blend * (1.0 - relief)
        return c.Wc * k, c.Hc * k
    return (WC_REG * relief + (c.Wc - WC_REG) * f,
            HC_REG * relief + (c.Hc - HC_REG) * f)


def _extend_stroke_ends(m, poly, r_start, r_end):
    """Re-extend a cleaned median's ends to the original outline minus pen radius."""
    m = [p.copy() for p in m]
    for end, r_mmah in ((0, r_start), (-1, r_end)):
        E = m[end]
        nb = m[1] if end == 0 else m[-2]
        dvec = E - nb
        dl = np.hypot(*dvec)
        if dl < 1e-6:
            continue
        dvec = dvec / dl
        if not point_in_poly(E, poly):
            continue
        t = ray_exit(E, dvec, poly)
        if t is None:
            continue
        ext = max(t - r_mmah, -0.7 * dl)
        m[end] = E + dvec * ext
    return m


def _draw(G, c, ch):
    from geom import quad_stroke
    from glyphlib import RECORD
    factors, sp_idx = local_relief(ch)
    d = data()[ch]
    for si, (path, med) in enumerate(zip(d['strokes'], d['medians'])):
        m = clean(med)
        if len(m) < 2:
            m = [np.array(med[0], float), np.array(med[-1], float)]
        poly = _outline_cached(ch, path)
        sp = sp_idx[si]
        w_start, _ = pen_for_piece(c, *factors[sp[0]])
        w_end, _ = pen_for_piece(c, *factors[sp[-1]])
        m_ext = _extend_stroke_ends(m, poly, (w_start / 2.0) / SCALE, (w_end / 2.0) / SCALE)
        keep = _thin_idx(m)
        m0 = [m[i] for i in keep]
        m_k = [m_ext[i] for i in keep]
        for pi_local, piece in enumerate(split_corners(m0)):
            Wc_p, Hc_p = pen_for_piece(c, *factors[sp[pi_local]])
            pen = (Wc_p / 2.0, Hc_p / 2.0)
            ctrl0 = [m0[i] for i in piece]
            ctrl = [to_font(m_k[i]) for i in piece]
            # structure from the uncorrected skeleton: which spans to refine
            ref = _refine_plan(ctrl0)
            ctrl = _apply_refine(ctrl, ref)
            G.contours.append(quad_stroke(ctrl, pen))
            if RECORD['on']:
                RECORD['items'].append({'pts': _sample_quad(ctrl), 'w': 2 * pen[0], 'h': 2 * pen[1],
                                        'closed': False, 'piece': True})


_XFIT = {}


def _ink_bounds(contours):
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.pens.pointPen import PointToSegmentPen
    bounds = BoundsPen(None)
    points = PointToSegmentPen(bounds)
    for contour in contours:
        if not contour:
            continue
        points.beginPath()
        for x, y, on in contour:
            points.addPoint((x, y), segmentType='qcurve' if on else None)
        points.endPath()
    return bounds.bounds


def horizontal_fit(ch):
    """Use one optical fit for every master, retaining the 1100-unit grid."""
    if ch not in _XFIT:
        from build import CTX
        from glyphlib import Glyph, RECORD
        recording = RECORD['on']
        RECORD['on'] = False
        try:
            bounds = {}
            for name, context in CTX.items():
                glyph = Glyph(glyph_name(ch), context, ADV)
                _draw(glyph, context, ch)
                bounds[name] = _ink_bounds(glyph.contours)
        finally:
            RECORD['on'] = recording
        regular = bounds['Regular']
        left = min(b[0] for b in bounds.values())
        right = max(b[2] for b in bounds.values())
        # Most characters reach a 950-unit ink width. The stretch limit
        # preserves naturally narrow forms; the master union protects edges.
        scale = min(1.14, max(1.0, 950 / (regular[2] - regular[0])),
                    (ADV - 60) / (right - left))
        shift = ADV / 2 - scale * (regular[0] + regular[2]) / 2
        shift = max(30 - scale * left, min(shift, ADV - 30 - scale * right))
        _XFIT[ch] = scale, shift
    return _XFIT[ch]


def draw(G, c, ch):
    from glyphlib import RECORD
    first_contour = len(G.contours)
    first_record = len(RECORD['items'])
    _draw(G, c, ch)
    scale, shift = horizontal_fit(ch)
    for i in range(first_contour, len(G.contours)):
        G.contours[i] = [(x * scale + shift, y, on) for x, y, on in G.contours[i]]
    if RECORD['on']:
        for item in RECORD['items'][first_record:]:
            item['pts'] = [[x * scale + shift, y] for x, y in item['pts']]
            item['w'] *= scale


def _dp(P, idx, tol):
    """Douglas-Peucker over P[idx] -> kept indices (ends kept)."""
    if len(idx) < 3:
        return list(idx)
    a, b = P[idx[0]], P[idx[-1]]
    d = b - a
    L = float(np.hypot(*d))
    best, bi = -1.0, None
    for k in idx[1:-1]:
        v = P[k] - a
        dist = abs(v[0] * d[1] - v[1] * d[0]) / L if L > 1e-9 else float(np.hypot(*v))
        if dist > best:
            best, bi = dist, k
    if best > tol:
        j = idx.index(bi)
        left = _dp(P, idx[:j + 1], tol)
        right = _dp(P, idx[j:], tol)
        return left[:-1] + right
    return [idx[0], idx[-1]]


def _thin_idx(m, min_gap=26.0, tol=3.2):
    keep = [0]
    for i in range(1, len(m) - 1):
        if np.hypot(*(m[i] - m[keep[-1]])) >= min_gap:
            keep.append(i)
    keep.append(len(m) - 1)
    return _dp(m, keep, tol)


def _refine_plan(P, max_turn_deg=36.0):
    """Indices of interior control points whose span gets split."""
    flags = []
    n = len(P) - 1
    for i in range(1, n):
        a, b = P[i] - P[i - 1], P[i + 1] - P[i]
        flags.append(abs(_turn(a, b)) > max_turn_deg)
    return flags


def _apply_refine(P, flags):
    """Uniform subdivision of every quadratic piece (keeps the TrueType
    implied-midpoint structure valid); only when some turn is sharp."""
    P = [np.asarray(p, float) for p in P]
    n = len(P) - 1
    if n < 2 or not any(flags):
        return P
    out = [P[0]]
    for i in range(1, n):
        A = P[0] if i == 1 else (P[i - 1] + P[i]) / 2
        B = P[n] if i == n - 1 else (P[i] + P[i + 1]) / 2
        out.append((A + P[i]) / 2)
        out.append((P[i] + B) / 2)
    out.append(P[n])
    return out


def _sample_quad(P, n=8):
    P = [np.asarray(p, float) for p in P]
    if len(P) == 2:
        return [P[0].tolist(), P[1].tolist()]
    out = [P[0].tolist()]
    m = len(P) - 2
    for i in range(1, len(P) - 1):
        a = P[0] if i == 1 else (P[i - 1] + P[i]) / 2
        b = P[-1] if i == len(P) - 2 else (P[i] + P[i + 1]) / 2
        for k in range(1, n + 1):
            t = k / n
            out.append(((1 - t) ** 2 * a + 2 * t * (1 - t) * P[i] + t * t * b).tolist())
    return out


def glyph_name(ch):
    return 'uni%04X' % ord(ch)
