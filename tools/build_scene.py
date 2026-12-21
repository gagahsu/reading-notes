"""深夜書房：以 Blender 程序化建模，輸出 Three.js 用的 GLB 與 Cycles 渲染海報。

用法（任一）：
  blender -b -P tools/build_scene.py
  python tools/build_scene.py          # 需先 pip install bpy（Blender 5.x 的 Python 模組）

產出：
  assets/study.glb        書房＋書櫃＋書桌上的「產經希引力」科技島
  assets/wood.jpg         Cycles 烘焙的木紋貼圖
  assets/floor.jpg        Cycles 烘焙的地板貼圖
  assets/poster.jpg       Cycles 渲染的載入畫面

座標：Blender Z 朝上、+Y 往牆內；匯出時轉為 glTF 的 Y 朝上。
物件命名與 custom property 是網頁互動的介面：
  book_*  (note=shortTitle)   可點的書
  ep_###  (note=shortTitle)   科技島上的集數旗標
  zone_*                       科技島分區標籤錨點
  island_hit                   整座科技島的點擊範圍
  anchor_*                     燈光與標籤錨點（Empty）
"""
import bpy, bmesh, json, math, os, random, colorsys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'assets')
os.makedirs(OUT, exist_ok=True)
DATA = json.load(open(os.path.join(ROOT, 'books.json'), encoding='utf-8'))
BOOKS = {b['shortTitle']: b for b in DATA['books']}
rng = random.Random(7)
def shash(s):
    return sum(ord(c) * (i + 1) for i, c in enumerate(s))

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# ---------------------------------------------------------------- 材質
MATS = {}
def mat(name, color, rough=0.6, metal=0.0, emit=None, strength=1.0, alpha=1.0, tex=None):
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes['Principled BSDF']
    p.inputs['Base Color'].default_value = (*color, 1)
    p.inputs['Roughness'].default_value = rough
    p.inputs['Metallic'].default_value = metal
    if emit:
        p.inputs['Emission Color'].default_value = (*emit, 1)
        p.inputs['Emission Strength'].default_value = strength
    if alpha < 1:
        p.inputs['Alpha'].default_value = alpha
    if tex:
        t = m.node_tree.nodes.new('ShaderNodeTexImage')
        t.image = tex
        m.node_tree.links.new(t.outputs['Color'], p.inputs['Base Color'])
    MATS[name] = m
    return m

def srgb(h):
    h = h.lstrip('#')
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)

# ---------------------------------------------------------------- 用 Cycles 烘焙程序化貼圖
scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.samples = 8

def bake_texture(name, size, build):
    """build(nodes, links) -> 輸出 Color 的 socket；以 Emission 烘焙成平面貼圖。"""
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
    scene.render.image_settings.quality = 88
    img.save()
    bpy.data.objects.remove(plane)
    return img

def wood_nodes(nodes, links):
    tc = nodes.new('ShaderNodeTexCoord')
    mp = nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (1.6, 0.35, 1)
    links.new(tc.outputs['UV'], mp.inputs['Vector'])
    nz = nodes.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 5.0
    nz.inputs['Detail'].default_value = 6
    links.new(mp.outputs['Vector'], nz.inputs['Vector'])
    wave = nodes.new('ShaderNodeTexWave')
    wave.inputs['Scale'].default_value = 2.2
    wave.inputs['Distortion'].default_value = 10
    wave.inputs['Detail'].default_value = 3
    links.new(mp.outputs['Vector'], wave.inputs['Vector'])
    mix = nodes.new('ShaderNodeMix')
    mix.data_type = 'FLOAT'
    mix.inputs['Factor'].default_value = 0.35
    links.new(wave.outputs['Fac'], mix.inputs['A'])
    links.new(nz.outputs['Fac'], mix.inputs['B'])
    ramp = nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (*srgb('#3b2414'), 1)
    ramp.color_ramp.elements[1].color = (*srgb('#7a4e2c'), 1)
    e = ramp.color_ramp.elements.new(0.55)
    e.color = (*srgb('#5a3820'), 1)
    links.new(mix.outputs['Result'], ramp.inputs['Fac'])
    return ramp.outputs['Color']

