"""
marine.py - marine modelling tools on top of kernel.py (runs inside Blender's bpy module).

TECHNICAL INFRASTRUCTURE ONLY. Fairing splines, trimmed surface patches, upholstery, stock deck hardware, marine
materials and instrument artwork. No vessel geometry lives here: every hull, deck, cabin and interior is modelled in its
own file from its own measured references.

Author space as in the kernel: millimetres, x forward, y to port, z up. Boats: z = 0 design waterline, x = 0 amidships.
"""
import sys, time
from kernel import *
from mathutils.geometry import delaunay_2d_cdt
X_, Y_, Z_ = v3(1, 0, 0), v3(0, 1, 0), v3(0, 0, 1)
SX = np.array([1., -1., 1.])


# ---------------------------------------------------------------- fairing
def sm(a, s):
    """Relax a sampled curve or surface along axis 0. End points stay put."""
    if s <= 0: return a
    k = int(3 * s) + 1; g = np.exp(-np.arange(-k, k + 1) ** 2 / (2 * s * s)); g /= g.sum(); a = A(a, float); n = len(a); i = np.arange(1, k + 1)
    e = np.concatenate([2 * a[:1] - a[np.minimum(i, n - 1)][::-1], a, 2 * a[-1:] - a[np.maximum(n - 1 - i, 0)]]); return sum(w * e[j:j + n] for j, w in enumerate(g))


def fn(*p, s=.006):
    """Fair curve y(x) through measured points (modified Akima, lightly relaxed so reflections flow)."""
    x, y = A(p, float).T; o = np.argsort(x); x, y = x[o], y[o]
    if len(x) < 3: return lambda q: np.interp(q, x, y)
    d = np.diff(y) / np.diff(x); D = np.r_[3*d[0]-2*d[1], 2*d[0]-d[1], d, 2*d[-1]-d[-2], 3*d[-1]-2*d[-2]]; w = np.abs(D[1:] - D[:-1]) + np.abs(D[1:] + D[:-1]) / 2 + 1e-9
    t = (w[2:] * D[1:-2] + w[:-2] * D[2:-1]) / (w[2:] + w[:-2]); X = np.linspace(x[0], x[-1], 800); k = np.clip(np.searchsorted(x, X, 'right') - 1, 0, len(x) - 2); h = x[k+1] - x[k]; u = (X - x[k]) / h
    Y = (2*u**3 - 3*u**2 + 1) * y[k] + (u**3 - 2*u**2 + u) * h * t[k] + (3*u**2 - 2*u**3) * y[k+1] + (u**3 - u**2) * h * t[k+1]; Y = sm(Y[:, None], s * 800)[:, 0]; return lambda q: np.interp(q, X, Y)


def resamp(D, n): D = A(D, float); s = arclen(D); q = np.linspace(0, s[-1], n); return np.stack([np.interp(q, s, D[:, k]) for k in range(D.shape[1])], 1)


def Ln(xy, z, n=170, mir=False):
    """Hull or deck line: plan-view control points plus height z(x). mir=True lets the line cross the centreline at right angles (blunt stem)."""
    P = A(xy, float)
    if mir: D = spline(np.vstack([P, P[-2] * (1, -1)]), 1600); k = int(np.argmax(D[:, 1] <= 1e-6)); D = np.vstack([D[:k], [[P[-1][0], 0]]])
    else: D = spline(P, 1200)
    D = resamp(D, n); z = z if callable(z) else fn(*z); return np.c_[D, z(D[:, 0])]


def herm(s, V, q):
    """Smooth interpolation of V[k] at knots s."""
    s, V, q = A(s, float), A(V, float), A(q, float); n = len(s); sh = [-1] + [1] * (V.ndim - 1); h = np.diff(s); d = np.diff(V, axis=0) / h.reshape(sh); T = np.empty_like(V); T[0], T[-1] = d[0], d[-1]
    for k in range(1, n - 1): T[k] = (d[k-1] * h[k] + d[k] * h[k-1]) / (h[k-1] + h[k])
    if n > 2: T[0] = 1.5 * d[0] - .5 * T[1]; T[-1] = 1.5 * d[-1] - .5 * T[-2]
    k = np.clip(np.searchsorted(s, q, 'right') - 1, 0, n - 2); u = ((q - s[k]) / h[k]).reshape(sh); H = h[k].reshape(sh)
    return (2*u**3 - 3*u**2 + 1) * V[k] + (u**3 - 2*u**2 + u) * H * T[k] + (3*u**2 - 2*u**3) * V[k+1] + (u**3 - u**2) * H * T[k+1]


# ---------------------------------------------------------------- 2D regions
def inpoly(p, lp):
    out = []; a = A(lp, float); b = np.roll(a, -1, 0)
    for q in np.array_split(A(p, float), len(p) // 1500 + 1):
        x, y = q[:, :1], q[:, 1:2]; c = (a[:, 1] > y) != (b[:, 1] > y); xi = (b[:, 0] - a[:, 0]) * (y - a[:, 1]) / (b[:, 1] - a[:, 1] + 1e-30) + a[:, 0]; out.append((c & (x < xi)).sum(1) % 2 == 1)
    return np.concatenate(out)
def dseg(p, lp, closed=True):
    lp = A(lp, float); a = lp if closed else lp[:-1]; b = np.roll(lp, -1, 0) if closed else lp[1:]; d = b - a; l = (d ** 2).sum(1) + 1e-12; out = []
    for q in np.array_split(A(p, float), len(p) // 1500 + 1): t = np.clip(((q[:, None] - a) * d).sum(2) / l, 0, 1); out.append(np.sqrt(((q[:, None] - a - t[..., None] * d) ** 2).sum(2)).min(1))
    return np.concatenate(out)
def ccw(lp): lp = A(lp, float); x, y = lp.T; return lp if (x * np.roll(y, -1) - np.roll(x, -1) * y).sum() > 0 else lp[::-1]
def loopd(lp, step): lp = A(lp, float); return densify(np.vstack([lp, lp[:1]]), step)[:-1]
def offs(lp, d): t = np.roll(lp, -1, 0) - np.roll(lp, 1, 0); t = t / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9); return lp + np.stack([-t[:, 1], t[:, 0]], 1) * d
def lattice(lp, step):
    lo, hi = A(lp).min(0), A(lp).max(0); ny = max(1, int((hi[1] - lo[1]) / (step * .866))); nx = max(1, int((hi[0] - lo[0]) / step)); y = lo[1] + (np.arange(ny) + .5) * (hi[1] - lo[1]) / ny
    return np.vstack([np.stack([lo[0] + (np.arange(nx) + (.25 if i % 2 else .75)) * (hi[0] - lo[0]) / nx, np.full(nx, v)], 1) for i, v in enumerate(y)])
def tri(outer, holes=(), pts=None):
    """Constrained Delaunay triangulation of a region with holes."""
    V, E, k = [], [], 0
    for lp in [outer, *holes]: lp = A(lp, float); n = len(lp); V.append(lp); E += [(k + i, k + (i + 1) % n) for i in range(n)]; k += n
    if pts is not None and len(pts): V.append(A(pts, float))
    r = delaunay_2d_cdt([Vector(p) for p in np.vstack(V)], E, [], 0, 1e-4); P = A([v[:] for v in r[0]], float); T = A([f for f in r[2] if len(f) == 3], int); c = P[T].mean(1); ok = inpoly(c, outer)
    for h in holes: ok &= ~inpoly(c, h)
    T = T[ok]; a, b = P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]; s = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]; T[s < 0] = T[s < 0][:, ::-1]; return P, T[np.abs(s) > 1e-7]
def rr2(x0, x1, y0, y1, r=40, seg=5): return rrect(x1 - x0, y1 - y0, r, ((x0 + x1) / 2, (y0 + y1) / 2), seg)
def fl(pts, r, seg=5): return fillet([A(p, float) for p in pts], r, seg, True)
def msym(pts): """Close a half outline (y >= 0) with its mirror image."""; P = A(pts, float); Q = P[::-1] * (1, -1); return np.vstack([P, Q[(1 if abs(P[-1][1]) < 1e-6 else 0):(len(Q) - 1 if abs(P[0][1]) < 1e-6 else None)]])


# ---------------------------------------------------------------- mesh helpers
def dn(m): return getattr(m, 'dense', None)
def mir(m):
    r = m.mirror(1)
    if dn(m) is not None: r.dense = (m.dense[0] * SX, m.dense[1] * SX)
    return r
def jn(*ms):
    L = []
    for m in ms:
        if m is None: continue
        L += [q for q in ([jn(*m)] if isinstance(m, (list, tuple)) else [m])]
    r = join(*L)
    if L and all(dn(m) is not None for m in L): r.dense = (np.vstack([m.dense[0] for m in L]), np.vstack([m.dense[1] for m in L]))
    return r
def flip(m):
    uv = m.cuv(); o, k = [], 0
    for q in m.f: o.append(uv[k:k+len(q)][::-1]); k += len(q)
    r = M(m.v, [q[::-1] for q in m.f], np.vstack(o))
    if dn(m) is not None: r.dense = (m.dense[0], -m.dense[1])
    return r
def fnr(m): I = np.array([(q[0], q[1], q[2], q[-1]) for q in m.f]); p = m.v; return np.cross(p[I[:, 1]] - p[I[:, 0]], p[I[:, 3]] - p[I[:, 0]]) + np.cross(p[I[:, 3]] - p[I[:, 2]], p[I[:, 1]] - p[I[:, 2]])
def face(m, d): return m if (fnr(m) @ A(d, float)).sum() >= 0 else flip(m)
def vnr(m):
    n = np.zeros_like(m.v); F = fnr(m)
    for k in range(max(len(q) for q in m.f)): I = np.array([q[k] if k < len(q) else -1 for q in m.f]); ok = I >= 0; np.add.at(n, I[ok], F[ok])
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
def shell(m, t):
    """Give an open sheet a thickness (towards the back of its faces) with a closed rim."""
    n = vnr(m) if dn(m) is None else None; n = n if n is not None else m.dense[1][:len(m.v)]; k = len(m.v); E = {}
    for q in m.f:
        for a, b in zip(q, q[1:] + q[:1]): E[(a, b)] = 1
    rim = [(b, a, a + k, b + k) for (a, b) in E if (b, a) not in E]; return M(np.vstack([m.v, m.v - n * t]), m.f + [tuple(i + k for i in q[::-1]) for q in m.f] + rim)
