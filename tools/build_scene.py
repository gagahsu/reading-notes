"""書房場景：以 Blender 程序化建模，輸出 Three.js 用的 GLB 與 Cycles 渲染海報。

用法（任一）：
  blender -b -P tools/build_scene.py
  python tools/build_scene.py          # 需先 pip install bpy（Blender 5.x 的 Python 模組）
  SKIP_POSTER=1 python tools/build_scene.py   # 只匯出 GLB，不渲染海報

產出 assets/：study.glb、wood.jpg、floor.jpg、rug.jpg（Cycles 烘焙）、poster.jpg（Cycles 渲染）

座標：Blender Z 朝上；匯出時轉為 glTF 的 Y 朝上（Blender -Y＝畫面正前方）。
物件命名與 custom property 是網頁互動的介面：
  tower_pivot                      旋轉書塔的轉軸（網頁繞 Y 軸旋轉它）
  tower_face_<k>  (face, group)   書塔第 k 面（k=0 朝前，逆時針 +90°）
  book_<n>  (note, face, shelf)   可點的書（封面朝外，網頁貼上封面）
  isle_<分區>                       科技島的浮空島（整組可點、可上下漂浮）
  ep_<集數>  (note, zone)          島上的集數旗標
  projector_core                   全息投影台中心（光束起點）
  outside                          窗外景色（網頁換成漸層貼圖）
"""
import bpy, json, math, os, random

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'assets')
os.makedirs(OUT, exist_ok=True)
DATA = json.load(open(os.path.join(ROOT, 'books.json'), encoding='utf-8'))
BOOKS = {b['shortTitle']: b for b in DATA['books']}
LAYOUT_CFG = json.load(open(os.path.join(ROOT, 'layout.json'), encoding='utf-8'))
rng = random.Random(11)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

def srgb(h):
    h = h.lstrip('#')
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)

MATS = {}
def mat(name, color, rough=0.6, metal=0.0, emit=None, strength=1.0, tex=None):
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes['Principled BSDF']
    p.inputs['Base Color'].default_value = (*(srgb(color) if isinstance(color, str) else color), 1)
    p.inputs['Roughness'].default_value = rough
    p.inputs['Metallic'].default_value = metal
    if emit:
        p.inputs['Emission Color'].default_value = (*srgb(emit), 1)
        p.inputs['Emission Strength'].default_value = strength
    if tex:
        t = m.node_tree.nodes.new('ShaderNodeTexImage')
        t.image = tex
        m.node_tree.links.new(t.outputs['Color'], p.inputs['Base Color'])
    MATS[name] = m
    return m

# ---------------------------------------------------------------- Cycles 烘焙程序化貼圖
scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.samples = 8