def floor_nodes(nodes, links):
    tc = nodes.new('ShaderNodeTexCoord')
    br = nodes.new('ShaderNodeTexBrick')
    br.inputs['Scale'].default_value = 4
    br.inputs['Mortar Size'].default_value = 0.006
    br.inputs['Brick Width'].default_value = 1.0
    br.inputs['Row Height'].default_value = 0.125
    br.offset = 0.37
    br.inputs['Color1'].default_value = (*srgb('#6b4a2e'), 1)
    br.inputs['Color2'].default_value = (*srgb('#8a6440'), 1)
    br.inputs['Mortar'].default_value = (*srgb('#24160c'), 1)
    links.new(tc.outputs['UV'], br.inputs['Vector'])
    grain = nodes.new('ShaderNodeTexNoise')
    grain.inputs['Scale'].default_value = 60
    mp = nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (0.08, 1, 1)
    links.new(tc.outputs['UV'], mp.inputs['Vector'])
    links.new(mp.outputs['Vector'], grain.inputs['Vector'])
    mix = nodes.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    mix.blend_type = 'MULTIPLY'
    mix.inputs['Factor'].default_value = 0.35
    links.new(br.outputs['Color'], mix.inputs['A'])
    links.new(grain.outputs['Color'], mix.inputs['B'])
    return mix.outputs['Result']

wood_img = bake_texture('wood', 1024, wood_nodes)
floor_img = bake_texture('floor', 1024, floor_nodes)

WOOD = mat('wood', (1, 1, 1), 0.55, tex=wood_img)
FLOOR = mat('floor', (1, 1, 1), 0.45, tex=floor_img)
WALL = mat('wall', srgb('#b9a585'), 0.95)
WALL2 = mat('wall_dark', srgb('#3a4a3f'), 0.9)
TRIM = mat('trim', srgb('#efe6d2'), 0.7)
BRASS = mat('brass', srgb('#c9a24a'), 0.3, 0.9)
BLACK = mat('black_metal', srgb('#1d1b19'), 0.4, 0.6)
PAPER = mat('paper', srgb('#f3ead4'), 0.9)

# ---------------------------------------------------------------- 幾何小工具
def finish(o, name, m, bevel=0.0, smooth=False, parent=None):
    o.name = name
    o.data.name = name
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
    bpy.context.view_layer.objects.active = o
    for s in bpy.context.selected_objects:
        s.select_set(False)
    o.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.cube_project(cube_size=size)
    bpy.ops.object.mode_set(mode='OBJECT')

def box(name, size, loc, m, bevel=0.004, uv=False, rot=(0, 0, 0), parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object
    o.scale = size
    finish(o, name, m, bevel, parent=parent)
    if uv:
        uv_cube(o)
    return o

def cyl(name, r, h, loc, m, verts=32, bevel=0.0, smooth=True, r2=None, rot=(0, 0, 0)):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=h, location=loc, rotation=rot)
    else:
        bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=r, radius2=r2, depth=h, location=loc, rotation=rot)
    return finish(bpy.context.object, name, m, bevel, smooth)

def sphere(name, r, loc, m, scale=(1, 1, 1), sub=2):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=sub, radius=r, location=loc)
    o = bpy.context.object
    o.scale = scale
    return finish(o, name, m, smooth=True)

def empty(name, loc):
    o = bpy.data.objects.new(name, None)
    o.location = loc
    scene.collection.objects.link(o)
    return o

def join(objs, name):
    for s in bpy.context.selected_objects:
        s.select_set(False)
    for o in objs:
        for md in list(o.modifiers):
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.modifier_apply(modifier=md.name)
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    o = bpy.context.object
    o.name = name
    o.data.name = name
    return o

# ---------------------------------------------------------------- 房間
floor = box('floor', (8, 7, 0.04), (0, 0.4, -0.02), FLOOR, 0)
uv_cube(floor, 2.0)
box('wall_back', (8, 0.1, 3.2), (0, 3.15, 1.6), WALL, 0)
box('wall_right', (0.1, 7, 3.2), (3.65, 0.4, 1.6), WALL, 0)
box('wainscot_back', (8, 0.04, 0.9), (0, 3.09, 0.45), WALL2, 0.002)
box('wainscot_right', (0.04, 7, 0.9), (3.59, 0.4, 0.45), WALL2, 0.002)
box('rail_back', (8, 0.06, 0.04), (0, 3.08, 0.92), TRIM)
box('rail_right', (0.06, 7, 0.04), (3.58, 0.4, 0.92), TRIM)

# 窗（右牆）
WIN_C = (3.6, 0.9, 1.75)
NIGHT = mat('night_sky', srgb('#0e1a33'), 1.0, emit=srgb('#1a2f5c'), strength=0.9)
box('window_glass', (0.02, 1.3, 1.5), WIN_C, NIGHT, 0)
for i, dy in enumerate((-0.67, 0, 0.67)):
    box(f'window_mullion_{i}', (0.08, 0.05, 1.56), (3.56, WIN_C[1] + dy, WIN_C[2]), TRIM)
