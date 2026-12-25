"""
kernel.py - shared modelling kernel for the vehicle studio (runs inside Blender's bpy module).

TECHNICAL INFRASTRUCTURE ONLY. There is no vehicle geometry in this file: it provides surface
construction (loft / sweep / lathe / bevelled plate / boolean / subdivision), standardised hardware
(ISO bolts, spokes, roller chain), PBR materials, AO baking and export. Every vehicle is modelled in
its own file from its own measured references.

Author space: millimetres, x = forward, y = left, z = up. Export space: glTF metres, +Z forward, +Y up.
"""
import bpy, bmesh, math, json, os
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
from PIL import Image, ImageDraw, ImageFont, ImageFilter

TAU = 2 * math.pi
A = np.asarray
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, '..', '.work')


def v3(*a): return np.array(a, float)
def norm(v): return float(np.linalg.norm(v))
def unit(v):
    v = A(v, float); n = np.linalg.norm(v)
    if n < 1e-12: raise ValueError('zero-length direction')
    return v / n
def smooth(t): t = np.clip(t, 0, 1); return t * t * (3 - 2 * t)
def polar(r, deg, o=(0, 0)): a = math.radians(deg); return np.array([o[0] + r * math.cos(a), o[1] + r * math.sin(a)])


def rotm(axis, ang):
    x, y, z = unit(axis); c, s = math.cos(ang), math.sin(ang); C = 1 - c
    return np.array([[c + x*x*C, x*y*C - z*s, x*z*C + y*s], [y*x*C + z*s, c + y*y*C, y*z*C - x*s], [z*x*C - y*s, z*y*C + x*s, c + z*z*C]])


class M:
    """Light mesh container: vertices, polygons, per-corner UVs (100 mm = 1 UV unit unless stated)."""
    def __init__(s, v, f, uv=None):
        s.v = A(v, float).reshape(-1, 3); s.f = [tuple(int(i) for i in q) for q in f]
        s.uv = None if uv is None else A(uv, float).reshape(-1, 2)
    def tf(s, R=None, t=None, o=None):
        v = s.v.copy()
        if o is not None: v = v - A(o)
        if R is not None: v = v @ A(R).T
        if o is not None: v = v + A(o)
        if t is not None: v = v + A(t)
        return M(v, s.f, s.uv)
    def mirror(s, ax=1):
        v = s.v.copy(); v[:, ax] *= -1; f = [q[::-1] for q in s.f]; uv = None
        if s.uv is not None:
            uv = []; k = 0
            for q in s.f: uv.append(s.uv[k:k+len(q)][::-1]); k += len(q)
            uv = np.vstack(uv)
        return M(v, f, uv)
    def cuv(s):
        if s.uv is None: s.uv = boxuv(s)
        return s.uv


def join(*ms):
    v, f, uv, k = [], [], [], 0
    for m in ms:
        if m is None: continue
        if isinstance(m, (list, tuple)): m = join(*m)
        v.append(m.v); f += [tuple(i + k for i in q) for q in m.f]; uv.append(m.cuv()); k += len(m.v)
    return M(np.vstack(v), f, np.vstack(uv))


def boxuv(m):
    out = []
    for q in m.f:
        p = m.v[list(q)]; n = np.abs(np.cross(p[1] - p[0], p[2] - p[0])); a = int(np.argmax(n))
        out.append(np.delete(p, a, 1) / 100)
    return np.vstack(out)


# ---------------------------------------------------------------- curves
def arc_pts(c, a, b, seg):
    u, w = a - c, b - c; ang = math.acos(np.clip(u @ w / (norm(u) * norm(w)), -1, 1))
    if ang < 1e-6: return np.vstack([a, b])
    t = np.linspace(0, 1, seg + 1)[:, None]
    return c + (np.sin((1 - t) * ang) * u + np.sin(t * ang) * w) / math.sin(ang)


def fillet(pts, r, seg=5, closed=False):
    """Round the corners of a 2D/3D polyline with true tangent arcs (mandrel bends / machined radii)."""
    pts = [A(p, float) for p in pts]; n = len(pts); r = [r] * n if np.isscalar(r) else r; out = []
    for i, p in enumerate(pts):
        if (not closed and i in (0, n - 1)) or r[i] <= 0: out.append(p[None]); continue
        a, b = pts[i - 1] - p, pts[(i + 1) % n] - p; la, lb = norm(a), norm(b)
        ua, ub = a / la, b / lb; phi = math.acos(np.clip(ua @ ub, -1, 1))
        if phi > math.pi - 1e-3 or phi < 1e-3: out.append(p[None]); continue
        tl = min(r[i] / math.tan(phi / 2), .49 * la, .49 * lb); rr = tl * math.tan(phi / 2)
        out.append(arc_pts(p + unit(ua + ub) * rr / math.sin(phi / 2), p + ua * tl, p + ub * tl, seg))
    return np.vstack(out)


def arclen(P): return np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]


def densify(P, step):
    P = A(P, float); out = [P[0]]
    for a, b in zip(P[:-1], P[1:]):
        k = max(1, int(math.ceil(norm(b - a) / step)))
        out += [a + (b - a) * i / k for i in range(1, k + 1)]
    return np.array(out)


def spline(pts, n, closed=False):
    """Centripetal Catmull-Rom through pts, resampled to n points uniform in arc length."""
    P = A(pts, float)
    Q = np.vstack([P[-1], P, P[0], P[1]]) if closed else np.vstack([2 * P[0] - P[1], P, 2 * P[-1] - P[-2]])
    out = []
    for i in range(1, len(Q) - 2):
        p0, p1, p2, p3 = Q[i-1:i+3]; t0 = 0; t1 = t0 + max(norm(p1-p0), 1e-6) ** .5; t2 = t1 + max(norm(p2-p1), 1e-6) ** .5; t3 = t2 + max(norm(p3-p2), 1e-6) ** .5
        t = np.linspace(t1, t2, 24, endpoint=False)[:, None]
        a1 = (t1-t)/(t1-t0)*p0 + (t-t0)/(t1-t0)*p1; a2 = (t2-t)/(t2-t1)*p1 + (t-t1)/(t2-t1)*p2; a3 = (t3-t)/(t3-t2)*p2 + (t-t2)/(t3-t2)*p3
        b1 = (t2-t)/(t2-t0)*a1 + (t-t0)/(t2-t0)*a2; b2 = (t3-t)/(t3-t1)*a2 + (t-t1)/(t3-t1)*a3
        out.append((t2-t)/(t2-t1)*b1 + (t-t1)/(t2-t1)*b2)
    D = np.vstack(out + [P[:1] if closed else P[-1:]]); s = arclen(D)
    q = np.linspace(0, s[-1], n, endpoint=not closed)
    return np.stack([np.interp(q, s, D[:, k]) for k in range(D.shape[1])], 1)


def curve1(xs, ys):
    """Smooth 1D profile through control points (monotone-ish Catmull), returns callable."""
    D = spline(np.c_[xs, ys], 400); o = np.argsort(D[:, 0]); return lambda x: np.interp(x, D[o, 0], D[o, 1])


def frames(P, up=None, closed=False):
    P = A(P, float); m = len(P)
    if closed: T = np.roll(P, -1, 0) - np.roll(P, 1, 0)
    else: T = np.gradient(P, axis=0); T[0] = P[1] - P[0]; T[-1] = P[-1] - P[-2]
    T /= np.linalg.norm(T, axis=1)[:, None]
    u = A(up if up is not None else ((0, 0, 1) if abs(T[0][2]) < .9 else (1, 0, 0)), float)
    n = unit(u - T[0] * (u @ T[0])); N = [n]
    for i in range(1, m + (1 if closed else 0)):
        a, b = P[i - 1], P[i % m]; v1 = b - a; c1 = v1 @ v1
        nl = n - (2 / c1) * (v1 @ n) * v1; tl = T[i - 1] - (2 / c1) * (v1 @ T[i - 1]) * v1
        v2 = T[i % m] - tl; c2 = v2 @ v2; n = nl - (2 / c2) * (v2 @ nl) * v2 if c2 > 1e-14 else nl
        n = unit(n - T[i % m] * (n @ T[i % m])); N.append(n)
    N = np.array(N)
    if closed:
        e, N = N[-1], N[:-1]; b0 = np.cross(T[0], N[0]); tw = math.atan2(e @ b0, e @ N[0]); s = np.arange(m) / m
        B = np.cross(T, N); N = np.cos(-tw * s)[:, None] * N + np.sin(-tw * s)[:, None] * B
    return T, N, np.cross(T, N)


def ell(rx, ry=None, n=24, e=2.0, ph=0.0):
    """Super-ellipse section (e=2 ellipse, larger = squarer)."""
    th = np.arange(n) / n * TAU + ph; ry = rx if ry is None else ry; c, s = np.cos(th), np.sin(th)
    return np.stack([rx * np.sign(c) * np.abs(c) ** (2 / e), ry * np.sign(s) * np.abs(s) ** (2 / e)], 1)