def bake_texture(name, size, build):
    bpy.ops.mesh.primitive_plane_add(size=2)
    plane = bpy.context.object
    m = bpy.data.materials.new('bake_' + name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    em = nt.nodes.new('ShaderNodeEmission')
    nt.links.new(build(nt.nodes, nt.links), em.inputs['Color'])
    nt.links.new(em.outputs['Emission'], out.inputs['Surface'])
    img = bpy.data.images.new(name, size, size)
    node = nt.nodes.new('ShaderNodeTexImage')
    node.image = img
    nt.nodes.active = node
    plane.data.materials.append(m)
    bpy.ops.object.bake(type='EMIT', margin=0)
    img.filepath_raw = os.path.join(OUT, name + '.jpg')
    img.file_format = 'JPEG'
    img.save()
    bpy.data.objects.remove(plane)
    return img

def ramp(nodes, stops):
    r = nodes.new('ShaderNodeValToRGB')
    els = r.color_ramp.elements
    els[0].position, els[0].color = stops[0][0], (*srgb(stops[0][1]), 1)
    els[1].position, els[1].color = stops[-1][0], (*srgb(stops[-1][1]), 1)
    for p, c in stops[1:-1]:
        e = els.new(p)
        e.color = (*srgb(c), 1)
    return r

def wood_nodes(nodes, links):
    tc = nodes.new('ShaderNodeTexCoord')
    mp = nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (1.6, 0.35, 1)
    links.new(tc.outputs['UV'], mp.inputs['Vector'])
    wave = nodes.new('ShaderNodeTexWave')
    wave.inputs['Scale'].default_value = 2.4
    wave.inputs['Distortion'].default_value = 8
    wave.inputs['Detail'].default_value = 3
    links.new(mp.outputs['Vector'], wave.inputs['Vector'])
    r = ramp(nodes, [(0, '#d2ab7c'), (0.5, '#dcbb90'), (1, '#c9a070')])
    links.new(wave.outputs['Fac'], r.inputs['Fac'])
    return r.outputs['Color']

def floor_nodes(nodes, links):
    tc = nodes.new('ShaderNodeTexCoord')
    br = nodes.new('ShaderNodeTexBrick')
    br.inputs['Scale'].default_value = 3
    br.inputs['Mortar Size'].default_value = 0.004
    br.inputs['Row Height'].default_value = 0.125
    br.inputs['Brick Width'].default_value = 1.0
    br.offset = 0.41
    br.inputs['Color1'].default_value = (*srgb('#cfa877'), 1)
    br.inputs['Color2'].default_value = (*srgb('#dcbb8e'), 1)
    br.inputs['Mortar'].default_value = (*srgb('#9c7a52'), 1)
    links.new(tc.outputs['UV'], br.inputs['Vector'])
    mp = nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (0.6, 14, 1)
    links.new(tc.outputs['UV'], mp.inputs['Vector'])
    grain = nodes.new('ShaderNodeTexNoise')
    grain.inputs['Scale'].default_value = 8
    grain.inputs['Detail'].default_value = 8
    links.new(mp.outputs['Vector'], grain.inputs['Vector'])
    mix = nodes.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    mix.blend_type = 'OVERLAY'
    mix.inputs['Factor'].default_value = 0.35
    links.new(br.outputs['Color'], mix.inputs['A'])
    links.new(grain.outputs['Color'], mix.inputs['B'])
    return mix.outputs['Result']

def rug_nodes(nodes, links):
    tc = nodes.new('ShaderNodeTexCoord')
    mp = nodes.new('ShaderNodeMapping')
    mp.inputs['Location'].default_value = (-0.5, -0.5, 0)
    links.new(tc.outputs['UV'], mp.inputs['Vector'])
    wave = nodes.new('ShaderNodeTexWave')
    wave.wave_type = 'RINGS'
    wave.inputs['Scale'].default_value = 26
    wave.inputs['Distortion'].default_value = 0.6
    links.new(mp.outputs['Vector'], wave.inputs['Vector'])
    nz = nodes.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 140
    links.new(tc.outputs['UV'], nz.inputs['Vector'])
    mix = nodes.new('ShaderNodeMix')
    mix.data_type = 'FLOAT'
    mix.inputs['Factor'].default_value = 0.3
    links.new(wave.outputs['Fac'], mix.inputs['A'])
    links.new(nz.outputs['Fac'], mix.inputs['B'])
    r = ramp(nodes, [(0.15, '#b49d7c'), (0.55, '#d8c7a8'), (0.9, '#e9dcc2')])
    links.new(mix.outputs['Result'], r.inputs['Fac'])
    return r.outputs['Color']

wood_img = bake_texture('wood', 1024, wood_nodes)
floor_img = bake_texture('floor', 1024, floor_nodes)
rug_img = bake_texture('rug', 1024, rug_nodes)

OAK = mat('oak', (1, 1, 1), 0.55, tex=wood_img)
FLOOR = mat('floor', (1, 1, 1), 0.5, tex=floor_img)
RUG = mat('rug', (1, 1, 1), 0.95, tex=rug_img)
WALL = mat('wall', '#f2eee8', 0.95)
WHITE = mat('white', '#f7f5f1', 0.5)
STEEL = mat('steel', '#dfe2e6', 0.3, 0.55)
PANEL = mat('frost_panel', '#fbf7ef', 0.9, emit='#fff6e6', strength=0.35)
PAPER = mat('paper', '#f6f1e4', 0.9)

# ---------------------------------------------------------------- 幾何工具
def deselect():
    for s in bpy.context.selected_objects:
        s.select_set(False)

def finish(o, name, m, bevel=0.0, smooth=False, parent=None):
    o.name = name
    o.data.name = name
    deselect()
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if m:
        o.data.materials.append(m)
    if bevel:
        b = o.modifiers.new('bevel', 'BEVEL')
        b.width = bevel
        b.segments = 2
        b.limit_method = 'ANGLE'
    if smooth:
        bpy.ops.object.shade_smooth()
    if parent:
        o.parent = parent
    return o

def uv_cube(o, size=0.45):
    deselect()
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.cube_project(cube_size=size)
    bpy.ops.object.mode_set(mode='OBJECT')

def uv_planar(o, scale):
    """以物件本身的 XY 座標做平面 UV（地毯同心圓需要以中心為原點）。"""
    me = o.data
    uv = me.uv_layers.active or me.uv_layers.new()
    for poly in me.polygons:
        for li in poly.loop_indices:
            v = me.vertices[me.loops[li].vertex_index].co
            uv.data[li].uv = (v.x * scale + 0.5, v.y * scale + 0.5)

def box(name, size, loc, m, bevel=0.004, uv=False, rot=(0, 0, 0), parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object
    o.scale = size
    finish(o, name, m, bevel, parent=parent)
    if uv:
        uv_cube(o)
    return o

def cyl(name, r, h, loc, m, verts=32, bevel=0.0, smooth=True, r2=None, rot=(0, 0, 0), parent=None):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=h, location=loc, rotation=rot)
    else:
        bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=r, radius2=r2, depth=h, location=loc, rotation=rot)
    return finish(bpy.context.object, name, m, bevel, smooth, parent)

