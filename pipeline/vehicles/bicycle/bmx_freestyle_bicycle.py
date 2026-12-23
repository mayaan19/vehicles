"""
BMX Freestyle Bicycle - individually modelled.
Reference: WeThePeople "Crysis" 20.5in, matt black (manufacturer gallery, 12 angles + published geometry table).
  TT 20.5in  CS 13.2in  HT 75deg  ST 71deg  BB height 11.65in  standover 8.75in  bar 9.7in x 29.5in, 12deg back / 2.5deg up,
  fork offset 26 mm, head tube 127 mm, stem reach 48 mm, 25T/9T, 170 mm cranks, 20 x 2.35in tyres, 12.12 kg.
Tube diameters, seat and guard shapes were scaled off the factory side view (1.174 mm/px, calibrated on crank and chainstay).
Lettering is original artwork: the inventory names no brand, so no trademarks are reproduced.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from kernel import *

SLUG = 'bmx_freestyle_bicycle'; S = Studio(SLUG, 'BMX Freestyle Bicycle')
WB, R = 893.0, 258.0; X0 = -WB / 2
def P(x, y, z): return v3(x + X0, y, z)
RA, FA, BB = P(0, 0, R), P(WB, 0, R), P(333, 0, 296)
HA = math.radians(75); hd, hf = v3(-math.cos(HA), 0, math.sin(HA)), v3(math.sin(HA), 0, math.cos(HA))
def ax(z): return P(764, 0, 637) + hd * ((z - 637) / hd[2])
SA = math.radians(71); sd = v3(-math.cos(SA), 0, math.sin(SA))
def st(z): return BB + sd * ((z - BB[2]) / sd[2])
HTb, HTt = ax(559), ax(681.7); Y = v3(0, 1, 0)

# ================================================================= textures (made for this bike)
def tread():
    """Blocky all-terrain tread: curved transverse sipes, three circumferential grooves, file-textured block tops."""
    H, W = 1024, 512; Lu, Lv = TAU * R / 36, 138.0; u = np.arange(W) / W * Lu; d = np.abs((np.arange(H) / H - .5) * Lv)[:, None]; g = np.zeros((H, W)); sh = .34 * d + 8.5 * np.sin(np.clip(d / 46, 0, 1) * math.pi * .86)
    def groove(dist, w, soft=.38): return np.clip((w / 2 + soft - dist) / soft, 0, 1)
    p = 11.25; q = (u[None] + sh) % p; g = np.maximum(g, groove(np.minimum(q, p - q), 1.25) * (d < 27)); p = 22.5; q = (u[None] + sh) % p; g = np.maximum(g, groove(np.minimum(q, p - q), 1.7) * (d < 47) * (d >= 26))
    for c, w in ((5.4, 1.3), (15.8, 1.4), (27.0, 1.6), (47.2, 1.0)): g = np.maximum(g, groove(np.abs(d - c), w) * np.ones((1, W)))
    k = TAU * 32 / Lu; y = np.arange(H)[:, None] / H * Lv; f = (np.sin(u[None] * k + y * k * .8) * np.sin(u[None] * k - y * k * .8)) * (d < 41) * .5 + .5 * (d < 41)
    side = (d > 48) * (.10 * np.sin(y * TAU / 1.15) + .35 * np.exp(-((d - 52) / .5) ** 2) + .35 * np.exp(-((d - 60) / .5) ** 2)); h = -1.45 * blur(g, 1.2) + .10 * f * (1 - g) + side * .35 + .05 * noise(H, W, 6, 3)
    n = nmap(h, (W / Lu, H / Lv), (True, False)); cav = 1 - .55 * blur(g, 2); base = np.stack([cav * .148, cav * .148, cav * .153], -1) * (.9 + .2 * fbm(H, W, 64, 4, 5))[..., None]; orm = np.stack([cav, .74 + .16 * g + .06 * noise(H, W, 5, 9), np.zeros_like(g)], -1)
    return dict(base=save(SLUG, 'tread_base', base), normal=save(SLUG, 'tread_normal', n), orm=save(SLUG, 'tread_orm', orm))

def corduroy():
    N = 320; x = np.arange(N) / N; wob = (fbm(N, N, 80, 3, 1) - .5) * .10; w = np.abs(np.sin((x[None] * 16 + wob) * math.pi)) ** .75; fz = noise(N, N, 3, 4); h = w * (.86 + .24 * fz); n = nmap(h, 3.4)
    c = np.array([.76, .48, .225]); b = (.50 + .52 * h)[..., None] * c * (.90 + .2 * fbm(N, N, 64, 3, 8))[..., None]; return dict(base=save(SLUG, 'cord_base', b), normal=save(SLUG, 'cord_normal', n))

def nylon(): return dict(normal=save(SLUG, 'nylon_normal', nmap(fbm(256, 256, 8, 3, 2), 2.2)))
def knurl(): N = 256; y, x = np.mgrid[0:N, 0:N] / N * TAU * 12; return dict(normal=save(SLUG, 'knurl_normal', nmap(np.abs(np.sin((x + y) / 2)) * np.abs(np.sin((x - y) / 2)), 5.0)))

m = S.mat
F = m('paint_matt_black', '#101113', rough=.44, coat=.45, coat_rough=.36); CH = m('chrome_plated', (.80, .80, .81), metal=1, rough=.055); AL = m('alloy_black_anodised', (.028, .028, .031), metal=.55, rough=.33)
SB = m('steel_black_oxide', (.075, .073, .072), metal=1, rough=.34); SS_ = m('steel_bright', (.66, .65, .63), metal=1, rough=.24); NY = m('nylon_glass_filled', '#1b1c1e', rough=.58, tex=nylon(), nk=.5, uv=(5, 5)); PD = m('nylon_pedal_knurled', '#1a1a1c', rough=.55, tex=knurl(), nk=.55, uv=(6, 6))
TY = m('rubber_tyre_overbite', (1, 1, 1), rough=.8, tex=tread(), nk=1.0); GR = m('rubber_grip', '#17181a', rough=.74); CO = m('corduroy_tan', (1, 1, 1), rough=.93, sheen=.55, sheen_rough=.45, sheen_tint=(1, .72, .42), tex=corduroy(), nk=.9); PL = m('plastic_seat_base', '#0f0f10', rough=.6)
RI = m('rim_black_anodised', (.022, .022, .024), metal=.45, rough=.30, coat=.3, coat_rough=.2); SP = m('spoke_black_ed', (.035, .035, .037), metal=.7, rough=.30); TH = m('thread_ochre', '#a86a2a', rough=.8)
def dec(n, *a, **k): kw = {q: k.pop(q) for q in ('rough',) if q in k}; return m(n, (1, 1, 1), rough=kw.get('rough', .5), tex=dict(decal=text_png(SLUG, n, *a, **k)))

# ================================================================= rig
S.node('frame'); S.node('steer', 'root', (HTb + HTt) / 2, up=hd, moves=True); S.node('wheel_front', 'steer', FA, moves=True); S.node('wheel_rear', 'root', RA, moves=True); S.node('crank', 'root', BB, moves=True)

# ================================================================= frame: 4130 tubes, TIG welded
TT0, TT1, DT0, DT1 = st(511.6), ax(644.5), P(327, 0, 313), ax(591.6)
ht = lathe(fillet([(0, 19), (0, 24.7), (7, 24.9), (17, 23.0), (36, 22.0), (91, 22.0), (110, 23.0), (120, 24.9), (127, 24.7), (127, 19)], [0, .8, 4, 20, 30, 30, 20, 4, .8, 0], 4), HTb, hd, 56)
tt = sweep([TT0, TT1], 16.2, 32, cap=(False, False)); dt = sweep([DT0, DT1], 19.05, 34, cap=(False, False)); se = sweep([BB, st(538)], 14.3, 32, cap=(False, True), bev=.5); bb = lathe(fillet([(-34, 18), (-34, 23.4), (34, 23.4), (34, 18)], [0, 1, 1, 0], 3), BB, Y, 48)
S.add('head_tube', ht, F, 'frame', label='127 mm head tube, integrated 45x45 cups'); S.add('top_tube', tt, F, 'frame', label='Top tube, 20.5 in'); S.add('down_tube', dt, F, 'frame', label='Down tube, 38.1 mm 4130'); S.add('seat_tube', se, F, 'frame', label='Seat tube, 71 deg'); S.add('bb_shell', bb, F, 'frame', label='Mid bottom-bracket shell')
bh, bs, bb_ = bvh(ht), bvh(se), bvh(bb); W_ = [weld(bh, TT1, TT0, 16.2), weld(bh, DT1, DT0, 19.05), weld(bs, TT0, TT1, 16.2), weld(bvh(join(bb, se)), DT0, DT1, 19.05), weld(bb_, BB, st(538), 14.3, 2.1)]
stays = []
for s in (1, -1):
    a = spline([P(262, s*11, 508), P(240, s*29, 488), P(206, s*43, 457), P(110, s*53, 370), P(27, s*58.5, 293)], 30); c = spline([P(320, s*22, 294.5), P(300, s*25, 292), P(273, s*29, 288.5), P(232, s*42, 283), P(120, s*51, 270), P(30, s*58.5, 258.5)], 30)
    La, Lc = arclen(a)[-1], arclen(c)[-1]; stays += [sweep(a, [(0, 9.0), (La*.35, 8.8), (La, 7.5)], 20, bev=2), sweep(c, [(0, 9.6), (Lc*.35, 9.4), (Lc, 7.8)], 20, bev=2)]; W_ += [weld(bs, a[0], a[3], 9.4, 1.9, back=30), weld(bb_, c[0], c[3], 9.6, 1.9, back=30)]
    sl = fillet([(-19, 7.3), (-19, 16), (-6, 20.5), (9, 23), (20, 44), (36, 40), (47, 9), (47, -8), (32, -15), (8, -20.5), (-8, -20), (-19, -16), (-19, -7.3), (0, -7.3), (7.3, -5), (7.3, 5), (0, 7.3)], [1, 4, 9, 9, 6, 8, 5, 5, 10, 14, 9, 4, 1, 1, 5, 5, 1], 4, True)
    S.add(f'rear_dropout_{"L" if s > 0 else "R"}', plate(sl, 6.4, o=RA + Y*s*58.3, bev=.7, bres=2), F, 'frame', label='14 mm slotted dropout, heat-treated plate')
br = spline([P(213, 41, 463), P(227, 26, 474), P(233, 0, 478), P(227, -26, 474), P(213, -41, 463)], 22); yoke = spline([P(262, 33, 287), P(284, 18, 290), P(291, 0, 291), P(284, -18, 290), P(262, -33, 287)], 20)
S.add('stays', stays + [sweep(br, 6.6, 16), sweep(yoke, 8.2, 16)], F, 'frame', label='Tapered seat and chain stays, investment-cast wishbone'); S.add('frame_welds', [w for w in W_ if w], F, 'frame', sharp=60, label='TIG weld beads')
td = unit(TT1 - TT0); tn = v3(td[2], 0, -td[0]); S.add('cable_guide_bosses', [lathe([(0, 4.6), (2.6, 4.2), (2.9, 3.6), (2.9, 1.9), (.5, 1.9), (.5, 0)], TT0 + td * q + tn * 15.8, tn, 18) for q in (118, 262)], F, 'frame', label='Removable cable-guide mounts'); S.add('gyro_tab_holes', [lathe([(0, 2.6), (.25, 2.3), (.25, 1.7), (-.8, 1.6), (-.8, 0)], HTb + hd*q + v3(*(rotm(hd, s*1.32) @ hf)) * 21.75, rotm(hd, s*1.32) @ hf, 14) for q in (86, 98) for s in (1, -1)], SB, 'frame', label='Threaded gyro-tab holes')

# ---- seat clamp, post, pivotal seat
cb = st(525); S.add('seat_clamp', [lathe(fillet([(0, 14.4), (0, 18.6), (17.5, 18.6), (17.5, 15.2), (18.6, 14.6)], [0, .9, 1.2, .6, 0], 3), cb, sd, 40), boolean(plate(rrect(17, 14, 3.5), 15, o=cb + sd*8.8 - v3(math.sin(SA), 0, math.cos(SA))*21, ex=v3(math.sin(SA), 0, math.cos(SA)), ey=sd, bev=.8), plate(rrect(30, 40, 1), 1.8, o=cb + sd*8.8 - v3(math.sin(SA), 0, math.cos(SA))*24, ex=v3(math.sin(SA), 0, math.cos(SA)), ey=sd, bev=.1))], F, 'frame', wn=True, label='Seat clamp, 4130'); sb = cb + sd*8.8 - v3(math.sin(SA), 0, math.cos(SA))*23.5
S.add('seat_clamp_bolt', bolt(sb - Y*6.8, (0, -1, 0), 8.6, 3.2, 5), SB, 'frame', label='Clamp bolt, 5 mm hex'); S.add('seat_post', sweep([st(505), st(592)], 12.7, 36), AL, 'frame', label='Pivotal seat post, 25.4 mm alloy')
tl = math.radians(15.6); ex, ez = v3(math.cos(tl), 0, math.sin(tl)), v3(-math.sin(tl), 0, math.cos(tl)); so = P(111, 0, 595.3); LQ = 247.0
hw = curve1([0, 18, 42, 68, 100, 132, 168, 206, 247], [50, 59, 65, 65.5, 54, 39.5, 29.5, 24.5, 19.5]); zt = curve1([0, 40, 100, 160, 210, 247], [45, 46, 44, 44.5, 46, 45]); zb = curve1([0, 26, 48, 70, 96, 120, 145, 175, 205, 247], [14, 3, -6, -16, -26, -17, -7, 0, 3, 16]); K = 56
def ends(q): a = min(1, q / 30); b = min(1, (LQ - q) / 19); return math.sqrt(max(0, 1 - (1 - a) ** 2.2)) * math.sqrt(max(0, 1 - (1 - b) ** 2.1))
qs = LQ * (.5 - .5 * np.cos(np.linspace(.035, math.pi - .035, 62))); G = []; ph = np.arange(K) / K * TAU
for q in qs:
    e = ends(q); w = hw(q) * e; zm = zb(q) + (zt(q) - zb(q)) * .40; up = (zt(q) - zm) * e ** .72; dn = (zm - zb(q)) * e ** .72; c, s = np.cos(ph), np.sin(ph); y = w * np.sign(c) * np.abs(c) ** (2 / 2.5); z = zm + np.where(s >= 0, up * np.abs(s) ** (2 / 2.75), -dn * np.abs(s) ** (2 / 4.2)); y[[5, K//2 - 5]] *= .988; z[[5, K//2 - 5]] -= .9 * e; G.append(so + ex * q + y[:, None] * Y + z[:, None] * ez)
G = np.array(G); aq = np.repeat(qs[:, None], K, 1); top = np.arange(5, K//2 - 4); s1 = np.arange(K//2 - 5, K//2 + 7); s2 = np.r_[np.arange(K - 6, K), np.arange(0, 6)]; bt = np.arange(K//2 + 6, K - 5); yy = G[..., 1]; zz = (G - so) @ ez
S.add('seat_top_panel', [gridm(G[:, top], np.stack([yy[:, top] / 20, aq[:, top] / 20], -1))], CO, 'frame', sharp=80, label='Corduroy top panel, fat padded pivotal seat'); S.add('seat_side_panels', [gridm(G[:, k], np.stack([aq[:, k] / 20, zz[:, k] / 20], -1)) for k in (s1, s2)] + [loft(np.stack([G[0] * .5 + G[0].mean(0) * .5, G[0]]), cap=(True, False)), loft(np.stack([G[-1], G[-1] * .5 + G[-1].mean(0) * .5]), cap=(False, True))], CO, 'frame', sharp=80, label='Corduroy side panels'); S.add('seat_base', [gridm(G[:, bt], np.stack([yy[:, bt], aq[:, bt]], -1) / 100)], PL, 'frame', sharp=60, label='Injection-moulded seat base')
sti = []
for j in (5, K//2 - 5):
    L = arclen(G[:, j]); g = 1 if j == 5 else -1
    for off in (2.1, -2.1):
        c = G[:, j] + (G[:, j + (1 if off > 0 else -1)] - G[:, j]) / np.linalg.norm(G[:, j + (1 if off > 0 else -1)] - G[:, j], axis=1)[:, None] * abs(off); nr = unit(np.cross(c[30] - c[28], G[29, j+1] - G[29, j-1])); nr = nr if nr @ (c[29] - so - ex*qs[29] - ez*15) > 0 else -nr; sm = arclen(c); ats = np.arange(6, sm[-1] - 6, 3.6); pt = lambda x: np.stack([np.interp(x, sm, c[:, k]) for k in range(3)], -1)
        for x in ats: a, b = pt(x), pt(x + 2.5); cn = so + ex * ((a - so) @ ex) + ez * 18; o_ = unit(a - cn); sti.append(sweep([a - o_ * .25, (a + b) / 2 + o_ * .32, b - o_ * .25], .36, 5, bev=0))
S.add('seat_stitching', sti, TH, 'frame', noao=1, label='Twin-needle stitching'); hd_ = st(594); S.add('pivotal_head', plate(fillet([(-15, -6), (15, -6), (23, 12), (20, 26), (-16, 22), (-23, 6)], [5, 5, 5, 7, 7, 4], 4, True), 25, o=hd_, ex=ex, ey=ez, bev=2.2, bres=2), AL, 'frame', label='Serrated pivotal head')

# ================================================================= front end
S.add('headset_cover', lathe(fillet([(0, 20), (0, 24.6), (2.2, 24.6), (8.2, 17.6), (9.6, 17.0), (9.6, 14)], [0, .6, 2, 2, .4, 0], 4), HTt, hd, 48), AL, 'steer', label='Integrated headset dust cover'); so_ = HTt + hd * 27.2
def loc(a, b, y=0): return so_ + hf * a + hd * b + Y * y
sb1 = plate(fillet([(-29, -17.4), (16, -17.4), (22.5, -10.5), (30, -10.5), (33.5, -14.5), (33.5, -22.6), (46.9, -22.6), (46.9, 22.6), (37, 22.6), (31.5, 17.4), (-29, 17.4)], [5, 4, 5, 3, 2, 1.5, .6, .6, 2, 4, 5], 4, True), 50, o=so_, ex=hf, ey=hd, bev=.05); sb2 = plate(fillet([(-30, -15), (-20, -20.5), (19, -20.5), (29, -25), (50, -25), (50, 25), (29, 25), (19, 20.5), (-20, 20.5), (-30, 15)], [4, 6, 8, 5, .5, .5, 5, 8, 6, 4], 4, True), 64, o=so_, ex=hf, ey=Y, bev=.05)
bod = boolean(boolean(sb1, sb2, 'INTERSECT'), plate(rrect(20, 60, .3), 2.4, o=loc(-24, 0), ex=hf, ey=hd, bev=.05), bev=.75, seg=2); S.add('stem_body', bod, AL, 'steer', wn=True, label='CNC front-load stem, 48 mm reach')
S.add('stem_faceplate', bevel(plate(fillet([(49.3, -22.6), (60.5, -22.6), (65, -17.8), (65, 17.8), (60.5, 22.6), (49.3, 22.6)], [.4, 2.5, 3, 3, 2.5, .4], 4, True), 50, o=so_, ex=hf, ey=hd, bev=.05), 1.0, 3), AL, 'steer', wn=True, label='Four-bolt faceplate')
S.add('stem_bolts', [bolt(loc(63.6, b, y), hf, 9.4, 3.4, 5) for b in (-14.8, 14.8) for y in (-17, 17)] + [bolt(loc(-19.5, b, -19.4), -Y, 9.4, 3.4, 5) for b in (-8.6, 8.6)], SB, 'steer', label='M8 stem bolts, 5 mm hex'); S.add('stem_topcap', [lathe(fillet([(0, 15.6), (2.4, 15.6), (2.4, 11), (1.7, 10), (1.7, 0)], [0, .8, .4, .4, 0], 3), loc(0, 17.2), hd, 40), bolt(loc(0, 18.9), hd, 9, 1.6, 6, 1.4)], AL, 'steer', label='Compression cap')
BC = loc(48, 0); ba = math.radians(76); bu = v3(-math.cos(ba), 0, math.sin(ba)); bk = v3(-math.sin(ba), 0, -math.cos(ba)); b1, b2 = math.radians(12), math.radians(2.5)
def bar(y, h): return BC + Y * y + bu * h
gd = {s: Y * s * math.cos(b1) * math.cos(b2) + bk * math.sin(b1) + bu * math.sin(b2) for s in (1, -1)}; GL = 224.5 / (math.cos(b1) * math.cos(b2)); ge = {s: bar(s * 150, 246) + gd[s] * GL for s in (1, -1)}
hb = sweep(fillet([ge[-1], bar(-150, 246), bar(-62, 0), bar(62, 0), bar(150, 246), ge[1]], [0, 60, 54, 54, 60, 0], 16), 11.1, 32); xb = 62 + 88 * 187 / 246; cb_ = sweep([bar(-xb, 187), bar(xb, 187)], 7.95, 24, cap=(False, False)); bv = bvh(hb)
S.add('handlebar', hb, CH, 'steer', label='Two-piece bar, 9.7 in rise x 29.5 in'); S.add('handlebar_crossbar', [cb_, weld(bv, bar(xb, 187), bar(0, 187), 7.95, 1.6, 1.8, back=40), weld(bv, bar(-xb, 187), bar(0, 187), 7.95, 1.6, 1.8, back=40)], CH, 'steer', label='Welded crossbar')
gp = [(0, 11.2), (0, 14.4), (7, 15.3), (9, 15.3), (10, 14.1)] + [q for i in range(33) for q in ((11 + i*4.2, 14.1), (12.1 + i*4.2, 14.95), (13.6 + i*4.2, 14.95), (14.7 + i*4.2, 14.1))] + [(151, 14.3), (152, 15.4), (161, 15.4), (164, 14.6), (165, 13.2)]
for s in (1, -1): S.add(f'grip_{"L" if s > 0 else "R"}', lathe(gp, ge[s] - gd[s] * 163, gd[s], 36), GR, 'steer', sharp=50, label='165 mm flangeless grip'); S.add(f'bar_end_{"L" if s > 0 else "R"}', lathe(fillet([(-2, 13.4), (2.6, 13.4), (4, 11.6), (3.2, 7), (3.2, 0)], [0, 1.2, 1, 1, 0], 3), ge[s] + gd[s]*2, gd[s], 32), NY, 'steer', label='Bar-end plug')
S.add('clamp_knurl', [lathe([(0, 11.15), (.4, 11.5), (4.5, 11.5), (5, 11.15)], BC + Y*s*24.6, Y*s, 40) for s in (1, -1)], CH, 'steer', label='Knurled clamp zone')

# ---- fork: bent-shoulder legs
def fk(t, f, y): return HTb - hd * t + hf * f + Y * y
S.add('fork_steerer', lathe(fillet([(-3, 14), (-3, 20), (.4, 20), (.6, 24), (3.8, 24.2), (6.8, 18.5), (33, 17.4), (35, 15.5), (35, 0)], [0, 0, 0, .5, 1, 4, 2, 1, 0], 4), HTb - hd * .6, -hd, 44), F, 'steer', label='Butted 4130 steerer and crown race'); stm = lathe([(-9, 17.5), (40, 17.5)], HTb, -hd, 44); fw = []
for s in (1, -1):
    p = fillet([fk(15, 0, s*2), fk(27, 0, s*56.5), fk(262, 0, s*57), fk(303, 17, s*57)], [0, 40, 60, 0], 14); p = densify(p, 18); L = arclen(p)[-1]; S.add(f'fork_leg_{"L" if s > 0 else "R"}', sweep(p, [(0, 16), (60, 15.8), (110, 15.4), (L - 45, 11.4), (L - 6, 10.6), (L, 9.4)], 26, bev=4), F, 'steer', label='Tapered fork leg'); fw.append(weld(bvh(stm), p[0], p[2], 16, 2.2, back=30))
    q = fillet([(-14, 26), (6, 30), (19, 10), (19, -9), (11, -19), (-9, -19), (-19, -8), (-22, 8)], [7, 8, 12, 11, 11, 11, 11, 8], 5, True); S.add(f'fork_dropout_{"L" if s > 0 else "R"}', plate(q, 6.6, o=FA + Y*s*53.4, ex=hf, ey=hd, holes=[circ(2.6, (-2, 21), 14)], bev=.8, bres=2), F, 'steer', label='Fork dropout, 3/8 in')
S.add('fork_welds', [w for w in fw if w], F, 'steer', sharp=60, label='TIG weld beads')

# ================================================================= wheels
def rim_sec(): return fillet([(-18.6, 210), (-15.9, 210), (-15.4, 204.6), (-8, 203.4), (0, 201.6), (8, 203.4), (15.4, 204.6), (15.9, 210), (18.6, 210), (18.9, 202.5), (16.2, 196.8), (9, 194.3), (0, 193.6), (-9, 194.3), (-16.2, 196.8), (-18.9, 202.5)], [.8, .5, 1, 3, 3, 3, 1, .5, .8, 2, 3, 6, 8, 6, 3, 2], 2, True)
def ty(phi): return (28.6 * math.sin(phi), 230.0 + 28.0 * math.cos(phi))
sec = spline([(-15.6, 205.2), (-18.2, 207.6)] + [ty(math.radians(a)) for a in np.linspace(-124, 124, 27)] + [(18.2, 207.6), (15.6, 205.2)], 34)
def arcdec(c, side, th0, dth, r0, h, name):
    def fn(u, v): a = math.radians(th0 - u * dth); r = r0 + v * h; y = 28.6 * math.sqrt(max(0, 1 - ((r - 230) / 28.0) ** 2)) + .22; return c + v3(-side * r * math.cos(a), side * y, r * math.sin(a))
    am = math.radians(th0 - dth / 2); return patch(fn, 30, 3, c + v3(-side * 230 * math.cos(am), 0, 230 * math.sin(am)))
sw = dec('sidewall_print', 'ALL-TERRAIN  20 x 2.35  60 PSI', 'Saira.ttf', 90, 1024, 72, var=[800, 125], rough=.7)
for nm, c, fl in (('front', FA, ((31, 26, 3.6), (-31, 26, 3.6))), ('rear', RA, ((31, 28.5, 3.8), (-26, 28.5, 3.8)))):
    N = f'wheel_{nm}'; S.add(f'tyre_{nm}', lathe(sec, c, Y, 144, uvk=(36, 1)), TY, N, sharp=70, label='20 x 2.35 in all-terrain tyre'); S.add(f'rim_{nm}', lathe(rim_sec(), c, Y, 144, closed=True), RI, N, sharp=40, label='36H double-wall alloy rim')
    spk, nip = lace(c, 36, 3, fl[0], fl[1], 196.5, 2.6, 1.0, ph=.05 if nm == 'front' else .09); S.add(f'spokes_{nm}', spk, SP, N, noao=1, label='36 x 14g spokes, 3-cross laced'); S.add(f'nipples_{nm}', nip, SP, N, noao=1, label='Spoke nipples'); S.add(f'valve_{nm}', [lathe(fillet([(0, 4.2), (16, 4.2), (17, 3.8), (17, 4.4), (27, 4.4), (28, 3.4), (28, 0)], [0, .5, 0, .4, 1, .6, 0], 2), c + v3(0, 0, -194), (0, 0, 1), 14)], GR, N, label='Schrader valve')
    S.add(f'sidewall_print_{nm}', [arcdec(c, s, 118, 46, 210.6, 6.2, sw) for s in (1, -1)], sw, N, noao=2, fix=False, label='Hot-stamped sidewall print')
hubf = fillet([(-36, 10), (-36, 15), (-33.2, 20), (-33, 30.6), (-29, 30.6), (-28.6, 21), (-20, 16.6), (20, 16.6), (28.6, 21), (29, 30.6), (33, 30.6), (33.2, 20), (36, 15), (36, 10)], [0, 1, 2, 1, 1, 3, 9, 9, 3, 1, 1, 2, 1, 0], 4); hubr = fillet([(-36, 14), (-36, 25), (-28.6, 26), (-28.4, 33.2), (-24, 33.2), (-23.6, 26), (-14, 20.4), (20, 20.4), (28.6, 25), (29, 33.2), (33, 33.2), (33.2, 23), (37, 17), (37, 10)], [0, 1, 2, 1, 1, 3, 9, 9, 3, 1, 1, 2, 1, 0], 4)
S.add('hub_front', lathe(hubf, FA, Y, 56), AL, 'wheel_front', label='Sealed front hub, 36H, female axle'); S.add('hub_rear', lathe(hubr, RA, Y, 56), AL, 'wheel_rear', label='Cassette rear hub, 36H, 14 mm axle')
gd_ = fillet([(0, 38.4), (-3.4, 38.6), (-5.0, 36.6), (-4.0, 32.5), (6.2, 16.5), (8.5, 13), (8.5, 11), (12, 11), (12, 16.6), (9.2, 17.5), (-.6, 33.5)], [.8, 1, 1, 3, 3, 1, 0, 0, 1, 3, 4], 4, True)
for s in (1, -1):
    S.add(f'hub_guard_front_{"L" if s > 0 else "R"}', [lathe(gd_, FA + Y*s*37.9, Y*s, 64, closed=True)] + [lathe([(0, 2.6), (.5, 2.4), (.5, 1.5), (-.5, 1.4), (-.5, 0)], FA + Y*s*41.1 + v3(*(rotm(Y, k) @ v3(27, 0, 0))), unit(Y*s*1.4 + rotm(Y, k) @ v3(1, 0, 0)), 12) for k in (.6, .6 + TAU/3, .6 + 2*TAU/3)], NY, 'steer', label='Conical nylon/fibreglass hub guard')
    S.add(f'axle_bolt_front_{"L" if s > 0 else "R"}', [lathe(fillet([(0, 5), (0, 14.6), (2.4, 14.6), (3, 7)], [0, .5, .6, 0], 2), FA + Y*s*56.8, Y*s, 32), hexnut(FA + Y*s*59.6, Y*s, 17, 9.5, 4.4)], SB, 'steer', label='3/8 in female axle bolt, 17 mm')
S.add('hub_guard_rear_L', lathe(gd_, RA + Y*43, Y, 64, closed=True), NY, 'frame', label='Non-drive hub guard'); S.add('hub_guard_rear_R', lathe(fillet([(0, 10), (0, 37.5), (2.5, 38.6), (5.4, 37.4), (11.5, 20), (12.4, 16), (12.4, 9)], [0, 1, 1.6, 3, 4, 1, 0], 4), RA - Y*61.8, -Y, 64), NY, 'frame', label='Drive-side hub guard')
for s, y in ((1, 61.6), (-1, 74.4)): S.add(f'axle_nut_{"L" if s > 0 else "R"}', [lathe(fillet([(0, 7), (0, 14.8), (2.2, 14.8), (2.8, 7)], [0, .5, .6, 0], 2), RA + Y*s*y, Y*s, 32), hexnut(RA + Y*s*(y + 2.6), Y*s, 19, 9, 7), lathe(fillet([(0, 7), (14.5, 7), (16, 5.8), (16, 0)], [0, .8, 1, 0], 2), RA + Y*s*y, Y*s, 24)], SB, 'frame', label='14 mm axle nut, 19 mm hex')

# ================================================================= drivetrain
CY = -42.0; s25, r25 = sprocket(25); r9 = sprocket(9)[1]; PTH = belt([(BB[0], BB[2], r25), (RA[0], RA[2], r9)]); Lp = arclen(np.vstack([PTH, PTH[:1]]))[-1]; pk = Lp / 70; print('chain pitch check: %.4f mm for 70 links' % pk)
a0 = math.atan2(PTH[0][1] - BB[2], PTH[0][0] - BB[0]); i1 = int(np.argmax(np.hypot(PTH[:, 0] - RA[0], PTH[:, 1] - RA[2]) < r9 + .05)); s1_ = arclen(PTH)[i1]; q = on_path(PTH, math.ceil(s1_ / pk) * pk); a9 = math.atan2(q[1] - RA[2], q[0] - RA[0])
tooth = sprocket(25, ph=a0)[0]; win = []
for i in range(6):
    c = 60 * i + 14; h1, h2 = 30 - math.degrees(math.asin(5.2 / 26.5)), 30 - math.degrees(math.asin(4.6 / 40.2)); o_ = [polar(40.2, c + a) for a in np.linspace(-h2, h2, 9)] + [polar(26.5, c + a) for a in np.linspace(h1, -h1, 6)]; win.append(fillet(o_, [3.2] + [0]*7 + [3.2, 2.4] + [0]*4 + [2.4], 4, True))
S.add('sprocket', [plate(tooth, 3.0, [circ(44.6, n=60)], o=BB + Y*CY, bev=.45), plate(circ(45.6, n=90), 6.0, win, o=BB + Y*CY, bev=.8, bres=2), lathe(fillet([(0, 21), (5, 21), (6, 19.6), (6, 12)], [0, .8, .6, 0], 3), BB + Y*(CY - 2.6), -Y, 40)], AL, 'crank', label='25T CNC sprocket, six-window'); S.add('driver_9t', [plate(sprocket(9, ph=a9)[0], 3.0, [circ(9, n=24)], o=RA + Y*CY, bev=.4), lathe(fillet([(-10, 14), (-1.5, 14), (-1.5, 9), (6, 9), (8, 12.5), (12, 12.5), (12, 7)], [0, .5, 0, 0, .5, .8, 0], 2), RA + Y*CY, -Y, 32)], SS_, 'wheel_rear', label='9T one-piece driver')
S.chain('chain', PTH, CY, 70, (SB, SB, SS_), 'root', label='1/8 in half-inch-pitch chain, 70 links'); ca = math.radians(-36); cd = v3(math.cos(ca), 0, math.sin(ca)); up_ = v3(-cd[2], 0, cd[0])
S.add('bb_bearings', [lathe(fillet([(33.5, 11), (33.5, 20.6), (37, 20.6), (38, 18), (38, 11)], [0, .6, 1, .6, 0], 3), BB, Y*s, 40) for s in (1, -1)], AL, 'frame', label='Mid BB, 19 mm sealed bearings'); S.add('crank_spindle', lathe([(-52, 0), (-52, 12), (52, 12), (52, 0)], BB, Y, 28), SB, 'crank', label='48-spline chromoly spindle')
for s in (1, -1):
    t = 'L' if s > 0 else 'R'; d = cd * -s; PC = BB + d * 170; y0, y1 = s * 62.5, s * 66; pa = [BB + Y*y0 + d*4, BB + Y*y0 + d*40, PC + Y*y1 - d*40, PC + Y*y1 + d*3]; pp = densify(pa, 16); L = arclen(pp)[-1]
    S.add(f'crank_arm_{t}', [sweep(pp, None, 32, sec=lambda x, i, L=L: ell(13.6 - 2.4 * x / L, 10.4 - 1.0 * x / L, 32, 5.2), up=(0, 0, 1), bev=2), lathe(fillet([(-12.5, 12), (-12.5, 18.4), (-11.5, 19.4), (11.5, 19.4), (12.8, 18), (12.8, 11), (10.5, 10.6), (10.5, 0)], [0, .8, .8, .9, .9, .5, .5, 0], 3), BB + Y*y0, Y*s, 44), lathe(fillet([(-11, 7), (-11, 13.6), (-10, 14.6), (10, 14.6), (11, 13.6), (11, 7)], [0, .8, .8, .8, .8, 0], 3), PC + Y*y1, Y*s, 36)], F, 'crank', label='170 mm square-profile tubular chromoly arm'); S.add(f'crank_bolt_{t}', bolt(BB + Y*s*72.6, Y*s, 19.5, 3.4, 8, 3.0, dome=.5), SB, 'crank', label='Spindle bolt, 8 mm hex')
    N = S.node(f'pedal_{t}', 'crank', PC + Y*s*66, moves=True); o_ = PC + Y*s*82; body = fillet([(-41, 5), (-19, 0), (19, 0), (41, 5), (53, 24), (53, 82), (43, 101), (-43, 101), (-53, 82), (-53, 24)], [6, 10, 10, 6, 7, 7, 7, 7, 7, 7], 5, True); w1 = fillet([(15, 19), (36, 22), (41, 31), (41, 74), (36, 83), (15, 86)], [4, 5, 5, 5, 5, 4], 4, True); w2 = w1 * [-1, 1]; sl_ = slot((19, 92.5), (37, 91), 2.3, 6)
    pl = plate(body, 12.6, [w1, w2[::-1], sl_, (sl_ * [-1, 1])[::-1]], o=o_, ex=v3(1, 0, 0), ey=Y*s, bev=1.7, bres=3); pins = [lathe([(5.6, 2.3), (6.6, 2.15), (9.6, 1.75), (10, 1.4), (10, 0)], o_ + v3(x, s*w, 0), (0, 0, z), 9) for z in (1, -1) for x, w in ((47, 28), (47, 45), (47, 62), (47, 79), (-47, 28), (-47, 45), (-47, 62), (-47, 79), (27, 9.5), (-27, 9.5), (30, 87.6), (-30, 87.6))]
    S.add(f'pedal_body_{t}', [pl, sweep([o_ + Y*s*-2, o_ + Y*s*102], None, 36, sec=lambda x, i: ell(9.4, 11.8, 36, 2.6), up=(0, 0, 1), bev=2)] + pins, PD, N, label='Nylon/fibreglass platform pedal, moulded pins'); S.add(f'pedal_spindle_{t}', [lathe(fillet([(-14, 7), (-4, 7), (-4, 9.4), (4, 9.4), (4, 7.4), (18, 6.6)], [0, 0, .5, .5, 0, 0], 2), PC + Y*s*76, Y*s, 28)], SB, N, label='Chromoly pedal spindle')

# ================================================================= graphics (original artwork)
g1 = dec('decal_downtube', 'FREESTYLE', 'Orbitron.ttf', 220, 1536, 132, outline=5, var=[900]); g2 = dec('decal_toptube', 'TWENTY', 'Orbitron.ttf', 150, 512, 76, outline=4, var=[900]); g3 = dec('decal_seattube', 'BMX', 'Orbitron.ttf', 200, 512, 86, outline=5, var=[900]); g4 = dec('decal_headtube', '20', 'Orbitron.ttf', 220, 256, 368, outline=6, var=[900], squeeze=1.7)
LT, LD = norm(TT1 - TT0), norm(DT1 - BB)
for s in (-1, 1): t = 'R' if s < 0 else 'L'; S.add(f'decal_downtube_{t}', tube_decal(DT0, DT1, 19.05, 96, 406, 44, 124, s), g1, 'frame', noao=2, fix=False); S.add(f'decal_toptube_{t}', tube_decal(TT0, TT1, 16.2, 332, 430, 62, 112, s), g2, 'frame', noao=2, fix=False); S.add(f'decal_seattube_{t}', tube_decal(BB, st(538), 14.3, 62, 172, 48, 122, s), g3, 'frame', noao=2, fix=False)
def hbadge(u, v): a = (u - .5) * 1.25; return HTb + hd * (32 + 40 * v) + (rotm(hd, a) @ hf) * 22.16
S.add('decal_headtube', patch(hbadge, 14, 2, HTb + hd * 50), g4, 'frame', noao=2, fix=False)

def gl(p): return [round(float(p[1]) / 1000, 4), round(float(p[2]) / 1000, 4), round(float(p[0]) / 1000, 4)]
VIEWS = [dict(id='stem', label='Stem and bars', eye=gl((820, -430, 900)), target=gl((330, 0, 740)), fov=26), dict(id='drive', label='Drivetrain', eye=gl((60, -900, 420)), target=gl((-190, -30, 285)), fov=26), dict(id='seat', label='Seat', eye=gl((-560, -520, 860)), target=gl((-230, 0, 610)), fov=26), dict(id='fronthub', label='Front hub', eye=gl((830, -520, 420)), target=gl((440, 0, 270)), fov=26), dict(id='rider', label='Rider', eye=gl((-260, 0, 1330)), target=gl((330, 0, 780)), fov=52)]
META = dict(views=VIEWS, slug=SLUG, name='BMX Freestyle Bicycle', category='BICYCLE', index=1, dimensions=dict(length=round((WB + 2*R)/1000, 3), width=.749, height=round(float(max(ge[1][2], bar(150, 246)[2]) + 15) / 1000, 3), wheelbase=WB/1000), mass=12.12,
    rig=dict(type='bicycle', wheels=[dict(node='wheel_front', radius=R/1000, driven=False), dict(node='wheel_rear', radius=R/1000, driven=True)], steer=dict(node='steer', limit=75), crank=dict(node='crank', ratio=round(25/9, 4), pedals=['pedal_L', 'pedal_R']), chain=dict(node='chain', teeth=25)),
    physics=dict(com=[0, .47, -.02], colliders=[dict(shape='cylinder', node='wheel_front', radius=.258, width=.057), dict(shape='cylinder', node='wheel_rear', radius=.258, width=.057), dict(shape='capsule', a=[0, .30, -.11], b=[0, .60, .33], radius=.03), dict(shape='capsule', a=[0, .30, -.11], b=[0, .64, -.22], radius=.05), dict(shape='capsule', a=[-.37, .95, .28], b=[.37, .95, .28], radius=.02)]))

if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'export'; print('tris', S.stats())
    if 'over' in mode: S.overlay(os.path.join(WORK, 'crysis/1.jpg'), (487.5, 954.5), (1535, 946.2), (RA[0], RA[2]), (FA[0], FA[2]), os.path.join(WORK, 'bmx_over.jpg'))
    if 'prev' in mode: S.preview(os.path.join(WORK, 'bmx_prev.jpg'), [((150, -2600, 620), (0, 0, 470), dict(lens=62)), ((1500, -1500, 900), (30, 0, 430), dict(lens=55)), ((-1500, -1300, 950), (-20, 0, 430), dict(lens=55)), ((620, -420, 900), (330, 0, 700), dict(lens=60)), ((130, -620, 420), (-90, -30, 300), dict(lens=60)), ((-420, -420, 850), (-240, 0, 600), dict(lens=60)), ((760, -420, 330), (440, 0, 280), dict(lens=60)), ((-800, 420, 400), (-440, 20, 270), dict(lens=62)), ((900, 900, 1200), (100, 0, 700), dict(lens=60))])
    if 'export' in mode: S.bake_ao(); S.export(META)