# ---------------------------------------------------------------- surfaces
def loft(R, closed=True, wrap=False, cap=(False, False), uvk=None):
    """Quad surface through rings R (m,n,3). wrap closes the loft direction as well (torus)."""
    R = A(R, float); m, n, _ = R.shape; v = R.reshape(-1, 3)
    du = np.linalg.norm(np.roll(R, -1, 1) - R, axis=2).mean(0); uu = np.r_[0, np.cumsum(du)] / 100
    dv = np.linalg.norm(np.roll(R, -1, 0) - R, axis=2).mean(1); vv = np.r_[0, np.cumsum(dv)] / 100
    if uvk: uu = np.linspace(0, uvk[0], n + 1) if uvk[0] else uu; vv = np.linspace(0, uvk[1], m + (1 if wrap else 0)) if uvk[1] else vv
    I = np.arange(m if wrap else m - 1); J = np.arange(n if closed else n - 1)
    ii, jj = [k.ravel() for k in np.meshgrid(I, J, indexing='ij')]; i1, j1 = (ii + 1) % m, (jj + 1) % n
    f = np.stack([ii*n + jj, ii*n + j1, i1*n + j1, i1*n + jj], 1)
    uv = np.stack([np.stack([uu[jj], vv[ii]], 1), np.stack([uu[jj+1], vv[ii]], 1), np.stack([uu[jj+1], vv[ii+1]], 1), np.stack([uu[jj], vv[ii+1]], 1)], 1).reshape(-1, 2)
    f = [tuple(q) for q in f.tolist()]
    for e, on in enumerate(cap):
        if not on: continue
        q = list(range(n)) if e else list(range(n))[::-1]; b = (m - 1) * n if e else 0
        f.append(tuple(b + i for i in q)); p = v[[b + i for i in q]]; c = p.mean(0); T, B = unit(p[0] - c), None
        w = p - c; k = np.cross(w[0], w[n // 4]); B = unit(np.cross(k, T)); uv = np.vstack([uv, np.stack([w @ T, w @ B], 1) / 100])
    return M(v, f, uv)


def radii(r, s):
    if callable(r): return A([r(x) for x in s], float)
    r = A(r, float); return np.full(len(s), float(r)) if r.ndim == 0 else (np.interp(s, r[:, 0], r[:, 1]) if r.ndim == 2 else r)


def sweep(P, r=None, n=24, sec=None, cap=(True, True), up=None, closed=False, bev=.6, uvk=None):
    """Sweep a section along a path. r: scalar | [(s_mm, r)] | f(s). sec: f(s, i) -> (n,2) in (normal, binormal)."""
    P = A(P, float); s = arclen(P); T, N, B = frames(P, up, closed)
    if sec is None: rr = radii(r, s); O = rr[:, None, None] * ell(1, n=n)[None]
    else: O = np.stack([sec(x, i) for i, x in enumerate(s)])
    R = P[:, None] + O[..., :1] * N[:, None] + O[..., 1:] * B[:, None]
    if closed: return loft(R, wrap=True, uvk=uvk)
    R = list(R)
    def lid(k, sg):
        c = R[k].mean(0); d = R[k] - c; q = np.linalg.norm(d, axis=1).mean(); g = min(bev, q * .45)
        return [c + d * (1 - .3 * g / q) + T[k] * sg * g * .7, c + d * (1 - g / q) + T[k] * sg * g] if bev else []
    a, b = (lid(0, -1)[::-1] if cap[0] else []), (lid(-1, 1) if cap[1] else [])
    return loft(np.stack(a + R + b), cap=cap, uvk=uvk)


def lathe(prof, o=(0, 0, 0), ax=(0, 1, 0), n=64, closed=False, up=None, uvk=None):
    """Revolve profile [(x along axis, r)] about axis through o. closed=True: profile is a closed ring section."""
    ax = unit(ax); u = A(up if up is not None else ((0, 0, 1) if abs(ax[2]) < .9 else (1, 0, 0)), float)
    N = unit(u - ax * (u @ ax)); B = np.cross(ax, N); th = np.arange(n) / n * TAU; C = np.cos(th)[:, None] * N + np.sin(th)[:, None] * B
    prof = [A(p, float) for p in prof]; o = A(o, float)
    p0, p1 = prof[0][1] < 1e-6, prof[-1][1] < 1e-6
    body = prof[(1 if p0 and not closed else 0):(len(prof) - 1 if p1 and not closed else None)]
    m = loft(np.stack([o + ax * x + C * r for x, r in body]), wrap=closed, uvk=uvk); v, f, uv = [m.v], list(m.f), [m.uv]; k = len(m.v)
    for on, pt, b, rev in ((p0, prof[0], 0, True), (p1, prof[-1], (len(body) - 1) * n, False)):
        if not on or closed: continue
        v.append((o + ax * pt[0])[None])
        for j in range(n):
            a, c = b + j, b + (j + 1) % n; f.append((k, c, a) if rev else (k, a, c)); q = [(0, 0), C[(j+1) % n] @ np.c_[N, B] * .05, C[j] @ np.c_[N, B] * .05]; uv.append(A(q if rev else [q[0], q[2], q[1]]))
        k += 1
    return M(np.vstack(v), f, np.vstack(uv))


# ---------------------------------------------------------------- blender mesh bridge
def to_bm(m, dist=None):
    bm = bmesh.new(); vs = [bm.verts.new(p) for p in m.v]; bm.verts.ensure_lookup_table()
    uvl = bm.loops.layers.uv.new('UVMap'); uv = m.cuv(); k = 0
    for q in m.f:
        try: fc = bm.faces.new([vs[i] for i in q])
        except ValueError: k += len(q); continue
        for j, l in enumerate(fc.loops): l[uvl].uv = uv[k + j]
        k += len(q)
    if dist: bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=dist)
    return bm


def from_me(me):
    v = np.empty(len(me.vertices) * 3); me.vertices.foreach_get('co', v); f = [tuple(p.vertices) for p in me.polygons]; uv = None
    if me.uv_layers: uv = np.empty(len(me.loops) * 2); me.uv_layers[0].data.foreach_get('uv', uv)
    return M(v.reshape(-1, 3), f, uv)


def modded(m, mods, others=()):
    """Run Blender modifiers on a container and read back the evaluated mesh."""
    def ob(x):
        bm = to_bm(x, 1e-4); bmesh.ops.recalc_face_normals(bm, faces=bm.faces); me = bpy.data.meshes.new('t'); bm.to_mesh(me); bm.free()
        o = bpy.data.objects.new('t', me); bpy.context.scene.collection.objects.link(o); return o
    o = ob(m); ex = [ob(x) for x in others]
    for k, (typ, kw) in enumerate(mods):
        md = o.modifiers.new(str(k), typ)
        for a, b in kw.items(): setattr(md, a, ex[b[1]] if isinstance(b, tuple) and b[0] == 'obj' else b)
    dg = bpy.context.evaluated_depsgraph_get(); dg.update(); me = bpy.data.meshes.new_from_object(o.evaluated_get(dg)); r = from_me(me)
    for x in [o] + ex: bpy.data.objects.remove(x, do_unlink=True)
    return r


def boolean(a, b, op='DIFFERENCE', bev=0, seg=2, ang=30):
    mods = [('BOOLEAN', dict(operation=op, solver='EXACT', object=('obj', 0)))]
    if bev: mods.append(('BEVEL', dict(width=bev, segments=seg, limit_method='ANGLE', angle_limit=math.radians(ang), use_clamp_overlap=True)))
    r = modded(a, mods, [b]); r.uv = None; return r


def bevel(m, w, seg=2, ang=30): r = modded(m, [('BEVEL', dict(width=w, segments=seg, limit_method='ANGLE', angle_limit=math.radians(ang)))]); r.uv = None; return r
def subd(m, lv=2): return modded(m, [('SUBSURF', dict(levels=lv, render_levels=lv))])


def plate(outline, th, holes=(), o=(0, 0, 0), ex=(1, 0, 0), ey=(0, 0, 1), bev=.4, bres=1):
    """Machined / stamped plate: 2D outline with holes, thickness th along ex x ey, chamfered edges."""
    cu = bpy.data.curves.new('p', 'CURVE'); cu.dimensions = '2D'; cu.fill_mode = 'BOTH'
    for lp in [outline] + list(holes):
        lp = A(lp, float); sp = cu.splines.new('POLY'); sp.points.add(len(lp) - 1); sp.use_cyclic_u = True
        for p, q in zip(sp.points, lp): p.co = (q[0], q[1], 0, 1)
    bev = min(bev, th * .49); cu.extrude = th / 2 - bev; cu.bevel_depth = bev; cu.bevel_resolution = bres; cu.offset = -bev
    ob = bpy.data.objects.new('p', cu); bpy.context.scene.collection.objects.link(ob); dg = bpy.context.evaluated_depsgraph_get(); dg.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg)); r = from_me(me); bpy.data.objects.remove(ob, do_unlink=True)
    bm = to_bm(M(r.v, r.f, None), 1e-3); bmesh.ops.recalc_face_normals(bm, faces=bm.faces); me = bpy.data.meshes.new('q'); bm.to_mesh(me); bm.free(); r = from_me(me)
    ex, ey = unit(ex), unit(ey); ez = np.cross(ex, ey)
    v = A(o, float) + r.v[:, :1] * ex + r.v[:, 1:2] * ey + r.v[:, 2:] * ez; return M(v, r.f, None)


def circ(r, c=(0, 0), n=32, ph=0): t = np.arange(n) / n * TAU + ph; return np.stack([c[0] + r * np.cos(t), c[1] + r * np.sin(t)], 1)
def rrect(w, h, r, c=(0, 0), seg=5): return fillet([(c[0]-w/2, c[1]-h/2), (c[0]+w/2, c[1]-h/2), (c[0]+w/2, c[1]+h/2), (c[0]-w/2, c[1]+h/2)], r, seg, True)
def slot(a, b, r, seg=10):
    a, b = A(a, float), A(b, float); d = unit(b - a); g = math.atan2(d[1], d[0]); t = np.linspace(-math.pi/2, math.pi/2, seg)
    return np.vstack([b + r * np.stack([np.cos(g+t), np.sin(g+t)], 1), a - r * np.stack([np.cos(g+t), np.sin(g+t)], 1)])


# ---------------------------------------------------------------- standard hardware
def bvh(m): return BVHTree.FromPolygons([tuple(p) for p in m.v], m.f)


def weld(target, p_in, p_out, r, bead=2.3, pitch=2.1, back=70, amp=.07, n=7, ry=None):
    """TIG bead ('stack of dimes') following the true intersection of a tube with a target surface."""
    d = unit(A(p_out, float) - p_in); u = A((0, 1, 0), float) if abs(d[1]) < .9 else A((0, 0, 1), float); a = unit(u - d * (u @ d)); b = np.cross(d, a); pts = []
    for t in np.linspace(0, TAU, 96, endpoint=False):
        o = A(p_in, float) + d * back + a * (ry or r) * math.cos(t) + b * r * math.sin(t); h = target.ray_cast(Vector(o), Vector(-d), back * 2.2)
        if h[0] is not None: pts.append(A(h[0]))
    if len(pts) < 24: return None
    L = arclen(np.vstack([pts, pts[:1]]))[-1]; k = int(L / pitch) * 3; P = spline(pts, k, closed=True); ph = np.arange(k) % 3
    rad = .82 * bead * np.where(ph == 0, 1 - amp, np.where(ph == 1, 1 + amp * .35, 1.0)); T, N, B = frames(P, None, True); O = ell(1, n=n)
    return loft(P[:, None] + rad[:, None, None] * (O[None, :, :1] * N[:, None] + O[None, :, 1:] * B[:, None]), wrap=True)


def hexr(k, th): return k / 2 / np.cos((th + math.pi / 6) % (math.pi / 3) - math.pi / 6)


def bolt(p, d, D=8.5, H=4, k=4, depth=None, n=24, c=.5, dome=0):
    """Socket-head cap screw with a real hexagon recess. p = seat point, d = outward direction."""
    d = unit(d); u = A((0, 0, 1) if abs(d[2]) < .9 else (1, 0, 0), float); a = unit(u - d * (u @ d)); b = np.cross(d, a); th = np.arange(n) / n * TAU
    depth = depth or H * .62; hx = hexr(k, th); one = np.ones(n); R = [(0, one*D/2), (H-c, one*D/2), (H-c*.3, one*(D/2-c*.35)), (H+dome*.4, one*(D/2-c)), (H+dome, hx+.45), (H+dome-.35, hx), (H-depth, hx)]
    ring = lambda x, r: A(p, float) + d * x + (r * np.cos(th))[:, None] * a + (r * np.sin(th))[:, None] * b
    return loft(np.stack([ring(x, r) for x, r in R]), cap=(True, True))


def hexnut(p, d, k=15, H=8, bore=5, n=24, c=1.0):
    d = unit(d); u = A((0, 0, 1) if abs(d[2]) < .9 else (1, 0, 0), float); a = unit(u - d * (u @ d)); b = np.cross(d, a); th = np.arange(n) / n * TAU; hx = hexr(k, th); cr = np.minimum(hx, k / 2 * 1.06)
    ring = lambda x, r: A(p, float) + d * x + (r * np.cos(th))[:, None] * a + (r * np.sin(th))[:, None] * b
    return loft(np.stack([ring(0, cr*.97), ring(c*.5, hx), ring(H-c*.6, hx), ring(H, cr*.96), ring(H, np.full(n, bore+.4)), ring(H-.5, np.full(n, bore)), ring(H-2, np.full(n, bore))]), cap=(True, True))