for i, dz in enumerate((-0.77, 0, 0.77)):
    box(f'window_bar_{i}', (0.08, 1.4, 0.05), (3.56, WIN_C[1], WIN_C[2] + dz), TRIM)
box('window_sill', (0.24, 1.6, 0.05), (3.5, WIN_C[1], WIN_C[2] - 0.8), TRIM)
MOON = mat('moon', srgb('#fff6da'), 1, emit=srgb('#fff2c8'), strength=6)
sphere('moon', 0.11, (3.582, WIN_C[1] + 0.32, WIN_C[2] + 0.42), MOON, (0.15, 1, 1))
STAR = mat('star', (1, 1, 1), 1, emit=(1, 1, 1), strength=5)
for i in range(14):
    sphere(f'star_{i}', 0.008, (3.586, WIN_C[1] + rng.uniform(-0.6, 0.6), WIN_C[2] + rng.uniform(-0.7, 0.7)), STAR, sub=1)
empty('anchor_moon', (6.5, 2.2, 4.2))

# 地毯
RUG = mat('rug', srgb('#7c2d2a'), 0.95)
RUG2 = mat('rug_border', srgb('#d6b66b'), 0.95)
bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=1, depth=0.012, location=(0.55, 0.35, 0.006))
r = bpy.context.object; r.scale = (2.1, 1.35, 1); finish(r, 'rug_border', RUG2)
bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=1, depth=0.014, location=(0.55, 0.35, 0.007))
r = bpy.context.object; r.scale = (1.95, 1.22, 1); finish(r, 'rug', RUG)

# ---------------------------------------------------------------- 書櫃
SX, SY, SW, SH, SD = -0.95, 2.8, 2.9, 2.5, 0.44
LEVELS = [0.06, 0.66, 1.26, 1.86, 2.46]
BAYS = [SX - SW / 2 + 0.04, SX - SW / 6, SX + SW / 6, SX + SW / 2 - 0.04]  # 邊界
box('shelf_back', (SW, 0.03, SH), (SX, SY + SD / 2 - 0.015, SH / 2), WOOD, 0, uv=True)
for i, x in enumerate(BAYS):
    box(f'shelf_side_{i}', (0.04 if 0 < i < 3 else 0.06, SD, SH), (x, SY, SH / 2), WOOD, 0.005, uv=True)
for i, z in enumerate(LEVELS):
    box(f'shelf_board_{i}', (SW, SD, 0.04), (SX, SY, z), WOOD, 0.005, uv=True)
box('shelf_crown', (SW + 0.12, SD + 0.08, 0.07), (SX, SY - 0.02, SH + 0.02), WOOD, 0.01, uv=True)
box('shelf_plinth', (SW, 0.02, 0.08), (SX, SY - SD / 2, 0.04), WOOD, 0.003, uv=True)

def bay_x(i):
    return (BAYS[i] + BAYS[i + 1]) / 2, BAYS[i + 1] - BAYS[i] - 0.06