def sphere(name, r, loc, m, scale=(1, 1, 1), sub=2, parent=None, smooth=True):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=sub, radius=r, location=loc)
    o = bpy.context.object
    o.scale = scale
    return finish(o, name, m, smooth=smooth, parent=parent)

def torus(name, R, r, loc, m, rot=(0, 0, 0), parent=None):
    bpy.ops.mesh.primitive_torus_add(major_radius=R, minor_radius=r, location=loc, rotation=rot, major_segments=48, minor_segments=8)
    return finish(bpy.context.object, name, m, smooth=True, parent=parent)

def empty(name, loc, parent=None, rot=(0, 0, 0)):
    o = bpy.data.objects.new(name, None)
    o.location = loc
    o.rotation_euler = rot
    scene.collection.objects.link(o)
    if parent:
        o.parent = parent
    return o

def join(objs, name):
    deselect()
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    o = bpy.context.object
    o.name = name
    o.data.name = name
    return o

# ---------------------------------------------------------------- 房間（白天、北歐木質）
floor = box('floor', (7.4, 6.6, 0.04), (0.05, 0.1, -0.02), FLOOR, 0)
uv_cube(floor, 2.2)
BACK_Y, LEFT_X, RIGHT_X, WALL_H = 2.7, -3.3, 3.4, 3.1
box('wall_back', (7.4, 0.1, WALL_H), (0.05, BACK_Y + 0.05, WALL_H / 2), WALL, 0)
box('wall_left', (0.1, 6.6, WALL_H), (LEFT_X - 0.05, 0.1, WALL_H / 2), WALL, 0)
# 右牆留出窗洞，讓陽光真的從窗戶照進來
WY, WZ, WW, WH = 0.75, 1.5, 2.0, 1.75
y0, y1 = -3.2, 3.4
for name, (ya, yb, za, zb) in {
        'wall_right_a': (y0, WY - WW / 2, 0, WALL_H), 'wall_right_b': (WY + WW / 2, y1, 0, WALL_H),
        'wall_right_c': (WY - WW / 2, WY + WW / 2, 0, WZ - WH / 2), 'wall_right_d': (WY - WW / 2, WY + WW / 2, WZ + WH / 2, WALL_H)}.items():
    box(name, (0.1, yb - ya, zb - za), (RIGHT_X + 0.05, (ya + yb) / 2, (za + zb) / 2), WALL, 0)
for name, size, loc in [('base_back', (7.4, 0.02, 0.1), (0.05, BACK_Y - 0.01, 0.05)),
                        ('base_left', (0.02, 6.6, 0.1), (LEFT_X + 0.01, 0.1, 0.05)),
                        ('base_right', (0.02, 6.6, 0.1), (RIGHT_X - 0.01, 0.1, 0.05))]:
    box(name, size, loc, WHITE, 0.002)
# 窗框（白）
FR = 0.06
for k, dy in enumerate((-WW / 2, -WW / 6, WW / 6, WW / 2)):
    box(f'window_mullion_{k}', (0.12, FR, WH), (RIGHT_X, WY + dy, WZ), WHITE, 0.004)
for k, dz in enumerate((-WH / 2, 0.15, WH / 2)):
    box(f'window_rail_{k}', (0.12, WW + FR, FR), (RIGHT_X, WY, WZ + dz), WHITE, 0.004)
box('window_sill', (0.26, WW + 0.2, 0.04), (RIGHT_X - 0.1, WY, WZ - WH / 2 - 0.03), WHITE, 0.006)
box('outside', (0.02, 6, 4), (RIGHT_X + 1.6, WY, 1.6), mat('outside', '#eaf2e6', 1, emit='#f2f7ee', strength=1.0), 0)

# 地毯（黃麻圓毯）
bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=1.55, depth=0.016, location=(-0.35, 0.25, 0.008))
rug = finish(bpy.context.object, 'rug', RUG, smooth=False)
uv_planar(rug, 1 / 3.1)

# 龜背芋盆栽
def monstera(name, loc, s=1.0):
    cyl(name + '_pot', 0.2 * s, 0.38 * s, (loc[0], loc[1], 0.19 * s), WHITE, 48, 0.01, r2=0.17 * s)
    cyl(name + '_soil', 0.18 * s, 0.01, (loc[0], loc[1], 0.37 * s), mat('soil', '#4a3a2c', 1))
    LEAF = mat('monstera', '#2f6b3a', 0.55)
    STEM = mat('stem', '#4f7f3c', 0.7)
    for k in range(9):
        a = k / 9 * math.tau + rng.uniform(-0.25, 0.25)
        h = rng.uniform(0.75, 1.25) * s
        reach = rng.uniform(0.2, 0.42) * s
        tip = (loc[0] + math.cos(a) * reach, loc[1] + math.sin(a) * reach, h)
        mid = ((loc[0] + tip[0]) / 2, (loc[1] + tip[1]) / 2, (0.38 * s + h) / 2)
        ln = math.dist((loc[0], loc[1], 0.38 * s), tip)
        bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=0.008 * s, depth=ln, location=mid)
        st = bpy.context.object
        dx, dy, dz = tip[0] - loc[0], tip[1] - loc[1], h - 0.38 * s
        st.rotation_euler = (0, math.acos(dz / ln), math.atan2(dy, dx))
        finish(st, f'{name}_stem_{k}', STEM)
        lf = sphere(f'{name}_leaf_{k}', 0.16 * s, tip, LEAF, (1.0, 0.75, 0.06), 2)
        lf.rotation_euler = (rng.uniform(-0.5, 0.5), rng.uniform(0.3, 0.8), a)