def lace(c, N, X, flL, flR, erd, rimy=2.0, r=1.0, nip=(2.05, 11.5), n=6, ph=0.0):
    """J-bend spokes, X-cross with the outer crossing interlaced. flL/flR = (y, hole radius, flange thickness). Returns (spokes, nipples)."""
    S, Q = [], []; K = N // 2; c = A(c, float)
    for side, (fy, fr, ft) in ((1, flL), (-1, flR)):
        W = []
        for k in range(K):
            dr = 1 if k % 2 == 0 else -1; al = ph + TAU * k / K + (0 if side > 0 else math.pi / K); be = al + dr * TAU * X / K
            out = side if dr > 0 else -side  # trailing spokes leave on the outside of the flange
            H = v3(fr * math.cos(al), fy, fr * math.sin(al)); E = H + v3(0, out * (ft / 2 + r + .15), 0); Z = v3(erd * math.cos(be), side * rimy, erd * math.sin(be)); W.append((dr, out, H, E, Z))
        for i, (dr, out, H, E, Z) in enumerate(W):
            best = None
            if X >= 2:
                for j, (d2, o2, H2, E2, Z2) in enumerate(W):
                    if d2 == dr: continue
                    a, b = (Z - E)[[0, 2]], (Z2 - E2)[[0, 2]]; q = (E2 - E)[[0, 2]]; det = a[0] * -b[1] + b[0] * a[1]
                    if abs(det) < 1e-9: continue
                    t = (q[0] * -b[1] + b[0] * q[1]) / det; u = (a[0] * q[1] - a[1] * q[0]) / det
                    if 0 < t < .92 and 0 < u < .92 and (best is None or t > best[0]): best = (t, E2 + (Z2 - E2) * u)
            path = [H - v3(0, out * (ft / 2 + 1.1), 0), E]
            if best:
                t, q = best; w = E + (Z - E) * t; mid = (w[1] + q[1]) / 2; w[1] = mid - out * r * 1.02; path.append(w)
            path.append(Z); P = fillet(path, [0, 2.2, 0, 0][:len(path)], 4); S.append(sweep(P, r, n, bev=.3)); d = unit(path[-1] - path[-2]); S.append(lathe([(-1.0, 0), (-1.0, 1.4), (-.3, 2.1), (.35, 2.1), (.5, 1.0)], path[0], (0, out, 0), 8))
            nr, nl = nip; Q.append(lathe([(-nl, r), (-nl, nr*.86), (-nl+.5, nr), (-nl*.45, nr), (-nl*.4, nr*.97), (2, nr*.97)], Z, d, 8))
    m, q = join(*S), join(*Q); m.v += c; q.v += c; return m, q


def belt(cs, step=2.0):
    """Closed belt/chain line round circles [(x, z, rho)], rho > 0 = centre on the right of travel. Returns polyline (closed, last != first)."""
    n = len(cs); C = [A(c[:2], float) for c in cs]; ro = [c[2] for c in cs]; tan = []
    for i in range(n):
        j = (i + 1) % n; d = C[j] - C[i]; D = norm(d); g = math.atan2(d[1], d[0]) + math.acos((ro[i] - ro[j]) / D); m = v3(math.cos(g), math.sin(g)); tan.append((C[i] + m * ro[i], C[j] + m * ro[j]))
    out = []
    for i in range(n):
        a, b = tan[i - 1][1], tan[i][0]; c = C[i]; t0 = math.atan2(*(a - c)[::-1]); t1 = math.atan2(*(b - c)[::-1]); dt = t1 - t0
        if ro[i] > 0: dt = -((-dt) % TAU)
        else: dt = dt % TAU
        k = max(2, int(abs(dt) * abs(ro[i]) / step)); t = t0 + dt * np.linspace(0, 1, k + 1); out.append(np.stack([c[0] + abs(ro[i]) * np.cos(t), c[1] + abs(ro[i]) * np.sin(t)], 1))
        e = tan[i][1]; q = max(1, int(norm(e - b) / (step * 6))); out.append(b + (e - b) * (np.arange(1, q) / q)[:, None])
    P = np.vstack(out); return P[np.r_[True, np.linalg.norm(np.diff(P, axis=0), axis=1) > 1e-6]]


def on_path(P, s):
    Q = np.vstack([P, P[:1]]); L = arclen(Q); s = np.asarray(s) % L[-1]; return np.stack([np.interp(s, L, Q[:, k]) for k in range(Q.shape[1])], -1)


def chain_links(width=3.3, t=1.3, h=8.6, rol=3.88, pin=1.85, pitch=12.7, waist=.62, n=14):
    """Bush roller chain (ISO 606 pitch). Returns (inner link, outer link): origin at first pin, x along pitch, y lateral, z outward."""
    def eight(h, w):
        a = np.linspace(math.radians(52), math.radians(308), n); R = h / 2; L = np.stack([R * np.cos(a), R * np.sin(a)], 1); mid = pitch / 2
        return np.vstack([L, [(mid, -R * w)], np.stack([pitch - R * np.cos(a), -R * np.sin(a)], 1), [(mid, R * w)]])
    y0 = width / 2 + t / 2; y1 = y0 + t + .12; i = []; o = []; pn = []
    for s in (1, -1):
        i.append(plate(eight(h, waist), t, o=(0, s * y0, 0), bev=.22, bres=0)); o.append(plate(eight(h * .97, waist * .95), t, o=(0, s * y1, 0), bev=.22, bres=0))
        for x in (0, pitch): pn.append(lathe([(0, 0), (0, pin * .8), (-.25, pin), (-.7, pin)], (x, s * (y1 + t / 2 + .3), 0), (0, s, 0), 10))
    for x in (0, pitch): i.append(lathe([(-width / 2, 2.4), (-width / 2, rol - .2), (-width / 2 + .2, rol), (width / 2 - .2, rol), (width / 2, rol - .2), (width / 2, 2.4)], (x, 0, 0), (0, 1, 0), 14))
    q = join(*o); return join(*i), join(q, *pn), len(q.f)


def sprocket(T, pitch=12.7, rol=3.88, tip=None, ph=0.0, seat=5, tipw=.32):
    """Tooth outline: roller seats on the pitch circle, straight flanks, narrow tips. ph = angle of roller seat 0."""
    R = pitch / 2 / math.sin(math.pi / T); rs = rol * 1.04; tp = tip or R + rol * .82; out = []
    for i in range(T):
        a = ph + TAU * i / T; c = R * v3(math.cos(a), math.sin(a)); er, et = v3(math.cos(a), math.sin(a)), v3(-math.sin(a), math.cos(a))
        for q in np.linspace(-1.12, 1.12, seat): out.append(c - er * rs * math.cos(q) + et * rs * math.sin(q))
        b = a + math.pi / T; w = math.pi / T * tipw; out += [tp * v3(math.cos(b - w), math.sin(b - w)), tp * v3(math.cos(b + w), math.sin(b + w))]
    return np.array(out), R


def gridm(G, UV, closed=False):
    """Open quad grid (m,n,3) with explicit UVs (m,n,2)."""
    G, UV = A(G, float), A(UV, float); m, n = G.shape[:2]; f, uv = [], []
    for i in range(m - 1):
        for j in range(n - 1): f.append((i*n+j, i*n+j+1, (i+1)*n+j+1, (i+1)*n+j)); uv += [UV[i, j], UV[i, j+1], UV[i+1, j+1], UV[i+1, j]]
    return M(G.reshape(-1, 3), f, uv)