GROUPS = [  # (層, 格, 分組名, 書)
    (2, 0, '交易・選股', ['活用技術分析寶典', '飆股新手的實戰筆記', '投資的底氣', '巨人思維']),
    (2, 1, '長期投資・存股', ['長期買進', '持續買進', '因子投資', '給存股族的ETF實驗筆記', '股息流']),
    (2, 2, '財富觀念', ['致富心態', '財富的真相', '蓋洛威教授的人生財富課', '一本書讀懂匯率']),
    (1, 1, 'AI・工具', ['AI Agent智能工作流', 'AI集客力', 'Muse Video 2 完整攻略', 'Notion自訂區塊教學']),
]
PALETTE = ['#8c2f39', '#2f4a6d', '#3e6b48', '#b5802f', '#5b3f6e', '#2f6b6b', '#a4552d', '#41352b', '#6d7b8c']
book_i = 0
for lvl, bay, label, titles in GROUPS:
    cx, width = bay_x(bay)
    z0 = LEVELS[lvl] + 0.02
    th = [0.03 + BOOKS[t]['noteLines'] / 1000 * 0.05 for t in titles]
    gap = 0.006
    total = sum(th) + gap * (len(th) - 1)
    x = cx - total / 2 - 0.12
    empty(f'anchor_group_{label}', (cx - 0.12, SY - SD / 2, z0 + 0.42))
    for t, w in zip(titles, th):
        h = 0.25 + (shash(t) % 7) * 0.012
        d = 0.19 + (shash(t[::-1]) % 4) * 0.01
        col = srgb(PALETTE[book_i % len(PALETTE)])
        m = mat(f'book_{book_i}', col, 0.55)
        o = box(f'book_{book_i}', (w, d, h), (x + w / 2, SY - SD / 2 + d / 2 + 0.03, z0 + h / 2), m, 0.0035)
        o['note'] = t
        o['group'] = label
        # 書頁（上緣可見）
        box(f'pages_{book_i}', (w * 0.82, d * 0.96, 0.004), (0, 0.006, h / 2 + 0.001), PAPER, 0, parent=o)
        x += w + gap
        book_i += 1
    # 書擋＋裝飾書
    box(f'bookend_{label}', (0.012, 0.14, 0.16), (x + 0.012, SY - SD / 2 + 0.13, z0 + 0.08), BRASS, 0.002)
    fx = x + 0.06
    for k in range(rng.randint(2, 4)):  # 平放的書堆
        w2, d2, h2 = rng.uniform(0.17, 0.22), rng.uniform(0.15, 0.2), rng.uniform(0.025, 0.04)
        c = srgb(rng.choice(PALETTE))
        box(f'stack_{label}_{k}', (w2, d2, h2), (fx + 0.1 + rng.uniform(-0.01, 0.01), SY - 0.02, z0 + h2 / 2),
            mat(f'filler_{k}_{label}', tuple(v * 0.6 for v in c), 0.7), 0.003, rot=(0, 0, rng.uniform(-0.15, 0.15)))
        z0 += h2

# 其他層的裝飾：舊書、盆栽、地球儀、相框、收納盒
def filler_row(bay, lvl, n, start=0.0):
    cx, width = bay_x(bay)
    x = cx - width / 2 + 0.03 + start
    z0 = LEVELS[lvl] + 0.02
    for k in range(n):
        w, h, d = rng.uniform(0.025, 0.05), rng.uniform(0.2, 0.3), rng.uniform(0.17, 0.21)
        c = srgb(rng.choice(PALETTE))
        box(f'filler_{bay}_{lvl}_{k}', (w, d, h), (x + w / 2, SY - 0.03, z0 + h / 2),
            mat(f'filler_dim_{bay}_{lvl}_{k}', tuple(v * 0.45 for v in c), 0.8), 0.003)
        x += w + 0.004
    return x

filler_row(0, 1, 16)
filler_row(2, 1, 13)
filler_row(0, 3, 5)
filler_row(2, 3, 7, 0.25)
# 地球儀
gx, _ = bay_x(1)
cyl('globe_base', 0.07, 0.02, (gx, SY - 0.02, LEVELS[3] + 0.03), BRASS)
cyl('globe_stem', 0.008, 0.12, (gx, SY - 0.02, LEVELS[3] + 0.1), BRASS)
GLOBE = mat('globe', srgb('#2f6b8a'), 0.4)
sphere('globe', 0.1, (gx, SY - 0.02, LEVELS[3] + 0.24), GLOBE, sub=3)
bpy.ops.mesh.primitive_torus_add(major_radius=0.115, minor_radius=0.004, location=(gx, SY - 0.02, LEVELS[3] + 0.24), rotation=(0, 0.4, 0))
finish(bpy.context.object, 'globe_ring', BRASS, smooth=True)
# 收納籃（最下層）
BASKET = mat('basket', srgb('#b89564'), 0.9)
for i in range(3):
    cx, w = bay_x(i)
    box(f'basket_{i}', (w * 0.8, SD * 0.8, 0.42), (cx, SY - 0.02, LEVELS[0] + 0.23), BASKET, 0.02)