monstera('plant', (-2.75, 1.85), 1.05)

# 牆上抽象畫
AX, AZ = 0.85, 1.75
box('art_frame', (0.82, 0.04, 1.02), (AX, BACK_Y - 0.03, AZ), OAK, 0.006, uv=True)
box('art_canvas', (0.7, 0.01, 0.9), (AX, BACK_Y - 0.052, AZ), mat('canvas', '#efe7da', 0.95), 0)
for k, (c, r, x, z, sx) in enumerate([('#d9b99c', 0.16, -0.12, 0.14, 1.0), ('#c9a183', 0.13, 0.12, -0.18, 1.2), ('#e6d2bd', 0.11, 0.15, 0.22, 0.9)]):
    o = cyl(f'art_blob_{k}', r, 0.004, (AX + x, BACK_Y - 0.06, AZ + z), mat(f'art_{k}', c, 0.95), 48, rot=(math.pi / 2, 0, 0))
    o.scale = (sx, 1.25, 1)
torus('art_line', 0.17, 0.003, (AX - 0.02, BACK_Y - 0.062, AZ - 0.02), mat('art_line', '#2b2622', 0.8), rot=(math.pi / 2, 0, 0)).scale = (0.8, 1.5, 1)

# ---------------------------------------------------------------- 旋轉書塔
TX, TY = -0.95, 0.5
pivot = empty('tower_pivot', (TX, TY, 0))
cyl('tower_base', 0.62, 0.07, (0, 0, 0.035), OAK, 64, 0.008, parent=pivot)
cyl('tower_base_ring', 0.64, 0.025, (0, 0, 0.0125), STEEL, 64, 0.004, parent=pivot)
TW, TP, TD, TH, Z0 = 0.92, 0.2, 0.21, 1.72, 0.07   # 寬、轉角燈箱、格深、高、底
C = TW / 2 - TD                                       # 中心柱半寬
LEVELS = [Z0 + 0.02 + i * 0.41 for i in range(5)]
box('tower_core', (2 * C, 2 * C, TH), (0, 0, Z0 + TH / 2), OAK, 0.004, uv=True, parent=pivot)
for cx in (-1, 1):
    for cy in (-1, 1):
        box(f'tower_post_{cx}_{cy}', (TP, TP, TH), (cx * (TW / 2 - TP / 2), cy * (TW / 2 - TP / 2), Z0 + TH / 2), PANEL, 0.006, parent=pivot)
box('tower_cap', (TW + 0.03, TW + 0.03, 0.035), (0, 0, Z0 + TH + 0.017), STEEL, 0.006, parent=pivot)