def place(m, o, ex=X_, ey=Y_): ex, ey = unit(ex), unit(ey); ey = unit(ey - ex * (ex @ ey)); r = M(A(o, float) + m.v @ np.stack([ex, ey, np.cross(ex, ey)]), m.f, m.uv); return r
def spin(m, o, ax, deg): return m.tf(rotm(ax, math.radians(deg)), o=A(o, float))
def move(m, d): r = M(m.v + A(d, float), m.f, m.uv); return r
def wrap(m, P, lean=0, up=Z_):
    """Bend a flat part round a horizontal path: local x runs along the path, y up, z out to the right of travel."""
    P = A(P, float); s = arclen(P); T = np.gradient(P, axis=0); T /= np.linalg.norm(T, axis=1, keepdims=True); q = np.clip(m.v[:, 0], 0, s[-1]); f = lambda V: np.stack([np.interp(q, s, V[:, k]) for k in range(3)], 1); t = f(T); t /= np.linalg.norm(t, axis=1, keepdims=True); p = f(P) + t * (m.v[:, 0] - q)[:, None]
    ez = np.cross(t, up); ez /= np.linalg.norm(ez, axis=1, keepdims=True); ey = np.cross(ez, t); c, w = math.cos(math.radians(lean)), math.sin(math.radians(lean)); return M(p + m.v[:, 1:2] * (c * ey - w * ez) + m.v[:, 2:] * (c * ez + w * ey), m.f, m.uv)


class Grid:
    """Smooth patch P[i, j] (i lengthwise, j across). Outward normal = across x lengthwise. Parameters are grid indices."""
    def __init__(s, P): s.P = A(P, float); s.M, s.N = s.P.shape[:2]; s._n = None
    def at(s, uv, Q=None):
        Q = s.P if Q is None else Q; uv = A(uv, float); u, v = np.clip(uv[:, 0], 0, s.M - 1.0000001), np.clip(uv[:, 1], 0, s.N - 1.0000001); i, j = u.astype(int), v.astype(int); a, b = (u - i)[:, None], (v - j)[:, None]
        return (Q[i, j] * (1-a) + Q[i+1, j] * a) * (1-b) + (Q[i, j+1] * (1-a) + Q[i+1, j+1] * a) * b
    @property
    def n(s):
        if s._n is None:
            n = np.cross(np.gradient(s.P, axis=1), np.gradient(s.P, axis=0)); l = np.linalg.norm(n, axis=2); ok = l > 1e-3 * np.median(l); n /= np.maximum(l, 1e-9)[..., None]
            for _ in range(3):
                for i, j in np.argwhere(~ok):
                    for a, b in ((i-1, j), (i+1, j), (i, j-1), (i, j+1)):
                        if 0 <= a < s.M and 0 <= b < s.N and ok[a, b]: n[i, j] = n[a, b]; ok[i, j] = True; break
            s._n = n
        return s._n
    def nat(s, uv): n = s.at(uv, s.n); return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    def loc(s, q, ax=(0, 2), it=12):
        """Parameters of surface points whose projection on a coordinate plane is q."""
        q = A(q, float)[:, :2]; F = s.P[..., list(ax)]; G = F.reshape(-1, 2); uv = []
        for z in np.array_split(q, len(q) // 200 + 1): k = ((G[:, None] - z[None]) ** 2).sum(2).argmin(0); uv.append(np.stack([k // s.N, k % s.N], 1))
        uv = np.vstack(uv).astype(float); h = .2; lim = np.array([s.M - 1., s.N - 1.])
        for _ in range(it):
            f = s.at(uv, F) - q; a = (s.at(uv + (h, 0), F) - s.at(uv - (h, 0), F)) / (np.minimum(uv[:, :1] + h, lim[0]) - np.maximum(uv[:, :1] - h, 0)); b = (s.at(uv + (0, h), F) - s.at(uv - (0, h), F)) / (np.minimum(uv[:, 1:] + h, lim[1]) - np.maximum(uv[:, 1:] - h, 0))
            D = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]; D = np.where(np.abs(D) < 1e-9, 1e-9, D); uv = np.clip(uv - np.clip(np.stack([(f[:, 0] * b[:, 1] - f[:, 1] * b[:, 0]) / D, (a[:, 0] * f[:, 1] - a[:, 1] * f[:, 0]) / D], 1), -2, 2), 0, lim)
        return uv
    def mesh(s): m = loft(s.P, closed=False); m.dense = (s.P.reshape(-1, 3), s.n.reshape(-1, 3)); return m
    def sub(s, j0=0, j1=None, i0=0, i1=None): g = Grid(s.P[i0:(None if i1 is None else i1 + 1), j0:(None if j1 is None else j1 + 1)]); return g
    def off(s, d): return Grid(s.P + s.n * d)
    def split(s, f):
        """Cut along f(P) = 0 (f rising across). Lower and upper patches share the cut edge."""
        F = f(s.P); v = np.empty(s.M)
        for i in range(s.M): k = np.argwhere((F[i, :-1] <= 0) & (F[i, 1:] > 0)); v[i] = k[0][0] + F[i, k[0][0]] / (F[i, k[0][0]] - F[i, k[0][0]+1]) if len(k) else (0 if F[i, 0] > 0 else s.N - 1)
        u = np.arange(s.M); g = lambda a, b, n: Grid(np.stack([s.at(np.stack([u, a + (b - a) * t], 1)) for t in np.linspace(0, 1, n)], 1)); return g(np.zeros(s.M), v, max(2, int(np.ceil(v.max())) + 1)), g(v, np.full(s.M, s.N - 1.), max(2, int(np.ceil(s.N - 1 - v.min())) + 1))
    def rim(s): i, j = np.arange(s.M), np.arange(s.N); return np.vstack([np.stack([i, 0*i], 1), np.stack([0*j + s.M - 1, j], 1)[1:], np.stack([i, 0*i + s.N - 1], 1)[::-1][1:], np.stack([0*j, j], 1)[::-1][1:-1]]).astype(float)
    def trim(s, outer=None, holes=(), step=70, ax=None, off=0):
        """Piece of the patch bounded by outlines, given in grid parameters or in a projection plane (ax)."""
        K = np.array([np.linalg.norm(np.diff(s.P, axis=0), axis=2).mean(), np.linalg.norm(np.diff(s.P, axis=1), axis=2).mean()]) + 1e-6
        q = lambda lp: (s.loc(loopd(lp, step * .45), ax) if ax else A(lp, float)) * K
        O = s.rim() * K if outer is None else q(outer); H = [q(h) for h in holes]; L = lattice(O, step); L = L[inpoly(L, O)]; L = L[dseg(L, O) > step * .5]
        for h in H: L = L[~inpoly(L, h)]; L = L[dseg(L, h) > step * .45]
        P, T = tri(O, H, L); uv = P / K; n = s.nat(uv); T = T[:, ::-1]; m = M(s.at(uv) + n * off, T.tolist(), (P / 100)[T.ravel()]); m.dense = (m.v.copy(), n); return m
    def ring(s, lp, ax=(0, 2), step=25, off=0): uv = s.loc(loopd(lp, step), ax) if ax else A(lp, float); n = s.nat(uv); return s.at(uv) + n * off, n


def skin(Q, div, bulge=None, r=None, seg=3):
    """Fair surface through lengthwise lines Q[line][station]. bulge[j]: mid-panel rise to the outside, r[j]: radius on line j."""
    Q = np.stack([A(q, float) for q in Q]); L, K, _ = Q.shape; bulge = bulge or [0] * (L - 1); r = r or [0] * L; cols, out = [], []
    for j in range(L - 1):
        a, b = Q[j], Q[j+1]; d = b - a; l = np.linalg.norm(d, axis=1, keepdims=True); l1 = np.maximum(l, 1e-6); n = np.cross(d, np.gradient((a + b) / 2, axis=0)); n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        a1 = a + d / l1 * np.minimum(r[j] if j else 0, .4 * l); b1 = b - d / l1 * np.minimum(r[j+1] if j + 1 < L - 1 else 0, .4 * l); bg = np.broadcast_to(A(bulge[j], float), (K,))[:, None]; sk = 1 if j and not r[j] else 0; cols.append(len(out) - sk)
        out += [a1 * (1-v) + b1 * v + 4 * v * (1-v) * bg * n for v in np.linspace(0, 1, div[j] + 1)[sk:]]
        if j + 1 < L - 1 and r[j+1]: e = Q[j+2] - b; le = np.maximum(np.linalg.norm(e, axis=1, keepdims=True), 1e-6); a2 = b + e / le * np.minimum(r[j+1], .4 * le); out += [(1-t)**2 * b1 + 2*t*(1-t) * b + t*t * a2 for t in np.linspace(0, 1, seg + 1)[1:-1]]
    cols.append(len(out) - 1); G = Grid(np.stack(out, 1)); G.cols = cols; return G


def net(curves, nu=60, nv=12):
    """Smooth patch through guide curves (each a list of 3D points)."""
    C_ = np.stack([A(c, float) if len(c) == nu else spline(c, nu) for c in curves]); s = np.r_[0, np.cumsum(np.maximum(np.linalg.norm(np.diff(C_, axis=0), axis=2).mean(1), 1e-3))]; return Grid(herm(s, C_, np.linspace(0, s[-1], nv)).transpose(1, 0, 2))


def strip(P, N, prof, closed=False):
    """Moulding on a surface path. prof = closed section in (sideways, outward); N = surface normals."""
    P, N = A(P, float), A(N, float); N = np.broadcast_to(N, P.shape); T = (np.roll(P, -1, 0) - np.roll(P, 1, 0)) if closed else np.gradient(P, axis=0); T = T / np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-9); N = N - (N * T).sum(1, keepdims=True) * T; N = N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9); B = np.cross(N, T); p = A(prof, float)
    return loft(P[:, None] + p[None, :, :1] * B[:, None] + p[None, :, 1:] * N[:, None], wrap=closed, cap=(not closed,) * 2)
def bar(w, h, b=.35): return [(-w/2, -h*.2), (w/2, -h*.2), (w/2, h*(1-b)), (w/2-h*b, h), (-w/2+h*b, h), (-w/2, h*(1-b))]
def halfr(r, k=6): t = np.linspace(0, math.pi, k + 1); return np.vstack([np.stack([r * np.cos(t), r * np.sin(t)], 1), [(-r, -r*.3), (r, -r*.3)]])