# 相框
FRAME_ART = mat('frame_art', srgb('#d9cfb8'), 0.8)
cx, _ = bay_x(0)
box('shelf_frame', (0.2, 0.02, 0.26), (cx + 0.25, SY + 0.12, LEVELS[3] + 0.15), BLACK, 0.004, rot=(-0.12, 0, 0))
box('shelf_frame_art', (0.16, 0.005, 0.21), (cx + 0.25, SY + 0.105, LEVELS[3] + 0.152), FRAME_ART, 0, rot=(-0.12, 0, 0))
# 小盆栽
POT = mat('pot', srgb('#c46f4b'), 0.8)
LEAF = mat('leaf', srgb('#3f7a3a'), 0.6)
def plant(name, loc, s=1.0, leaves=9):
    cyl(name + '_pot', 0.07 * s, 0.12 * s, (loc[0], loc[1], loc[2] + 0.06 * s), POT, r2=0.055 * s)
    for k in range(leaves):
        a = k / leaves * math.tau + rng.uniform(-0.2, 0.2)
        rr = rng.uniform(0.03, 0.07) * s
        sphere(f'{name}_leaf_{k}', 0.05 * s, (loc[0] + math.cos(a) * rr, loc[1] + math.sin(a) * rr, loc[2] + (0.15 + rng.uniform(0, 0.12)) * s),
               LEAF, (0.5, 0.9, 1.6), sub=1).rotation_euler = (rng.uniform(-0.5, 0.5), rng.uniform(-0.5, 0.5), a)
cx, _ = bay_x(2)
plant('shelf_plant', (cx - 0.15, SY - 0.02, LEVELS[3] + 0.02), 1.0)

# 大盆栽（左側）
plant('floor_plant', (-2.95, 2.3, 0), 3.2, 16)

# ---------------------------------------------------------------- 書桌、椅子、檯燈
DX, DY, DZ = 1.95, 0.75, 0.76
DW, DD = 2.0, 1.05
box('desk_top', (DW, DD, 0.05), (DX, DY, DZ - 0.025), WOOD, 0.01, uv=True)
for sx in (-1, 1):
    for sy in (-1, 1):
        box(f'desk_leg_{sx}_{sy}', (0.06, 0.06, DZ - 0.05), (DX + sx * (DW / 2 - 0.08), DY + sy * (DD / 2 - 0.08), (DZ - 0.05) / 2), WOOD, 0.004, uv=True)
box('desk_apron', (DW - 0.2, 0.03, 0.1), (DX, DY + DD / 2 - 0.08, DZ - 0.1), WOOD, 0.003, uv=True)
# 椅子（在桌後）
CH = (DX, DY + 0.85)
box('chair_seat', (0.5, 0.48, 0.05), (CH[0], CH[1], 0.47), WOOD, 0.01, uv=True)
box('chair_back', (0.5, 0.04, 0.5), (CH[0], CH[1] + 0.24, 0.75), WOOD, 0.01, uv=True)
CUSH = mat('cushion', srgb('#2f4a6d'), 0.95)
box('chair_cushion', (0.44, 0.42, 0.05), (CH[0], CH[1] - 0.01, 0.515), CUSH, 0.02)
for sx in (-1, 1):
    for sy in (-1, 1):
        box(f'chair_leg_{sx}_{sy}', (0.04, 0.04, 0.45), (CH[0] + sx * 0.21, CH[1] + sy * 0.2, 0.225), WOOD, 0.003, uv=True)
# 檯燈
LX, LY = DX + 0.78, DY + 0.32
cyl('lamp_base', 0.09, 0.025, (LX, LY, DZ + 0.0125), BRASS)
bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.01, depth=0.5, location=(LX - 0.06, LY - 0.05, DZ + 0.25), rotation=(0.2, -0.25, 0))
finish(bpy.context.object, 'lamp_arm', BRASS, smooth=True)
SHADE = mat('lamp_shade', srgb('#1f3b2c'), 0.5, 0.3)
cyl('lamp_shade', 0.05, 0.15, (LX - 0.12, LY - 0.11, DZ + 0.46), SHADE, r2=0.03, rot=(0.0, 0, 0))
BULB = mat('bulb', srgb('#ffe6b0'), 1, emit=srgb('#ffd27a'), strength=12)
sphere('lamp_bulb', 0.03, (LX - 0.12, LY - 0.11, DZ + 0.39), BULB)
empty('anchor_lamp', (LX - 0.12, LY - 0.11, DZ + 0.37))
# 桌上小物：筆記本、咖啡杯、眼鏡般的書堆
NOTE = mat('notebook', srgb('#c9b48a'), 0.85)
box('desk_notebook', (0.21, 0.29, 0.015), (DX - 0.72, DY - 0.2, DZ + 0.008), NOTE, 0.003, rot=(0, 0, 0.25))
box('desk_notebook_page', (0.2, 0.28, 0.004), (DX - 0.72, DY - 0.2, DZ + 0.017), PAPER, 0, rot=(0, 0, 0.25))
CUP = mat('cup', srgb('#efe8dc'), 0.25)
COFFEE = mat('coffee', srgb('#3b2414'), 0.15)
cyl('desk_cup', 0.04, 0.09, (DX - 0.78, DY + 0.25, DZ + 0.045), CUP)
cyl('desk_coffee', 0.035, 0.005, (DX - 0.78, DY + 0.25, DZ + 0.085), COFFEE)
bpy.ops.mesh.primitive_torus_add(major_radius=0.025, minor_radius=0.006, location=(DX - 0.735, DY + 0.25, DZ + 0.05), rotation=(math.pi / 2, 0, 0))
finish(bpy.context.object, 'desk_cup_handle', CUP, smooth=True)
for k in range(3):
    c = srgb(PALETTE[k + 3])
    box(f'desk_stack_{k}', (0.22 - k * 0.01, 0.16, 0.035), (DX + 0.8, DY - 0.28, DZ + 0.018 + k * 0.036),
        mat(f'desk_stack_{k}', c, 0.6), 0.003, rot=(0, 0, 0.1 * k - 0.1))