GROUPS = [(f['group'], f['books']) for f in LAYOUT_CFG['faces']]   # 面 0 朝前，依序逆時針
COVERS = LAYOUT_CFG['covers']
FILL = ['#e9e1d3', '#d8cdbb', '#3c4a5c', '#b9a58a', '#f2ede4', '#6b7a8a', '#a48b6c', '#2e3440', '#cbbfa9']
BW = TW - 2 * TP          # 每格內寬
book_n = 0
for k, (group, titles) in enumerate(GROUPS):
    face = empty(f'tower_face_{k}', (0, 0, 0), pivot, (0, 0, k * math.pi / 2))
    face['face'] = k
    face['group'] = group
    yb = -C                   # 格子的背板（往前為 -Y）
    for i, z in enumerate(LEVELS):
        box(f'shelf_{k}_{i}', (BW, TD, 0.025), (0, yb - TD / 2, z), OAK, 0.003, uv=True, parent=face)
    # 每層 1～2 本封面朝外的「真書」，其餘用書脊朝外的裝飾書填滿
    per = [[] for _ in range(4)]
    for i, t in enumerate(titles):
        per[i % 4].append(t)
    for s in range(4):
        z = LEVELS[3 - s] + 0.0125         # 由上往下排
        real = per[s]
        x = -BW / 2 + 0.012
        if not real:
            n_fill = 9
        else:
            n_fill = 4 if len(real) == 1 else 1
        # 左側裝飾書
        for f in range(n_fill if len(real) != 1 else 3):
            w = rng.uniform(0.024, 0.038)
            h = rng.uniform(0.22, 0.29)
            box(f'filler_{k}_{s}_{f}', (w, rng.uniform(0.15, 0.18), h), (x + w / 2, yb - 0.095, z + h / 2),
                mat(f'fill_{rng.randint(0, 8)}', FILL[rng.randint(0, 8)], 0.75), 0.002, parent=face)
            x += w + 0.002
        for t in real:
            b = BOOKS[t]
            cw, ch, th = 0.165, 0.235, 0.022 + min(b['noteLines'], 1000) / 1000 * 0.018
            lean = math.radians(11)
            cx = x + cw / 2 + 0.008
            o = box(f'book_{book_n}', (cw, th, ch),
                    (cx, yb - 0.035 - math.sin(lean) * ch / 2 - th, z + math.cos(lean) * ch / 2 + 0.002),
                    mat(f'cover_{book_n}', COVERS[book_n % len(COVERS)], 0.5), 0.003, rot=(-lean, 0, 0), parent=face)
            o['note'] = t
            o['face'] = k
            o['shelf'] = s
            box(f'pages_{book_n}', (cw * 0.96, th * 0.8, 0.004), (0, 0.001, ch / 2 + 0.001), PAPER, 0, parent=o)
            x = cx + cw / 2 + 0.014
            book_n += 1
        # 右側補滿
        while x < BW / 2 - 0.04:
            w = rng.uniform(0.024, 0.036)
            h = rng.uniform(0.2, 0.28)
            if rng.random() < 0.18 and x < BW / 2 - 0.12:      # 偶爾放一疊平放的書
                for q in range(rng.randint(2, 3)):
                    box(f'stack_{k}_{s}_{q}_{book_n}_{x:.2f}', (0.13, 0.15, 0.028), (x + 0.07, yb - 0.09, z + 0.014 + q * 0.029),
                        mat(f'fill_{rng.randint(0, 8)}', FILL[rng.randint(0, 8)], 0.75), 0.002, parent=face,
                        rot=(0, 0, rng.uniform(-0.1, 0.1)))
                x += 0.15
                continue
            box(f'filler_{k}_{s}_r_{x:.3f}', (w, rng.uniform(0.15, 0.18), h), (x + w / 2, yb - 0.095, z + h / 2),
                mat(f'fill_{rng.randint(0, 8)}', FILL[rng.randint(0, 8)], 0.75), 0.002, parent=face)
            x += w + 0.002
    # 小盆栽裝飾（每面一個）
    s = 1 + k % 2
    px = BW / 2 - 0.06
    cyl(f'mini_pot_{k}', 0.035, 0.06, (px, yb - 0.1, LEVELS[3 - s] + 0.043), WHITE, 24, parent=face)
    for q in range(5):
        a = q / 5 * math.tau
        sphere(f'mini_leaf_{k}_{q}', 0.03, (px + math.cos(a) * 0.015, yb - 0.1 + math.sin(a) * 0.015, LEVELS[3 - s] + 0.1),
               mat('succulent', '#6f9a5a', 0.7), (0.5, 0.5, 1.2), 1, parent=face).rotation_euler = (math.cos(a) * 0.5, math.sin(a) * 0.5, 0)

# ---------------------------------------------------------------- 書桌、椅子、檯燈
DX, DY, DZ, DW, DD = 1.95, 1.45, 0.75, 1.7, 0.82
box('desk_top', (DW, DD, 0.04), (DX, DY, DZ - 0.02), OAK, 0.008, uv=True)
for sx in (-1, 1):   # 白色鋼管框腳
    x = DX + sx * (DW / 2 - 0.1)
    for sy in (-1, 1):
        box(f'desk_leg_{sx}_{sy}', (0.035, 0.035, DZ - 0.04), (x, DY + sy * (DD / 2 - 0.06), (DZ - 0.04) / 2), WHITE, 0.003)
    box(f'desk_foot_{sx}', (0.035, DD - 0.09, 0.035), (x, DY, 0.0175), WHITE, 0.003)
    box(f'desk_rail_{sx}', (0.035, DD - 0.09, 0.035), (x, DY, DZ - 0.06), WHITE, 0.003)
CH = (DX - 0.35, DY - 0.75)
box('chair_seat', (0.44, 0.42, 0.035), (CH[0], CH[1], 0.45), OAK, 0.01, uv=True)
box('chair_back', (0.44, 0.03, 0.22), (CH[0], CH[1] + 0.2, 0.78), OAK, 0.01, uv=True)
for sx in (-1, 1):
    for sy in (-1, 1):
        box(f'chair_leg_{sx}_{sy}', (0.03, 0.03, 0.45 if sy < 0 else 0.9), (CH[0] + sx * 0.19, CH[1] + sy * 0.18, 0.225 if sy < 0 else 0.45), OAK, 0.003, uv=True)