def slab(lp, top, bot, r=30, step=90, holes=(), seg=4):
    """Moulded panel with curved top and underside. top/bot: height or f(x, y). Edges rolled over with radius r."""
    lp = ccw(loopd(lp, step * .5)); H = [ccw(loopd(h, step * .5)) for h in holes]; f = lambda g: g if callable(g) else (lambda x, y: np.full(np.shape(x), float(g))); top, bot = f(top), f(bot); D = r * (1 - np.cos(np.linspace(0, math.pi / 2, seg + 1)[1:])); pts = []
    al = [lp] + H; dist = lambda q: np.min([dseg(q, l) for l in al], 0)
    for d in D:
        for l, sg in [(lp, 1)] + [(h, -1) for h in H]: q = offs(l, d * sg); pts.append(q[dist(q) > d * .94])
    L = lattice(lp, step); L = L[inpoly(L, lp)]
    for h in H: L = L[~inpoly(L, h)]
    pts.append(L[dist(L) > r + step * .3]); P, T = tri(lp, H, np.vstack(pts)); d = np.minimum(dist(P) / r, 1); zt = top(P[:, 0], P[:, 1]) - r + r * np.sqrt(np.maximum(0, 1 - (1 - d) ** 2)); a = M(np.c_[P, zt], T.tolist(), (P / 100)[T.ravel()])
    P2, T2 = tri(lp, H, L[dist(L) > step * .4]); b = M(np.c_[P2, bot(P2[:, 0], P2[:, 1])], T2[:, ::-1].tolist(), (P2 / 100)[T2[:, ::-1].ravel()]); w = []
    for l, sg in [(lp, 1)] + [(h, -1) for h in H]: q = np.stack([np.c_[l, bot(l[:, 0], l[:, 1])], np.c_[l, top(l[:, 0], l[:, 1]) - r]]); w.append(loft(q if sg > 0 else q[::-1]))
    return join(a, b, *w)


def pad(lp, h, r=30, crown=12, seams=(), step=55, g=7, gw=10, under=True):
    """Upholstered cushion in its own plane: rolled edge, crowned face, stitched seams. Local z up from the base."""
    lp = ccw(loopd(lp, step * .55)); r = min(r, h * .9); D = r * (1 - np.cos(np.linspace(0, math.pi / 2, 5)[1:])); pts = []
    for d in D: q = offs(lp, d); pts.append(q[dseg(q, lp) > d * .94])
    L = lattice(lp, step); L = L[inpoly(L, lp)]; L = L[dseg(L, lp) > r + step * .3]; Q = []
    for s in seams:
        s = densify(A(s, float), step * .45); t = np.gradient(s, axis=0); t /= np.linalg.norm(t, axis=1, keepdims=True); n = np.stack([-t[:, 1], t[:, 0]], 1); L = L[dseg(L, s, False) > gw * 2.2] if len(L) else L
        for k in (-1.7, -.7, 0, .7, 1.7): q = s + n * k * gw; q = q[inpoly(q, lp)]; Q.append(q[dseg(q, lp) > 3] if len(q) else q)
    P, T = tri(lp, (), np.vstack(pts + [L] + Q)); d = dseg(P, lp); z = h - r + r * np.sqrt(np.maximum(0, 1 - (1 - np.minimum(d / r, 1)) ** 2)) + crown * (1 - np.exp(-np.maximum(d - r * .3, 0) / (2.4 * r)))
    for s in seams: z = z - g * np.exp(-(dseg(P, A(s, float), False) / (gw * .6)) ** 2) * np.minimum(1, d / (r * .5) + .25)
    top = M(np.c_[P, z], T.tolist(), (P / 100)[T.ravel()]); i = offs(lp, r * .22); w = loft(np.stack([np.c_[i, 0*i[:, 0]], np.c_[lp, 0*lp[:, 0] + r * .3], np.c_[lp, 0*lp[:, 0] + h - r]])); o = [top, w]
    if under: P2, T2 = tri(i); o.append(M(np.c_[P2, 0*P2[:, 0]], T2[:, ::-1].tolist(), (P2 / 100)[T2[:, ::-1].ravel()]))
    return join(*o)
def piping(lp, z, r=4, n=6): lp = ccw(loopd(lp, 30)); return sweep(np.c_[lp, 0*lp[:, 0] + z], r, n, closed=True)
def pillow(w, h, t, n=15, seed=0):
    """Loose cushion: puffed, with pinched corners and soft creases."""
    a = np.linspace(-1, 1, n); x, y = np.meshgrid(a, a, indexing='ij'); q = np.clip((1 - np.abs(x) ** 2.6) * (1 - np.abs(y) ** 2.6), 0, 1) ** .46; e = 1 - .07 * (1 - np.abs(x) ** 2) * np.abs(y) ** 3; k = 1 - .07 * (1 - np.abs(y) ** 2) * np.abs(x) ** 3; w_ = noise(n, n, 5, seed) - .5; P = np.stack([x * w/2 * k, y * h/2 * e, q * t/2 * (1 + .16 * w_)], 2); B = P.copy(); B[..., 2] *= -1; return join(loft(P.transpose(1, 0, 2), closed=False), loft(B, closed=False))


# ---------------------------------------------------------------- solids
def rb(x0, x1, y0, y1, z0, z1, r=8, k=2):
    """Radiused block between two corners (moulded or machined edge radii on every side)."""
    c = A([(x0+x1)/2, (y0+y1)/2, (z0+z1)/2]); h = np.abs(A([x1-x0, y1-y0, z1-z0])) / 2; r = min(r, h.min() * .98); n = 2*k + 2; f = np.array([(i/k - 1) if i <= k else (i-k-1)/k for i in range(n)]); sg = np.array([-1.] * (k+1) + [1.] * (k+1)); a, b = np.meshgrid(np.arange(n), np.arange(n), indexing='ij'); ms = []
    for ax in range(3):
        for s in (1, -1):
            D = np.empty((n, n, 3)); I = np.empty((n, n, 3)); u, w = (ax+1) % 3, (ax+2) % 3; D[..., ax] = s; D[..., u] = np.tan(f[a] * math.pi/4); D[..., w] = np.tan(f[b] * math.pi/4); D /= np.linalg.norm(D, axis=2, keepdims=True); I[..., ax] = s; I[..., u] = sg[a]; I[..., w] = sg[b]; P = c + I * (h - r) + r * D; m = loft(P if s < 0 else P.transpose(1, 0, 2), closed=False); m.uv = None; ms.append(m)
    return join(*ms)
def ext(lp, x0, x1, bev=3, holes=(), bres=2): return plate(lp, abs(x1-x0), holes, o=((x0+x1)/2, 0, 0), ex=Y_, ey=Z_, bev=bev, bres=bres)
def exty(lp, y0, y1, bev=3, holes=(), bres=2): return plate(lp, abs(y1-y0), holes, o=(0, (y0+y1)/2, 0), ex=X_, ey=Z_, bev=bev, bres=bres)
def extz(lp, z0, z1, bev=3, holes=(), bres=2): return plate(lp, abs(z1-z0), holes, o=(0, 0, (z0+z1)/2), ex=X_, ey=Y_, bev=bev, bres=bres)
def tube(P, r, R=0, n=12, closed=False, **k): return sweep(fillet(P, R, 6, closed) if R else P, r, n, closed=closed, **k)
def cyl(a, b, r, n=20, bev=1.0): return sweep([a, b], r, n, bev=bev)
def disc(p, d, r, h, n=32, bev=2): return lathe([(0, 0), (0, r), (h - bev, r), (h, r - bev), (h, 0)], p, d, n)
def cone(p, d, prof, n=32): return lathe(prof, p, d, n)
def quad(o, ex, ey, w, h): ex, ey = unit(ex) * w / 2, unit(ey) * h / 2; o = A(o, float); return M([o-ex-ey, o+ex-ey, o+ex+ey, o-ex+ey], [(0, 1, 2, 3)], [(0, 0), (1, 0), (1, 1), (0, 1)])
def capf(P, ax=(1, 2)):
    """Fill a planar outline."""
    P = A(P, float); keep = np.r_[True, np.linalg.norm(np.diff(P, axis=0), axis=1) > .05]; P = P[keep]; Q, T = tri(P[:, list(ax)]); k = [((P[:, list(ax)] - q) ** 2).sum(1).argmin() for q in Q]; return M(P[k], T.tolist())


def skirt(path, z0, z1, th=14): P = A(path, float); return shell(loft(np.stack([np.c_[P, np.full(len(P), float(z0))], np.c_[P, np.full(len(P), float(z1))]]), closed=False), th)
def carc(hb, x0, x1, y0, y1, z0, z1, bev=4, n=12):
    """Joinery block scribed to the hull: y0 inboard face, y1 outboard limit, hb(x, z) the inside half-breadth."""
    sg = 1 if abs(y1) == y1 else -1; a, b = sorted((abs(y0), abs(y1))); zz = np.linspace(z0, z1, n); w = np.minimum(hb(np.full(n, float(x0)), zz), hb(np.full(n, float(x1)), zz)); f = np.linspace(z0, z1, 200); k = np.interp(f, zz, w) > a + 4; z0 = float(f[k][0]) if k.any() else z1 - 5; zz = np.linspace(z0, z1, n); w = np.clip(np.minimum(hb(np.full(n, float(x0)), zz), hb(np.full(n, float(x1)), zz)), a + 3, b); return ext(ccw(np.vstack([[(a, z0)], np.c_[w, zz], [(a, z1)]]) * (sg, 1)), x0, x1, bev)
def bulk(hb, x, z0, z1, th=24, holes=(), n=16, y1=1e9): zz = np.linspace(z0, z1, n); w = np.minimum(hb(np.full(n, float(x)), zz), y1); return ext(np.vstack([np.c_[w, zz], np.c_[-w, zz][::-1]]), x - th/2, x + th/2, 2, holes)


def bottom(hull, k1): g = hull.sub(0, k1); return lambda x, y: g.at(g.loc(np.stack([A(x, float), np.abs(A(y, float))], 1), (0, 1)))[:, 2]
def sole(hb, z, x0, x1, w=1e9, end=70, n=28, inset=0):
    """Cabin floor outline scribed to the hull at height z."""
    x = np.linspace(x0, x1, n); h = np.minimum(hb(x, np.full(n, float(z))), w) - inset; k = int(np.argmax(h < end)) or n; return np.vstack([np.c_[x[:k], h[:k]], np.c_[x[:k], -h[:k]][::-1]])
def skirtc(path, z0, z1, zh, th=14, gap=34):
    """Furniture front that stops on the hull bottom instead of running through it."""
    P = densify(A(path, float), 120); b = np.minimum(np.maximum(z0, zh(P[:, 0], P[:, 1]) + gap), z1 - 5); return shell(loft(np.stack([np.c_[P, b], np.c_[P, np.full(len(P), float(z1))]]), closed=False), th)