# 牆上的畫（桌子上方）
box('art_frame', (1.1, 0.03, 0.72), (DX, 3.08, 1.95), BLACK, 0.006)
for k, (c, w, x) in enumerate([('#e0b25a', 0.32, -0.28), ('#3e6b8a', 0.22, 0.05), ('#b5502f', 0.26, 0.3)]):
    box(f'art_block_{k}', (w, 0.01, 0.5 - k * 0.08), (DX + x, 3.06, 1.92 - k * 0.04), mat(f'art_{k}', srgb(c), 0.9), 0)

# ---------------------------------------------------------------- 書桌上的科技島（產經希引力）
IC = (DX - 0.05, DY - 0.02, DZ)
IR = 0.44
cyl('island_plinth', IR + 0.03, 0.04, (IC[0], IC[1], IC[2] + 0.02), WOOD, 64, 0.004)
WATER = mat('water', srgb('#1d5f7a'), 0.15, emit=srgb('#0c2a3a'), strength=0.6)
cyl('island_water', IR, 0.012, (IC[0], IC[1], IC[2] + 0.046), WATER, 64)
hit = cyl('island_hit', IR + 0.03, 0.42, (IC[0], IC[1], IC[2] + 0.21), None, 24, smooth=False)
hit.hide_render = True
TOP = IC[2] + 0.052

ZONE_EPS = {'光通訊港': [218, 221, 224, 227, 228, 229, 230], '封裝工廠區': [211, 213, 222, 232],
            'AI機櫃城市': [212, 214, 215, 225], '散熱山脈': [216, 223, 234], '電源發電廠': [210, 217, 220],
            '材料礦區': [219, 226, 231], '太空站': [233]}
ZONE_COL = {'光通訊港': '#35b5c9', '封裝工廠區': '#e08a3c', 'AI機櫃城市': '#7d6cf0', '散熱山脈': '#7fc8e8',
            '電源發電廠': '#f2c84b', '材料礦區': '#c45c8a', '太空站': '#e8e8f0'}
ring = ['封裝工廠區', 'AI機櫃城市', '電源發電廠', '材料礦區', '散熱山脈', '太空站']
ZPOS = {'光通訊港': (0.0, 0.0, 0.135)}
for k, z in enumerate(ring):
    a = math.radians(90 + 60 * k + 30)
    ZPOS[z] = (math.cos(a) * 0.29, math.sin(a) * 0.29, 0.105)
SAND = mat('sand', srgb('#d9c48f'), 0.95)
GRASS = mat('grass', srgb('#6f9a4c'), 0.9)
CONCRETE = mat('concrete', srgb('#b9b3a8'), 0.8)
GLOW = {z: mat('glow_' + z, srgb(c), 0.4, emit=srgb(c), strength=2.5) for z, c in ZONE_COL.items()}

def hexland(name, cx, cy, r):
    bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=r + 0.008, depth=0.016, location=(cx, cy, TOP + 0.008))
    finish(bpy.context.object, name + '_sand', SAND, 0.003)
    bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=r, depth=0.012, location=(cx, cy, TOP + 0.02))
    finish(bpy.context.object, name + '_grass', GRASS, 0.003)
    return TOP + 0.026