# 檯燈（白）
LX, LY = DX + 0.78, DY + 0.06   # 靠桌面右側、燈罩朝牆，讓出科技島右側空間
cyl('lamp_base', 0.075, 0.02, (LX, LY, DZ + 0.01), WHITE, 32, 0.004)
bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.008, depth=0.42, location=(LX, LY, DZ + 0.21))
finish(bpy.context.object, 'lamp_arm', WHITE, smooth=True)
bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.008, depth=0.26, location=(LX, LY + 0.11, DZ + 0.46), rotation=(math.radians(-70), 0, 0))
finish(bpy.context.object, 'lamp_arm2', WHITE, smooth=True)
cyl('lamp_shade', 0.07, 0.11, (LX, LY + 0.24, DZ + 0.44), WHITE, 32, r2=0.025, rot=(math.radians(25), 0, 0))
# 桌上小物
box('desk_notebook', (0.2, 0.27, 0.012), (DX - 0.5, DY - 0.18, DZ + 0.006), mat('notebook', '#e8e2d6', 0.85), 0.003, rot=(0, 0, 0.3))
box('desk_pen', (0.12, 0.008, 0.008), (DX - 0.48, DY - 0.2, DZ + 0.017), mat('pen', '#2b2b2b', 0.4), 0.002, rot=(0, 0, -0.6))
CUP = mat('mug', '#f4f1ec', 0.3)
cyl('desk_mug', 0.04, 0.09, (DX - 0.66, DY + 0.18, DZ + 0.045), CUP, 32)
cyl('desk_coffee', 0.035, 0.004, (DX - 0.66, DY + 0.18, DZ + 0.086), mat('coffee', '#4a3020', 0.15), 32)
torus('desk_mug_handle', 0.024, 0.006, (DX - 0.618, DY + 0.18, DZ + 0.05), CUP, (math.pi / 2, 0, 0))
for k, c in enumerate(['#3e6b6a', '#e9e1d3']):
    box(f'desk_book_{k}', (0.2 - k * 0.02, 0.14, 0.03), (DX + 0.55, DY - 0.22, DZ + 0.015 + k * 0.031), mat(f'deskbook_{k}', c, 0.6), 0.003, rot=(0, 0, 0.1 - k * 0.15))

# ---------------------------------------------------------------- 全息投影台＋浮空科技島
PX, PY = DX + 0.05, DY + 0.02
cyl('projector_base', 0.3, 0.05, (PX, PY, DZ + 0.025), STEEL, 64, 0.01)
cyl('projector_rim', 0.27, 0.02, (PX, PY, DZ + 0.055), mat('projector_dark', '#5c6670', 0.3, 0.6), 64, 0.004)
cyl('projector_core', 0.11, 0.012, (PX, PY, DZ + 0.066), mat('holo_core', '#bff3ff', 0.2, emit='#6fe3ff', strength=4), 64)
box('projector_display', (0.06, 0.004, 0.02), (PX + 0.16, PY - 0.25, DZ + 0.035), mat('display', '#1d2a33', 0.3, emit='#5ad1f0', strength=0.8), 0.001, rot=(0.3, 0, 0))

ZONE_EPS = {z: v['eps'] for z, v in LAYOUT_CFG['zones'].items()}
ZONE_COL = {z: v['color'] for z, v in LAYOUT_CFG['zones'].items()}
HZ = DZ + 0.42           # 浮空島平均高度
ring = [z for z in ['封裝工廠區', 'AI機櫃城市', '電源發電廠', '特化實驗室', '材料礦區', '散熱山脈', '軍工生技園', '太空站'] if z in ZONE_EPS]
ring += [z for z in ZONE_EPS if z not in ring and z != '光通訊港']
# 注意：網頁載入後會依 layout.json 的 chain 把各島重新排成「上游在左、下游在右」的產業鏈軸（index.html「產業鏈軸」一段），
# 這裡的環形位置只影響 GLB 的初始位置與 Cycles 海報。
LAYOUT = {'光通訊港': (0, 0, 0.05, 1.2)}
for k, z in enumerate(ring):
    a = math.radians(100) + k * math.tau / len(ring)
    LAYOUT[z] = (math.cos(a) * 0.5, math.sin(a) * 0.36, (0.17 if k % 2 else -0.04) + (0.08 if z == '太空站' else 0), 0.9)
ROCK = mat('island_rock', '#8a7663', 0.9)
GRASS = mat('island_grass', '#86b36a', 0.85)
CONC = mat('concrete', '#e6e2da', 0.7)
DARK = mat('dark_metal', '#2e3440', 0.4, 0.5)
GLOW = {z: mat('glow_' + z, ZONE_COL[z], 0.4, emit=ZONE_COL[z], strength=2.5) for z in ZONE_COL}
SNOW = mat('snow', '#f6f8fb', 0.6)
GREY = mat('mountain', '#8d99a3', 0.9)