# ---------------------------------------------------------------- stock deck hardware
def cleat(p, d=X_, L=250, up=Z_):
    d, up = unit(d), unit(up); h = L * .2; r = L * .052; t = np.linspace(-1, 1, 17); P = A(p, float) + d * (t * L/2)[:, None] + up * (h + L * .045 * np.abs(t) ** 2.2)[:, None]
    return [sweep(P, lambda s: r * (1.05 - .5 * abs(2*s/L - 1) ** 2.4), 12, bev=2)] + [lathe([(0, 0), (0, r*1.9), (3, r*1.9), (6, r*1.25), (h*.7, r*.95), (h, r*.9), (h, 0)], A(p) + d * L * .15 * s, up, 18) for s in (1, -1)]
def post(base, top, r=12.5, fl_=30, n=12): d = unit(A(top, float) - base); return [cyl(base, top, r, n), lathe([(0, 0), (0, fl_), (4, fl_), (7, r * 1.5), (14, r * 1.12), (14, 0)], base, Z_ if d[2] > .3 else d, 20)]
def screwring(c, n_, R, k=8, r=4): n_ = unit(n_); a = unit(np.cross(n_, X_ if abs(n_[0]) < .9 else Y_)); b = np.cross(n_, a); return [disc(A(c, float) + a * R * math.cos(t) + b * R * math.sin(t), n_, r, 1.6, 8, .6) for t in np.arange(k) / k * TAU]
def windowpart(g, lp, ax=(0, 2), fw=22, fh=8, off=-3, step=80): P, N = g.ring(lp, ax, 22); return g.trim(lp, ax=ax, off=off, step=step), strip(P, N, bar(fw, fh), True)
def prop(D, nb=4, hub=.2, pitch=1.1, EAR=.62, skew=22, hand=1, L=None, m=13):
    """Screw propeller about +x (thrust forward): true helicoidal blades with camber, skew and thinning tips."""
    R = D/2; rh = R*hub; L = L or D*.3; B = []; c = np.linspace(-.5, .5, 9)
    for b in range(nb):
        rows = []
        for i in range(m):
            q = i/(m-1); r = rh*.9 + (R - rh*.9) * q ** .92; f = r/R; ch = 2.1 * R * EAR / nb * 1.9 * (math.sin(math.pi * (.2 + .8 * q ** 1.08)) ** .62 * .92 + .06); ch = min(ch, L * 1.25 / max(.2, math.sin(math.atan(pitch * D / (TAU * r))))) if q < .25 else ch; be = math.atan(pitch * D / (TAU * r)); th = D * (.030 - .021 * q); cam = .022 * ch
            u = np.r_[c, c[::-1][1:-1]]; sg = np.r_[np.ones(9), -np.ones(7)]; tk = sg * th/2 * np.sqrt(np.maximum(0, 1 - (2*u) ** 2)) + cam * (1 - (2*u) ** 2); al = TAU*b/nb + math.radians(skew) * f**2; ang = al - hand * (u * ch * math.cos(be) - tk * math.sin(be)) / r; x = u * ch * math.sin(be) + tk * math.cos(be); rows.append(np.stack([x, r * np.cos(ang), r * np.sin(ang)], 1))
        B.append(loft(np.stack(rows), cap=(False, True)))
    return B + [lathe([(-L*.56, 0), (-L*.56, rh*.62), (-L*.5, rh*.8), (-L*.1, rh), (L*.35, rh*1.02), (L*.42, rh*.9), (L*.42, 0)], (0, 0, 0), X_, 36)]