for zone, (ox, oy, r) in ZPOS.items():
    cx, cy = IC[0] + ox, IC[1] + oy
    floating = zone == '太空站'
    g = TOP + 0.2 if floating else hexland('land_' + zone, cx, cy, r)
    glow = GLOW[zone]
    if zone == '光通訊港':
        cyl('lighthouse', 0.018, 0.12, (cx, cy, g + 0.06), TRIM, 16, r2=0.013)
        cyl('lighthouse_top', 0.02, 0.025, (cx, cy, g + 0.13), glow, 16)
        for k in range(6):
            a = k / 6 * math.tau
            bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.0025, depth=0.09, location=(cx + math.cos(a) * 0.05, cy + math.sin(a) * 0.05, g + 0.003), rotation=(0, math.pi / 2, a))
            finish(bpy.context.object, f'fiber_{k}', glow, smooth=True)
        for k in range(3):
            a = math.radians(-60 + 40 * k)
            box(f'dish_base_{k}', (0.012, 0.012, 0.03), (cx + math.cos(a) * 0.08, cy + math.sin(a) * 0.08, g + 0.015), CONCRETE, 0.001)
            sphere(f'dish_{k}', 0.018, (cx + math.cos(a) * 0.08, cy + math.sin(a) * 0.08, g + 0.04), TRIM, (1, 1, 0.35))
    elif zone == '封裝工廠區':
        for k, (dx, dy, w, h) in enumerate([(-0.03, -0.02, 0.06, 0.035), (0.03, 0.02, 0.05, 0.05), (0.0, 0.05, 0.04, 0.03)]):
            box(f'factory_{k}', (w, 0.04, h), (cx + dx, cy + dy, g + h / 2), CONCRETE, 0.002)
            box(f'factory_roof_{k}', (w + 0.004, 0.044, 0.006), (cx + dx, cy + dy, g + h + 0.003), glow, 0.001)
        cyl('chimney_0', 0.007, 0.08, (cx + 0.05, cy - 0.04, g + 0.04), TRIM, 12)
        cyl('chimney_1', 0.007, 0.065, (cx + 0.065, cy - 0.025, g + 0.032), TRIM, 12)
    elif zone == 'AI機櫃城市':
        for k in range(7):
            a = k / 7 * math.tau
            rr = 0.0 if k == 0 else 0.045
            h = rng.uniform(0.06, 0.13) if k else 0.16
            tx, ty = cx + math.cos(a) * rr, cy + math.sin(a) * rr
            box(f'tower_{k}', (0.028, 0.028, h), (tx, ty, g + h / 2), BLACK, 0.002)
            for s in range(int(h / 0.02)):
                box(f'tower_led_{k}_{s}', (0.0285, 0.0285, 0.003), (tx, ty, g + 0.012 + s * 0.02), glow, 0)
    elif zone == '散熱山脈':
        SNOW = mat('snow', srgb('#f4f7fb'), 0.6)
        ROCK = mat('rock', srgb('#6e7c86'), 0.9)
        for k, (dx, dy, h) in enumerate([(0, 0.01, 0.13), (-0.045, -0.03, 0.09), (0.05, -0.02, 0.08)]):
            cyl(f'mountain_{k}', 0.05, h, (cx + dx, cy + dy, g + h / 2), ROCK, 7, r2=0.0, smooth=False)
            cyl(f'snowcap_{k}', 0.05 * 0.32 + 0.001, h * 0.32, (cx + dx, cy + dy, g + h * 0.84), SNOW, 7, r2=0.0, smooth=False)
        bpy.ops.mesh.primitive_torus_add(major_radius=0.07, minor_radius=0.003, location=(cx, cy, g + 0.004))
        finish(bpy.context.object, 'coolant_loop', glow, smooth=True)
    elif zone == '電源發電廠':
        for k, dx in enumerate((-0.03, 0.03)):
            cyl(f'cooling_tower_{k}', 0.025, 0.08, (cx + dx, cy + 0.01, g + 0.04), CONCRETE, 24, r2=0.018)
        for k in range(3):
            x = cx - 0.05 + k * 0.05
            box(f'pylon_{k}', (0.004, 0.004, 0.07), (x, cy - 0.05, g + 0.035), BLACK, 0)
            box(f'pylon_arm_{k}', (0.03, 0.003, 0.003), (x, cy - 0.05, g + 0.065), BLACK, 0)
        box('powerline', (0.1, 0.0015, 0.0015), (cx, cy - 0.05, g + 0.063), glow, 0)
        sphere('reactor_core', 0.012, (cx, cy + 0.05, g + 0.012), glow)
    elif zone == '材料礦區':
        for k in range(6):
            a = k / 6 * math.tau + 0.3
            rr = 0.02 + (k % 2) * 0.025
            s = sphere(f'crystal_{k}', 0.016, (cx + math.cos(a) * rr, cy + math.sin(a) * rr, g + 0.02), glow, (0.6, 0.6, 2.0), sub=0)
            s.rotation_euler = (rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), 0)
        box('mine_cart', (0.03, 0.02, 0.015), (cx + 0.055, cy - 0.04, g + 0.008), BLACK, 0.002)
    elif zone == '太空站':
        bpy.ops.mesh.primitive_torus_add(major_radius=0.05, minor_radius=0.007, location=(cx, cy, g), rotation=(0.35, 0, 0))
        finish(bpy.context.object, 'station_ring', TRIM, smooth=True)
        sphere('station_core', 0.02, (cx, cy, g), glow)
        for k, dx in enumerate((-0.085, 0.085)):
            box(f'solar_panel_{k}', (0.06, 0.03, 0.002), (cx + dx, cy, g), mat('solar', srgb('#24427a'), 0.3, 0.5), 0)
        cyl('station_beam', 0.0015, g - TOP, (cx, cy, (g + TOP) / 2), mat('beam', srgb('#cfe8ff'), 1, emit=srgb('#9fd0ff'), strength=1.5, alpha=0.4), 8)
    empty('zone_' + zone, (cx, cy, g + (0.06 if floating else 0.17)))
    # 集數旗標：沿著陸塊外緣排一圈
    eps = ZONE_EPS[zone]
    pr = 0.08 if floating else r * 0.82
    for k, n in enumerate(eps):
        a = math.radians(-90) + (k - (len(eps) - 1) / 2) * (math.tau / max(len(eps) + 1, 6)) if not floating else math.radians(-90)
        px, py = cx + math.cos(a) * pr, cy + math.sin(a) * pr
        pz = g - 0.03 if floating else g
        stem = cyl(f'_stem_{n}', 0.0018, 0.05, (px, py, pz + 0.025), BRASS, 8)
        head = sphere(f'_head_{n}', 0.011, (px, py, pz + 0.055), glow)
        pin = join([stem, head], f'ep_{n}')
        t = next(s for s in BOOKS if s.startswith('《產經希引力》EP.%d ' % n))
        pin['note'] = t
        pin['zone'] = zone
        bpy.context.view_layer.objects.active = pin