for zone, (ox, oy, oz, s) in LAYOUT.items():
    g = empty('isle_' + zone, (PX + ox, PY + oy, HZ + oz))
    g['zone'] = zone
    r = 0.085 * s
    glow = GLOW[zone]
    if zone != '太空站':
        bpy.ops.mesh.primitive_cone_add(vertices=7, radius1=r, radius2=0.005, depth=0.11 * s, location=(0, 0, -0.06 * s), rotation=(math.pi, 0, 0.3))
        finish(bpy.context.object, f'rock_{zone}', ROCK, parent=g)
        cyl(f'grass_{zone}', r, 0.018, (0, 0, 0.004), GRASS, 7, 0.003, smooth=False, rot=(0, 0, 0.3), parent=g)
        top = 0.013
    else:
        top = 0.0
    if zone == '光通訊港':
        cyl('lighthouse', 0.014, 0.1, (0, 0, top + 0.05), CONC, 16, r2=0.01, parent=g)
        cyl('lighthouse_top', 0.016, 0.02, (0, 0, top + 0.11), glow, 16, parent=g)
        for k in range(6):
            a = k / 6 * math.tau
            bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=0.002, depth=0.07, location=(math.cos(a) * 0.04, math.sin(a) * 0.04, top + 0.002), rotation=(0, math.pi / 2, a))
            finish(bpy.context.object, f'fiber_{k}', glow, parent=g)
        for k in range(2):
            a = math.radians(-40 + 80 * k)
            sphere(f'dish_{k}', 0.016, (math.cos(a) * 0.06, math.sin(a) * 0.06, top + 0.03), CONC, (1, 1, 0.35), parent=g)
            cyl(f'dish_stand_{k}', 0.003, 0.03, (math.cos(a) * 0.06, math.sin(a) * 0.06, top + 0.015), CONC, 8, parent=g)
    elif zone == '封裝工廠區':
        for k, (dx, dy, w, h) in enumerate([(-0.025, -0.015, 0.05, 0.03), (0.025, 0.015, 0.04, 0.045)]):
            box(f'factory_{k}', (w, 0.035, h), (dx, dy, top + h / 2), CONC, 0.002, parent=g)
            box(f'factory_roof_{k}', (w + 0.003, 0.038, 0.005), (dx, dy, top + h + 0.0025), glow, 0.001, parent=g)
        cyl('chimney', 0.006, 0.07, (0.045, -0.03, top + 0.035), CONC, 12, parent=g)
    elif zone == 'AI機櫃城市':
        for k in range(5):
            a = k / 5 * math.tau
            rr = 0 if k == 0 else 0.038
            h = 0.13 if k == 0 else rng.uniform(0.06, 0.1)
            tx, ty = math.cos(a) * rr, math.sin(a) * rr
            box(f'tower_{k}', (0.022, 0.022, h), (tx, ty, top + h / 2), DARK, 0.0015, parent=g)
            for q in range(int(h / 0.018)):
                box(f'tower_led_{k}_{q}', (0.0225, 0.0225, 0.0025), (tx, ty, top + 0.01 + q * 0.018), glow, 0, parent=g)
    elif zone == '散熱山脈':
        for k, (dx, dy, h) in enumerate([(0, 0.01, 0.11), (-0.04, -0.025, 0.075), (0.042, -0.02, 0.07)]):
            cyl(f'mountain_{k}', 0.042, h, (dx, dy, top + h / 2), GREY, 7, r2=0, smooth=False, parent=g)
            cyl(f'snowcap_{k}', 0.0145, h * 0.33, (dx, dy, top + h * 0.835), SNOW, 7, r2=0, smooth=False, parent=g)
    elif zone == '電源發電廠':
        for k, dx in enumerate((-0.025, 0.025)):
            cyl(f'cooling_{k}', 0.02, 0.065, (dx, 0.012, top + 0.0325), CONC, 24, r2=0.014, parent=g)
        for k in range(3):
            box(f'pylon_{k}', (0.003, 0.003, 0.055), (-0.04 + k * 0.04, -0.04, top + 0.0275), DARK, 0, parent=g)
        box('powerline', (0.085, 0.0012, 0.0012), (0, -0.04, top + 0.052), glow, 0, parent=g)
    elif zone == '材料礦區':
        for k in range(6):
            a = k / 6 * math.tau + 0.3
            rr = 0.015 + (k % 2) * 0.022
            sphere(f'crystal_{k}', 0.013, (math.cos(a) * rr, math.sin(a) * rr, top + 0.018), glow, (0.6, 0.6, 2.0), 0, parent=g, smooth=False).rotation_euler = (rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), 0)
    elif zone == '特化實驗室':
        GLASS = mat('lab_glass', '#e8f4f6', 0.15)
        for k, (dx, dy, rb) in enumerate([(-0.03, 0.012, 0.02), (0.002, -0.018, 0.026), (0.032, 0.016, 0.018)]):
            sphere(f'flask_{k}', rb, (dx, dy, top + rb), glow, parent=g)
            cyl(f'flask_neck_{k}', rb * 0.32, rb * 1.4, (dx, dy, top + rb * 2.5), GLASS, 12, parent=g)
            cyl(f'flask_lip_{k}', rb * 0.42, 0.003, (dx, dy, top + rb * 3.2), GLASS, 12, parent=g)
        box('lab_bench', (0.08, 0.02, 0.006), (0, 0.04, top + 0.003), CONC, 0.001, parent=g)
    elif zone == '軍工生技園':
        box('hangar', (0.06, 0.04, 0.025), (-0.01, 0.0, top + 0.0125), CONC, 0.002, parent=g)
        cyl('hangar_roof', 0.02, 0.06, (-0.01, 0.0, top + 0.025), DARK, 16, rot=(0, math.pi / 2, 0), parent=g)
        sphere('helix_dome', 0.018, (0.04, -0.02, top), glow, (1, 1, 1.4), parent=g)
    elif zone == '太空站':
        torus('station_ring', 0.05, 0.006, (0, 0, 0), CONC, (0.35, 0, 0), parent=g)
        sphere('station_core', 0.018, (0, 0, 0), glow, parent=g)
        for k, dx in enumerate((-0.085, 0.085)):
            box(f'solar_{k}', (0.06, 0.028, 0.002), (dx, 0, 0), mat('solar', '#24427a', 0.3, 0.5), 0, parent=g)
    empty('label_' + zone, (0, 0, (0.07 if zone == '太空站' else 0.16) * (1.1 if s > 1 else 1)), g)
    eps = ZONE_EPS[zone]
    pr = 0.075 if zone == '太空站' else r * 0.8
    for k, n in enumerate(eps):
        a = math.radians(-90) + (k - (len(eps) - 1) / 2) * (math.tau / max(len(eps) + 1, 6))
        px, py = math.cos(a) * pr, math.sin(a) * pr
        pz = -0.03 if zone == '太空站' else top
        stem = cyl(f'_stem_{n}', 0.0015, 0.042, (px, py, pz + 0.021), STEEL, 8)
        head = sphere(f'_head_{n}', 0.009, (px, py, pz + 0.047), glow)
        pin = join([stem, head], f'ep_{n}')
        pin.parent = g
        pin['note'] = next(t for t in BOOKS if t.startswith('《產經希引力》EP.%d ' % n))
        pin['zone'] = zone