def patch(fn, nu, nv, inner, ur=(0, 1), vr=(0, 1)):
    """Conformal surface patch (decals, badges): fn(u, v) -> point, u/v in 0..1. Wound so normals point away from `inner`."""
    U, V = np.linspace(0, 1, nu), np.linspace(0, 1, nv); G = A([[fn(u, v) for v in V] for u in U]); UV = A([[(ur[0] + (ur[1]-ur[0]) * u, vr[0] + (vr[1]-vr[0]) * v) for v in V] for u in U]); m = gridm(G, UV)
    q = m.f[len(m.f) // 2]; a = m.v[list(q)]; nn = np.cross(a[1] - a[0], a[2] - a[0])
    if nn @ (a.mean(0) - A(inner(.5, .5) if callable(inner) else inner, float)) < 0:
        uv = m.uv.reshape(-1, 4, 2)[:, ::-1].reshape(-1, 2); m = M(m.v, [f[::-1] for f in m.f], uv)
    return m


def tube_decal(p0, p1, r, s0, s1, a0, a1, side=-1, off=.14, nu=2, nv=14):
    """Vinyl decal wrapped on a tube; angles in degrees from the tube's top towards the given side (-1 = right). Reads correctly from that side."""
    p0, p1 = A(p0, float), A(p1, float); d = unit(p1 - p0); up = A((0, 0, 1) if abs(d[2]) < .94 else (1, 0, 0), float); u = unit(up - d * (up @ d)); b = v3(0, side, 0); b = unit(b - d * (b @ d) - u * (b @ u)); rr = r if callable(r) else (lambda s: r)
    fwd = np.cross(d, u) @ b > 0  # keep lettering readable whatever the tube angle
    def fn(x, y): s = s0 + (s1 - s0) * (x if fwd else 1 - x); a = math.radians(a1 + (a0 - a1) * y); return p0 + d * s + (rr(s) + off) * (math.cos(a) * u + math.sin(a) * b)
    return patch(fn, nu, nv, p0 + d * (s0 + s1) / 2)


def text_png(slug, name, text, fnt, size, W, H, col=(236, 232, 222), outline=0, squeeze=1.0, dy=0, var=None, extra=None):
    """Transparent decal artwork; outline>0 draws hollow lettering."""
    f = font(fnt, size)
    if var:
        try: f.set_variation_by_axes(var)
        except Exception: pass
    x0, y0, x1, y1 = f.getbbox(text, stroke_width=outline); w, h = x1 - x0, y1 - y0; L = Image.new('L', (w + 8, h + 8), 0); d = ImageDraw.Draw(L); d.text((4 - x0, 4 - y0), text, font=f, fill=255, stroke_width=outline, stroke_fill=255)
    if outline: I = Image.new('L', L.size, 0); ImageDraw.Draw(I).text((4 - x0, 4 - y0), text, font=f, fill=255); L = Image.fromarray(np.clip(np.asarray(L).astype(int) - np.asarray(I), 0, 255).astype(np.uint8))
    k = min(W * .97 / L.width, H * .94 / (L.height * squeeze)); L = L.resize((max(1, int(L.width * k)), max(1, int(L.height * k * squeeze))), Image.LANCZOS); a = Image.new('L', (W, H), 0); a.paste(L, ((W - L.width) // 2, (H - L.height) // 2 + dy))
    if extra: extra(ImageDraw.Draw(a), W, H)
    im = np.zeros((H, W, 4), np.uint8); im[..., :3] = col; im[..., 3] = np.asarray(a); return save(slug, name, im)


def fuse(parts, voxel=2.2, smooth_it=8, ratio=.5):
    """Monocoque shell: closed volumes are unioned in a voxel field, relaxed into blended junctions, then reduced. For moulded carbon and castings."""
    m = join(*parts); m.uv = np.zeros((sum(len(f) for f in m.f), 2)); mods = [('REMESH', dict(mode='VOXEL', voxel_size=voxel, adaptivity=0.0)), ('SMOOTH', dict(factor=.5, iterations=smooth_it))]
    D = modded(m, mods); D.uv = None; bm = to_bm(D); bm.normal_update(); bm.verts.ensure_lookup_table(); nrm = np.array([v.normal[:] for v in bm.verts]); bm.free()
    r = modded(D, [('DECIMATE', dict(decimate_type='COLLAPSE', ratio=ratio))]) if ratio < 1 else D; r.uv = None; r.dense = (D.v, nrm); return r


def cut(m, planes):
    """Insert edge loops where planes (point, normal) cross the mesh, so paint boundaries are crisp."""
    bm = to_bm(m)
    for co, no in planes: bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=Vector(co), plane_no=Vector(unit(no)), dist=.02)
    me = bpy.data.meshes.new('c'); bm.to_mesh(me); bm.free(); r = from_me(me); r.uv = None; r.dense = getattr(m, 'dense', None); return r


def project_decal(tree, o, ex, ey, w, h, view, nu=28, nv=8, off=.42, far=300):
    """Decal draped on any surface: a w x h rectangle centred at o is projected along view (pointing into the surface)."""
    ex, ey, view = unit(ex), unit(ey), unit(view); P, UV, F, uv, ix = [], [], [], [], {}
    for i in range(nu):
        for j in range(nv):
            u, v = i / (nu - 1), j / (nv - 1); q = A(o, float) + ex * (u - .5) * w + ey * (v - .5) * h - view * far; hit = tree.ray_cast(Vector(q), Vector(view), far * 2)
            if hit[0] is None: continue
            n = A(hit[1]); n = n if n @ view < 0 else -n; ix[(i, j)] = len(P); P.append(A(hit[0]) + n * off); UV.append((u, v))
    for i in range(nu - 1):
        for j in range(nv - 1):
            k = [(i, j), (i+1, j), (i+1, j+1), (i, j+1)]
            if all(q in ix for q in k):
                f = [ix[q] for q in k]; a = np.array([P[q] for q in f])
                if np.cross(a[1] - a[0], a[2] - a[0]) @ view > 0: f = f[::-1]
                F.append(tuple(f)); uv += [UV[q] for q in f]
    return M(np.array(P), F, np.array(uv))


# ---------------------------------------------------------------- textures
def tex_dir(slug): d = os.path.join(WORK, 'tex', slug); os.makedirs(d, exist_ok=True); return d
def nmap(h, k, wrap=(True, True)):
    """Height field (row 0 = top) to tangent-space normal map, OpenGL convention."""
    def d(ax, w): return (np.roll(h, -1, ax) - np.roll(h, 1, ax)) / 2 if w else np.gradient(h, axis=ax)
    kx, ky = (k, k) if np.isscalar(k) else k; gx, gy = d(1, wrap[0]) * kx, -d(0, wrap[1]) * ky; n = np.stack([-gx, -gy, np.ones_like(h)], -1); n /= np.linalg.norm(n, axis=-1, keepdims=True); return n * .5 + .5
def save(slug, name, a):
    a = A(a); a = (np.clip(a, 0, 1) * 255 + .5).astype(np.uint8) if a.dtype != np.uint8 else a; p = os.path.join(tex_dir(slug), name + '.png'); Image.fromarray(a).save(p); return p
def noise(h, w, cell, seed=0):
    """Tileable value noise."""
    g = np.random.default_rng(seed); gy, gx = max(1, h // cell), max(1, w // cell); G = g.random((gy, gx)); y, x = np.arange(h) / h * gy, np.arange(w) / w * gx; y0, x0 = y.astype(int), x.astype(int); fy, fx = smooth(y - y0)[:, None], smooth(x - x0)[None]
    q = lambda a, b: G[np.ix_((y0 + a) % gy, (x0 + b) % gx)]; return (q(0, 0) * (1 - fy) + q(1, 0) * fy) * (1 - fx) + (q(0, 1) * (1 - fy) + q(1, 1) * fy) * fx
def fbm(h, w, cell, oct=4, seed=0): return sum(noise(h, w, max(1, cell >> i), seed + i) / 2 ** i for i in range(oct)) / (2 - 2 ** (1 - oct))
def blur(a, r):
    k = int(3 * r) + 1; x = np.arange(-k, k + 1); g = np.exp(-x * x / (2 * r * r)); g /= g.sum(); a = A(a, float)
    for ax in (0, 1): a = sum(w * np.roll(a, s, ax) for w, s in zip(g, x))
    return a
def font(name, size): return ImageFont.truetype(os.path.join(HERE, 'fonts', name), size)


# ---------------------------------------------------------------- asset assembly
def C(p): p = np.atleast_2d(A(p, float)); return np.stack([p[:, 1], -p[:, 0], p[:, 2]], 1) * .001


class Studio:
    def __init__(s, slug, name):
        bpy.ops.wm.read_factory_settings(use_empty=True); s.slug, s.name = slug, name; s.nodes, s.mats, s.objs, s.group = {}, {}, [], {}; s.sc = bpy.context.scene
        s.node('root', None); s.nodes['root'].name = slug

    def node(s, name, parent='root', at=(0, 0, 0), up=None, group=None, **props):
        e = bpy.data.objects.new(name, None); e.empty_display_size = .02; s.sc.collection.objects.link(e); mw = Matrix.Identity(4)
        if up is not None:
            z = unit(C(up)[0]); x = v3(1, 0, 0) if abs(z[0]) < .95 else v3(0, 0, 1); x = unit(x - z * (x @ z)); y = np.cross(z, x); mw = Matrix([[x[i], y[i], z[i], 0] for i in range(3)] + [[0, 0, 0, 1]])
        mw.translation = Vector(C(at)[0]); e['mw'] = [c for r in mw for c in r]; pm = s.world(parent) if parent else Matrix.Identity(4)
        if parent: e.parent = s.nodes[parent]
        e.matrix_basis = pm.inverted() @ mw; s.nodes[name] = e; s.group[name] = group or (s.group.get(parent) if parent and not props.get('moves') else name)
        for k, val in props.items(): e[k] = val
        return name

    def world(s, n): m = list(s.nodes[n]['mw']); return Matrix([m[0:4], m[4:8], m[8:12], m[12:16]])

    def add(s, name, m, mat, node='root', sharp=32, wn=False, fix=True, label=None, inst=None, uvs=None, zones=None, **props):
        """Create a named mesh part under a rig node. Geometry stays in world rest pose; it is stored node-local."""
        m = join(*m) if isinstance(m, (list, tuple)) else m; dense = getattr(m, 'dense', None)
        if not np.isfinite(m.v).all() or not np.isfinite(m.cuv()).all(): print('NON-FINITE GEOMETRY in', name); m.uv = np.nan_to_num(m.uv); m.v = np.nan_to_num(m.v)
        bm = to_bm(m, 2e-3)
        if fix: bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        W = np.array(s.world(node).inverted()); me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); n = len(me.vertices); v = np.empty(n * 3); me.vertices.foreach_get('co', v); q = C(v.reshape(-1, 3)); q = q @ W[:3, :3].T + W[:3, 3]; me.vertices.foreach_set('co', q.ravel())
        me.polygons.foreach_set('use_smooth', np.ones(len(me.polygons), bool)); me.set_sharp_from_angle(angle=math.radians(sharp)); me.materials.append(s.mats[mat]); me.update(); o = bpy.data.objects.new(name, me); s.sc.collection.objects.link(o); o.parent = s.nodes[node]; o['grp'] = s.group[node]
        if dense:  # shade the reduced shell with the normals of the full-resolution surface
            kd = KDTree(len(dense[0])); [kd.insert(p, i) for i, p in enumerate(dense[0])]; kd.balance(); Wi = np.array(s.world(node))[:3, :3]; out = []
            for p in v.reshape(-1, 3):
                h = kd.find_n(p, 4); w = np.array([1 / (d + .15) for _, _, d in h]); a = (dense[1][[i for _, i, _ in h]] * w[:, None]).sum(0); a = np.array([a[1], -a[0], a[2]]) @ Wi; out.append(a / max(1e-9, np.linalg.norm(a)))
            me.normals_split_custom_set_from_vertices(out)
        if zones:
            for zm, _ in zones: me.materials.append(s.mats[zm])
            Q = s.world(node)
            for f in me.polygons:
                c = Q @ f.center; c = v3(-c.y, c.x, c.z) * 1000
                for k, (_, fn) in enumerate(zones):
                    if fn(c): f.material_index = k + 1; break
        if wn: w = o.modifiers.new('wn', 'WEIGHTED_NORMAL'); w.keep_sharp = True; w.weight = 60
        if label: o['label'] = label
        for k, val in props.items(): o[k] = val
        s.objs.append(o); return o

    def mat(s, name, base=(.8, .8, .8), metal=0., rough=.5, coat=0., coat_rough=.04, sheen=0., sheen_rough=.4, sheen_tint=None, trans=0., ior=1.5, alpha=1., emit=None, estr=1., aniso=0., arot=0., tex=None, nk=1., uv=(1, 1), double=False, spec=.5):
        mt = bpy.data.materials.new(name); mt.use_nodes = True; mt.use_backface_culling = not double; nt = mt.node_tree; b = nt.nodes['Principled BSDF']; I = b.inputs
        if isinstance(base, str): h = base.lstrip('#'); base = tuple((lambda c: c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4)(int(h[i:i+2], 16) / 255) for i in (0, 2, 4))
        for k, val in {'Base Color': (*base, 1), 'Metallic': metal, 'Roughness': rough, 'Coat Weight': coat, 'Coat Roughness': coat_rough, 'Sheen Weight': sheen, 'Sheen Roughness': sheen_rough, 'Transmission Weight': trans, 'IOR': ior, 'Alpha': alpha, 'Specular IOR Level': spec}.items(): I[k].default_value = val
        if sheen_tint: I['Sheen Tint'].default_value = (*sheen_tint, 1)
        if emit: I['Emission Color'].default_value = (*emit, 1); I['Emission Strength'].default_value = estr
        if tex:
            uvn = nt.nodes.new('ShaderNodeUVMap'); uvn.uv_map = 'UVMap'; mp = nt.nodes.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = (uv[0], uv[1], 1); nt.links.new(uvn.outputs[0], mp.inputs[0])
            for k, path in tex.items():
                t = nt.nodes.new('ShaderNodeTexImage'); t.image = bpy.data.images.load(path, check_existing=True); nt.links.new(mp.outputs[0], t.inputs[0])
                if k in ('normal', 'orm'): t.image.colorspace_settings.name = 'Non-Color'
                if k == 'base': nt.links.new(t.outputs['Color'], I['Base Color'])
                if k == 'decal': nt.links.new(t.outputs['Color'], I['Base Color']); nt.links.new(t.outputs['Alpha'], I['Alpha']); mt.surface_render_method = 'BLENDED'
                if k == 'normal': nn = nt.nodes.new('ShaderNodeNormalMap'); nn.inputs['Strength'].default_value = nk; nn.uv_map = 'UVMap'; nt.links.new(t.outputs['Color'], nn.inputs['Color']); nt.links.new(nn.outputs[0], I['Normal'])
                if k == 'orm': sp = nt.nodes.new('ShaderNodeSeparateColor'); nt.links.new(t.outputs['Color'], sp.inputs[0]); nt.links.new(sp.outputs[1], I['Roughness']); nt.links.new(sp.outputs[2], I['Metallic'])
        s.mats[name] = mt; return name

    def chain(s, name, P, y, links, mats, node='root', pitch=12.7, half=None, label=None, live=None, **kw):
        """Instance real links along the chain line. Path is stored in metadata so the runtime can run the chain."""
        inn, out, npl = chain_links(**kw); L = arclen(np.vstack([P, P[:1]]))[-1]; n = links; pk = L / n; ys = (lambda x: y) if np.isscalar(y) else y
        s.node(name, node); s.nodes[name]['chain'] = json.dumps(dict(live=live, links=n, pitch=round(pk * .001, 7), path=[[round(float(ys(p[0])) * .001, 5), round(float(p[1]) * .001, 5), round(float(p[0]) * .001, 5)] for p in P])); src = {}
        for i in range(n):
            a, b = on_path(P, i * pk), on_path(P, (i + 1) * pk); k = i % 2; d = unit(b - a)
            if k not in src:
                o = s.add(f'{name}_{"outer" if k else "inner"}', out if k else inn, mats[k], name, label=label); src[k] = o
                if k and len(mats) > 2:
                    o.data.materials.append(s.mats[mats[2]])
                    for f in list(o.data.polygons)[npl:]: f.material_index = 1
            else: o = bpy.data.objects.new(f'{name}_{i:03d}', src[k].data); s.sc.collection.objects.link(o); o.parent = s.nodes[name]; o['inst'] = 1; o['label'] = label or name; o['grp'] = s.group[name]
            q = C((a[0], ys(a[0]), a[1]))[0]; e2 = C((b[0], ys(b[0]), b[1]))[0]; x = unit(q - e2); zc = v3(1, 0, 0); zc = unit(zc - x * (zc @ x)); zz = np.cross(zc, x)
            o.matrix_basis = Matrix([[zc[j], x[j], zz[j], q[j]] for j in range(3)] + [[0, 0, 0, 1]]); o['link'] = i

    def bake_ao(s, spp=48, dist=.09, floor=.25):
        """Cycles ray-traced ambient occlusion to vertex colour, one rigid group at a time so moving parts never carry stale shading."""
        sc = s.sc; sc.render.engine = 'CYCLES'; sc.cycles.samples = spp; sc.cycles.use_denoising = False; w = bpy.data.worlds.new('w'); sc.world = w; w.light_settings.distance = dist; vl = bpy.context.view_layer
        for o in s.objs:
            if 'AO' not in o.data.color_attributes: o.data.color_attributes.new('AO', 'FLOAT_COLOR', 'POINT')
            o.data.color_attributes.active_color = o.data.color_attributes['AO']; o.data.color_attributes.render_color_index = 0
        al = [o for o in sc.objects if o.type == 'MESH']
        for g in sorted({o['grp'] for o in s.objs}):
            for o in al: o.hide_render = o.get('grp') != g or o.get('noao', 0) == 2
            sel = [o for o in s.objs if o['grp'] == g and not o.get('noao')]
            if not sel: continue
            for o in sc.objects: o.select_set(False)
            for o in sel: o.select_set(True)
            vl.objects.active = sel[0]; bpy.ops.object.bake(type='AO', target='VERTEX_COLORS')
        for o in al: o.hide_render = False
        for o in s.objs:
            a = o.data.color_attributes['AO'].data; c = np.empty(len(a) * 4, np.float32); a.foreach_get('color', c); c = c.reshape(-1, 4); q = np.ones(len(c)) if o.get('noao') else np.clip(floor + (1 - floor) * np.clip(c[:, 0], 0, 1) ** .9 * 1.06, 0, 1); a.foreach_set('color', np.stack([q, q, q, np.ones_like(q)], 1).astype(np.float32).ravel())

    def stats(s): t = 0; dg = bpy.context.evaluated_depsgraph_get(); return sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in s.sc.objects if o.type == 'MESH')

    def export(s, meta):
        r = s.nodes['root']; r['meta'] = json.dumps(meta)
        for n, e in s.nodes.items():
            if 'mw' in e: del e['mw']
        for o in s.sc.objects:
            for k in ('grp', 'noao'):
                if k in o: del o[k]
        d = os.path.join(WORK, 'raw'); os.makedirs(d, exist_ok=True); p = os.path.join(d, s.slug + '.glb')
        bpy.ops.export_scene.gltf(filepath=p, export_format='GLB', export_apply=True, export_yup=True, export_extras=True, export_animations=False, export_vertex_color='ACTIVE', export_all_vertex_colors=False, export_image_format='AUTO', export_tangents=False)
        print('EXPORTED', p, f'{os.path.getsize(p)/1e6:.1f} MB', 'tris', s.stats()); return p

    # ------------------------------------------------------------ inspection renders
    def _cam(s, eye, tgt, lens=50, ortho=None):
        cd = bpy.data.cameras.new('c'); c = bpy.data.objects.new('c', cd); s.sc.collection.objects.link(c); e, t = Vector(C(eye)[0]), Vector(C(tgt)[0]); c.location = e; c.rotation_euler = (t - e).to_track_quat('-Z', 'Y').to_euler(); cd.lens = lens; cd.clip_start = .005
        if ortho: cd.type = 'ORTHO'; cd.ortho_scale = ortho * .001
        s.sc.camera = c; return c

    def preview(s, out, shots, w=700, h=470, spp=14, cols=3):
        """Modelling-stage check render (final QA happens in the Three.js viewer)."""
        sc = s.sc; sc.render.engine = 'CYCLES'; sc.cycles.samples = spp; sc.cycles.use_denoising = True; sc.render.resolution_x, sc.render.resolution_y = w, h; sc.render.film_transparent = False; W = bpy.data.worlds.new('pw'); W.use_nodes = True; W.node_tree.nodes['Background'].inputs[0].default_value = (.62, .64, .67, 1); W.node_tree.nodes['Background'].inputs[1].default_value = .75; sc.world = W; tmp = []
        for p, e, sz in (((900, -1600, 2200), 60, 1.6), ((-1400, 900, 1800), 28, 1.4), ((1800, 1500, 900), 22, 1.2)):
            ld = bpy.data.lights.new('l', 'AREA'); ld.energy = e; ld.size = sz; lo = bpy.data.objects.new('l', ld); sc.collection.objects.link(lo); lo.location = C(p)[0]; lo.rotation_euler = (Vector(C((300, 0, 400))[0]) - lo.location).to_track_quat('-Z', 'Y').to_euler(); tmp.append(lo)
        ims = []
        for i, sh in enumerate(shots):
            c = s._cam(*sh[:2], **(sh[2] if len(sh) > 2 else {})); sc.render.filepath = os.path.join(WORK, f'_p{i}.png'); bpy.ops.render.render(write_still=True); ims.append(Image.open(sc.render.filepath).convert('RGB')); bpy.data.objects.remove(c, do_unlink=True)
        for l in tmp: bpy.data.objects.remove(l, do_unlink=True)
        r = (len(ims) + cols - 1) // cols; S = Image.new('RGB', (cols * w, r * h))
        for i, im in enumerate(ims): S.paste(im, ((i % cols) * w, (i // cols) * h))
        S.save(out, quality=88)

    def overlay(s, ref, pa, pb, ma, mb, out, width=1500, spp=8, side=-1):
        """Blueprint check: orthographic model render registered to a reference photo by its two axle centres."""
        R = Image.open(ref).convert('RGB'); k = width / R.width; R = R.resize((width, int(R.height * k))); pa, pb = A(pa) * k, A(pb) * k; ma, mb = A(ma, float), A(mb, float); mm = norm(mb - ma) / norm(pb - pa); sc = s.sc; sc.render.engine = 'CYCLES'; sc.cycles.samples = spp; sc.render.resolution_x, sc.render.resolution_y = R.size; sc.render.film_transparent = True
        ctr = A([R.width / 2, R.height / 2]) - (pa + pb) / 2; mid = (ma + mb) / 2; cx, cz = mid[0] + ctr[0] * mm * (-side), mid[1] - ctr[1] * mm; W = bpy.data.worlds.new('ow'); W.use_nodes = True; W.node_tree.nodes['Background'].inputs[1].default_value = 1; sc.world = W
        c = s._cam((cx, side * 3000, cz), (cx, 0, cz), ortho=R.width * mm); sc.render.filepath = os.path.join(WORK, '_o.png'); bpy.ops.render.render(write_still=True); bpy.data.objects.remove(c, do_unlink=True); O = Image.open(sc.render.filepath); a = np.asarray(O.split()[3], float) / 255; r = np.asarray(R, float); g = r.mean(2, keepdims=True) * .75 + 60
        col = np.array([255, 60, 40.]); mix = np.where(a[..., None] > .5, g * .45 + col * .55, r); e = np.abs(np.gradient(a)[0]) + np.abs(np.gradient(a)[1]); mix[e > .25] = (0, 90, 255); Image.fromarray(np.clip(mix, 0, 255).astype(np.uint8)).save(out, quality=88); sc.render.film_transparent = False

    def overlay_cam(s, ref, cam, out, steer=0, spp=8):
        """Overlay through a solved perspective camera: cam = f, cy in pixels of ref; D, s0, h in mm; yaw in degrees (camera on the right side)."""
        R = Image.open(ref).convert('RGB'); w, h = R.size; sc = s.sc; sc.render.engine = 'CYCLES'; sc.cycles.samples = spp; sc.render.resolution_x, sc.render.resolution_y = w, h; sc.render.film_transparent = True; ps = math.radians(cam['yaw']); eye = v3(cam['s0'] + cam['D'] * math.sin(ps), -cam['D'] * math.cos(ps), cam['h']); tgt = eye + v3(-math.sin(ps), math.cos(ps), 0) * 1000
        W = bpy.data.worlds.new('ow'); W.use_nodes = True; W.node_tree.nodes['Background'].inputs[1].default_value = 1; sc.world = W; c = s._cam(eye, tgt); c.data.sensor_width = 36; c.data.lens = cam['f'] / w * 36; c.data.shift_y = -(h / 2 - cam['cy']) / w; e = s.nodes['steer']; keep = e.matrix_basis.copy(); e.matrix_basis = keep @ Matrix.Rotation(math.radians(steer), 4, 'Z')
        sc.render.filepath = os.path.join(WORK, '_o.png'); bpy.ops.render.render(write_still=True); e.matrix_basis = keep; bpy.data.objects.remove(c, do_unlink=True); a = np.asarray(Image.open(sc.render.filepath).split()[3], float) / 255; r = np.asarray(R, float); mix = np.where(a[..., None] > .5, r * .62 + np.array([255, 50, 30.]) * .38, r); e2 = np.abs(np.gradient(a)[0]) + np.abs(np.gradient(a)[1]); mix[e2 > .25] = (0, 220, 255); Image.fromarray(np.clip(mix, 0, 255).astype(np.uint8)).save(out, quality=86); sc.render.film_transparent = False


# ---------------------------------------------------------------- road vehicles: surfacing and standard hardware (no vehicle geometry)
def _mr():
    import marine; return marine


def cage(lines, nu=9, step=16, crease=None, relax=0, ymax=None, zmax=None, facet=0):
    """Tensor surface through lengthwise lines of 3D control points (same station count). lines run bottom to top, stations tail to nose.
    crease: {line index: fillet radius in mm}. Returns the half surface (y >= 0) as control-dense array P[i, j]."""
    mr = _mr(); Q = A([[A(p, float) for p in l] for l in lines]); J, K = Q.shape[:2]; crease = crease or {}
    sk = np.r_[0, np.cumsum(np.maximum(np.linalg.norm(np.diff(Q, axis=1), axis=2).mean(0), 8))]; U = np.concatenate([np.linspace(sk[k], sk[k+1], nu, endpoint=False) for k in range(K - 1)] + [[sk[-1]]])
    # mirror the stations over the centre plane at both ends so the plan curves cross it at right angles
    F = np.array([1, -1, 1.]); ext_ = np.concatenate([Q[:, 2:0:-1] * F, Q, Q[:, -2:-4:-1] * F], 1); se = np.r_[-sk[2:0:-1], sk, 2 * sk[-1] - sk[-2:-4:-1]]
    if facet:  # straight runs between stations, corners eased over `facet` samples
        L = np.stack([np.stack([np.interp(U, se, ext_[j][:, k]) for k in range(3)], 1) for j in range(J)]); L = mr.sm(L.transpose(1, 0, 2), facet).transpose(1, 0, 2)
    else: L = np.stack([mr.herm(se, ext_[j], U) for j in range(J)])
    L[:, 0, 1] = L[:, -1, 1] = 0
    if relax: L = mr.sm(L.transpose(1, 0, 2), relax).transpose(1, 0, 2)
    sv = np.r_[0, np.cumsum(np.maximum(np.linalg.norm(np.diff(L, axis=0), axis=2).mean(1), 4))]; cuts = [0] + sorted(crease) + [J - 1]; seg = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        n = max(3, int((sv[b] - sv[a]) / step) + 1); V = L[a:b+1]; s = sv[a:b+1]
        if b == J - 1:  # meet the centreline flat
            V = np.concatenate([V, V[-2:-3:-1] * F]); s = np.r_[s, 2 * s[-1] - s[-2]]
        seg.append(mr.herm(s, V, np.linspace(sv[a], sv[b], n)) if b - a > 0 else V)
    out = seg[0]
    for c, nx in zip(sorted(crease), seg[1:]):
        r = crease[c]; k = max(1, int(round(r / step))); k = min(k, len(out) - 2, len(nx) - 2); p, q, m = out[-1-k], nx[k], out[-1]; t = np.linspace(0, 1, max(5, 2 * k + 3))[:, None, None]; out = np.concatenate([out[:-1-k], (1-t)**2 * p + 2*t*(1-t) * m + t*t * q, nx[k+1:]])
    if ymax: out[..., 1] *= ymax / out[..., 1].max()  # the spline may bulge a few mm past its control points
    if zmax: out[..., 2] *= zmax / out[..., 2].max()
    return out.transpose(1, 0, 2)


class Pair(list):
    """Left and right halves of an outline that crosses the centre plane."""


class Skin:
    """Symmetric body skin. Outlines are given in side (x, z), top (x, y), front or rear (y, z) projection and become loops in surface parameters."""
    def __init__(s, half):
        mr = _mr(); s.h = mr.Grid(half); s.N = s.h.N; s.g = mr.Grid(np.concatenate([half, half[:, -2::-1] * (1, -1, 1)], 1)); s.V = 2 * (s.N - 1); n = s.g.n; n[[0, -1], :, 1] = 0; n /= np.linalg.norm(n, axis=2, keepdims=True); s.h._n = n[:, :s.N].copy()
    def _loc(s, q, ax, i=None, j=None):
        i0, i1 = i or (0, s.h.M - 1); j0, j1 = j or (0, s.N - 1); return s.h.sub(j0, j1, i0, i1).loc(q, ax) + (i0, j0)
    def _rng(s, where):
        P = s.h.P; x = P[:, 0, 0]; xm = (x[0] + x[-1]) / 2; k = int(np.argmin(np.abs(x - xm)))
        return (0, k) if where == 'rear' else (k, s.h.M - 1)
    def side(s, lp, step=11, right=False, j=None):
        """Closed side outline; right=True gives the starboard twin."""
        uv = s._loc(_mr().loopd(lp, step), (0, 2), j=j); return s.twin(uv) if right else uv
    def twin(s, uv): r = uv.copy(); r[:, 1] = s.V - r[:, 1]; return r[::-1]
    def sym(s, half, view=None, step=11, j=None, i=None):
        """Outline symmetric about the centre plane, given as an open half path from y=0 to y=0 (3D points, or a 'top', 'front' or 'rear' view). Returns its left and right halves."""
        q = densify(half, step); uv = s.near(q) if view is None else s._loc(q, (0, 1) if view == 'top' else (1, 2), i or (None if view == 'top' else s._rng(view)), j); m, n = s.h.M - 1., s.N - 1.; e = []
        for k in (0, -1):  # both ends sit on the centre plane: the top line, or the nose or tail edge of the patch
            c = np.array([[uv[k, 0], n], [0, uv[k, 1]], [m, uv[k, 1]]]); d = np.linalg.norm(s.h.at(c) - (q[k] if view is None else s.h.at(uv[k:][:1] if k else uv[:1])[0]), axis=1); w = int(d.argmin()); uv[k] = c[w]; e.append(w)
        if e[0] != e[1]: u = m if 2 in e else 0.; r = np.linspace(uv[-1], (u, n), 12)[1:]; t = np.linspace((u, n), uv[0], 12)[1:-1]; uv = np.vstack([uv, r, t])
        else: uv = np.vstack([uv, np.linspace(uv[-1], uv[0], 24)[1:-1]])
        return Pair([uv, s.twin(uv)])
    def near(s, q, it=8):
        """Parameters of the surface points nearest to 3D points."""
        q = A(q, float); F = s.h.P.reshape(-1, 3); uv = np.vstack([np.stack(divmod(((F[:, None] - z[None]) ** 2).sum(2).argmin(0), s.N), 1) for z in np.array_split(q, len(q) // 200 + 1)]).astype(float); lim = np.array([s.h.M - 1., s.N - 1.]); h = .2
        for _ in range(it):
            f = q - s.h.at(uv); a = (s.h.at(uv + (h, 0)) - s.h.at(uv - (h, 0))) / (2 * h); b = (s.h.at(uv + (0, h)) - s.h.at(uv - (0, h))) / (2 * h); A1, A2, A3 = (a*a).sum(1), (a*b).sum(1), (b*b).sum(1); D = A1 * A3 - A2 ** 2 + 1e-6 * A1 * A3 + 1e-9; x, y = (f*a).sum(1), (f*b).sum(1); uv = np.clip(uv + np.clip(np.stack([(x*A3 - y*A2) / D, (y*A1 - x*A2) / D], 1), -1, 1), 0, lim)
        return uv
    def spot(s, q, off=0, right=False):
        """Point and outward normal on the skin nearest to a 3D point."""
        uv = s.near([q]); n = s.h.nat(uv)[0]; p = s.h.at(uv)[0] + n * off; f = A([1, -1 if right else 1, 1]); return p * f, n * f
    def one(s, lp, view, step=9, right=False, j=None, i=None):
        """Closed outline on one side, given in the front, rear or top view with y > 0."""
        uv = s._loc(_mr().loopd(lp, step), (0, 1) if view == 'top' else (1, 2), i or (None if view == 'top' else s._rng(view)), j); return s.twin(uv) if right else uv
    def pts(s, uv, off=0): n = s.g.nat(uv); return s.g.at(uv) + n * off, n
    def grow(s, uv, d):
        """Offset a parameter loop by d millimetres (positive = outwards)."""
        P, n = s.pts(uv); T = np.roll(P, -1, 0) - np.roll(P, 1, 0); bd = (uv[:, 0] < .02) | (uv[:, 0] > s.g.M - 1.02) | (np.abs(uv[:, 1] - s.N + 1) < 1e-6)
        for i in np.flatnonzero(bd):  # where the outline meets the centre plane only its free side sets the direction
            a, b = (i - 1) % len(uv), (i + 1) % len(uv)
            if bd[a] != bd[b]: T[i] = P[i] - P[a] if bd[b] else P[b] - P[i]
        T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-9); w = np.cross(T, n); mr = _mr(); K = s.K(); a = mr.ccw(uv * K); same = np.allclose(a[0], uv[0] * K); e = 1e-1
        du = s.g.at(uv + (e, 0)) - s.g.at(uv - (e, 0)); dv = s.g.at(uv + (0, e)) - s.g.at(uv - (0, e)); a11, a12, a22 = (du*du).sum(1), (du*dv).sum(1), (dv*dv).sum(1); b1, b2 = (du*w).sum(1), (dv*w).sum(1); D = np.maximum(a11*a22 - a12**2, 1e-9)
        st = np.stack([(b1*a22 - b2*a12) / D, (b2*a11 - b1*a12) / D], 1) * 2 * e; c = uv.mean(0); sg = np.sign(((uv - c) * K * (st * K)).sum()) or 1; r = uv + np.clip(st * sg * d, -4, 4); u_, v_ = uv[:, 0], uv[:, 1]; r[:, 0] = np.where((u_ < .02) | (u_ > s.g.M - 1.02), u_, r[:, 0]); r[:, 1] = np.where((v_ < .02) | (v_ > s.V - .02) | (np.abs(v_ - s.N + 1) < 1e-6), v_, r[:, 1]); return np.clip(r, 0, (s.g.M - 1, s.V))
    def K(s): P = s.g.P; return np.array([np.linalg.norm(np.diff(P, axis=0), axis=2).mean(), np.linalg.norm(np.diff(P, axis=1), axis=2).mean()]) + 1e-6
    def lip(s, uv, depth=14, r=1.6, out=1, off=0):
        """Turned-in flange along a panel edge: small radius, then straight back. out=1 for the rim of a panel, -1 for the rim of an opening."""
        P, n = s.pts(uv, off); T = np.roll(P, -1, 0) - np.roll(P, 1, 0); T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-9); w = np.cross(T, n); sg = np.sign(((P - P.mean(0)) * w).sum()) or 1; w = w * sg * out
        R = [P, P + w * r * .7 - n * r * .3, P + w * r - n * r, P + w * r - n * depth]; edge = (np.abs(uv[:, 1] - s.N + 1) < 1e-6) | (uv[:, 1] < .02) | (uv[:, 1] > s.V - .02) | (uv[:, 0] < .02) | (uv[:, 0] > s.g.M - 1.02); I = np.arange(len(uv)); k = len(uv); v = np.vstack(R); f = []
        for q in range(3):
            for i in I:
                j = (i + 1) % k
                if edge[i] and edge[j]: continue
                f.append((q*k + i, q*k + j, (q+1)*k + j, (q+1)*k + i))
        if not f: return None
        m = M(v, f); m = _mr().face(m, (0, 0, 0)); a = m.v[[q[0] for q in m.f]]; fn_ = _mr().fnr(m); c = np.vstack([w] * 1); d = np.array([c[q[0] % k] for q in m.f]); fl = (fn_ * d).sum(1) < 0; m.f = [q[::-1] if t else q for q, t in zip(m.f, fl)]; m.uv = None; return m
    def panel(s, uv, gap=2.0, depth=16, step=24, holes=(), off=0, r=1.6):
        """Separate body panel: outline pulled in by the shut-line gap, with turned edges."""
        if isinstance(uv, Pair): p = [s.panel(u, gap, depth, step, holes if k == 0 else (), off, r) for k, u in enumerate(uv)]; return _mr().jn(*p)
        q = s.grow(uv, -(gap + r)) if gap else uv; m = s.g.trim(q, holes, step, off=off); d = m.dense; L = [s.lip(q, depth, r, 1, off)] + [s.lip(h, depth, r, -1, off) for h in holes]; return s._merge(m, d, L)
    def shell(s, holes, step=24, depth=16, r=1.6, gap=2.0, open_=(), off=0):
        """Everything that is not a separate panel. holes: loops that receive a panel; open_: loops that stay open (arches, glass)."""
        fl = lambda L: [u for h in L for u in (h if isinstance(h, Pair) else [h])]; H = [s.grow(h, gap + r) for h in fl(holes)] + fl(open_); m = s.g.trim(None, H, step, off=off); d = m.dense; return s._merge(m, d, [s.lip(h, depth, r, -1, off) for h in H])
    @staticmethod
    def _merge(m, d, L):
        L = [l for l in L if l is not None]
        if not L: return m
        l = join(*L); ln = _mr().vnr(l); r = join(m, l); r.dense = (np.vstack([d[0], l.v]), np.vstack([d[1], ln])); r.exact = True; return r
    def glaze(s, uv, off=-4, step=60): return _mr().jn(*[s.g.trim(u, (), step, off=off) for u in (uv if isinstance(uv, Pair) else [uv])])
    def edge(s, uv):
        """Loop without the points that run along the centre plane, so mouldings stay on the outside."""
        P = s.g.at(uv); k = np.abs(P[:, 1]) > 1.0; i = np.flatnonzero(k); a = np.flatnonzero(~k)
        if not len(a): return uv, True
        st = (a[np.flatnonzero(np.diff(np.r_[a, a[0] + len(uv)]) > 1)[0]]) % len(uv); r = np.roll(uv, -st, 0); q = np.flatnonzero(np.abs(np.roll(P, -st, 0)[:, 1]) > 1.0); return r[q[0]-1 if q[0] else 0:q[-1] + 2], False
    def strip(s, uv, prof, closed=True, off=0):
        if isinstance(uv, Pair): return _mr().jn(*[s.strip(u, prof, closed, off) for u in uv])
        uv, closed = s.edge(uv) if closed else (uv, False); P, n = s.pts(uv, off); return _mr().strip(P, n, prof, closed)


def tread(slug, name, ribs=5, lugs=60, w=200, circ=2000, sipe=.35, depth=.7, kind='road'):
    """Tyre tread normal map: circumferential grooves and staggered transverse sipes, repeated round the tyre."""
    H, W = 512, 256; y, x = np.mgrid[0:H, 0:W]; y = y / H; x = x / W; d = np.abs(y - .5) * 2; g = np.zeros((H, W))
    if kind == 'road':
        for c in np.linspace(-.62, .62, ribs - 1): g = np.maximum(g, np.exp(-((y * 2 - 1 - c) / .032) ** 4))
        s = np.abs(((x * 4 + np.abs(y - .5) * 3 + .25 * np.floor((y * 2 - 1 + .62) / 1.24 * (ribs - 2)) ) % 1) - .5); g = np.maximum(g, sipe * np.exp(-((s) / .07) ** 4) * (d < .82))
    else:
        s = np.abs(((x * 2 + .5 * (y > .5) + .25 * np.sin(y * 9)) % 1) - .5); g = np.exp(-((s) / .13) ** 4) * (d < .9); g = np.maximum(g, np.exp(-((d - .30 - .06 * np.sign(np.sin(x * TAU * 2))) / .05) ** 4))
    h = -depth * blur(g, 1.2) * 6 * (d < .86); b = (.055 * (1 - .5 * blur(g, 2)))[..., None] * np.ones(3); return dict(base=save(slug, name + '_c', b ** .75), normal=save(slug, name + '_n', nmap(h, .8, (True, False))))


def tyre(c, R, w, rim_r, shoulder=.16, bulge=.045, n=112, rep=None):
    """Tyre carcass by size: crowned tread, rounded shoulders, sidewall bulge and bead. Returns (tread, sidewalls); axis along y."""
    h = R - rim_r; tw = w * (1 - shoulder) / 2; yw = w / 2; rs = min(h * .32, w * .12); tr = [(y, R - 2.5 * (y / tw) ** 2 * (w / 200)) for y in np.linspace(-tw + rs * .6, tw - rs * .6, 13)]
    sd = [tr[-1], (tw + rs * .15, R - rs * .28), (yw * .985, R - rs * .95), (yw * (1 + bulge * .3), R - h * .48), (yw * .985, R - h * .72), (yw * .90, rim_r + h * .07), (yw * .86, rim_r + 2), (yw * .82, rim_r - 5)]; sd = spline(sd, 22); a = lathe(tr, c, (0, 1, 0), n, uvk=(rep or max(12, round(TAU * R / 110)), 1)); rib = sd.copy(); k = np.arange(len(rib)); b = [lathe(rib * (s, 1), c, (0, 1, 0), n) for s in (1, -1)]; return a, join(*b)


def seat(path, width, bolster=38, flutes=0, th=95, inset=.62, n=33, puff=9, taper=None, round_=.10):
    """Upholstered squab or cushion: side path (x, z) through its face, width along the path, raised side bolsters and stitched flutes. The face lies to the left of travel."""
    P = spline(path, 40); s = arclen(P) / arclen(P)[-1]; T = np.gradient(P, axis=0); T /= np.linalg.norm(T, axis=1, keepdims=True); N = np.stack([-T[:, 1], T[:, 0]], 1); u = np.linspace(-1, 1, n * 2 + 1); W = np.array([np.interp(t, *zip(*width)) if not np.isscalar(width) else width for t in s]) / 2; e = np.clip(np.minimum(s, 1 - s) / round_, 0, 1); ef = np.sqrt(1 - (1 - e) ** 2); G, B = [], []
    b = smooth((np.abs(u) - inset * .92) / .2) * bolster * (1 - smooth((np.abs(u) - .86) / .14) * .9); edge = np.sqrt(np.clip(1 - np.clip((np.abs(u) - .9) / .1, 0, 1) ** 2, 0, 1))
    if flutes: q = (u / inset * flutes / 2 + (0 if flutes % 2 == 0 else .5)); fl_ = (np.abs(np.sin(q * math.pi)) ** .6 - .6) * puff * (np.abs(u) < inset)
    else: fl_ = 0 * u
    seam = -puff * .8 * np.exp(-((np.abs(u) - inset) / .02) ** 2)
    for i in range(len(P)): h = (th * .5 + (b + fl_ * ef[i] + seam)) * edge * (.25 + .75 * ef[i]) ; wy = W[i] * (.9 + .1 * ef[i]); G.append(np.stack([P[i, 0] + N[i, 0] * h, u * wy, P[i, 1] + N[i, 1] * h], 1)); k = -th * .5 * edge * (.4 + .6 * ef[i]); B.append(np.stack([P[i, 0] + N[i, 0] * k, u * wy, P[i, 1] + N[i, 1] * k], 1))
    R = np.concatenate([A(G), A(B)[:, ::-1]], 1); return loft(R, cap=(True, True))


def camfit(pts, px, w, h, eye, tgt, lens=50, it=200):
    """Solve a level camera (eye, target, lens) from 3D points and their pixels. Returns eye, target, lens, rms pixel error."""
    X, Y = A(pts, float), A(px, float); p = np.r_[A(eye, float) / 1000, A(tgt, float) / 1000, math.log(lens)]
    def pr(p):
        e, t, f = p[:3] * 1000, p[3:6] * 1000, math.exp(p[6]) / 36 * w; d = unit(t - e); r = unit(np.cross(d, (0, 0, 1))); u = np.cross(r, d); q = X - e; z = q @ d; return np.stack([w / 2 + f * (q @ r) / z, h / 2 - f * (q @ u) / z], 1)
    lam = 1e-2; E = lambda p: np.r_[(pr(p) - Y).ravel(), .02 * (np.linalg.norm(p[3:6] - p[:3]) - 5)]; r = E(p)
    for _ in range(it):
        Jm = np.stack([(E(p + np.eye(7)[k] * 1e-5) - r) / 1e-5 for k in range(7)], 1); H = Jm.T @ Jm; st = np.linalg.solve(H + lam * np.diag(np.diag(H) + 1e-9), -Jm.T @ r); q = E(p + st)
        if (q @ q) < (r @ r): p, r, lam = p + st, q, lam * .5
        else: lam *= 3
    return p[:3] * 1000, p[3:6] * 1000, math.exp(p[6]), float(np.sqrt((r[:-1] ** 2).mean() * 2)), pr(p)


def over3(S, photo, pts, px, eye, tgt, lens=50, out=None, scale=1.0):
    """Photo overlay for three-quarter pictures: solve the camera from known points, render the model through it, and stack photo, render and blend."""
    im = Image.open(photo).convert('RGB'); w, h = im.size; e, t, L, err, q = camfit(pts, px, w, h, eye, tgt, lens); print(f'camera fit rms {err:.1f} px of {w}, eye {e.round()}, lens {L:.0f} mm'); f = os.path.join(WORK, '_o3.png'); a, b = int(w * scale), int(h * scale)
    S.look(f, [(e, t, dict(lens=L))], w=a, h=b, cols=1); r = Image.open(f).convert('RGB'); p = im.resize((a, b)); d = ImageDraw.Draw(p)
    for (x, y), (u, v) in zip(px, q): d.ellipse((x*scale-4, y*scale-4, x*scale+4, y*scale+4), outline='red', width=2); d.line((x*scale, y*scale, u*scale, v*scale), fill='yellow', width=2)
    s = Image.new('RGB', (a * 3, b)); s.paste(p, (0, 0)); s.paste(r, (a, 0)); s.paste(Image.blend(p, r, .5), (2 * a, 0)); s.save(out or os.path.join(WORK, f'{S.slug}_over.jpg'), quality=86)


def road_palette(slug, **over):
    """Materials common to road vehicles. A vehicle passes its own paint, trim and any overrides."""
    P = dict(paint_inner=dict(base='#0b0c0d', rough=.7), seal=dict(base='#0c0c0d', rough=.62), underbody=dict(base='#17181a', rough=.82), lens_clear=dict(base=(.92, .95, .97), rough=.04, alpha=.16, coat=1), lens_red=dict(base='#a30d0a', rough=.08, coat=1), lens_amber=dict(base='#e0700c', rough=.08, coat=1), lens_white=dict(base='#dfe3e4', rough=.1, coat=1), reflector=dict(base=(.9, .9, .9), metal=1, rough=.08), disc_steel=dict(base=(.52, .51, .5), metal=1, rough=.28), cast_iron=dict(base=(.17, .165, .16), metal=.75, rough=.55), alloy_cast=dict(base=(.56, .57, .58), metal=.9, rough=.42), alloy_bright=dict(base=(.78, .79, .80), metal=1, rough=.2), hose=dict(base='#101011', rough=.5), exhaust_steel=dict(base=(.45, .42, .39), metal=1, rough=.38), spring=dict(base='#1a1b1d', rough=.4, coat=.4), dash_black=dict(base='#141415', rough=.55), pedal_rubber=dict(base='#121213', rough=.8), mesh_black=dict(base='#060607', rough=.7), plate_white=dict(base='#e9e9e4', rough=.4), plate_black=dict(base='#0c0c0d', rough=.4),
             tyre_wall=dict(base='#141415', rough=.78), tyre_tread=dict(tex=lambda n: tread(slug, n), rough=.86, nk=.9)); P.update(over); return P


def coil(a, b, R, r, turns, n=8):
    """Coil spring between two points."""
    a, b = A(a, float), A(b, float); d = unit(b - a); u = unit(np.cross(d, (1, 0, 0) if abs(d[0]) < .9 else (0, 1, 0))); v = np.cross(d, u); t = np.linspace(0, 1, int(turns * 18)); return sweep(a + (b - a) * t[:, None] + R * (np.cos(t * turns * TAU)[:, None] * u + np.sin(t * turns * TAU)[:, None] * v), r, n)


def rotor(c, ro, ri, th, hat=0, side=1, holes=0, n=64):
    """Brake disc with its bell; hat = offset of the bell towards `side`. Axis along y."""
    m = [lathe([(-th/2, ri), (-th/2, ro), (th/2, ro), (th/2, ri)], c, (0, 1, 0), n, closed=True)]
    if hat: m.append(lathe([(0, ri + 3), (side * hat * .9, ri - 4), (side * hat, ri - 12), (side * hat, ri * .4)], c, (0, 1, 0), n))
    return join(*m)


def barrel(c, rr, w, s=1, lip=11, drop=26, n=96):
    """Wheel rim by size: rr = flange radius, w = width between flanges, s = outer side. Open in the middle, axis along y."""
    h = w / 2; p = [(-h, rr), (-h + 7, rr), (-h + 9, rr - lip), (-h + 40, rr - lip - 3), (-h + 58, rr - drop), (h - 62, rr - drop), (h - 44, rr - lip - 3), (h - 9, rr - lip), (h - 7, rr), (h, rr), (h - 1, rr - lip - 5), (h - 30, rr - lip - 9), (h - 50, rr - drop - 6), (-h + 50, rr - drop - 6), (-h + 34, rr - lip - 8), (-h + 1, rr - lip - 5)]
    return lathe(fillet(p, 2.5, 2, True) * (s, 1), c, (0, 1, 0), n, closed=True)


def spokes(c, s, n, prof, sec, face, ph=0.0, twist=0.0):
    """Cast wheel spokes. prof: [(r, half width, thickness)], face(r) = outboard position of the spoke face, sec: corner exponent."""
    R = A(prof, float); r = np.linspace(R[0, 0], R[-1, 0], 14); hw, th = np.interp(r, R[:, 0], R[:, 1]), np.interp(r, R[:, 0], R[:, 2]); L = []
    for k in range(n):
        a = ph + TAU * k / n; G = []
        for x, w, t in zip(r, hw, th): b = a + twist * (x - r[0]) / 1000; e = ell(w, t / 2, 16, sec); d = v3(math.cos(b), 0, math.sin(b)); q = v3(-math.sin(b), 0, math.cos(b)); G.append(A(c) + d * x + e[:, :1] * q + (s * (face(x) - t / 2 + e[:, 1:])) * v3(0, 1, 0))
        L.append(loft(np.stack(G), cap=(True, True)))
    return join(*L)


def dial(S, name, p, d, r, label, node='root', ring='chrome', k=.3):
    """Round instrument: printed face and bezel. d = direction towards the reader."""
    mr = _mr(); d = unit(d); y = unit(np.cross((0, 0, 1), d)); z = np.cross(d, y); t = np.linspace(0, TAU, 36, endpoint=False); mt = 'dial_' + name
    if mt not in S.mats: S.emat(mt, mr.art(S.slug, mt, 'dial', 256, 256, label), k)
    S.add('dash_dial_' + name, M(A(p) + d * 1.5 + r * (np.cos(t)[:, None] * y + np.sin(t)[:, None] * z), [tuple(range(36))], np.stack([.5 + .47 * np.cos(t), .5 + .47 * np.sin(t)], 1)), mt, node, d=d, noao=1, label=label.title() + ' gauge'); S.add('dash_bezel_' + name, lathe([(0, r - 1), (0, r + 5), (6, r + 3), (5, r - 1)], p, d, 40, closed=True), ring, node, label='Instrument bezel')


def housing(x, z, r, y0, y1, a0=-8, a1=188, n=30, th=3):
    """Half-round wheel housing between two lateral planes, with its inboard wall at y0."""
    mr = _mr(); a = np.radians(np.linspace(a0, a1, n)); P = np.stack([x + r * np.cos(a), 0 * a, z + r * np.sin(a)], 1); return join(mr.shell(loft(np.stack([P + (0, y0, 0), P + (0, y1, 0)]), closed=False), th), mr.exty(P[:, [0, 2]], y0 - th, y0 + th, .5))


def recess(P, back, k=.92, floor=True):
    """Lamp or duct recess: walls drawn back from an opening loop, closed by a floor."""
    P = A(P, float); c = P.mean(0); d = A(back, float); q = c + (P - c) * k + d; R = [P, c + (P - c) * (1 + k) / 2 + d * .5, q] + ([c + (P - c) * k * .5 + d, c + (P - c) * .02 + d] if floor else []); return loft(np.stack(R))


def lamp(S, name, o, d, r, node='root', mats=('reflector', 'lens_clear'), ring='chrome', label='Headlamp', deep=.7):
    """Round lamp unit: bowl, bulb, domed lens and bezel. o = lens plane centre, d = beam direction."""
    d = unit(d); S.add(name + '_bowl', lathe([(-r * deep, r * .16), (-r * deep * .8, r * .5), (-r * deep * .4, r * .84), (0, r * .97)], o, d, 40), mats[0], node, d=d, label=label + ' reflector'); S.add(name + '_bulb', lathe([(-r * deep, r * .11), (-r * deep * .4, r * .11), (-r * deep * .32, 0)], o, d, 14), 'light_white', node, label=label + ' bulb')
    S.add(name + '_lens', lathe([(2, r * .97), (r * .13, r * .74), (r * .22, r * .4), (r * .25, 0)], o, d, 40), mats[1], node, d=d, noao=2, label=label + ' lens')
    if ring: S.add(name + '_bezel', lathe([(-5, r * .95), (-5, r * 1.12), (5, r * 1.11), (9, r * 1.02), (4, r * .95)], o, d, 40, closed=True), ring, node, label=label + ' bezel')


def wheel_helm(S, sc, col, R=185, r=14, rim='leather', spoke='alloy_black', angles=(0, 180, 270), boss=(62, 46), hw=20, dish=16, th=8):
    """Steering wheel on its own pivot: rim, spokes at the given angles (0 = left, 90 = top) and boss. Returns its up vector."""
    col = unit(col); S.node('steering_wheel', 'root', sc, up=col, moves=True); y = v3(0, 1, 0); up = unit(np.cross(y, -col)); up = up if up[2] > 0 else -up; D = lambda a: math.cos(a) * y + math.sin(a) * up
    S.add('steering_wheel_rim', sweep(np.array([sc + R * D(a) for a in np.linspace(0, TAU, 72, endpoint=False)]), r, 14, closed=True), rim, 'steering_wheel', label='Steering wheel rim'); S.add('steering_wheel_spokes', [sweep([sc - col * (dish + 6) + boss[1] * .5 * D(a), sc - col * dish * .7 + R * .55 * D(a), sc + (R - r * .4) * D(a)], sec=lambda q, i: ell(th, hw, 14, 3), up=col, bev=0) for a in np.radians(angles)], spoke, 'steering_wheel', label='Steering wheel spokes'); S.add('steering_boss', lathe([(-dish - 16, 0), (-dish - 16, boss[0] * .86), (-6, boss[0]), (6, boss[0] * .86), (13, boss[1] * .5), (15, 0)], sc, col, 40), rim if rim != 'wood_rim' else 'gloss_black', 'steering_wheel', label='Steering wheel boss'); return up


def road_joints(front_hood=False, doors=62, hood=55, boot=60, names=('Bonnet', 'Boot lid')):
    """Joint list for two doors and two lids. front_hood: the front lid is hinged at its leading edge."""
    j = [dict(id='door_L', label='Left door', node='door_L', axis=[0, 1, 0], kind='rotate', min=0, max=doors, unit='°', curve=[[0, 0], [doors, -doors]]), dict(id='door_R', label='Right door', node='door_R', axis=[0, 1, 0], kind='rotate', min=0, max=doors, unit='°')]; j.append(dict(id='bonnet', label=names[0], node='bonnet_lid', axis=[1, 0, 0], kind='rotate', min=0, max=hood, unit='°', curve=[[0, 0], [hood, hood if front_hood else -hood]]))
    if boot: j.append(dict(id='boot', label=names[1], node='boot_lid', axis=[1, 0, 0], kind='rotate', min=0, max=boot, unit='°'))
    return j


def wiper(S, G, name, pivot, tip, L, node='root', mat='plastic_black', r=4):
    """Wiper laid on the glass skin G: arm from the pivot to the blade centre, blade of length L across it."""
    p, t = A(pivot, float), A(tip, float); on = lambda q, h: G.spot((q[0], abs(q[1]), q[2]), h, q[1] < 0)[0]; ax = unit(t - p); a = [p + (0, 0, 14)] + [on(p + (t - p) * k, 24) for k in (.3, .6, .85)] + [on(p + (t - p), 13)]; b = [on(t - ax * L * .5 + ax * L * k + (0, 0, 0), 7) for k in np.linspace(0, 1, 9)]
    S.add('wiper_' + name, [_mr().disc(p - (0, 0, 10), (0, 0, 1), r * 2.8, 24, 16), sweep(spline(a, 12), r * 1.1, 8), sweep(b, sec=lambda s, i: ell(7, 3.4, 8, 4), up=(0, 0, 1), bev=1)], mat, node, label='Windscreen wiper')