# ---------------------------------------------------------------- 匯出 GLB
for o in scene.objects:
    o.select_set(o.type in ('MESH', 'EMPTY') and not o.name.startswith('_'))
bpy.ops.export_scene.gltf(
    filepath=os.path.join(OUT, 'study.glb'), export_format='GLB', use_selection=True,
    export_apply=True, export_extras=True, export_lights=False, export_cameras=False,
    export_image_format='JPEG', export_image_quality=85)
print('GLB:', os.path.getsize(os.path.join(OUT, 'study.glb')) // 1024, 'KB')

# ---------------------------------------------------------------- Cycles 海報
if os.environ.get('SKIP_POSTER') != '1':
    hit.hide_render = True
    world = bpy.data.worlds.new('night')
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs['Color'].default_value = (*srgb('#0d1424'), 1)
    world.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.6
    scene.world = world
    def light(name, kind, loc, energy, color, size=0.1, rot=(0, 0, 0)):
        d = bpy.data.lights.new(name, kind)
        d.energy = energy
        d.color = color
        if kind == 'AREA':
            d.size = size
        else:
            d.shadow_soft_size = size
        o = bpy.data.objects.new(name, d)
        o.location = loc
        o.rotation_euler = rot
        scene.collection.objects.link(o)
    light('L_lamp', 'POINT', (LX - 0.12, LY - 0.11, DZ + 0.36), 60, (1.0, 0.78, 0.5), 0.03)
    light('L_moon', 'AREA', (3.3, WIN_C[1], WIN_C[2]), 220, (0.62, 0.72, 1.0), 1.4, (0, -math.pi / 2, 0))
    light('L_fill', 'AREA', (0.4, -3.0, 2.9), 90, (1.0, 0.85, 0.7), 3.0, (math.radians(55), 0, 0))
    light('L_shelf', 'AREA', (SX, SY - 1.1, 2.9), 70, (1.0, 0.8, 0.6), 2.4, (math.radians(25), 0, 0))
    cam = bpy.data.cameras.new('cam')
    cam.lens = 30
    co = bpy.data.objects.new('cam', cam)
    co.location = (0.35, -4.4, 2.05)
    scene.collection.objects.link(co)
    tgt = empty('cam_target', (0.35, 1.6, 1.05))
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