# ---------------------------------------------------------------- 匯出 GLB
deselect()
for o in scene.objects:
    o.select_set(not o.name.startswith('_'))
bpy.ops.export_scene.gltf(
    filepath=os.path.join(OUT, 'study.glb'), export_format='GLB', use_selection=True,
    export_apply=True, export_extras=True, export_lights=False, export_cameras=False,
    export_image_format='JPEG', export_image_quality=85)
print('GLB:', os.path.getsize(os.path.join(OUT, 'study.glb')) // 1024, 'KB')

# ---------------------------------------------------------------- Cycles 海報（白天）
if os.environ.get('SKIP_POSTER') != '1':
    world = bpy.data.worlds.new('day')
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs['Color'].default_value = (*srgb('#eef1f4'), 1)
    world.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.9
    scene.world = world
    sun = bpy.data.lights.new('sun', 'SUN')
    sun.energy = 4.5
    sun.angle = math.radians(3)
    sun.color = (1.0, 0.93, 0.82)
    so = bpy.data.objects.new('sun', sun)
    so.rotation_euler = (math.radians(55), 0, math.radians(-110))
    scene.collection.objects.link(so)
    area = bpy.data.lights.new('window_fill', 'AREA')
    area.energy = 120
    area.size = 2.0
    ao = bpy.data.objects.new('window_fill', area)
    ao.location = (RIGHT_X - 0.2, WY, WZ)
    ao.rotation_euler = (0, -math.pi / 2, 0)
    scene.collection.objects.link(ao)
    cam = bpy.data.cameras.new('cam')
    cam.lens = 28
    co = bpy.data.objects.new('cam', cam)
    co.location = (0.35, -4.6, 1.75)
    scene.collection.objects.link(co)
    tgt = empty('cam_target', (0.35, 1.2, 0.95))
    c = co.constraints.new('TRACK_TO')
    c.target = tgt
    scene.camera = co
    scene.render.resolution_x, scene.render.resolution_y = 1600, 900
    scene.cycles.samples = int(os.environ.get('POSTER_SAMPLES', '48'))
    scene.cycles.use_denoising = True
    scene.view_settings.view_transform = 'AgX'
    scene.render.image_settings.file_format = 'JPEG'
    scene.render.image_settings.quality = 82
    scene.render.filepath = os.path.join(OUT, 'poster.jpg')
    bpy.ops.render.render(write_still=True)
    print('poster done')