# ---------------------------------------------------------------- textures
def rgb(h): h = h.lstrip('#'); return np.array([int(h[i:i+2], 16) / 255 for i in (0, 2, 4)])
def grain(h, w, a, b, seed=0, oct=4):
    """Tileable value noise, cells of a rows by b columns."""
    g = np.random.default_rng(seed); o = 0; t = 0
    for k in range(oct):
        gy, gx = max(1, h // max(1, a >> k)), max(1, w // max(1, b >> k)); G = g.random((gy, gx)); y, x = np.arange(h) / h * gy, np.arange(w) / w * gx; y0, x0 = y.astype(int), x.astype(int); fy, fx = smooth(y - y0)[:, None], smooth(x - x0)[None]; q = lambda i, j: G[np.ix_((y0 + i) % gy, (x0 + j) % gx)]; o = o + ((q(0, 0) * (1-fy) + q(1, 0) * fy) * (1-fx) + (q(0, 1) * (1-fy) + q(1, 1) * fy) * fx) / 2 ** k; t += 1 / 2 ** k
    return o / t
def orm(r, m=0.): r = A(r, float); return np.stack([np.ones_like(r), r, np.full_like(r, m)], -1)
def t_teak(sl, nm, c='#b08457', k='#1c1917', planks=8, gw=.1, n=512, wear=.0):
    y, x = np.mgrid[0:n, 0:n] / n; p = y * planks; i = p.astype(int); f = p - i; sea = np.clip((np.minimum(f, 1-f) - gw/2) / .025, 0, 1); tone = np.random.default_rng(3).uniform(.84, 1.1, planks)[i]; g = grain(n, n, 5, 190, 1) * .6 + grain(n, n, 2, 256, 5) * .4; v = tone * (.76 + .46 * g); b = rgb(c) * v[..., None]; b = b * (1-wear) + b.mean(-1, keepdims=True) * wear; b = b * sea[..., None] + rgb(k) * (1 - sea[..., None]); return dict(base=save(sl, nm + '_c', b), normal=save(sl, nm + '_n', nmap(sea * 2 + g * .5, 1.3)), orm=save(sl, nm + '_r', orm(.56 + .24 * (1-g))))
def t_wood(sl, nm, a, b, n=512, k=9, seed=2):
    y, x = np.mgrid[0:n, 0:n] / n; w = grain(n, n, 90, 400, seed, 3); r = .5 + .5 * np.sin(TAU * (y * k + w * 3.2)); f = grain(n, n, 2, 150, seed+3, 3); v = np.clip(.62 * r * grain(n, n, 60, 300, seed+7, 2) * 1.5 + .5 * f, 0, 1)[..., None]; return dict(base=save(sl, nm + '_c', rgb(a) * (1-v) + rgb(b) * v))
def t_grain(sl, nm, cell=7, k=1.1, n=256, seed=4): h = np.abs(grain(n, n, cell, cell, seed, 2) - .5) * 2; return dict(normal=save(sl, nm + '_n', nmap(h ** .6, k)))
def t_weave(sl, nm, n=256, k=32, amp=1.6): y, x = np.mgrid[0:n, 0:n] / n * TAU * k; h = np.maximum(np.sin(x/2) ** 2 * (np.sin(y) * .5 + .5), np.sin(y/2) ** 2 * (np.sin(x) * .5 + .5)) + .25 * grain(n, n, 24, 24, 6); return dict(normal=save(sl, nm + '_n', nmap(h, amp)))
def t_carpet(sl, nm, c, n=256): h = grain(n, n, 3, 3, 8, 2); b = rgb(c) * (.74 + .5 * h)[..., None]; return dict(base=save(sl, nm + '_c', b), normal=save(sl, nm + '_n', nmap(h, 2.4)))
def t_nonskid(sl, nm, n=256, k=16): y, x = np.mgrid[0:n, 0:n] / n * TAU * k; h = np.clip(np.sin((x+y)/2) * np.sin((x-y)/2) * 1.7, -.1, .7); return dict(normal=save(sl, nm + '_n', nmap(h, 1.5)))
def t_quilt(sl, nm, kind='hex', n=256, k=3):
    y, x = np.mgrid[0:n, 0:n] / n
    if kind == 'hex':
        X, Y = x * k * 1.0, y * k * 2 / math.sqrt(3) * .8660254; best = np.full((n, n), 9.); sec = best.copy()
        for i in range(-1, 2*k + 2):
            for j in range(-1, k + 2): d = np.hypot((X - j - .5 * (i % 2)), (y * k - i * .5) * 1.732 / 1.0 * .5 * 2 * .8660254 / .8660254 * .577 * 1.732); s = d < best; sec = np.where(s, best, np.minimum(sec, d)); best = np.where(s, d, best)
        e = sec - best
    else: a = (x + y) * k; b = (x - y) * k; e = np.minimum(np.abs((a % 1) - .5), np.abs((b % 1) - .5)) * -2 + 1; e = np.minimum(np.minimum(a % 1, 1 - a % 1), np.minimum(b % 1, 1 - b % 1)) * 1.4
    h = np.clip(e / .30, 0, 1) ** .55; return dict(normal=save(sl, nm + '_n', nmap(h * 5 + .15 * grain(n, n, 5, 5, 3), 1.6)))
def t_carbon(sl, nm, n=256, k=16):
    y, x = np.mgrid[0:n, 0:n]; c = n // k; i, j = x // c, y // c; w = ((i + j) % 4) < 2; u, v = (x % c) / c, (y % c) / c; h = np.where(w, np.sin(math.pi * v), np.sin(math.pi * u)); b = (.035 + .05 * h * np.where(w, 1, .7))[..., None] * np.ones(3); return dict(base=save(sl, nm + '_c', b), normal=save(sl, nm + '_n', nmap(h * 1.2, 1.4)))
def t_stone(sl, nm, c, d, n=256): v = (grain(n, n, 3, 3, 9, 2) > .62)[..., None] * .8; w = (grain(n, n, 2, 2, 12, 1) > .8)[..., None] * .6; return dict(base=save(sl, nm + '_c', np.clip(rgb(c) * (1-v) + rgb(d) * v - w * .12, 0, 1)))
def t_brush(sl, nm, n=256): h = grain(n, n, 1, 200, 5, 1); return dict(normal=save(sl, nm + '_n', nmap(h, .35)), orm=save(sl, nm + '_r', orm(.24 + .14 * h, 1.)))
def t_canvas(sl, nm, seams=5, n=512): y, x = np.mgrid[0:n, 0:n] / n; s = np.abs((y * seams) % 1 - .5) * 2; se = np.exp(-((1-s) * 60 / seams) ** 2); h = se * 2 + .2 * grain(n, n, 60, 60, 4) + .12 * grain(n, n, 2, 2, 5, 1); return dict(base=save(sl, nm + '_c', (.93 - .05 * se - .05 * grain(n, n, 120, 60, 3))[..., None] * np.array([1, .995, .97])), normal=save(sl, nm + '_n', nmap(h, 1.0)))

def art(sl, nm, kind, W=768, H=480, title='', accent=(40, 150, 235)):
    """Original instrument artwork: chart plotter, engine page, radar, analogue dials, switch panels."""
    im = Image.new('RGB', (W, H), (8, 10, 13)); d = ImageDraw.Draw(im); F = lambda s: font('Saira.ttf', s); rg = np.random.default_rng(len(nm) * 7 + W)
    if kind == 'chart':
        d.rectangle((0, 0, W, H), fill=(150, 205, 236)); xs = np.linspace(0, W, 60)
        for k, c in enumerate([(120, 184, 224), (176, 220, 242), (214, 236, 248), (150, 190, 120), (226, 205, 140)]): y = H * (.86 - .15 * k) + 34 * np.sin(xs / W * 5 + k) + 22 * np.sin(xs / W * 13 + k * 2) - xs * .16; d.polygon([(0, 0)] + list(zip(xs, y)) + [(W, 0)], fill=c)
        d.line([(W*.18, H*.97), (W*.4, H*.7), (W*.62, H*.62), (W*.9, H*.36)], fill=(190, 0, 150), width=4)
        for q in range(26): x, y = rg.uniform(0, W), rg.uniform(H*.35, H); d.text((x, y), str(int(rg.uniform(4, 60))), font=F(15), fill=(40, 70, 110))
        x, y = W*.4, H*.7; d.polygon([(x, y-22), (x+12, y+14), (x, y+6), (x-12, y+14)], fill=(20, 20, 20)); d.rectangle((0, 0, W*.2, H), fill=(12, 16, 22))
        for q, (a, b) in enumerate((('SOG', '24.6'), ('DPT', '18.2'), ('COG', '042'), ('WPT', '3.71'))): d.text((12, 12 + q*H*.24), a, font=F(20), fill=(130, 150, 170)); d.text((12, 36 + q*H*.24), b, font=F(int(W*.058)), fill=(240, 246, 250))
    elif kind == 'engine':
        for q in range(2):
            cx, cy, R = W * (.27 + .46*q), H*.45, H*.33; d.arc((cx-R, cy-R, cx+R, cy+R), 135, 405, fill=(60, 70, 82), width=int(R*.12)); d.arc((cx-R, cy-R, cx+R, cy+R), 135, 300, fill=accent, width=int(R*.12)); d.text((cx, cy-8), '3420', font=F(int(R*.42)), fill=(245, 248, 250), anchor='mm'); d.text((cx, cy+R*.38), 'RPM', font=F(int(R*.17)), fill=(150, 160, 170), anchor='mm')
        for q, t in enumerate(('FUEL 68%', 'OIL 61 PSI', 'TEMP 161°F', 'VOLT 14.1')): d.rectangle((W*(.02+.245*q), H*.84, W*(.25+.245*q), H*.97), fill=(24, 30, 38)); d.text((W*(.135+.245*q), H*.905), t, font=F(int(H*.05)), fill=(215, 225, 232), anchor='mm')
    elif kind == 'radar':
        cx, cy, R = W/2, H/2, H*.46
        for k in range(1, 5): d.ellipse((cx-R*k/4, cy-R*k/4, cx+R*k/4, cy+R*k/4), outline=(30, 90, 60), width=2)
        d.line((cx, cy, cx, cy-R), fill=(60, 220, 120), width=2)
        for q in range(90): a, r = rg.normal(-.6, .35), rg.uniform(.55, .98) * R; x, y = cx + r*math.cos(a), cy + r*math.sin(a); d.ellipse((x-5, y-3, x+5, y+3), fill=(240, 190, 40))
        d.text((12, 8), 'RDR 1.5 NM', font=F(20), fill=(150, 230, 180))
    elif kind.startswith('dial'):
        lab = title.split('|'); n = len(lab); bg = (236, 236, 230) if kind == 'dialw' else (14, 15, 17); fg = (20, 20, 22) if kind == 'dialw' else (240, 240, 235); im.paste(bg, (0, 0, W, H))
        for q, t in enumerate(lab):
            cx, cy, R = W*(q+.5)/n, H*.5, min(W/n, H)*.46; d.ellipse((cx-R, cy-R, cx+R, cy+R), outline=(120, 122, 126), width=3)
            for k in range(41): a = math.radians(135 + 270*k/40); r0 = R*(.80 if k % 5 == 0 else .87); d.line((cx+r0*math.cos(a), cy+r0*math.sin(a), cx+R*.93*math.cos(a), cy+R*.93*math.sin(a)), fill=fg, width=3 if k % 5 == 0 else 1)
            for k in range(9): a = math.radians(135 + 270*k/8); d.text((cx+R*.64*math.cos(a), cy+R*.64*math.sin(a)), str(k*10 if n < 3 else k), font=F(int(R*.17)), fill=fg, anchor='mm')
            a = math.radians(135 + 270*rg.uniform(.2, .6)); d.line((cx-R*.12*math.cos(a), cy-R*.12*math.sin(a), cx+R*.76*math.cos(a), cy+R*.76*math.sin(a)), fill=(222, 60, 30), width=max(3, int(R*.045))); d.ellipse((cx-R*.09, cy-R*.09, cx+R*.09, cy+R*.09), fill=(60, 62, 66)); d.text((cx, cy+R*.40), t, font=F(int(R*.16)), fill=fg, anchor='mm')
    elif kind == 'switch':
        lab = title.split('|'); n = len(lab); c = max(1, int(math.ceil(n / (2 if n > 7 else 1)))); r = int(math.ceil(n / c)); im.paste((16, 17, 19), (0, 0, W, H))
        for q, t in enumerate(lab): x, y = W*((q % c)+.5)/c, H*((q // c)+.5)/r; a, b = W/c*.32, H/r*.30; d.rounded_rectangle((x-a, y-b, x+a, y+b), 8, fill=(38, 40, 44), outline=(80, 84, 90), width=2); d.text((x, y+b*.35), t, font=F(int(min(a*.42, b*.55))), fill=(222, 226, 230), anchor='mm'); d.ellipse((x-5, y-b*.62-5, x+5, y-b*.62+5), fill=accent if q % 3 else (70, 200, 110))
    else: d.text((W/2, H/2), title, font=F(int(H*.4)), fill=(240, 240, 240), anchor='mm')
    return save(sl, nm, np.asarray(im))


# ---------------------------------------------------------------- materials
def _lib(sl):
    T = lambda f, *a, **k: (lambda nm: f(sl, nm, *a, **k))
    return {
        'gelcoat_white': dict(base='#f0efe9', rough=.26, coat=1, coat_rough=.045), 'gelcoat_cream': dict(base='#e9e3d3', rough=.34, coat=.6, coat_rough=.1), 'gelcoat_hull': dict(base='#0f1c33', rough=.2, coat=1, coat_rough=.03), 'gelcoat_grey': dict(base='#8d9296', rough=.3, coat=.8, coat_rough=.08), 'boot_stripe': dict(base='#e8e8e4', rough=.3, coat=.8), 'antifoul': dict(base='#15171b', rough=.78), 'nonskid': dict(base='#e4e3dd', rough=.72, tex=T(t_nonskid), uv=(1.6, 1.6), nk=.8), 'bilge_paint': dict(base='#dcdcd6', rough=.5),
        'steel_polished': dict(base=(.72, .72, .71), metal=1, rough=.1), 'steel_brushed': dict(base=(.62, .62, .61), metal=1, rough=.3, tex=T(t_brush), uv=(.6, .6)), 'chrome': dict(base=(.80, .80, .81), metal=1, rough=.045), 'alloy_anodised': dict(base=(.68, .69, .70), metal=1, rough=.36), 'alloy_black': dict(base=(.022, .022, .024), metal=.4, rough=.36), 'bronze_prop': dict(base=(.72, .47, .24), metal=1, rough=.24), 'steel_prop': dict(base=(.70, .70, .70), metal=1, rough=.16), 'zinc': dict(base=(.50, .52, .54), metal=.9, rough=.55), 'cast_iron': dict(base='#2a2c2f', rough=.6, metal=.3), 'copper': dict(base=(.80, .42, .28), metal=1, rough=.3),
        'teak': dict(tex=T(t_teak), uv=(.075, .25), rough=.6), 'teak_synthetic': dict(tex=T(t_teak, c='#c08f56', k='#241d17', gw=.09), uv=(.075, .21), rough=.7), 'teak_grey': dict(tex=T(t_teak, c='#8e8c88', k='#2b2c2e', wear=.7), uv=(.075, .25), rough=.7), 'teak_solid': dict(tex=T(t_wood, a='#8a5a30', b='#b67f4a'), uv=(.12, .3), rough=.42, coat=.4, coat_rough=.15),
        'walnut': dict(tex=T(t_wood, a='#35241a', b='#5b4030'), uv=(.1, .22), rough=.38, coat=.35, coat_rough=.2), 'oak': dict(tex=T(t_wood, a='#c4a67f', b='#dcc5a2'), uv=(.1, .22), rough=.5), 'cherry': dict(tex=T(t_wood, a='#5a3420', b='#865638'), uv=(.1, .2), rough=.25, coat=1, coat_rough=.05), 'wenge': dict(tex=T(t_wood, a='#211c1a', b='#3d3632'), uv=(.1, .25), rough=.42), 'wood_grey': dict(tex=T(t_wood, a='#75685e', b='#9a8c80'), uv=(.1, .22), rough=.45),
        'vinyl_white': dict(base='#ece9e2', rough=.5, sheen=.1, tex=T(t_grain), uv=(1.1, 1.1), nk=.35), 'vinyl_tan': dict(base='#c9b496', rough=.5, sheen=.1, tex=T(t_grain), uv=(1.1, 1.1), nk=.35), 'vinyl_dark': dict(base='#2a2522', rough=.48, tex=T(t_grain), uv=(1.1, 1.1), nk=.35), 'vinyl_grey': dict(base='#8f9396', rough=.5, tex=T(t_grain), uv=(1.1, 1.1), nk=.35), 'vinyl_quilt': dict(base='#ece9e2', rough=.5, sheen=.1, tex=T(t_quilt), uv=(.55, .55), nk=.7), 'leather_cream': dict(base='#ddcfb4', rough=.46, coat=.1, coat_rough=.4, tex=T(t_grain, cell=9), uv=(.8, .8), nk=.45), 'leather_brown': dict(base='#33221b', rough=.42, coat=.15, coat_rough=.35, tex=T(t_grain, cell=9), uv=(.8, .8), nk=.45),
        'fabric_cream': dict(base='#d9d2c4', rough=.9, sheen=.35, tex=T(t_weave), uv=(1.0, 1.0), nk=.5), 'fabric_grey': dict(base='#9a9a99', rough=.92, sheen=.35, tex=T(t_weave), uv=(1.0, 1.0), nk=.5), 'fabric_blue': dict(base='#1d3461', rough=.9, sheen=.3, tex=T(t_weave), uv=(1.0, 1.0), nk=.5), 'linen_white': dict(base='#efede8', rough=.92, sheen=.3, tex=T(t_weave, k=48), uv=(.8, .8), nk=.25), 'canvas_black': dict(base='#17181a', rough=.88, tex=T(t_weave), uv=(1.2, 1.2), nk=.5), 'canvas_navy': dict(base='#18233c', rough=.88, tex=T(t_weave), uv=(1.2, 1.2), nk=.5), 'curtain': dict(base='#8c8880', rough=.95, sheen=.3, double=True), 'carpet': dict(tex=T(t_carpet, c='#a79d8e'), uv=(.7, .7), rough=.97), 'headliner': dict(base='#ebe7dd', rough=.8, tex=T(t_grain), uv=(.8, .8), nk=.2),
        'rubber_black': dict(base='#141416', rough=.72), 'plastic_black': dict(base='#131416', rough=.42), 'plastic_grey': dict(base='#5a5e62', rough=.5), 'plastic_white': dict(base='#e9e9e6', rough=.42), 'gloss_black': dict(base='#08090a', rough=.12, coat=1, coat_rough=.03), 'carbon': dict(tex=T(t_carbon), uv=(1.6, 1.6), rough=.3, coat=1, coat_rough=.04), 'stone_white': dict(tex=T(t_stone, c='#e9e6de', d='#c9c2b4'), uv=(.6, .6), rough=.22, coat=.5), 'stone_dark': dict(tex=T(t_stone, c='#27282a', d='#4b4c4e'), uv=(.6, .6), rough=.2, coat=.6), 'mirror': dict(base=(.9, .9, .9), metal=1, rough=.02), 'ceramic': dict(base='#f4f4f1', rough=.12, coat=1),
        'glass_tint': dict(base=(.012, .016, .018), rough=.03, alpha=.62, double=True), 'glass_clear': dict(base=(.10, .16, .15), rough=.02, alpha=.2, double=True), 'glass_dark': dict(base=(.004, .005, .006), rough=.03, alpha=.9, double=True), 'glass_acrylic': dict(base=(.03, .035, .04), rough=.05, alpha=.7, double=True),
        'light_red': dict(base='#7a0b08', rough=.15, emit=(1, .05, .02), estr=.6), 'light_green': dict(base='#05602c', rough=.15, emit=(.02, 1, .25), estr=.6), 'light_white': dict(base='#f3f0e4', rough=.2, emit=(1, .93, .8), estr=.6), 'light_cabin': dict(base='#f6efe0', rough=.3, emit=(1, .82, .58), estr=1.0), 'light_blue': dict(base='#2d63c8', rough=.2, emit=(.1, .35, 1), estr=.5),
        'engine_black': dict(base='#101113', rough=.38, coat=.3, coat_rough=.2), 'engine_grey': dict(base='#6f7478', rough=.42, metal=.4), 'engine_white': dict(base='#e6e6e2', rough=.35, coat=.4), 'engine_green': dict(base='#1f6a4d', rough=.4, coat=.4), 'engine_red': dict(base='#a81713', rough=.35, coat=.5), 'engine_blue': dict(base='#1c3f7a', rough=.4, coat=.3), 'hose_red': dict(base='#b3261c', rough=.5), 'hose_blue': dict(base='#23539e', rough=.5), 'belt_rubber': dict(base='#0c0c0d', rough=.8), 'brass': dict(base=(.78, .60, .28), metal=1, rough=.26),
    }


class Boat(Studio):
    def __init__(s, slug, name, **pal): super().__init__(slug, name); s.lib = _lib(slug); s.pal = pal; s.t0 = time.time(); s.hull = []
    def m(s, k):
        if k not in s.mats:
            kw = dict(s.lib.get(k, {})); kw.update(s.pal.get(k, {}))
            if not kw: raise KeyError('no material ' + k)
            if callable(kw.get('tex')): kw['tex'] = kw['tex'](k)
            s.mat(k, **kw)
            if kw.get('alpha', 1) < 1: s.mats[k].surface_render_method = 'BLENDED'
        return k
    def emat(s, name, path, k=1.1):
        """Backlit screen: artwork drives base colour and emission."""
        s.mat(name, (1, 1, 1), rough=.18, tex=dict(base=path)); nt = s.mats[name].node_tree; b = nt.nodes['Principled BSDF']; t = [n for n in nt.nodes if n.type == 'TEX_IMAGE'][0]; nt.links.new(t.outputs['Color'], b.inputs['Emission Color']); b.inputs['Emission Strength'].default_value = k; return name
    def add(s, name, m, mat, node='root', d=None, sharp=35, wn=None, label=None, sym=False, **kw):
        """d: direction an open sheet must face. sym: mirror to starboard in the same mesh."""
        m = jn(*m) if isinstance(m, (list, tuple)) else m
        if d is not None and not isinstance(d, str): m = face(m, d)  # d='keep': the surface tools already wound the faces
        if sym: m = jn(m, mir(m))
        s.m(mat)
        if mat.startswith(('glass', 'light', 'screen')): kw.setdefault('noao', 2 if mat.startswith('glass') else 1)
        return super().add(name, m, mat, node, sharp=sharp, wn=(d is None and dn(m) is None) if wn is None else wn, fix=d is None, label=label, **kw)
    def screen(s, name, o, ex, ey, w, h, kind, node='root', bezel=14, th=16, mat='plastic_black', label=None, W=640, **k):
        n = np.cross(unit(ex), unit(ey)); s.add(name + '_case', plate(rrect(w + 2*bezel, h + 2*bezel, bezel), th, o=A(o, float) + n * th/2, ex=ex, ey=ey, bev=2.5), mat, node, label=label or 'Display housing'); s.emat('screen_' + name, art(s.slug, name, kind, W, int(W * h / w), **k)); s.add(name + '_display', quad(A(o, float) + n * (th + .6), ex, ey, w, h), 'screen_' + name, node, d=n, label=label or 'Display')
    def text(s, name, txt, fnt, o, ex, ey, w, h, col=(230, 232, 234), on=None, view=None, node='root', px=768, metal=0, sq=1.0, **k):
        n = np.cross(unit(ex), unit(ey)); mt = 'decal_' + name
        if mt not in s.mats: s.mat(mt, (1, 1, 1), rough=.3, metal=metal, tex=dict(decal=text_png(s.slug, mt, txt, fnt, 200, px, max(16, int(px * h / w)), col, squeeze=sq)))
        m = project_decal(on, o, ex, ey, w, h, -n if view is None else view, 26, 6, .9, 400) if on is not None else quad(A(o, float) + n * .8, ex, ey, w, h); return s.add(mt + k.pop('sfx', ''), m, mt, node, d=n, noao=1, label=k.pop('label', f'Lettering, {txt}'), **k)
    def clone(s, src, dst, shift, parent='root', skip=(), names=None):
        """Second identical unit sharing the same mesh data (twin engines, drives, seats)."""
        mw = s.world(src); at = np.array([-0.0, 0, 0]); p = mw.translation; q = v3(-p.y, p.x, p.z) * 1000 + A(shift, float); e = bpy.data.objects.new(dst, None); e.empty_display_size = .02; s.sc.collection.objects.link(e); n = mw.copy(); n.translation = Vector(C(q)[0]); e['mw'] = [c for r in n for c in r]; e.parent = s.nodes[parent]; e.matrix_basis = s.world(parent).inverted() @ n; s.nodes[dst] = e; s.group[dst] = dst
        for o in [o for o in s.sc.objects if o.parent == s.nodes[src] and o.type == 'MESH']:
            c = bpy.data.objects.new(o.name + '_' + dst, o.data); s.sc.collection.objects.link(c); c.parent = e; c.matrix_basis = o.matrix_basis.copy()
            for md in o.modifiers: w = c.modifiers.new(md.name, md.type); w.keep_sharp = True; w.weight = md.weight
            if 'label' in o: c['label'] = o['label']
        for k, ch in list(s.nodes.items()):
            if ch.parent == s.nodes[src] and k not in skip: a, b = names or (src, dst); s.clone(k, k.replace(a, b), shift, dst, skip, (a, b))
        return dst
    # ------------------------------------------------------------ checks
    def bounds(s, rx='.'):
        import re; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
        for o in s.objs:
            if not re.search(rx, o.name): continue
            W = np.array(s.world([k for k, v in s.nodes.items() if v == o.parent][0])); v = np.empty(len(o.data.vertices) * 3); o.data.vertices.foreach_get('co', v); q = v.reshape(-1, 3) @ W[:3, :3].T + W[:3, 3]; q = np.stack([-q[:, 1], q[:, 0], q[:, 2]], 1) * 1000; lo, hi = np.minimum(lo, q.min(0)), np.maximum(hi, q.max(0))
        return lo.round(), hi.round()
    def convex(s, rx, x0=None, x1=None, y0=None, y1=None, z0=None, z1=None, k=36):
        """Convex collision piece: support points of the real mesh vertices in k directions (glTF metres)."""
        import re; V = []
        for o in s.objs:
            if not re.search(rx, o.name): continue
            W = np.array(s.world([n for n, v in s.nodes.items() if v == o.parent][0])); v = np.empty(len(o.data.vertices) * 3); o.data.vertices.foreach_get('co', v); q = v.reshape(-1, 3) @ W[:3, :3].T + W[:3, 3]; V.append(np.stack([-q[:, 1], q[:, 0], q[:, 2]], 1) * 1000)
        V = np.vstack(V)
        for a, (lo, hi) in enumerate(((x0, x1), (y0, y1), (z0, z1))): V = V[(V[:, a] >= (-1e9 if lo is None else lo)) & (V[:, a] <= (1e9 if hi is None else hi))]
        i = np.arange(k) + .5; ph = np.arccos(1 - 2*i/k); th = math.pi * (1 + 5 ** .5) * i; D = np.stack([np.cos(th) * np.sin(ph), np.sin(th) * np.sin(ph), np.cos(ph)], 1); I = sorted(set((V @ D.T).argmax(0).tolist())); return dict(shape='convex', points=[[round(float(p[1])/1000, 3), round(float(p[2])/1000, 3), round(float(p[0])/1000, 3)] for p in V[I]])
    def look(s, out, shots, w=720, h=470, spp=10, cols=3, lamps=()):
        """Modelling-stage check render under an open sky."""
        sc = s.sc; sc.render.engine = 'CYCLES'; sc.cycles.samples = spp; sc.cycles.use_denoising = True; sc.cycles.max_bounces = 5; sc.render.use_persistent_data = True; sc.render.resolution_x, sc.render.resolution_y = w, h; sc.view_settings.view_transform = 'Standard'; W = bpy.data.worlds.new('sky'); W.use_nodes = True; nt = W.node_tree; bg = nt.nodes['Background']; tc = nt.nodes.new('ShaderNodeTexCoord'); sx = nt.nodes.new('ShaderNodeSeparateXYZ'); mr = nt.nodes.new('ShaderNodeMapRange'); mr.inputs[1].default_value = -1; cr = nt.nodes.new('ShaderNodeValToRGB'); nt.links.new(tc.outputs['Generated'], sx.inputs[0]); nt.links.new(sx.outputs[2], mr.inputs[0]); nt.links.new(mr.outputs[0], cr.inputs[0]); nt.links.new(cr.outputs[0], bg.inputs[0]); e = cr.color_ramp.elements; e[0].color = (.10, .12, .14, 1); e[1].color = (.18, .34, .66, 1); q = e.new(.495); q.color = (.20, .24, .27, 1); q = e.new(.505); q.color = (.85, .92, 1, 1); q = e.new(.62); q.color = (.42, .60, .88, 1); bg.inputs[1].default_value = .85; sc.world = W
        ld = bpy.data.lights.new('sun', 'SUN'); ld.energy = 3.0; ld.angle = .03; ld.color = (1, .95, .87); lo = bpy.data.objects.new('sun', ld); sc.collection.objects.link(lo); lo.rotation_euler = (Vector((0, 0, 0)) - Vector(C((900, -1400, 1900))[0])).to_track_quat('-Z', 'Y').to_euler(); T = [lo]
        for p, e_ in lamps: pl = bpy.data.lights.new('pt', 'POINT'); pl.energy = e_; pl.shadow_soft_size = .12; pl.color = (1, .86, .68); po = bpy.data.objects.new('pt', pl); sc.collection.objects.link(po); po.location = C(p)[0]; T.append(po)
        ims = []
        for i, sh in enumerate(shots): c = s._cam(sh[0], sh[1], **(sh[2] if len(sh) > 2 else {})); c.data.clip_end = 200; sc.render.filepath = os.path.join(WORK, f'_b{i}.png'); bpy.ops.render.render(write_still=True); ims.append(Image.open(sc.render.filepath).convert('RGB')); bpy.data.objects.remove(c, do_unlink=True)
        for o in T: bpy.data.objects.remove(o, do_unlink=True)
        r = (len(ims) + cols - 1) // cols; S_ = Image.new('RGB', (cols * w, r * h))
        for i, im in enumerate(ims): S_.paste(im, ((i % cols) * w, (i // cols) * h))
        S_.save(out, quality=86)
    def run(s, meta, shots, lamps=(), ao=dict(spp=32, dist=1.1, floor=.24)):
        lo, hi = s.bounds(); print(f'{s.slug}: {len(s.objs)} parts, {s.stats()} tris, x {lo[0]:.0f}..{hi[0]:.0f} y {lo[1]:.0f}..{hi[1]:.0f} z {lo[2]:.0f}..{hi[2]:.0f}  build {time.time()-s.t0:.0f}s', flush=True)
        for a in sys.argv[1:]:
            if a.startswith('prev'): k = a.split(':'); sel = [int(q) for q in k[1].split(',')] if len(k) > 1 else range(len(shots)); s.look(os.path.join(WORK, f'{s.slug}_prev.jpg'), [shots[q] for q in sel], lamps=lamps); print('preview', f'{time.time()-s.t0:.0f}s', flush=True)
            if a == 'export': s.bake_ao(**ao); print('ao', f'{time.time()-s.t0:.0f}s', flush=True); s.export(meta); print('done', f'{time.time()-s.t0:.0f}s', flush=True)

    # ------------------------------------------------------------ fittings
    def cush(s, nm, lp, z, h=120, mat='vinyl_white', seams=(), pipe=None, node='root', r=34, crown=12, label='Seat cushion', zfn=None, step=55):
        m = pad(lp, h, r, crown, seams, step); m = move(m, (0, 0, z)); s.add(nm, m, mat, node, label=label)
        if pipe: s.add(nm + '_piping', move(piping(lp, h - r * .8, 4), (0, 0, z)), pipe, node, label='Piping')
    def back(s, nm, path, z, h=420, th=100, lean=10, mat='vinyl_white', R=120, cuts=(), hseam=None, pipe=None, node='root', label='Backrest', r=40, step=60):
        """Upholstered backrest along a plan path; it faces the right-hand side of travel."""
        P = densify(fillet([A(p, float) for p in path], R, 7), 40); P = np.c_[P, np.full(len(P), float(z))]; L = arclen(P)[-1]; n = cuts if not np.isscalar(cuts) else [L * k / cuts for k in range(1, cuts)]; se = [[(c, -20), (c, h + 20)] for c in n]
        if hseam: se.append([(-20, h * hseam), (L + 20, h * hseam)])
        s.add(nm, wrap(pad(rr2(0, L, 0, h, min(70, h * .3)), th, r, 14, se, step), P, lean), mat, node, label=label)
        if pipe: s.add(nm + '_piping', wrap(piping(rr2(0, L, 0, h, min(70, h * .3)), th - r * .8, 4), P, lean), pipe, node, label='Piping')
    def joinery(s, nm, lo, hi, f, cols=2, rows=1, mat='walnut', top=None, topth=30, over=14, handle='steel_brushed', node='root', label='Cabinet', kick=50, front=None):
        """Cabinet with reveals between the fronts, bar handles and a separate worktop. f = side the doors face."""
        lo, hi = A(lo, float), A(hi, float); n = {'+x': X_, '-x': -X_, '+y': Y_, '-y': -Y_}[f]; ex = np.cross(Z_, n); c = (lo + hi) / 2; W = abs((hi - lo) @ ex); H = hi[2] - lo[2]; D = abs((hi - lo) @ n); s.add(nm, rb(lo[0], hi[0], lo[1], hi[1], lo[2], hi[2], 4), mat, node, label=label); P, Q = [], []; w, h = W / cols - 5, (H - kick - 8) / rows - 5
        for i in range(cols):
            for j in range(rows):
                o = c + n * (D / 2) + ex * (W * ((i + .5) / cols - .5)); o[2] = lo[2] + kick + (H - kick - 8) * (j + .5) / rows; P.append(plate(rrect(w, h, 3), 16, o=o + n * 8, ex=ex, ey=Z_, bev=1.5)); hl = min(150, w * .5); a = o + n * 40 + Z_ * (h / 2 - 32); Q.append(tube([a - ex * hl/2 - n * 26, a - ex * hl/2, a + ex * hl/2, a + ex * hl/2 - n * 26], 5, 9, 8))
        s.add(nm + '_fronts', P, front or mat, node, label=label + ' doors and drawers')
        if handle: s.add(nm + '_handles', Q, handle, node, label='Handles')
        if top: s.add(nm + '_top', rb(lo[0] - over, hi[0] + over, lo[1] - over, hi[1] + over, hi[2], hi[2] + topth, 7), top, node, label='Worktop')
    def wheel(s, nm, at, ax, R=185, parent='root', spokes=3, rim='vinyl_dark', arm='steel_polished', r=15, dish=38):
        at, ax = A(at, float), unit(ax); s.node(nm, parent, at, up=ax, moves=True); u = unit(np.cross(ax, Y_)); v = np.cross(ax, u); th = np.arange(72) / 72 * TAU; s.add(nm + '_rim', sweep(at + ax * dish + R * (np.cos(th)[:, None] * u + np.sin(th)[:, None] * v), None, 14, sec=lambda q, i: ell(r * 1.1, r, 14), closed=True, up=ax), rim, nm, label='Steering wheel rim'); B = []
        for k in range(spokes):
            a = TAU * (k / spokes) + math.pi * (.5 if spokes == 3 else .25); d = math.cos(a) * u + math.sin(a) * v; e = np.cross(ax, d); B.append(sweep([at + ax * 8 + d * R * .16, at + ax * (dish * .5) + d * R * .5, at + ax * dish + d * (R - 4)], None, 12, sec=lambda q, i: ell(4, (24, 15, 13)[min(i, 2)], 12, 3), up=ax))
        s.add(nm + '_spokes', B + [lathe([(-46, 0), (-46, 24), (-6, 26), (0, R * .22), (12, R * .22), (20, R * .16), (24, 0)], at, ax, 36)], arm, nm, label='Wheel spokes and hub')
    def levers(s, nm, at, n=2, h=150, parent='root', base='plastic_black', gap=46, lean=0, mat='chrome'):
        """Binnacle throttle: each lever is its own pivot."""
        at = A(at, float); s.add(nm + '_base', [rb(at[0] - 70, at[0] + 70, at[1] - 28 - gap * n / 2, at[1] + 28 + gap * n / 2, at[2] - 6, at[2] + 46, 20)], base, parent, label='Throttle binnacle'); N = []
        for k in range(n):
            y = (k - (n - 1) / 2) * gap; o = at + (0, y, 30); q = f'{nm}_{k+1}'; s.node(q, parent, o, up=Y_, moves=True); s.add(q + '_arm', [sweep([o, o + (4, 0, h * .55), o + (10, 0, h)], None, 12, sec=lambda t, i: ell(8, 6, 12, 3)), cyl(o - (0, gap * .42, 0), o + (0, gap * .42, 0), 24, 24)], mat, q, label='Throttle lever'); s.add(q + '_grip', rb(o[0] - 8, o[0] + 30, o[1] - 14, o[1] + 14, o[2] + h - 8, o[2] + h + 40, 13), base, q, label='Throttle grip'); N.append(q)
        return N
    def tap(s, nm, at, d, h=150, reach=110, node='root', mat='chrome'): at, d = A(at, float), unit(d); s.add(nm, [tube([at, at + Z_ * h, at + Z_ * h + d * reach, at + Z_ * (h - 40) + d * (reach + 4)], 9, 34, 12), lathe([(0, 0), (0, 21), (5, 21), (8, 12), (8, 0)], at, Z_, 20), cyl(at + np.cross(d, Z_) * 34 + Z_ * 2, at + np.cross(d, Z_) * 34 + Z_ * 42, 9, 12)], mat, node, label='Tap')
    def basin(s, nm, at, rx, ry, dep=130, mat='steel_brushed', node='root', rim=10):
        at = A(at, float); R = [np.c_[ell(rx * k, ry * k, 32, 3.2), np.full(32, z)] + at for k, z in ((1 + rim / rx, 0), (1 + rim / rx, 5), (1, 5), (.97, -4), (.93, -dep * .55), (.72, -dep * .95), (.1, -dep))]; s.add(nm, [loft(np.stack(R), cap=(False, True)), lathe([(0, 0), (0, 18), (3, 18), (3, 0)], at - Z_ * dep, Z_, 16)], mat, node, d=None, label='Basin')
    def toilet(s, nm, at, d, node='root'):
        at, d = A(at, float), unit(d); e = np.cross(Z_, d); g = lambda k, a, b, x, z: at + d * x + Z_ * z + (ell(a * k, b * k, 32, 2.3) @ np.stack([d, e])); R = [g(1, 120, 95, 0, 0), g(1, 130, 105, 0, 40), g(1, 120, 95, 10, 160), g(1, 190, 150, 50, 300), g(1, 215, 180, 60, 365), g(1, 218, 182, 60, 385)]; s.add(nm + '_bowl', [loft(np.stack(R), cap=(True, True)), rb(*(lambda c: (c[0]-95, c[0]+95, c[1]-165, c[1]+165) if abs(d[0]) > .5 else (c[0]-165, c[0]+165, c[1]-95, c[1]+95))(at - d * 200), at[2] + 230, at[2] + 640, 26)], 'ceramic', node, label='Marine toilet'); s.add(nm + '_seat', [loft(np.stack([g(1, 214, 180, 58, z) if k else g(.98, 214, 180, 58, z) for k, z in ((1, 390), (1, 408), (0, 414))]), cap=(True, True))], 'plastic_white', node, label='Toilet seat')
    def hob(s, nm, c, ex, w=420, d=300, n=2, node='root'): c = A(c, float); ey = np.cross(Z_, unit(ex)); s.add(nm, plate(rrect(w, d, 14), 8, o=c + Z_ * 4, ex=ex, ey=ey, bev=1.5), 'gloss_black', node, label='Ceramic hob'); s.add(nm + '_rings', [sweep(np.c_[circ(r, n=40), np.zeros(40)] @ np.stack([unit(ex), ey, Z_]) + c + unit(ex) * w * (((k + .5) / n - .5) * .9) + Z_ * 8.4, 1.4, 5, closed=True) for k in range(n) for r in (w * .15, w * .10)], 'plastic_grey', node, label='Hob zones')
    def oven(s, nm, o, ex, w=440, h=270, node='root', trim='steel_brushed'):
        o, ex = A(o, float), unit(ex); n = np.cross(ex, Z_); s.add(nm + '_frame', plate(rrect(w, h, 8), 18, [rr2(-w*.44, w*.22, -h*.36, h*.36, 8)], o=o + n * 9, ex=ex, ey=Z_, bev=2), trim, node, label='Microwave oven'); s.add(nm + '_glass', plate(rrect(w * .66, h * .72, 6), 8, o=o + n * 10 - ex * w * .11, ex=ex, ey=Z_, bev=1), 'gloss_black', node, label='Oven door glass'); s.emat('screen_' + nm, art(s.slug, nm, 'label', 128, 48, title='12:45', accent=(80, 220, 180))); s.add(nm + '_clock', quad(o + n * 18.6 + ex * w * .36 + Z_ * h * .26, ex, Z_, w * .17, h * .13), 'screen_' + nm, node, d=n, label='Oven display'); s.add(nm + '_handle', tube([o + ex * w * .26 + Z_ * z + n * k for z, k in ((-h*.3, 18), (-h*.3, 46), (h*.1, 46), (h*.1, 18))], 6, 10, 8), trim, node, label='Oven handle')
    def hatch(s, nm, o, ex, ey, w, h, node='root', frame='alloy_anodised', lens='glass_acrylic', r=45, proud=16):
        o = A(o, float); n = np.cross(unit(ex), unit(ey)); s.add(nm + '_frame', plate(rrect(w, h, r), proud, [rrect(w - 70, h - 70, r * .7)], o=o + n * proud / 2, ex=ex, ey=ey, bev=3), frame, node, label='Deck hatch frame'); s.add(nm + '_lens', plate(rrect(w - 66, h - 66, r * .7), 9, o=o + n * (proud - 3), ex=ex, ey=ey, bev=1.5), lens, node, label='Hatch lens'); s.add(nm + '_dogs', [rb(-22, 22, -9, 9, 0, 12, 4).tf(np.stack([unit(ex), unit(ey), n]).T, o + unit(ex) * w * .28 * k + n * proud - unit(ey) * h * .36) for k in (1, -1)], 'plastic_black', node, label='Hatch handles')
    def lamp(s, nm, p, d, r=26, mat='light_cabin', trim='steel_polished', node='root'): s.add(nm + '_trim', lathe([(0, r * .8), (0, r * 1.25), (3, r * 1.25), (5, r), (3, r * .8)], p, d, 24, closed=True), trim, node, label='Lamp trim'); s.add(nm + '_lens', disc(A(p, float) + unit(d) * 1.5, d, r * .82, 2.5, 20, .8), mat, node, label='Lamp')
    def lamps(s, nm, P, d, r=26, mat='light_cabin', trim='steel_polished', node='root'): s.add(nm + '_trim', [lathe([(0, r * .8), (0, r * 1.25), (3, r * 1.25), (5, r), (3, r * .8)], p, d, 20, closed=True) for p in P], trim, node, label='Lamp trims'); s.add(nm + '_lens', [disc(A(p, float) + unit(d) * 1.5, d, r * .82, 2.5, 16, .8) for p in P], mat, node, label='Lamps')
    def speaker(s, nm, p, d, r=85, node='root'): d = unit(d); s.add(nm + '_grille', [lathe([(0, r), (6, r), (9, r * .92), (4, r * .8), (3, r * .3), (6, r * .22), (7, 0)], p, d, 36)] + [sweep([A(p) + d * 7 + a * r * .22, A(p) + d * 8 + a * r * .9], 2.4, 5) for a in [math.cos(t) * unit(np.cross(d, X_ if abs(d[0]) < .9 else Z_)) + math.sin(t) * np.cross(d, unit(np.cross(d, X_ if abs(d[0]) < .9 else Z_))) for t in np.arange(12) / 12 * TAU]], 'plastic_black', node, label='Speaker')
    def cups(s, nm, P, node='root'): s.add(nm, [lathe([(-70, 0), (-70, 34), (0, 38), (4, 47), (0, 50), (-2, 50)], p, Z_, 24) for p in P], 'steel_polished', node, label='Cup holders')
    def curtain(s, nm, a, b, z0, z1, waves=9, amp=26, mat='curtain', node='root'):
        a, b = A(a, float), A(b, float); t = np.linspace(0, 1, waves * 8 + 1); d = unit(b - a); n = np.array([-d[1], d[0]]); R = [np.c_[a + (b - a) * t[:, None] + n * (amp * k * np.sin(t * TAU * waves) + amp * .3 * np.sin(t * 17 + k * 3))[:, None], np.full(len(t), z)] for z, k in ((z0, 1), (z0 * .6 + z1 * .4, .9), (z0 * .15 + z1 * .85, .75), (z1, .5))]; s.add(nm, loft(np.stack(R), closed=False), mat, node, d=np.r_[n, 0], sharp=80, label='Curtain')
    def anchor(s, nm, tip, L=620, node='root'):
        """Plough anchor stowed on the bow roller, crown forward."""
        t = A(tip, float); s.add(nm, [exty([(p[0] + t[0], p[1] + t[2]) for p in ((-L, 95), (-L + 40, 130), (-L*.35, 95), (-L*.08, -30), (-L*.02, -70), (-L*.12, -60), (-L*.42, 45), (-L, 60))], t[1] - 9, t[1] + 9, 3), loft(np.stack([[t + (0, 0, -85), t + (-L*.1, 105, -150), t + (-L*.46, 150, -45), t + (-L*.40, 0, -20)], [t + (6, 0, -96), t + (-L*.1, 112, -164), t + (-L*.48, 158, -52), t + (-L*.41, 0, -34)]]), closed=True, cap=(True, True)), loft(np.stack([[t + (0, 0, -85), t + (-L*.40, 0, -20), t + (-L*.46, -150, -45), t + (-L*.1, -105, -150)], [t + (6, 0, -96), t + (-L*.41, 0, -34), t + (-L*.48, -158, -52), t + (-L*.1, -112, -164)]]), closed=True, cap=(True, True))], 'steel_polished', node, label='Plough anchor'); return nm
    def antenna(s, nm, base, h=1500, node='root'): b = A(base, float); s.add(nm, [lathe([(0, 0), (0, 26), (30, 24), (60, 14), (110, 12), (120, 8), (h, 2.6), (h, 0)], b, Z_, 12)], 'plastic_white', node, label='VHF antenna')
    def wiper(s, nm, G, u, v=.4, L=460, sw=12, parent='root'):
        """Screen wiper parked on a glass patch, pivoting about the local glass normal."""
        p, n, q = G.at([(u, v)])[0], G.nat([(u, v)])[0], G.at([(u, G.N - 1)])[0]; d = unit(q - p); d = unit(d - n * (d @ n)); e = np.cross(n, d); s.node(nm, parent, p, up=n, moves=True); a = p + n * 26; t = a + d * L * .62 - n * 6; f = unit(d * math.cos(math.radians(sw)) + e * math.sin(math.radians(sw))); s.add(nm + '_arm', [lathe([(-6, 0), (-6, 17), (30, 14), (34, 0)], p, n, 18), sweep([a, a + d * L * .3 + n * 6, t], None, 8, sec=lambda k, i: ell(4, 8, 8, 4), up=n)], 'alloy_black', nm, label='Wiper arm'); s.add(nm + '_blade', [sweep([t - f * L * .5 - n * 6, t + f * L * .5 - n * 6], None, 8, sec=lambda k, i: ell(9, 5, 8, 4), up=n)], 'rubber_black', nm, label='Wiper blade')
    def rails(s, nm, path, posts=(), r=12.7, R=0, node='root', mat='steel_polished', label='Guard rail', fl_=28):
        """path: 3D rail line; posts: (top, base) pairs."""
        s.add(nm, [tube(path, r, R, 12)] + [q for t, b in posts for q in post(b, t, r * .94, fl_)], mat, node, label=label)
    def waterline(s, hull, x0, n=40):
        """Waterplane outline at z = 0 (glTF x, z metres): lets the viewer keep the sea out of the hull."""
        i = np.arange(hull.M); P = []
        for k in np.linspace(0, hull.M - 1, n).astype(int):
            z = hull.P[k, :, 2]; j = np.argwhere((z[:-1] < 0) & (z[1:] >= 0))
            if len(j) and hull.P[k, 0, 0] >= x0 - 5: j = j[0][0]; t = -z[j] / (z[j+1] - z[j]); q = hull.P[k, j] * (1-t) + hull.P[k, j+1] * t; P.append((q[1] / 1000, q[0] / 1000))
        return [[round(float(a), 3), round(float(b), 3)] for a, b in P] + [[round(float(-a), 3), round(float(b), 3)] for a, b in P[::-1]]
