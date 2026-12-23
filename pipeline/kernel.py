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
