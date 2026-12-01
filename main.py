import pygame
import math
import random
import json
import os

pygame.init()
WIDTH, HEIGHT = 1280, 640
real_screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
screen = pygame.Surface((WIDTH, HEIGHT), 0, 32)
pygame.display.set_caption("Pen Fight")
clock = pygame.time.Clock()

CHALK_UNIT_PX = 98.0
SUPERSAMPLE = 3


def get_stats_filepath():
    try:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    except Exception:
        base_dir = os.getcwd()
    return os.path.join(base_dir, "penfight_annual_report.json")


def default_annual_stats():
    return {
        "matches_played": 0,
        "matches_won": 0,
        "rounds_played": 0,
        "rounds_won": 0,
        "flicks": 0,
        "contacts": 0,
        "ring_outs_forced": 0,
        "self_ring_outs": 0,
        "cap_toggles": 0,
        "best_flick_chalks": 0.0,
        "total_dist_chalks": 0.0,
        "pen_rounds": {},
        "pen_flicks": {},
        "pen_kos": {},
        "pen_wins": {},
    }


def load_annual_stats():
    path = get_stats_filepath()
    data = default_annual_stats()
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, dict):
                    for k in ("matches_played", "matches_won", "rounds_played", "rounds_won",
                              "flicks", "contacts", "ring_outs_forced", "self_ring_outs", "cap_toggles"):
                        if k in loaded and isinstance(loaded[k], (int, float)):
                            data[k] = int(loaded[k])
                    for k in ("best_flick_chalks", "total_dist_chalks"):
                        if k in loaded and isinstance(loaded[k], (int, float)):
                            data[k] = float(loaded[k])
                    for d_key in ("pen_rounds", "pen_flicks", "pen_kos", "pen_wins"):
                        if isinstance(loaded.get(d_key), dict):
                            cleaned = {}
                            for pid, val in loaded[d_key].items():
                                if isinstance(val, (int, float)):
                                    cleaned[str(pid)] = int(val)
                            data[d_key] = cleaned
                    if "best_flick_chalks" not in loaded and "max_pull_px" in loaded:
                        data["best_flick_chalks"] = round(float(loaded["max_pull_px"]) / CHALK_UNIT_PX, 1)
    except Exception:
        pass
    return data


def save_annual_stats(stats):
    path = get_stats_filepath()
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(stats, f, indent=2)
    except Exception:
        pass


def grade_from_ratio(ratio):
    if ratio >= 0.85:
        return "A+"
    if ratio >= 0.70:
        return "A"
    if ratio >= 0.50:
        return "B"
    if ratio >= 0.30:
        return "C"
    return "D"


def format_chalks(val):
    return f"{float(val):.1f} chalks"


def get_item_name_by_id(item_id):
    for sp in ALL_ITEMS:
        if sp["id"] == item_id:
            return sp["name"]
    return str(item_id)


def get_favourite_pen_summary(stats):
    pen_rounds = stats.get("pen_rounds", {})
    pen_flicks = stats.get("pen_flicks", {})
    if not pen_rounds:
        return "—"
    best_id = max(
        pen_rounds.keys(),
        key=lambda pid: (pen_rounds.get(pid, 0), pen_flicks.get(pid, 0)),
    )
    rds = pen_rounds.get(best_id, 0)
    if rds <= 0:
        return "—"
    return f"{get_item_name_by_id(best_id)} ({rds} rd{'s' if rds != 1 else ''})"


def get_best_performer_summary(stats):
    pen_kos = stats.get("pen_kos", {})
    pen_rounds = stats.get("pen_rounds", {})
    pen_wins = stats.get("pen_wins", {})
    positive_ids = [pid for pid, kos in pen_kos.items() if kos > 0]
    if not positive_ids:
        return "—"

    def perf_key(pid):
        kos = pen_kos.get(pid, 0)
        rds = max(1, pen_rounds.get(pid, 0))
        wins = pen_wins.get(pid, 0)
        win_rate = wins / float(rds)
        return (kos, win_rate, wins)

    best_id = max(positive_ids, key=perf_key)
    kos = pen_kos.get(best_id, 0)
    return f"{get_item_name_by_id(best_id)} ({kos} KO{'s' if kos != 1 else ''})"


def get_monitor_assessment(stats):
    mp = stats.get("matches_played", 0)
    mw = stats.get("matches_won", 0)
    flicks = stats.get("flicks", 0)
    contacts = stats.get("contacts", 0)
    self_kos = stats.get("self_ring_outs", 0)
    caps = stats.get("cap_toggles", 0)

    if mp == 0:
        return (
            "Needs Improvement",
            (110, 68, 36),
            "Perhaps should spend less time sharpening pencils.",
        )

    win_rate = mw / float(mp)
    acc_rate = (contacts / float(flicks)) if flicks > 0 else 0.0
    chaos = caps + self_kos * 2

    if win_rate >= 0.75 and mp >= 3:
        return (
            "Overachiever Alert",
            (170, 42, 36),
            "Takes recreational pen fighting far too seriously.",
        )
    if acc_rate >= 0.65 and flicks >= 6:
        return (
            "Natural Talent",
            (32, 96, 62),
            "A promising student with exceptional flicking ability.",
        )
    if chaos >= 6 or self_kos >= 3:
        return (
            "Class Menace",
            (92, 48, 128),
            "Other students have requested a seating change.",
        )
    if caps >= 3 or win_rate < 0.45:
        return (
            "Backbencher Behaviour",
            (158, 86, 22),
            "Frequently causes chaos during class.",
        )
    return (
        "Natural Talent",
        (32, 96, 62),
        "A promising student with exceptional flicking ability.",
    )


def get_earned_titles(stats):
    mp = stats.get("matches_played", 0)
    mw = stats.get("matches_won", 0)
    flicks = stats.get("flicks", 0)
    contacts = stats.get("contacts", 0)
    kos = stats.get("ring_outs_forced", 0)
    self_kos = stats.get("self_ring_outs", 0)
    caps = stats.get("cap_toggles", 0)
    best_c = stats.get("best_flick_chalks", 0.0)

    earned = []
    if flicks >= 6 and (contacts / float(flicks)) >= 0.65:
        earned.append("Sharpshooter")
    if (caps + self_kos * 2) >= 6:
        earned.append("Class Menace")
    if mp >= 3 and mw >= 2 and self_kos >= 2:
        earned.append("Comeback Kid")
    if mp >= 3 and mw == mp and self_kos == 0:
        earned.append("Perfect Student")
    if caps >= 4 and (kos >= 2 or best_c >= 5.0):
        earned.append("Backbench Legend")
    return earned


def to_virtual_pos(pos):
    surf = pygame.display.get_surface()
    rw, rh = surf.get_size() if surf else real_screen.get_size()
    x, y = pos[0], pos[1]
    if 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 and (isinstance(x, float) or isinstance(y, float)):
        return (int(x * WIDTH), int(y * HEIGHT))
    if rw <= 0 or rh <= 0:
        return (int(x), int(y))
    return (int(x * WIDTH / rw), int(y * HEIGHT / rh))


def make_font(size, bold=False):
    f = pygame.font.Font(None, size)
    f.set_bold(bold)
    return f


chalk_title_font = make_font(56, bold=True)
chalk_sub_font = make_font(27, bold=True)
chalk_card_title = make_font(29, bold=True)
chalk_body_font = make_font(24)
chalk_rules_hdr = make_font(25, bold=True)
chalk_rules_body = make_font(22)
chalk_rules_sub = make_font(20)
chalk_pill_font = make_font(22, bold=True)

rc_title_font = make_font(40, bold=True)
rc_hdr_font = make_font(27, bold=True)
rc_body_font = make_font(25, bold=False)
rc_body_bold = make_font(25, bold=True)
rc_small_font = make_font(22, bold=False)
rc_small_bold = make_font(22, bold=True)
rc_grade_font = make_font(42, bold=True)
rc_stamp_font = make_font(24, bold=True)

title_font = make_font(46, bold=True)
big_font = make_font(36, bold=True)
font = make_font(27, bold=True)
med_font = make_font(24, bold=True)
small_font = make_font(21)

DESK_RECT = pygame.Rect(210, 145, 860, 445)

FLOOR_COLOR = (28, 31, 39)
CARD_BG = (44, 48, 60)
CARD_HOVER = (62, 68, 84)

MAX_PULL = 148
PHYSICS_SUBSTEPS = 5
FALL_ANIM_FRAMES = 48


def _shade_color(color, delta):
    return (
        max(0, min(255, int(color[0] + delta))),
        max(0, min(255, int(color[1] + delta))),
        max(0, min(255, int(color[2] + delta))),
    )


# --- Pure-Python 2D Rigid-Body Engine ---
class Vec2:
    __slots__ = ("x", "y")

    def __init__(self, x=0.0, y=0.0):
        self.x = float(x)
        self.y = float(y)

    @property
    def length(self):
        return math.hypot(self.x, self.y)

    def __add__(self, o):
        return Vec2(self.x + o[0], self.y + o[1])

    def __sub__(self, o):
        return Vec2(self.x - o[0], self.y - o[1])

    def __mul__(self, s):
        return Vec2(self.x * s, self.y * s)

    def __getitem__(self, i):
        if i == 0:
            return self.x
        if i == 1:
            return self.y
        raise IndexError("Vec2 index out of range")


class RigidPenBody:
    def __init__(self, mass, length, thickness, elasticity):
        self.mass = float(mass)
        self.inv_mass = 1.0 / self.mass
        self.length = float(length)
        self.thickness = float(thickness)
        self.elasticity = float(elasticity)
        self.position = Vec2(0.0, 0.0)
        self.velocity = Vec2(0.0, 0.0)
        self.angle = 0.0
        self.angular_velocity = 0.0
        self.moment = 1.0
        self.inv_moment = 1.0

    def set_moment(self, moment):
        self.moment = float(moment)
        self.inv_moment = 1.0 / self.moment if self.moment > 0 else 0.0

    def local_to_world(self, pt):
        lx, ly = pt[0], pt[1]
        c = math.cos(self.angle)
        s = math.sin(self.angle)
        return Vec2(
            self.position.x + lx * c - ly * s,
            self.position.y + lx * s + ly * c,
        )

    def world_to_local(self, pt):
        dx = pt[0] - self.position.x
        dy = pt[1] - self.position.y
        c = math.cos(-self.angle)
        s = math.sin(-self.angle)
        return Vec2(dx * c - dy * s, dx * s + dy * c)

    def get_corners(self):
        hl = self.length * 0.5
        ht = self.thickness * 0.5
        return [
            self.local_to_world((-hl, -ht)),
            self.local_to_world((hl, -ht)),
            self.local_to_world((hl, ht)),
            self.local_to_world((-hl, ht)),
        ]

    def apply_impulse_at_world_point(self, impulse, world_pt):
        ix, iy = impulse[0], impulse[1]
        self.velocity.x += ix * self.inv_mass
        self.velocity.y += iy * self.inv_mass
        rx = world_pt[0] - self.position.x
        ry = world_pt[1] - self.position.y
        torque_impulse = rx * iy - ry * ix
        self.angular_velocity += torque_impulse * self.inv_moment


def resolve_obb_collision(pen_a, pen_b):
    ba = pen_a["body"]
    bb = pen_b["body"]
    verts_a = ba.get_corners()
    verts_b = bb.get_corners()

    min_overlap = float("inf")
    best_axis = None

    for poly in (verts_a, verts_b):
        for i in range(4):
            p1 = poly[i]
            p2 = poly[(i + 1) % 4]
            nx = -(p2.y - p1.y)
            ny = p2.x - p1.x
            d = math.hypot(nx, ny)
            if d == 0:
                continue
            nx /= d
            ny /= d

            min_a = min(v.x * nx + v.y * ny for v in verts_a)
            max_a = max(v.x * nx + v.y * ny for v in verts_a)
            min_b = min(v.x * nx + v.y * ny for v in verts_b)
            max_b = max(v.x * nx + v.y * ny for v in verts_b)

            if max_a < min_b or max_b < min_a:
                return False

            overlap = min(max_a, max_b) - max(min_a, min_b)
            if overlap < min_overlap:
                min_overlap = overlap
                best_axis = (nx, ny)

    if best_axis is None:
        return False

    nx, ny = best_axis
    abx = bb.position.x - ba.position.x
    aby = bb.position.y - ba.position.y
    if abx * nx + aby * ny < 0:
        nx, ny = -nx, -ny

    total_inv_mass = ba.inv_mass + bb.inv_mass
    if total_inv_mass > 0:
        corr = (min_overlap / total_inv_mass) * 0.85
        ba.position.x -= nx * corr * ba.inv_mass
        ba.position.y -= ny * corr * ba.inv_mass
        bb.position.x += nx * corr * bb.inv_mass
        bb.position.y += ny * corr * bb.inv_mass

    support_b = min(verts_b, key=lambda v: v.x * nx + v.y * ny)
    support_a = max(verts_a, key=lambda v: v.x * nx + v.y * ny)
    cx = (support_a.x + support_b.x) * 0.5
    cy = (support_a.y + support_b.y) * 0.5

    ra_x = cx - ba.position.x
    ra_y = cy - ba.position.y
    rb_x = cx - bb.position.x
    rb_y = cy - bb.position.y

    va_x = ba.velocity.x - ba.angular_velocity * ra_y
    va_y = ba.velocity.y + ba.angular_velocity * ra_x
    vb_x = bb.velocity.x - bb.angular_velocity * rb_y
    vb_y = bb.velocity.y + bb.angular_velocity * rb_x

    rv_x = vb_x - va_x
    rv_y = vb_y - va_y
    vel_along_normal = rv_x * nx + rv_y * ny

    if vel_along_normal > 0:
        return True

    e = min(ba.elasticity, bb.elasticity)
    ra_cross_n = ra_x * ny - ra_y * nx
    rb_cross_n = rb_x * ny - rb_y * nx
    denom = (
        ba.inv_mass
        + bb.inv_mass
        + (ra_cross_n * ra_cross_n) * ba.inv_moment
        + (rb_cross_n * rb_cross_n) * bb.inv_moment
    )
    if denom == 0:
        return True

    j = -(1.0 + e) * vel_along_normal / denom
    imp_x = j * nx
    imp_y = j * ny

    ba.apply_impulse_at_world_point((-imp_x, -imp_y), (cx, cy))
    bb.apply_impulse_at_world_point((imp_x, imp_y), (cx, cy))

    tx = -ny
    ty = nx
    vt = rv_x * tx + rv_y * ty
    ra_cross_t = ra_x * ty - ra_y * tx
    rb_cross_t = rb_x * ty - rb_y * tx
    t_denom = (
        ba.inv_mass
        + bb.inv_mass
        + (ra_cross_t * ra_cross_t) * ba.inv_moment
        + (rb_cross_t * rb_cross_t) * bb.inv_moment
    )
    if t_denom > 0:
        jt = -vt / t_denom
        mu = 0.35
        jt = max(-j * mu, min(j * mu, jt))
        ba.apply_impulse_at_world_point((-jt * tx, -jt * ty), (cx, cy))
        bb.apply_impulse_at_world_point((jt * tx, jt * ty), (cx, cy))

    return True


CORE_PENS = [
    {
        "id": "045_fine",
        "name": "045 Fine",
        "subtitle": "Slim Ballpoint",
        "has_cap": True,
        "strength": "+ Fast glide & sharp spin",
        "weakness": "- Lighter than heavy markers",
        "cap_off_gain": "Shorter body, faster snap & slicker slide",
        "cap_off_loss": "Slightly lighter mass & tighter spin arc",
        "cap_off_desc": "CAP OFF: Faster snap, shorter body, lighter mass.",
        "boost_desc": "OVERDRIVE: +45% speed & glide!",
        "length": 156,
        "thickness": 14,
        "mass": 1.38,
        "spin_mult": 1.05,
        "power_mult": 5.8,
        "friction_drag": 0.968,
        "elasticity": 0.80,
    },
    {
        "id": "perm_marker",
        "name": "Permanent Marker",
        "subtitle": "Heavy Teacher's Marker",
        "has_cap": True,
        "strength": "+ Heavy knockback & push",
        "weakness": "- Low spin / slow turn",
        "cap_off_gain": "Higher shot power & quicker turn",
        "cap_off_loss": "Shorter reach & lighter weight",
        "cap_off_desc": "CAP OFF: More power, shorter & lighter.",
        "boost_desc": "JUGGERNAUT: +50% knockback!",
        "length": 144,
        "thickness": 22,
        "mass": 2.9,
        "spin_mult": 3.4,
        "power_mult": 12.2,
        "friction_drag": 0.952,
        "elasticity": 0.65,
    },
    {
        "id": "rubber_grip",
        "name": "Rubber Grip",
        "subtitle": "Ribbed Grip Pen",
        "has_cap": True,
        "strength": "+ High grip & hazard resist",
        "weakness": "- Shorter slide range",
        "cap_off_gain": "Extra desk grip & hazard braking",
        "cap_off_loss": "Shorter body & lighter mass",
        "cap_off_desc": "CAP OFF: Stronger grip, shorter & lighter.",
        "boost_desc": "REALIGN: Tap < ROTATE > buttons!",
        "length": 140,
        "thickness": 18,
        "mass": 1.75,
        "spin_mult": 1.85,
        "power_mult": 7.9,
        "friction_drag": 0.924,
        "elasticity": 0.68,
    },
    {
        "id": "highlighter",
        "name": "Highlighter",
        "subtitle": "Chisel-Tip Marker",
        "has_cap": True,
        "strength": "+ Wide slap & bouncy hits",
        "weakness": "- Wild ricochets",
        "cap_off_gain": "Higher bounce (0.98) & slimmer tip",
        "cap_off_loss": "Shorter length, narrower slap & lighter mass",
        "cap_off_desc": "CAP OFF: Bouncier & slimmer, shorter & lighter.",
        "boost_desc": "CHAOS MODE: Mega-bounce!",
        "length": 112,
        "thickness": 30,
        "mass": 1.95,
        "spin_mult": 1.15,
        "power_mult": 9.2,
        "friction_drag": 0.958,
        "elasticity": 0.94,
    },
]

SPECIAL_ITEMS = [
    {
        "id": "pencil",
        "name": "Wooden Pencil",
        "subtitle": "Hexagonal Graphite Pencil",
        "has_cap": False,
        "strength": "+ Extra-long sweeping spin",
        "weakness": "- Light wood, low bounce",
        "cap_off_gain": "No cap on this item",
        "cap_off_loss": "No cap toggle available",
        "cap_off_desc": "",
        "boost_desc": "",
        "length": 174,
        "thickness": 14,
        "mass": 1.15,
        "spin_mult": 1.0,
        "power_mult": 6.2,
        "friction_drag": 0.960,
        "elasticity": 0.58,
    },
    {
        "id": "chalk",
        "name": "Chalk Stick",
        "subtitle": "Dusty Blackboard Chalk",
        "has_cap": False,
        "strength": "+ Dead-stop grip & chalk trail",
        "weakness": "- Light momentum",
        "cap_off_gain": "No cap on this item",
        "cap_off_loss": "No cap toggle available",
        "cap_off_desc": "",
        "boost_desc": "",
        "length": 98,
        "thickness": 18,
        "mass": 0.95,
        "spin_mult": 1.3,
        "power_mult": 5.3,
        "friction_drag": 0.915,
        "elasticity": 0.45,
    },
    {
        "id": "eraser",
        "name": "Long Eraser",
        "subtitle": "Heavy Rubber Brick",
        "has_cap": False,
        "strength": "+ Massive weight & bounce",
        "weakness": "- Very short range",
        "cap_off_gain": "No cap on this item",
        "cap_off_loss": "No cap toggle available",
        "cap_off_desc": "",
        "boost_desc": "",
        "length": 94,
        "thickness": 36,
        "mass": 3.4,
        "spin_mult": 2.9,
        "power_mult": 10.4,
        "friction_drag": 0.910,
        "elasticity": 1.05,
    },
]

ALL_ITEMS = CORE_PENS + SPECIAL_ITEMS
annual_stats = load_annual_stats()

SURFACES = [
    {
        "id": "fresh",
        "name": "Fresh Hard Desk",
        "tagline": "Balanced classic wood",
        "desc": "Smooth friction and clean bounces.",
        "desk_color": (198, 158, 110),
        "grain_color": (182, 140, 92),
        "border_color": (118, 82, 46),
        "drag_offset": 0.0,
        "slope_pull": 0.0,
    },
    {
        "id": "worn",
        "name": "Worn-Out Desk",
        "tagline": "Streaks & Dead Zone",
        "desc": "Streaks deflect shots; gouge traps pens!",
        "desk_color": (168, 132, 92),
        "grain_color": (146, 112, 76),
        "border_color": (98, 68, 42),
        "drag_offset": -0.004,
        "slope_pull": 0.0,
    },
    {
        "id": "laminated",
        "name": "Laminated Table",
        "tagline": "Slick dark slate gloss",
        "desc": "Pens glide far & spin longer!",
        "desk_color": (52, 66, 78),
        "grain_color": (68, 86, 102),
        "border_color": (28, 36, 44),
        "drag_offset": 0.016,
        "slope_pull": 0.0,
    },
    {
        "id": "angled",
        "name": "Angled Desk",
        "tagline": "Downward tilt",
        "desc": "Curves moving shots toward bottom edge.",
        "desk_color": (188, 146, 102),
        "grain_color": (170, 128, 86),
        "border_color": (112, 76, 44),
        "drag_offset": 0.001,
        "slope_pull": 38.0,
    },
]

MODES = [
    {
        "id": "freeplay",
        "title": "FREE PLAY",
        "tag": "Best-of Series + Special Items",
        "desc": [
            "• Best of 3, 5, 7, 9, or 11 rounds",
            "• Unlocks Pencil, Chalk & Eraser!",
            "• Swap items from box each round"
        ],
        "chalk_accent": (145, 210, 255)
    },
    {
        "id": "knockout",
        "title": "ARCADE: KNOCKOUT",
        "tag": "4-Pen Box • King of the Hill",
        "desc": [
            "• Pick surface; 4 pens in Pencil Box",
            "• Winner STAYS where they landed!",
            "• Knocked-out pens grey out in box"
        ],
        "chalk_accent": (255, 165, 150)
    },
    {
        "id": "tactical",
        "title": "ARCADE: TACTICAL",
        "tag": "Contact Rule • 1-Turn Boosts",
        "desc": [
            "• 4-pen Box + swap between rounds",
            "• Hit opponent or give 1-turn BOOST!",
            "• Cap On/Off once per pen per round"
        ],
        "chalk_accent": (155, 240, 185)
    }
]

OPPONENT_OPTIONS = [
    {"id": "2p", "label": "2 Players", "sub": "Pass & Play", "color": (145, 210, 255)},
    {"id": "topper", "label": "vs Topper", "sub": "Easy CPU", "color": (155, 240, 185)},
    {"id": "regular", "label": "vs Class Regular", "sub": "Medium CPU", "color": (255, 225, 125)},
    {"id": "backbencher", "label": "vs Backbencher", "sub": "Hard CPU", "color": (255, 150, 140)},
]

SERIES_OPTIONS = [3, 5, 7, 9, 11]

P1_THEME = {"primary": (35, 110, 230), "accent": (140, 195, 255), "box_bg": (28, 52, 92), "label": "Player 1"}
P2_THEME = {"primary": (225, 55, 55), "accent": (255, 165, 165), "box_bg": (88, 32, 36), "label": "Player 2"}

BOX_W, BOX_H = 210, 68
P1_BOX_RECT = pygame.Rect(16, 44, BOX_W, BOX_H)
P2_BOX_RECT = pygame.Rect(WIDTH - 16 - BOX_W, 44, BOX_W, BOX_H)

P1_SPAWN = (DESK_RECT.x + 170, DESK_RECT.centery)
P2_SPAWN = (DESK_RECT.right - 170, DESK_RECT.centery)

MENU_BTN_RECT = pygame.Rect(WIDTH // 2 - 58, HEIGHT - 46, 116, 40)
CAP_BTN_RECT = pygame.Rect(WIDTH // 2 - 125, 62, 250, 42)
ROT_LEFT_RECT = pygame.Rect(WIDTH // 2 - 255, 62, 118, 42)
ROT_RIGHT_RECT = pygame.Rect(WIDTH // 2 + 137, 62, 118, 42)
REPLAY_BTN_RECT = pygame.Rect(WIDTH // 2 - 215, HEIGHT - 54, 200, 46)
END_MENU_BTN_RECT = pygame.Rect(WIDTH // 2 + 15, HEIGHT - 54, 200, 46)
SETUP_BACK_RECT = pygame.Rect(24, 20, 130, 44)


def get_p2_name():
    if opponent_mode == "2p":
        return "Player 2"
    return next(o["label"].replace("vs ", "") for o in OPPONENT_OPTIONS if o["id"] == opponent_mode)


def get_box_rect(player_idx):
    return P1_BOX_RECT if player_idx == 0 else P2_BOX_RECT


def get_dropdown_tray_rect(player_idx, is_freeplay):
    box = get_box_rect(player_idx)
    if is_freeplay:
        tray_w = 430
        tray_x = box.x if player_idx == 0 else box.right - tray_w
        return pygame.Rect(tray_x, box.bottom + 6, tray_w, 4 * 72 + 34)
    else:
        tray_w = 225
        tray_x = box.x if player_idx == 0 else box.right - tray_w
        return pygame.Rect(tray_x, box.bottom + 6, tray_w, 4 * 72 + 12)


def get_dropdown_slot_rect(player_idx, item_idx, is_freeplay):
    tray = get_dropdown_tray_rect(player_idx, is_freeplay)
    if not is_freeplay:
        return pygame.Rect(tray.x + 6, tray.y + 6 + item_idx * 72, tray.width - 12, 66)
    else:
        col = 0 if item_idx < 4 else 1
        row = item_idx if item_idx < 4 else (item_idx - 4)
        col_w = (tray.width - 18) // 2
        sx = tray.x + 6 + col * (col_w + 6)
        sy = tray.y + 28 + row * 72
        return pygame.Rect(sx, sy, col_w, 66)


def pens_touching(pen_a, pen_b, padding=1.5):
    verts_a = pen_a["body"].get_corners()
    verts_b = pen_b["body"].get_corners()

    for poly in (verts_a, verts_b):
        for i in range(4):
            p1 = poly[i]
            p2 = poly[(i + 1) % 4]
            nx = -(p2.y - p1.y)
            ny = p2.x - p1.x
            length = math.hypot(nx, ny)
            if length == 0:
                continue
            nx /= length
            ny /= length

            min_a = min(v.x * nx + v.y * ny for v in verts_a) - padding
            max_a = max(v.x * nx + v.y * ny for v in verts_a) + padding
            min_b = min(v.x * nx + v.y * ny for v in verts_b)
            max_b = max(v.x * nx + v.y * ny for v in verts_b)

            if max_a < min_b or max_b < min_a:
                return False
    return True


def get_effective_specs(spec, cap_on):
    l = spec["length"]
    t = spec["thickness"]
    mass = spec["mass"]
    spin_mult = spec["spin_mult"]
    power_mult = spec["power_mult"]
    drag = spec["friction_drag"]
    elast = spec["elasticity"]

    if not spec.get("has_cap", False) or cap_on:
        return l, t, mass, spin_mult, power_mult, drag, elast

    pid = spec["id"]
    if pid == "045_fine":
        l -= 16
        mass *= 0.85
        spin_mult *= 0.82
        power_mult *= 1.06
    elif pid == "perm_marker":
        l -= 18
        mass *= 0.80
        power_mult *= 1.18
        spin_mult *= 0.82
    elif pid == "rubber_grip":
        l -= 14
        mass *= 0.88
        drag -= 0.016
    elif pid == "highlighter":
        l -= 16
        t -= 4
        mass *= 0.88
        spin_mult *= 0.78
        elast = 0.98

    return l, t, mass, spin_mult, power_mult, drag, elast


def create_pen(x, y, angle, spec, theme, player_label, cap_on=True):
    l, t, mass, spin_mult, _, _, elast = get_effective_specs(spec, cap_on)
    body = RigidPenBody(mass, l, t, elast)
    body.position = Vec2(x, y)
    body.angle = angle
    moment = (mass * (l * l + t * t) / 12.0) * spin_mult
    body.set_moment(moment)
    return {
        "body": body,
        "spec": spec,
        "theme": theme,
        "cap_on": cap_on,
        "cap_toggled_this_round": False,
        "eff_length": l,
        "eff_thickness": t,
        "name": f"{player_label} ({spec['name']})"
    }


def toggle_pen_cap(pen):
    spec = pen["spec"]
    if not spec.get("has_cap", False) or pen["cap_toggled_this_round"]:
        return False

    pen["cap_on"] = not pen["cap_on"]
    pen["cap_toggled_this_round"] = True

    l, t, mass, spin_mult, _, _, elast = get_effective_specs(spec, pen["cap_on"])
    pen["eff_length"] = l
    pen["eff_thickness"] = t

    body = pen["body"]
    body.mass = mass
    body.inv_mass = 1.0 / mass
    body.length = l
    body.thickness = t
    body.elasticity = elast
    body.set_moment((mass * (l * l + t * t) / 12.0) * spin_mult)
    return True


def point_in_oriented_ellipse(pt, hazard):
    dx = pt[0] - hazard["pos"][0]
    dy = pt[1] - hazard["pos"][1]
    cos_a = math.cos(-hazard["angle"])
    sin_a = math.sin(-hazard["angle"])
    lx = dx * cos_a - dy * sin_a
    ly = dx * sin_a + dy * cos_a
    rx, ry = hazard["rx"], hazard["ry"]
    return (lx * lx) / (rx * rx) + (ly * ly) / (ry * ry) <= 1.0


def generate_worn_hazards():
    hazards = []

    def far_from_spawns(px, py, clearance):
        return (
            math.hypot(px - P1_SPAWN[0], py - P1_SPAWN[1]) >= clearance
            and math.hypot(px - P2_SPAWN[0], py - P2_SPAWN[1]) >= clearance
        )

    for _ in range(200):
        px = random.randint(DESK_RECT.left + 150, DESK_RECT.right - 150)
        py = random.randint(DESK_RECT.top + 95, DESK_RECT.bottom - 95)
        if far_from_spawns(px, py, 140):
            hazards.append({
                "kind": "deadzone",
                "pos": (px, py),
                "rx": random.randint(68, 84),
                "ry": random.randint(48, 62),
                "angle": random.uniform(-0.4, 0.4),
            })
            break

    attempts = 0
    while sum(1 for h in hazards if h["kind"] == "streak") < 3 and attempts < 400:
        attempts += 1
        px = random.randint(DESK_RECT.left + 110, DESK_RECT.right - 110)
        py = random.randint(DESK_RECT.top + 75, DESK_RECT.bottom - 75)
        if not far_from_spawns(px, py, 115):
            continue
        if all(math.hypot(px - h["pos"][0], py - h["pos"][1]) >= 150 for h in hazards):
            hazards.append({
                "kind": "streak",
                "pos": (px, py),
                "rx": random.randint(62, 86),
                "ry": random.randint(13, 18),
                "angle": random.uniform(-1.1, 1.1),
            })

    attempts = 0
    while sum(1 for h in hazards if h["kind"] == "patch") < 3 and attempts < 400:
        attempts += 1
        px = random.randint(DESK_RECT.left + 100, DESK_RECT.right - 100)
        py = random.randint(DESK_RECT.top + 70, DESK_RECT.bottom - 70)
        if not far_from_spawns(px, py, 105):
            continue
        if all(math.hypot(px - h["pos"][0], py - h["pos"][1]) >= 140 for h in hazards):
            scale_roll = random.choice(["small", "medium", "large"])
            if scale_roll == "small":
                rx, ry = random.randint(24, 30), random.randint(18, 24)
            elif scale_roll == "medium":
                rx, ry = random.randint(38, 48), random.randint(28, 36)
            else:
                rx, ry = random.randint(52, 64), random.randint(36, 46)
            hazards.append({
                "kind": "patch",
                "pos": (px, py),
                "rx": rx,
                "ry": ry,
                "angle": random.uniform(0, math.pi),
            })

    return hazards


WORN_HAZARDS = generate_worn_hazards()


def setup_fresh_round(p1_spec, p2_spec):
    p1 = create_pen(P1_SPAWN[0], P1_SPAWN[1], -math.pi / 2, p1_spec, P1_THEME, "Player 1", cap_on=True)
    p2 = create_pen(P2_SPAWN[0], P2_SPAWN[1], -math.pi / 2, p2_spec, P2_THEME, get_p2_name(), cap_on=True)
    return [p1, p2]


def setup_koth_round(winner_idx, winner_pen_data, new_loser_spec):
    wx, wy = winner_pen_data["pos"]
    w_angle = winner_pen_data["angle"]
    w_spec = winner_pen_data["spec"]
    w_cap = winner_pen_data.get("cap_on", True)
    p2_lbl = get_p2_name()

    if winner_idx == 0:
        p1 = create_pen(wx, wy, w_angle, w_spec, P1_THEME, "Player 1", cap_on=w_cap)
        p2 = create_pen(P2_SPAWN[0], P2_SPAWN[1], -math.pi / 2, new_loser_spec, P2_THEME, p2_lbl, cap_on=True)
    else:
        p1 = create_pen(P1_SPAWN[0], P1_SPAWN[1], -math.pi / 2, new_loser_spec, P1_THEME, "Player 1", cap_on=True)
        p2 = create_pen(wx, wy, w_angle, w_spec, P2_THEME, p2_lbl, cap_on=w_cap)

    return [p1, p2]


_PEN_BASE_CACHE = {}


def _build_hires_pen_surface(spec, primary_color, accent_color, cap_on=True):
    raw_l, raw_t, _, _, _, _, _ = get_effective_specs(spec, cap_on)
    base_l = max(14, int(raw_l))
    base_t = max(6, int(raw_t))
    s = SUPERSAMPLE
    l = base_l * s
    t = base_t * s
    surf = pygame.Surface((l, t), pygame.SRCALPHA)
    pid = spec["id"]

    hi_col = _shade_color(primary_color, 45)
    lo_col = _shade_color(primary_color, -45)
    acc_hi = _shade_color(accent_color, 35)

    if pid == "045_fine":
        if cap_on:
            cap_w = 32 * s
            body_w = max(4 * s, l - cap_w)
            pygame.draw.rect(surf, primary_color, (0, 1 * s, body_w, max(2 * s, t - 2 * s)), border_radius=4 * s)
            pygame.draw.rect(surf, hi_col, (2 * s, 2 * s, max(2 * s, body_w - 4 * s), max(1 * s, t // 4)), border_radius=2 * s)
            pygame.draw.rect(surf, lo_col, (2 * s, max(2 * s, t - 4 * s), max(2 * s, body_w - 4 * s), max(1 * s, t // 4)), border_radius=2 * s)
            pygame.draw.rect(surf, acc_hi, (14 * s, t // 2 - 2 * s, max(2 * s, body_w - 22 * s), 4 * s), border_radius=2 * s)
            pygame.draw.rect(surf, (238, 242, 250), (l - cap_w, 0, cap_w, t), border_radius=4 * s)
            pygame.draw.rect(surf, primary_color, (l - cap_w + 3 * s, 2 * s, max(4 * s, cap_w - 8 * s), 4 * s), border_radius=2 * s)
            pygame.draw.rect(surf, (150, 158, 172), (l - cap_w, 0, cap_w, t), width=max(1, s // 2), border_radius=4 * s)
        else:
            tip_w = 20 * s
            body_w = max(4 * s, l - tip_w)
            pygame.draw.rect(surf, primary_color, (0, 1 * s, body_w, max(2 * s, t - 2 * s)), border_radius=4 * s)
            pygame.draw.rect(surf, hi_col, (2 * s, 2 * s, max(2 * s, body_w - 4 * s), max(1 * s, t // 4)), border_radius=2 * s)
            pygame.draw.rect(surf, acc_hi, (14 * s, t // 2 - 2 * s, max(2 * s, body_w - 22 * s), 4 * s), border_radius=2 * s)
            pygame.draw.polygon(surf, (224, 230, 238), [(l - tip_w, 1 * s), (l, t // 2), (l - tip_w, t - 1 * s)])
            pygame.draw.polygon(surf, (130, 138, 152), [(l - tip_w, 1 * s), (l, t // 2), (l - tip_w, t - 1 * s)], width=max(1, s // 2))

    elif pid == "perm_marker":
        if cap_on:
            cap_w = 34 * s
            body_w = max(4 * s, l - cap_w - 1 * s)
            pygame.draw.rect(surf, primary_color, (0, 0, body_w, t), border_radius=4 * s)
            pygame.draw.rect(surf, hi_col, (2 * s, 2 * s, max(2 * s, body_w - 4 * s), max(2 * s, t // 4)), border_radius=2 * s)
            pygame.draw.rect(surf, lo_col, (2 * s, max(2 * s, t - 5 * s), max(2 * s, body_w - 4 * s), max(2 * s, t // 5)), border_radius=2 * s)
            pygame.draw.rect(surf, (230, 195, 78), (l - cap_w - 6 * s, 0, max(2 * s, 6 * s), t))
            pygame.draw.rect(surf, (218, 224, 232), (l - cap_w, 0, cap_w, t), border_radius=4 * s)
            pygame.draw.rect(surf, (230, 195, 78), (l - 26 * s, 2 * s, max(4 * s, 18 * s), max(2 * s, 4 * s)), border_radius=2 * s)
        else:
            nib_w = 20 * s
            body_w = max(4 * s, l - nib_w)
            pygame.draw.rect(surf, primary_color, (0, 0, body_w, t), border_radius=4 * s)
            pygame.draw.rect(surf, hi_col, (2 * s, 2 * s, max(2 * s, body_w - 4 * s), max(2 * s, t // 4)), border_radius=2 * s)
            pygame.draw.rect(surf, (230, 195, 78), (l - nib_w - 6 * s, 0, max(2 * s, 6 * s), t))
            pygame.draw.polygon(surf, (28, 30, 36), [(l - nib_w, 3 * s), (l, 2 * s), (l, t - 3 * s), (l - nib_w, t - 3 * s)])

    elif pid == "rubber_grip":
        grip_w = 32 * s
        if cap_on:
            cap_w = 28 * s
            body_w = max(4 * s, l - cap_w)
            pygame.draw.rect(surf, primary_color, (0, 0, body_w, t), border_radius=5 * s)
            pygame.draw.rect(surf, hi_col, (2 * s, 2 * s, max(2 * s, body_w - 4 * s), max(2 * s, t // 4)), border_radius=2 * s)
            pygame.draw.rect(surf, (224, 226, 230), (0, max(1 * s, 3 * s), max(3 * s, 10 * s), max(2 * s, t - 6 * s)), border_radius=2 * s)
            grip_x = l - cap_w - grip_w
            pygame.draw.rect(surf, (34, 37, 44), (grip_x, 0, grip_w, t), border_radius=2 * s)
            for gx in range(grip_x + 4 * s, grip_x + grip_w - 2 * s, 7 * s):
                pygame.draw.line(surf, (62, 66, 76), (gx, 2 * s), (gx, t - 2 * s), max(1, s))
            pygame.draw.rect(surf, (228, 232, 240), (l - cap_w, 1 * s, cap_w, max(2 * s, t - 2 * s)), border_radius=4 * s)
        else:
            tip_w = 20 * s
            body_w = max(4 * s, l - tip_w)
            pygame.draw.rect(surf, primary_color, (0, 0, body_w, t), border_radius=5 * s)
            pygame.draw.rect(surf, hi_col, (2 * s, 2 * s, max(2 * s, body_w - 4 * s), max(2 * s, t // 4)), border_radius=2 * s)
            grip_x = l - tip_w - grip_w
            pygame.draw.rect(surf, (34, 37, 44), (grip_x, 0, grip_w, t), border_radius=2 * s)
            for gx in range(grip_x + 4 * s, grip_x + grip_w - 2 * s, 7 * s):
                pygame.draw.line(surf, acc_hi, (gx, 2 * s), (gx, t - 2 * s), max(2, s))
            pygame.draw.polygon(surf, (238, 242, 248), [(l - tip_w, 1 * s), (l, t // 2), (l - tip_w, t - 1 * s)])

    elif pid == "highlighter":
        if cap_on:
            cap_w = 30 * s
            body_w = max(4 * s, l - cap_w)
            pygame.draw.rect(surf, primary_color, (0, 0, body_w, t), border_radius=6 * s)
            pygame.draw.rect(surf, hi_col, (2 * s, 2 * s, max(2 * s, body_w - 4 * s), max(2 * s, t // 5)), border_radius=3 * s)
            pygame.draw.rect(surf, acc_hi, (10 * s, max(2 * s, 5 * s), max(4 * s, l - 46 * s), max(2 * s, t - 10 * s)), border_radius=4 * s)
            pygame.draw.rect(surf, (242, 244, 248), (l - cap_w, 1 * s, cap_w, max(2 * s, t - 2 * s)), border_radius=5 * s)
        else:
            nib_w = 18 * s
            body_w = max(4 * s, l - nib_w)
            pygame.draw.rect(surf, primary_color, (0, 0, body_w, t), border_radius=6 * s)
            pygame.draw.rect(surf, acc_hi, (10 * s, max(2 * s, 5 * s), max(4 * s, l - nib_w - 18 * s), max(2 * s, t - 10 * s)), border_radius=4 * s)
            pygame.draw.polygon(surf, acc_hi, [(l - nib_w, 3 * s), (l, 2 * s), (l, t - 4 * s), (l - nib_w, t - 3 * s)])

    elif pid == "pencil":
        eraser_w = 16 * s
        ferrule_w = 10 * s
        tip_w = 26 * s
        pygame.draw.rect(surf, (232, 124, 138), (0, 1 * s, eraser_w, max(2 * s, t - 2 * s)), border_radius=3 * s)
        pygame.draw.rect(surf, (206, 212, 220), (eraser_w, 0, ferrule_w, t), border_radius=1 * s)
        pygame.draw.line(surf, (140, 146, 156), (eraser_w + ferrule_w // 2, 1 * s), (eraser_w + ferrule_w // 2, t - 1 * s), max(1, s))
        body_x = eraser_w + ferrule_w
        body_w = max(4 * s, l - body_x - tip_w)
        pygame.draw.rect(surf, (238, 190, 58), (body_x, 0, body_w, t), border_radius=2 * s)
        pygame.draw.rect(surf, (248, 216, 108), (body_x, 1 * s, body_w, max(2 * s, t // 4)))
        pygame.draw.line(surf, primary_color, (body_x, t // 2), (body_x + body_w, t // 2), max(2, 3 * s))
        pygame.draw.polygon(surf, (238, 210, 170), [(l - tip_w, 0), (l, t // 2), (l - tip_w, t)])
        pygame.draw.polygon(surf, (42, 45, 52), [(l - 10 * s, int(t * 0.30)), (l, t // 2), (l - 10 * s, int(t * 0.70))])

    elif pid == "chalk":
        pygame.draw.rect(surf, (244, 246, 250), (0, 0, l, t), border_radius=5 * s)
        pygame.draw.rect(surf, (252, 253, 255), (2 * s, 2 * s, max(4 * s, l - 4 * s), max(2 * s, t // 4)), border_radius=2 * s)
        pygame.draw.rect(surf, primary_color, (int(l * 0.25), 0, max(5 * s, int(l * 0.16)), t), border_radius=2 * s)
        pygame.draw.rect(surf, (198, 204, 214), (0, 0, l, t), width=max(1, s), border_radius=5 * s)

    elif pid == "eraser":
        pygame.draw.rect(surf, (245, 247, 250), (0, 0, l, t), border_radius=6 * s)
        pygame.draw.rect(surf, (253, 254, 255), (3 * s, 2 * s, max(4 * s, l - 6 * s), max(2 * s, t // 5)), border_radius=3 * s)
        sleeve_x = int(l * 0.22)
        sleeve_w = int(l * 0.56)
        pygame.draw.rect(surf, primary_color, (sleeve_x, 0, sleeve_w, t), border_radius=2 * s)
        pygame.draw.rect(surf, acc_hi, (sleeve_x + 4 * s, 4 * s, max(4 * s, sleeve_w - 8 * s), max(2 * s, t - 8 * s)), width=max(2, 2 * s), border_radius=2 * s)
        pygame.draw.rect(surf, (185, 192, 204), (0, 0, l, t), width=max(1, s), border_radius=6 * s)

    return surf


def render_pen_surface(spec, primary_color, accent_color, scale=1.0, cap_on=True):
    raw_l, raw_t, _, _, _, _, _ = get_effective_specs(spec, cap_on)
    target_l = max(14, int(raw_l * scale))
    target_t = max(6, int(raw_t * scale))

    cache_key = (spec["id"], primary_color, accent_color, bool(cap_on))
    hires = _PEN_BASE_CACHE.get(cache_key)
    if hires is None:
        hires = _build_hires_pen_surface(spec, primary_color, accent_color, cap_on=cap_on)
        _PEN_BASE_CACHE[cache_key] = hires

    if target_l == hires.get_width() and target_t == hires.get_height():
        return hires.copy()
    return pygame.transform.smoothscale(hires, (target_l, target_t))


def draw_pen(surface, pen, boosted=False, fall_scale=1.0):
    body = pen["body"]
    cx, cy = int(body.position.x), int(body.position.y)

    if boosted and fall_scale >= 0.99:
        glow_r = int(pen["eff_length"] * 0.55)
        pygame.draw.circle(surface, (255, 220, 75), (cx, cy), glow_r, width=3)

    surf = render_pen_surface(pen["spec"], pen["theme"]["primary"], pen["theme"]["accent"], scale=fall_scale, cap_on=pen["cap_on"])

    # Tight bottom-edge contact line right along the pen body so it stays planted on the desk
    contact_pad = max(2, int(3 * fall_scale))
    c_surf = pygame.Surface((surf.get_width(), surf.get_height() + contact_pad), pygame.SRCALPHA)
    pygame.draw.rect(
        c_surf,
        (15, 17, 22, 42),
        (2, surf.get_height() - 1, max(4, surf.get_width() - 4), contact_pad),
        border_radius=2,
    )
    c_surf.blit(surf, (0, 0))

    rotated = pygame.transform.rotate(c_surf, -math.degrees(body.angle))
    rect = rotated.get_rect(center=(body.position.x, body.position.y))
    surface.blit(rotated, rect.topleft)


def pens_stopped(pens_list):
    for p in pens_list:
        if p["body"].velocity.length > 8 or abs(p["body"].angular_velocity) > 0.22:
            return False
    return True


def is_off_desk(pen):
    pos = pen["body"].position
    return not DESK_RECT.collidepoint(pos.x, pos.y)


def get_grab_point(pen, touch_pos):
    body = pen["body"]
    eff_l = pen["eff_length"]
    eff_t = pen["eff_thickness"]
    local_pt = body.world_to_local(touch_pos)
    half_len = eff_l / 2 + 44
    half_thick = eff_t / 2 + 46
    if abs(local_pt.x) <= half_len and abs(local_pt.y) <= half_thick:
        if abs(local_pt.x) < 12:
            return Vec2(0, 0)
        tip_reach = eff_l * 0.48
        clamped_x = max(-tip_reach, min(tip_reach, local_pt.x * 1.15))
        return Vec2(clamped_x, 0)
    return None


def try_safe_rotate_pen(pen, other_pen, delta_rad):
    body = pen["body"]
    old_angle = body.angle
    body.angle = old_angle + delta_rad

    if pens_touching(pen, other_pen, padding=1.0):
        body.angle = old_angle
        return False

    half_l = pen["eff_length"] * 0.45
    tip1 = body.local_to_world((half_l, 0))
    tip2 = body.local_to_world((-half_l, 0))
    if not DESK_RECT.collidepoint(tip1.x, tip1.y) or not DESK_RECT.collidepoint(tip2.x, tip2.y):
        body.angle = old_angle
        return False

    return True


def step_desk_physics(sim_pens, surf_spec, dt, substeps=PHYSICS_SUBSTEPS):
    for p in sim_pens:
        body = p["body"]
        spec = p["spec"]
        is_rubber_grip = (spec["id"] == "rubber_grip")
        speed = body.velocity.length

        stop_thresh = 34.0 if is_rubber_grip else 24.0
        if surf_spec["slope_pull"] > 0 and speed > stop_thresh:
            slope_factor = 0.55 if is_rubber_grip else 1.0
            body.velocity.y += (surf_spec["slope_pull"] * slope_factor) * dt

        _, _, _, _, _, native_drag, _ = get_effective_specs(spec, p["cap_on"])
        base_drag = min(0.992, max(0.84, native_drag + surf_spec["drag_offset"]))

        if surf_spec["id"] == "worn" and speed > 8:
            for h in WORN_HAZARDS:
                if point_in_oriented_ellipse((body.position.x, body.position.y), h):
                    if h["kind"] == "deadzone":
                        base_drag -= 0.068
                        body.angular_velocity *= 0.85
                    elif h["kind"] == "streak":
                        base_drag -= 0.016
                        twist = 0.025 if is_rubber_grip else 0.062
                        body.angular_velocity += twist * (1 if math.sin(h["angle"]) >= 0 else -1)
                    else:
                        base_drag -= 0.015
                        jolt = 0.014 if is_rubber_grip else 0.032
                        body.angular_velocity += jolt * (1 if (int(h["pos"][0]) % 2 == 0) else -1)
                    break

        sub_drag = max(0.80, base_drag) ** (1.0 / substeps)
        body.velocity.x *= sub_drag
        body.velocity.y *= sub_drag
        body.angular_velocity *= sub_drag

        body.position.x += body.velocity.x * dt
        body.position.y += body.velocity.y * dt
        body.angle += body.angular_velocity * dt

        if body.velocity.length < 8.5 and abs(body.angular_velocity) < 0.22:
            body.velocity.x = 0.0
            body.velocity.y = 0.0
            body.angular_velocity = 0.0

    if len(sim_pens) == 2:
        resolve_obb_collision(sim_pens[0], sim_pens[1])


def execute_flick(pen_idx, grab_pt, target_pull_vec):
    global pen_touched_this_shot, shot_count_in_round, active_boost_player, boost_notice, turn
    body = pens[pen_idx]["body"]
    spec = pens[pen_idx]["spec"]
    anchor_world = body.local_to_world(grab_pt)

    dx, dy = target_pull_vec
    pull_dist = math.hypot(dx, dy)
    if pull_dist <= 12:
        return False

    clamped_pull = min(pull_dist, MAX_PULL)
    if pen_idx in term_stats:
        term_stats[pen_idx]["flicks"] += 1
        active_flick_dist[pen_idx] = 0.0
        if pen_idx == 0:
            pid = spec["id"]
            pen_flick_session[pid] = pen_flick_session.get(pid, 0) + 1

    is_boosted = (game_mode == "tactical" and active_boost_player == pen_idx)
    _, _, _, _, power_mult, _, _ = get_effective_specs(spec, pens[pen_idx]["cap_on"])

    if is_boosted:
        if spec["id"] == "045_fine":
            power_mult *= 1.45
        elif spec["id"] == "perm_marker":
            power_mult *= 1.50
            body.mass *= 1.45
            body.inv_mass = 1.0 / body.mass
        elif spec["id"] == "highlighter":
            power_mult *= 1.25
            body.elasticity = 1.15
            body.set_moment(body.moment * 0.65)

    power = clamped_pull * power_mult
    angle = math.atan2(dy, dx)
    impulse = (math.cos(angle) * power, math.sin(angle) * power)
    body.apply_impulse_at_world_point(impulse, anchor_world)

    pen_touched_this_shot = False
    shot_count_in_round += 1
    if is_boosted:
        active_boost_player = None
        boost_notice = ""

    turn = 1 - turn
    return True


def simulate_cpu_shot(grab_pt, pull_vec, cap_on_state):
    surf_spec = SURFACES[selected_surface_idx]
    p0_src = pens[0]
    p1_src = pens[1]

    sim_p0 = create_pen(
        p0_src["body"].position.x,
        p0_src["body"].position.y,
        p0_src["body"].angle,
        p0_src["spec"],
        P1_THEME,
        "P1",
        cap_on=p0_src["cap_on"],
    )
    sim_p1 = create_pen(
        p1_src["body"].position.x,
        p1_src["body"].position.y,
        p1_src["body"].angle,
        p1_src["spec"],
        P2_THEME,
        "CPU",
        cap_on=cap_on_state,
    )
    sim_pens = [sim_p0, sim_p1]

    is_boosted = (game_mode == "tactical" and active_boost_player == 1)
    _, _, _, _, power_mult, _, _ = get_effective_specs(sim_p1["spec"], cap_on_state)

    if is_boosted:
        sid = sim_p1["spec"]["id"]
        if sid == "045_fine":
            power_mult *= 1.45
        elif sid == "perm_marker":
            power_mult *= 1.50
            sim_p1["body"].mass *= 1.45
            sim_p1["body"].inv_mass = 1.0 / sim_p1["body"].mass
        elif sid == "highlighter":
            power_mult *= 1.25
            sim_p1["body"].elasticity = 1.15
            sim_p1["body"].set_moment(sim_p1["body"].moment * 0.65)

    dx, dy = pull_vec
    pull_dist = min(MAX_PULL, math.hypot(dx, dy))
    angle = math.atan2(dy, dx)
    power = pull_dist * power_mult
    anchor_world = sim_p1["body"].local_to_world(grab_pt)
    sim_p1["body"].apply_impulse_at_world_point((math.cos(angle) * power, math.sin(angle) * power), anchor_world)

    touched = False
    p0_out = False
    p1_out = False

    sim_substeps = 2
    sim_dt = 1.0 / (60.0 * sim_substeps)
    for _ in range(110):
        for _ in range(sim_substeps):
            step_desk_physics(sim_pens, surf_spec, sim_dt, substeps=sim_substeps)
            if not touched and pens_touching(sim_p0, sim_p1, padding=2.0):
                touched = True

        if not DESK_RECT.collidepoint(sim_p0["body"].position.x, sim_p0["body"].position.y):
            p0_out = True
        if not DESK_RECT.collidepoint(sim_p1["body"].position.x, sim_p1["body"].position.y):
            p1_out = True
        if p0_out or p1_out:
            break
        if pens_stopped(sim_pens):
            break

    if p1_out and not p0_out:
        return -2000.0
    if p1_out and p0_out:
        return -450.0
    if p0_out and not p1_out:
        return 1500.0

    score = 0.0
    if touched:
        score += 220.0
    elif game_mode == "tactical" and shot_count_in_round >= 1:
        score -= 320.0

    p0x, p0y = sim_p0["body"].position.x, sim_p0["body"].position.y
    p0_edge_margin = min(
        p0x - DESK_RECT.left,
        DESK_RECT.right - p0x,
        p0y - DESK_RECT.top,
        DESK_RECT.bottom - p0y,
    )
    score += max(0.0, (230.0 - p0_edge_margin)) * 1.65

    p1x, p1y = sim_p1["body"].position.x, sim_p1["body"].position.y
    p1_edge_margin = min(
        p1x - DESK_RECT.left,
        DESK_RECT.right - p1x,
        p1y - DESK_RECT.top,
        DESK_RECT.bottom - p1y,
    )
    if p1_edge_margin < 55.0:
        score -= (55.0 - p1_edge_margin) * 4.5

    if surf_spec["id"] == "worn":
        for h in WORN_HAZARDS:
            if h["kind"] == "deadzone" and point_in_oriented_ellipse((p1x, p1y), h):
                score -= 280.0

    final_dist = math.hypot(p0x - p1x, p0y - p1y)
    score -= final_dist * 0.12

    return score


def cpu_choose_item():
    is_fp = (game_mode == "freeplay")
    pool = list(range(len(ALL_ITEMS))) if is_fp else list(alive_pens[1])
    if not pool:
        return 0

    surf_id = SURFACES[selected_surface_idx]["id"]
    if opponent_mode == "topper":
        return random.choice(pool)

    weights = []
    for idx in pool:
        sid = ALL_ITEMS[idx]["id"]
        w = 1.0
        if surf_id in ("angled", "worn") and sid == "rubber_grip":
            w = 3.0 if opponent_mode == "backbencher" else 1.8
        elif surf_id == "laminated" and sid in ("rubber_grip", "perm_marker"):
            w = 2.4
        elif sid == "perm_marker":
            w = 2.0
        elif is_fp and sid in ("pencil", "eraser"):
            w = 1.7
        weights.append(w)

    return random.choices(pool, weights=weights, k=1)[0]


def cpu_plan_shot():
    cpu_pen = pens[1]
    hum_pen = pens[0]
    c_body = cpu_pen["body"]
    h_body = hum_pen["body"]
    spec = cpu_pen["spec"]

    if game_mode == "tactical" and active_boost_player == 1 and spec["id"] == "rubber_grip":
        for _ in range(12):
            ang_to_target = math.atan2(h_body.position.y - c_body.position.y, h_body.position.x - c_body.position.x)
            diff = (ang_to_target - c_body.angle + math.pi) % (2 * math.pi) - math.pi
            if abs(diff) < 0.12:
                break
            step = math.radians(6) if diff > 0 else -math.radians(6)
            if not try_safe_rotate_pen(cpu_pen, hum_pen, step):
                break

    if opponent_mode == "topper":
        grab_pt = Vec2(0, 0)
        anchor_world = c_body.local_to_world(grab_pt)
        dx = h_body.position.x - anchor_world.x
        dy = h_body.position.y - anchor_world.y
        dist = math.hypot(dx, dy)
        ang = math.atan2(dy, dx) + random.uniform(-0.24, 0.24)
        pull = min(MAX_PULL, max(42.0, dist * 0.42 * random.uniform(0.72, 1.15)))
        return grab_pt, (math.cos(ang) * pull, math.sin(ang) * pull), False

    cap_states_to_test = [cpu_pen["cap_on"]]
    if spec.get("has_cap", False) and not cpu_pen["cap_toggled_this_round"] and opponent_mode == "backbencher":
        cap_states_to_test.append(not cpu_pen["cap_on"])

    best_score = -999999.0
    best_plan = None

    hx, hy = h_body.position.x, h_body.position.y
    h_half = hum_pen["eff_length"] * 0.36
    h_tip1 = h_body.local_to_world((h_half, 0))
    h_tip2 = h_body.local_to_world((-h_half, 0))
    target_points = [(hx, hy), (h_tip1.x, h_tip1.y), (h_tip2.x, h_tip2.y)]

    if opponent_mode == "backbencher":
        grab_offsets = [0.0, -0.34, 0.34]
        power_candidates = [68.0, 98.0, 126.0, 148.0]
        slope_offsets = [0.0, -26.0] if SURFACES[selected_surface_idx]["slope_pull"] > 0 else [0.0]
    else:
        grab_offsets = [0.0, 0.26]
        power_candidates = [75.0, 112.0, 146.0]
        slope_offsets = [0.0]

    for cap_state in cap_states_to_test:
        eff_l, _, _, _, _, _, _ = get_effective_specs(spec, cap_state)
        for g_frac in grab_offsets:
            g_pt = Vec2(g_frac * eff_l, 0)
            anchor_w = c_body.local_to_world(g_pt)
            for tx, ty in target_points:
                for sy in slope_offsets:
                    base_ang = math.atan2((ty + sy) - anchor_w.y, tx - anchor_w.x)
                    for p_mag in power_candidates:
                        p_vec = (math.cos(base_ang) * p_mag, math.sin(base_ang) * p_mag)
                        sc = simulate_cpu_shot(g_pt, p_vec, cap_state)
                        if cap_state != cpu_pen["cap_on"]:
                            sc -= 25.0
                        if sc > best_score:
                            best_score = sc
                            best_plan = (g_pt, p_vec, cap_state != cpu_pen["cap_on"])

    g_pt, p_vec, do_cap = best_plan
    noise_ang = random.uniform(-0.08, 0.08) if opponent_mode == "regular" else random.uniform(-0.018, 0.018)
    noise_pow = random.uniform(0.90, 1.08) if opponent_mode == "regular" else random.uniform(0.98, 1.02)
    ang = math.atan2(p_vec[1], p_vec[0]) + noise_ang
    mag = min(MAX_PULL, max(36.0, math.hypot(p_vec[0], p_vec[1]) * noise_pow))

    return g_pt, (math.cos(ang) * mag, math.sin(ang) * mag), do_cap


def draw_dotted_line(surface, color, start, end, spacing=14):
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    dist = math.hypot(dx, dy)
    if dist == 0:
        return
    steps = int(dist // spacing)
    for i in range(1, steps + 1):
        t = i / steps
        x = int(start[0] + dx * t)
        y = int(start[1] + dy * t)
        radius = max(3, int(6 * (1 - t * 0.45)))
        pygame.draw.circle(surface, color, (x, y), radius)


def draw_rotated_ellipse(surface, fill_color, border_color, pos, rx, ry, angle_rad):
    w, h = rx * 2 + 6, ry * 2 + 6
    temp = pygame.Surface((w, h), pygame.SRCALPHA)
    rect = pygame.Rect(3, 3, rx * 2, ry * 2)
    pygame.draw.ellipse(temp, fill_color, rect)
    if border_color:
        pygame.draw.ellipse(temp, border_color, rect, width=2)
    rot = pygame.transform.rotate(temp, -math.degrees(angle_rad))
    surface.blit(rot, rot.get_rect(center=pos).topleft)


def draw_chalk_rect(surface, rect, color, width=3):
    tl = (rect.left, rect.top)
    tr = (rect.right, rect.top)
    br = (rect.right, rect.bottom)
    bl = (rect.left, rect.bottom)
    pygame.draw.line(surface, color, (tl[0] - 2, tl[1]), (tr[0] + 2, tr[1]), width)
    pygame.draw.line(surface, color, (bl[0] - 2, bl[1]), (br[0] + 2, br[1]), width)
    pygame.draw.line(surface, color, (tl[0], tl[1] - 2), (bl[0], bl[1] + 2), width)
    pygame.draw.line(surface, color, (tr[0], tr[1] - 2), (br[0], br[1] + 2), width)


def draw_wrapped_chalk_text(surface, text, font_obj, color, x, y, max_width, line_height=24):
    words = text.split(" ")
    lines = []
    current = ""
    for w in words:
        test = f"{current} {w}".strip()
        if font_obj.size(test)[0] <= max_width:
            current = test
        else:
            if current:
                lines.append(current)
            current = w
    if current:
        lines.append(current)

    for i, line in enumerate(lines):
        surf = font_obj.render(line, True, color)
        surface.blit(surf, (x, y + i * line_height))
    return len(lines) * line_height


def draw_board_frame(surface):
    surface.fill((36, 40, 48))
    board_outer = pygame.Rect(24, 12, WIDTH - 48, HEIGHT - 28)
    board_inner = board_outer.inflate(-22, -22)
    pygame.draw.rect(surface, (112, 76, 44), board_outer, border_radius=12)
    pygame.draw.rect(surface, (78, 50, 28), board_outer, width=4, border_radius=12)
    pygame.draw.rect(surface, (33, 44, 41), board_inner, border_radius=6)

    smudge_surf = pygame.Surface((board_inner.width, board_inner.height), pygame.SRCALPHA)
    pygame.draw.ellipse(smudge_surf, (255, 255, 255, 9), (120, 40, 380, 130))
    pygame.draw.ellipse(smudge_surf, (255, 255, 255, 7), (600, 190, 420, 160))
    pygame.draw.ellipse(smudge_surf, (255, 255, 255, 8), (220, 310, 340, 110))
    surface.blit(smudge_surf, board_inner.topleft)

    ledge = pygame.Rect(board_outer.x - 10, board_outer.bottom - 10, board_outer.width + 20, 18)
    pygame.draw.rect(surface, (128, 88, 52), ledge, border_radius=5)
    pygame.draw.rect(surface, (82, 54, 30), ledge, width=2, border_radius=5)
    return board_inner


def draw_duster_prop(surface, center_pos, angle_deg=0):
    d_w, d_h = 92, 36
    d_surf = pygame.Surface((d_w, d_h), pygame.SRCALPHA)
    pygame.draw.rect(d_surf, (132, 86, 46), (4, 2, d_w - 8, 14), border_radius=4)
    pygame.draw.rect(d_surf, (232, 235, 238), (2, 16, d_w - 4, 18), border_radius=4)
    pygame.draw.line(d_surf, (195, 200, 208), (8, 24), (d_w - 8, 24), 2)
    rot = pygame.transform.rotate(d_surf, angle_deg)
    surface.blit(rot, rot.get_rect(center=center_pos).topleft)


def draw_pinned_report_slip(surface, rect, hovered):
    shadow = rect.move(3, 4)
    pygame.draw.rect(surface, (18, 24, 22), shadow, border_radius=4)

    paper_col = (246, 238, 212) if not hovered else (252, 246, 226)
    pygame.draw.rect(surface, paper_col, rect, border_radius=4)
    pygame.draw.rect(surface, (175, 155, 115), rect, width=2, border_radius=4)

    pygame.draw.line(surface, (212, 202, 174), (rect.x + 12, rect.y + 34), (rect.right - 12, rect.y + 34), 1)
    pygame.draw.line(surface, (212, 202, 174), (rect.x + 12, rect.y + 72), (rect.right - 12, rect.y + 72), 1)

    pin_pos = (rect.centerx, rect.y + 5)
    pygame.draw.circle(surface, (120, 25, 25), (pin_pos[0] + 1, pin_pos[1] + 2), 6)
    pygame.draw.circle(surface, (215, 52, 48), pin_pos, 6)
    pygame.draw.circle(surface, (250, 150, 145), (pin_pos[0] - 2, pin_pos[1] - 2), 2)

    mp = annual_stats.get("matches_played", 0)
    mw = annual_stats.get("matches_won", 0)
    ml = max(0, mp - mw)

    hdr_s = chalk_rules_sub.render("STUDENT REPORT CARD", True, (85, 65, 42))
    wlp_s = chalk_rules_hdr.render(f"W:{mw}   L:{ml}   P:{mp}", True, (28, 34, 38))
    cta_s = chalk_rules_sub.render("OPEN REPORT CARD →", True, (30, 95, 165) if hovered else (45, 110, 175))

    surface.blit(hdr_s, (rect.x + 14, rect.y + 13))
    surface.blit(wlp_s, (rect.x + 14, rect.y + 42))
    surface.blit(cta_s, (rect.x + 14, rect.y + 79))


def draw_blackboard_menu(surface, mouse_pos, mode_rects, opp_rects, rules_btn_rect, report_slip_rect):
    board_inner = draw_board_frame(surface)

    chalk_white = (242, 244, 240)
    chalk_dim = (195, 205, 200)

    hdr = chalk_title_font.render("PEN FIGHT", True, chalk_white)
    surface.blit(hdr, (board_inner.x + 28, 30))
    pygame.draw.line(surface, chalk_white, (board_inner.x + 28, 86), (board_inner.x + 345, 86), 3)

    sub = chalk_sub_font.render("1. Tap Opponent Below   •   2. Tap a Game Mode", True, chalk_dim)
    surface.blit(sub, (board_inner.x + 28, 102))

    slip_hov = report_slip_rect.collidepoint(mouse_pos)
    draw_pinned_report_slip(surface, report_slip_rect, slip_hov)

    r_hov = rules_btn_rect.collidepoint(mouse_pos)
    if r_hov:
        hl = pygame.Surface((rules_btn_rect.width, rules_btn_rect.height), pygame.SRCALPHA)
        hl.fill((255, 255, 255, 20))
        surface.blit(hl, rules_btn_rect.topleft)
    draw_chalk_rect(surface, rules_btn_rect, (255, 225, 110) if r_hov else chalk_white, width=3 if r_hov else 2)
    r_lbl = chalk_pill_font.render("CLASS RULES", True, (255, 225, 110) if r_hov else chalk_white)
    surface.blit(r_lbl, r_lbl.get_rect(center=rules_btn_rect.center))

    for i, m in enumerate(MODES):
        rect = mode_rects[i]
        hovered = rect.collidepoint(mouse_pos)
        accent = m["chalk_accent"]

        if hovered:
            hl = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
            hl.fill((255, 255, 255, 18))
            surface.blit(hl, rect.topleft)

        draw_chalk_rect(surface, rect, accent if hovered else chalk_dim, width=3 if hovered else 2)

        t_surf = chalk_card_title.render(m["title"], True, chalk_white)
        tag_surf = chalk_rules_body.render(m["tag"], True, accent)
        surface.blit(t_surf, t_surf.get_rect(center=(rect.centerx, rect.y + 32)))
        surface.blit(tag_surf, tag_surf.get_rect(center=(rect.centerx, rect.y + 60)))

        pygame.draw.line(surface, chalk_dim, (rect.x + 18, rect.y + 80), (rect.right - 18, rect.y + 80), 1)

        cur_y = rect.y + 92
        inner_max_w = rect.width - 32
        for line in m["desc"]:
            used_h = draw_wrapped_chalk_text(surface, line, chalk_rules_body, chalk_white, rect.x + 16, cur_y, inner_max_w, line_height=24)
            cur_y += used_h + 6

        btn = pygame.Rect(rect.x + 36, rect.bottom - 48, rect.width - 72, 36)
        draw_chalk_rect(surface, btn, accent if hovered else chalk_dim, width=2)
        play_lbl = chalk_sub_font.render("PLAY", True, accent if hovered else chalk_white)
        surface.blit(play_lbl, play_lbl.get_rect(center=btn.center))

    opp_hdr = chalk_pill_font.render("OPPONENT:", True, chalk_dim)
    surface.blit(opp_hdr, (opp_rects[0].x - opp_hdr.get_width() - 14, opp_rects[0].centery - opp_hdr.get_height() // 2))

    for i, opt in enumerate(OPPONENT_OPTIONS):
        r = opp_rects[i]
        is_sel = (opponent_mode == opt["id"])
        hov = r.collidepoint(mouse_pos)
        col = opt["color"]

        if is_sel or hov:
            hl = pygame.Surface((r.width, r.height), pygame.SRCALPHA)
            hl.fill((255, 255, 255, 28 if is_sel else 14))
            surface.blit(hl, r.topleft)

        draw_chalk_rect(surface, r, col if is_sel else (chalk_white if hov else chalk_dim), width=3 if is_sel else 1)

        lbl_s = chalk_pill_font.render(opt["label"], True, col if is_sel else chalk_white)
        sub_s = chalk_rules_sub.render(opt["sub"], True, chalk_dim)
        surface.blit(lbl_s, lbl_s.get_rect(center=(r.centerx, r.y + 20)))
        surface.blit(sub_s, sub_s.get_rect(center=(r.centerx, r.y + 44)))


def draw_student_report_card(surface, mouse_pos, back_rect):
    surface.fill(FLOOR_COLOR)

    sheet = pygame.Rect(64, 14, WIDTH - 128, HEIGHT - 28)
    pygame.draw.rect(surface, (15, 18, 24), sheet.move(6, 8), border_radius=10)
    pygame.draw.rect(surface, (245, 237, 212), sheet, border_radius=10)
    pygame.draw.rect(surface, (142, 116, 80), sheet, width=3, border_radius=10)

    pygame.draw.rect(surface, (32, 48, 72), (sheet.x + 16, sheet.y + 14, sheet.width - 32, 62), border_radius=6)
    title_s = rc_title_font.render("STUDENT REPORT CARD", True, (252, 244, 218))
    surface.blit(title_s, (sheet.x + 32, sheet.y + 26))

    b_hov = back_rect.collidepoint(mouse_pos)
    pygame.draw.rect(surface, (82, 108, 142) if b_hov else (54, 76, 106), back_rect, border_radius=8)
    pygame.draw.rect(surface, (250, 236, 188), back_rect, width=2, border_radius=8)
    b_lbl = rc_hdr_font.render("< BACK", True, (255, 255, 255))
    surface.blit(b_lbl, b_lbl.get_rect(center=back_rect.center))

    mp = annual_stats.get("matches_played", 0)
    mw = annual_stats.get("matches_won", 0)
    ml = max(0, mp - mw)
    flicks = annual_stats.get("flicks", 0)
    contacts = annual_stats.get("contacts", 0)
    kos = annual_stats.get("ring_outs_forced", 0)
    self_kos = annual_stats.get("self_ring_outs", 0)
    caps = annual_stats.get("cap_toggles", 0)
    best_flick_c = annual_stats.get("best_flick_chalks", 0.0)
    total_dist_c = annual_stats.get("total_dist_chalks", 0.0)

    win_rate = (mw / float(mp)) if mp > 0 else 0.0
    acc_rate = (contacts / float(flicks)) if flicks > 0 else 0.0
    ko_rate = min(1.0, kos / float(max(1, mp * 2)))
    cap_rate = min(1.0, caps / float(max(1, mp * 3)))
    overall_grade = grade_from_ratio(win_rate) if mp > 0 else "—"

    summary_box = pygame.Rect(sheet.x + 20, sheet.y + 84, sheet.width - 40, 50)
    pygame.draw.rect(surface, (234, 223, 192), summary_box, border_radius=6)
    pygame.draw.rect(surface, (168, 146, 108), summary_box, width=2, border_radius=6)

    s1 = rc_body_bold.render(f"Overall Grade: {overall_grade}", True, (30, 38, 48))
    s2 = rc_body_bold.render(f"Record: {mw}W – {ml}L ({mp}P)", True, (30, 38, 48))
    s3 = rc_body_bold.render(f"Total Flicks: {flicks}", True, (30, 38, 48))
    surface.blit(s1, (summary_box.x + 20, summary_box.y + 13))
    surface.blit(s2, (summary_box.x + 255, summary_box.y + 13))
    surface.blit(s3, (summary_box.x + 530, summary_box.y + 13))

    promoted = (mp >= 2 and win_rate >= 0.5)
    stamp_txt = "PROMOTED" if promoted else "UNDER REVIEW"
    stamp_col = (34, 118, 66) if promoted else (172, 54, 44)
    stamp_rect = pygame.Rect(summary_box.right - 210, summary_box.y + 7, 192, 36)
    pygame.draw.rect(surface, (250, 245, 232), stamp_rect, border_radius=5)
    pygame.draw.rect(surface, stamp_col, stamp_rect, width=2, border_radius=5)
    st_s = rc_stamp_font.render(stamp_txt, True, stamp_col)
    surface.blit(st_s, st_s.get_rect(center=stamp_rect.center))

    mid_top = sheet.y + 142
    mid_h = 324
    left_w = 620
    right_x = sheet.x + 20 + left_w + 16
    right_w = (sheet.width - 40) - left_w - 16

    subj_box = pygame.Rect(sheet.x + 20, mid_top, left_w, mid_h)
    pygame.draw.rect(surface, (236, 226, 196), subj_box, border_radius=8)
    pygame.draw.rect(surface, (168, 146, 108), subj_box, width=2, border_radius=8)

    surface.blit(rc_hdr_font.render("SUBJECTS & GRADES", True, (36, 44, 54)), (subj_box.x + 20, subj_box.y + 12))
    pygame.draw.line(surface, (168, 146, 108), (subj_box.x + 18, subj_box.y + 44), (subj_box.right - 18, subj_box.y + 44), 2)

    subjects = [
        ("Flick Marksmanship", f"{contacts}/{flicks} hits", grade_from_ratio(acc_rate), (45, 115, 225)),
        ("Ring-Out & KO Craft", f"{kos} forced / {self_kos} self", grade_from_ratio(ko_rate), (210, 70, 62)),
        ("Cap & Gear Tactics", f"{caps} cap flips", grade_from_ratio(cap_rate), (44, 145, 92)),
        ("Match Record", f"{mw}W – {ml}L ({mp} played)", grade_from_ratio(win_rate), (145, 95, 35)),
    ]

    for idx, (s_name, s_stat, s_grade, marker_col) in enumerate(subjects):
        ry = subj_box.y + 54 + idx * 65
        row_rect = pygame.Rect(subj_box.x + 14, ry - 2, subj_box.width - 28, 56)
        row_bg = (247, 240, 218) if idx % 2 == 0 else (230, 218, 186)
        pygame.draw.rect(surface, row_bg, row_rect, border_radius=6)

        pygame.draw.circle(surface, marker_col, (row_rect.x + 16, row_rect.centery), 6)
        surface.blit(rc_body_bold.render(s_name, True, (28, 34, 42)), (row_rect.x + 32, row_rect.y + 15))
        surface.blit(rc_small_font.render(s_stat, True, (82, 70, 54)), (row_rect.x + 282, row_rect.y + 16))

        g_badge = pygame.Rect(row_rect.right - 74, row_rect.y + 6, 62, 44)
        g_col = (165, 42, 36) if s_grade in ("A+", "A") else ((34, 112, 68) if s_grade in ("C", "D") else (36, 76, 142))
        pygame.draw.rect(surface, (252, 248, 236), g_badge, border_radius=6)
        pygame.draw.rect(surface, g_col, g_badge, width=2, border_radius=6)
        g_surf = rc_grade_font.render(s_grade, True, g_col)
        surface.blit(g_surf, g_surf.get_rect(center=g_badge.center))

    perf_box = pygame.Rect(right_x, mid_top, right_w, mid_h)
    pygame.draw.rect(surface, (236, 226, 196), perf_box, border_radius=8)
    pygame.draw.rect(surface, (168, 146, 108), perf_box, width=2, border_radius=8)

    assess_title, assess_col, _ = get_monitor_assessment(annual_stats)
    surface.blit(rc_hdr_font.render("OVERALL PERFORMANCE", True, (36, 44, 54)), (perf_box.x + 18, perf_box.y + 10))
    pygame.draw.line(surface, (168, 146, 108), (perf_box.x + 16, perf_box.y + 40), (perf_box.right - 16, perf_box.y + 40), 2)

    surface.blit(rc_hdr_font.render(assess_title, True, assess_col), (perf_box.x + 18, perf_box.y + 46))

    earned_titles = get_earned_titles(annual_stats)
    if earned_titles:
        title_line = "Earned: " + ", ".join(earned_titles[:2])
        surface.blit(rc_small_font.render(title_line, True, (42, 74, 128)), (perf_box.x + 18, perf_box.y + 73))
        rec_top_y = perf_box.y + 100
    else:
        rec_top_y = perf_box.y + 78

    pygame.draw.line(surface, (192, 174, 138), (perf_box.x + 16, rec_top_y), (perf_box.right - 16, rec_top_y), 1)
    surface.blit(rc_small_bold.render("CAREER RECORDS", True, (36, 44, 54)), (perf_box.x + 18, rec_top_y + 6))

    fav_pen_str = get_favourite_pen_summary(annual_stats)
    best_perf_str = get_best_performer_summary(annual_stats)

    career_rows = [
        ("Best Flick", format_chalks(best_flick_c)),
        ("Total Distance", format_chalks(total_dist_c)),
        ("Favourite Pen", fav_pen_str),
        ("Best Performer", best_perf_str),
    ]
    for i, (c_lbl, c_val) in enumerate(career_rows):
        cy = rec_top_y + 30 + i * 33
        surface.blit(rc_small_font.render(c_lbl, True, (42, 48, 56)), (perf_box.x + 18, cy))
        v_s = rc_small_bold.render(c_val, True, (26, 32, 40))
        surface.blit(v_s, (perf_box.right - 18 - v_s.get_width(), cy))

    rem_box = pygame.Rect(sheet.x + 20, sheet.y + 474, sheet.width - 40, 122)
    pygame.draw.rect(surface, (236, 226, 196), rem_box, border_radius=8)
    pygame.draw.rect(surface, (168, 146, 108), rem_box, width=2, border_radius=8)

    surface.blit(rc_hdr_font.render("CLASS MONITOR REMARKS", True, (36, 44, 54)), (rem_box.x + 20, rem_box.y + 12))

    sig_rect = pygame.Rect(rem_box.right - 215, rem_box.y + 10, 195, 32)
    pygame.draw.rect(surface, (248, 242, 222), sig_rect, border_radius=5)
    pygame.draw.rect(surface, (130, 106, 72), sig_rect, width=1, border_radius=5)
    sig_s = rc_small_font.render("Signed: Class Monitor", True, (82, 64, 42))
    surface.blit(sig_s, sig_s.get_rect(center=sig_rect.center))

    _, _, assess_note = get_monitor_assessment(annual_stats)
    combined_remark = (
        f"“{assess_note}”"
        if mp == 0
        else f"“{assess_note}” ({format_chalks(total_dist_c)} logged across {mp} {'match' if mp == 1 else 'matches'})"
    )
    draw_wrapped_chalk_text(surface, combined_remark, rc_body_font, (28, 34, 42), rem_box.x + 20, rem_box.y + 48, rem_box.width - 40, line_height=28)


def draw_rules_board(surface, mouse_pos, active_tab, tab_rects, back_rect):
    board_inner = draw_board_frame(surface)
    chalk_white = (242, 244, 240)
    chalk_dim = (195, 205, 200)

    b_hov = back_rect.collidepoint(mouse_pos)
    draw_chalk_rect(surface, back_rect, (255, 225, 110) if b_hov else chalk_white, width=3 if b_hov else 2)
    b_lbl = chalk_pill_font.render("< BACK", True, (255, 225, 110) if b_hov else chalk_white)
    surface.blit(b_lbl, b_lbl.get_rect(center=back_rect.center))

    hdr = chalk_title_font.render("CLASS RULES", True, chalk_white)
    surface.blit(hdr, hdr.get_rect(center=(WIDTH // 2 + 40, 52)))

    tab_labels = ["MODES", "SURFACES", "PENS & CAPS"]
    tab_accents = [(145, 210, 255), (255, 225, 125), (155, 240, 185)]
    for i, t_lbl in enumerate(tab_labels):
        tr = tab_rects[i]
        sel = (active_tab == i)
        hov = tr.collidepoint(mouse_pos)
        acc = tab_accents[i]
        if sel or hov:
            hl = pygame.Surface((tr.width, tr.height), pygame.SRCALPHA)
            hl.fill((255, 255, 255, 26 if sel else 12))
            surface.blit(hl, tr.topleft)
        draw_chalk_rect(surface, tr, acc if sel else (chalk_white if hov else chalk_dim), width=3 if sel else 2)
        ts = chalk_pill_font.render(t_lbl, True, acc if sel else chalk_white)
        surface.blit(ts, ts.get_rect(center=tr.center))

    content_top = 152
    content_h = board_inner.bottom - content_top - 12

    if active_tab == 0:
        col_w = (board_inner.width - 64) // 3
        for idx, m in enumerate(MODES):
            cx = board_inner.x + 16 + idx * (col_w + 16)
            box = pygame.Rect(cx, content_top, col_w, content_h)
            draw_chalk_rect(surface, box, m["chalk_accent"], width=2)
            surface.blit(chalk_rules_hdr.render(m["title"], True, chalk_white), (box.x + 14, box.y + 14))
            surface.blit(chalk_rules_sub.render(m["tag"], True, m["chalk_accent"]), (box.x + 14, box.y + 44))
            pygame.draw.line(surface, chalk_dim, (box.x + 12, box.y + 72), (box.right - 12, box.y + 72), 1)
            yy = box.y + 84
            for ln in m["desc"]:
                used = draw_wrapped_chalk_text(surface, ln, chalk_rules_body, chalk_white, box.x + 14, yy, box.width - 28, line_height=28)
                yy += used + 12

    elif active_tab == 1:
        pair_w = (board_inner.width - 48) // 2
        pair_h = (content_h - 16) // 2
        for idx, sf in enumerate(SURFACES):
            r_idx = idx // 2
            c_idx = idx % 2
            sx = board_inner.x + 16 + c_idx * (pair_w + 16)
            sy = content_top + r_idx * (pair_h + 16)
            box = pygame.Rect(sx, sy, pair_w, pair_h)
            draw_chalk_rect(surface, box, chalk_dim, width=2)

            swatch = pygame.Rect(box.x + 14, box.y + 16, 66, 46)
            pygame.draw.rect(surface, sf["desk_color"], swatch, border_radius=6)
            pygame.draw.rect(surface, sf["border_color"], swatch, width=3, border_radius=6)

            surface.blit(chalk_rules_hdr.render(sf["name"], True, chalk_white), (box.x + 92, box.y + 14))
            surface.blit(chalk_rules_sub.render(sf["tagline"], True, (255, 225, 125)), (box.x + 92, box.y + 42))
            draw_wrapped_chalk_text(surface, sf["desc"], chalk_rules_body, chalk_white, box.x + 14, box.y + 74, box.width - 28, line_height=26)

    else:
        row_h = content_h // 4
        for idx, sp in enumerate(ALL_ITEMS):
            r_col = idx // 4
            r_row = idx % 4
            col_w = (board_inner.width - 48) // 2
            rx = board_inner.x + 16 + r_col * (col_w + 16)
            ry = content_top + r_row * row_h
            box = pygame.Rect(rx, ry + 2, col_w, row_h - 5)
            draw_chalk_rect(surface, box, chalk_dim, width=1)

            ps = render_pen_surface(sp, (90, 165, 245), (185, 220, 255), scale=0.62, cap_on=True)
            surface.blit(ps, ps.get_rect(center=(box.x + 62, box.centery)))

            title_line = f"{sp['name']} ({sp['subtitle']})"
            surface.blit(chalk_rules_sub.render(title_line, True, chalk_white), (box.x + 124, box.y + 5))
            surface.blit(chalk_rules_sub.render(f"{sp['strength']} | {sp['weakness']}", True, (145, 210, 255)), (box.x + 124, box.y + 27))

            if sp.get("has_cap", False):
                surface.blit(chalk_rules_sub.render(f"Cap Off +: {sp['cap_off_gain']}", True, (155, 240, 185)), (box.x + 124, box.y + 49))
                surface.blit(chalk_rules_sub.render(f"Cap Off -: {sp['cap_off_loss']}", True, (255, 165, 150)), (box.x + 124, box.y + 70))
            else:
                surface.blit(chalk_rules_sub.render("Free Play Special Item (No Cap)", True, (255, 225, 125)), (box.x + 124, box.y + 50))


def draw_desk(surface, surf_spec, trails):
    pygame.draw.rect(surface, (14, 16, 22), DESK_RECT.move(10, 14), border_radius=12)
    pygame.draw.rect(surface, surf_spec["desk_color"], DESK_RECT, border_radius=12)

    sid = surf_spec["id"]
    if sid in ("fresh", "worn", "angled"):
        for gy in range(DESK_RECT.top + 36, DESK_RECT.bottom - 16, 54):
            pygame.draw.line(surface, surf_spec["grain_color"], (DESK_RECT.left + 12, gy), (DESK_RECT.right - 12, gy), 2)
            pygame.draw.line(surface, _shade_color(surf_spec["desk_color"], 18), (DESK_RECT.left + 12, gy + 2), (DESK_RECT.right - 12, gy + 2), 1)

    if sid == "fresh":
        for px in (DESK_RECT.left + 215, DESK_RECT.left + 430, DESK_RECT.left + 645):
            pygame.draw.line(surface, _shade_color(surf_spec["desk_color"], -24), (px, DESK_RECT.top + 8), (px, DESK_RECT.bottom - 8), 2)
        pygame.draw.line(surface, _shade_color(surf_spec["desk_color"], 30), (DESK_RECT.left + 10, DESK_RECT.top + 6), (DESK_RECT.right - 10, DESK_RECT.top + 6), 3)

    elif sid == "laminated":
        gloss = pygame.Surface((DESK_RECT.width, DESK_RECT.height), pygame.SRCALPHA)
        pygame.draw.polygon(gloss, (255, 255, 255, 18), [(65, 10), (245, 10), (145, DESK_RECT.height - 10), (25, DESK_RECT.height - 10)])
        pygame.draw.polygon(gloss, (255, 255, 255, 11), [(285, 10), (355, 10), (255, DESK_RECT.height - 10), (185, DESK_RECT.height - 10)])
        surface.blit(gloss, DESK_RECT.topleft)
        pygame.draw.line(surface, (118, 146, 170), (DESK_RECT.left + 10, DESK_RECT.top + 6), (DESK_RECT.right - 10, DESK_RECT.top + 6), 2)

    elif sid == "worn":
        for h in WORN_HAZARDS:
            if h["kind"] == "deadzone":
                draw_rotated_ellipse(surface, (92, 66, 44), (66, 46, 28), h["pos"], h["rx"], h["ry"], h["angle"])
                draw_rotated_ellipse(surface, (76, 54, 35), None, h["pos"], int(h["rx"] * 0.72), int(h["ry"] * 0.72), h["angle"])
                dz_lbl = small_font.render("DEAD ZONE", True, (168, 136, 102))
                surface.blit(dz_lbl, dz_lbl.get_rect(center=h["pos"]))
            elif h["kind"] == "streak":
                draw_rotated_ellipse(surface, (122, 92, 62), (102, 74, 48), h["pos"], h["rx"], h["ry"], h["angle"])
            else:
                draw_rotated_ellipse(surface, (136, 104, 72), (114, 84, 56), h["pos"], h["rx"], h["ry"], h["angle"])

    elif sid == "angled":
        tilt_overlay = pygame.Surface((DESK_RECT.width, DESK_RECT.height), pygame.SRCALPHA)
        pygame.draw.rect(tilt_overlay, (0, 0, 0, 26), (0, DESK_RECT.height - 70, DESK_RECT.width, 70))
        surface.blit(tilt_overlay, DESK_RECT.topleft)
        for cx in (DESK_RECT.left + 140, DESK_RECT.centerx, DESK_RECT.right - 140):
            for cy in (DESK_RECT.top + 95, DESK_RECT.centery, DESK_RECT.bottom - 95):
                pygame.draw.lines(surface, (146, 106, 68), False, [(cx - 16, cy - 7), (cx, cy + 8), (cx + 16, cy - 7)], 3)

    for dot in trails:
        pygame.draw.circle(surface, (244, 246, 250), (int(dot[0]), int(dot[1])), 4)

    pygame.draw.rect(surface, surf_spec["border_color"], DESK_RECT, width=7, border_radius=12)
    pygame.draw.rect(surface, _shade_color(surf_spec["border_color"], 32), DESK_RECT.inflate(-10, -10), width=2, border_radius=9)


def draw_pencil_boxes(surface, mouse_pos, picking_player, open_box_player_idx):
    hovered_spec = None
    is_fp = (game_mode == "freeplay")

    for p_idx, theme in [(0, P1_THEME), (1, P2_THEME)]:
        box = get_box_rect(p_idx)
        is_picker = (picking_player == p_idx)
        is_open = (open_box_player_idx == p_idx)
        p_name = "Player 1" if p_idx == 0 else get_p2_name()

        if is_fp:
            needed = (best_of_target // 2) + 1
            hdr_txt = f"{p_name} • Wins: {series_wins[p_idx]}/{needed}"
        else:
            hdr_txt = f"{p_name} • Pens: {len(alive_pens[p_idx])}/4"
        hdr_s = med_font.render(hdr_txt, True, theme["accent"])
        if p_idx == 0:
            surface.blit(hdr_s, (box.x, 14))
        else:
            surface.blit(hdr_s, (box.right - hdr_s.get_width(), 14))

        pygame.draw.rect(surface, theme["box_bg"], box, border_radius=10)
        border_c = (255, 235, 110) if (is_picker or is_open) else theme["primary"]
        pygame.draw.rect(surface, border_c, box, width=3 if is_picker else 2, border_radius=10)

        clasp_x = box.right - 16 if p_idx == 0 else box.x + 8
        pygame.draw.rect(surface, (210, 215, 225), (clasp_x, box.centery - 7, 8, 14), border_radius=2)

        lbl_str = "TAP TO OPEN" if (is_picker and not is_open) else ("PICK ITEM" if is_open else "PENCIL BOX")
        lbl_x = box.x + 12 if p_idx == 0 else box.x + 24
        lbl_s = med_font.render(lbl_str, True, (255, 245, 180) if is_picker else (225, 230, 240))
        surface.blit(lbl_s, (lbl_x, box.y + 10))

        for pip_i in range(4):
            alive = pip_i in alive_pens[p_idx]
            px = lbl_x + pip_i * 30
            py = box.y + 42
            pip_col = theme["accent"] if alive else (75, 80, 92)
            pygame.draw.rect(surface, pip_col, (px, py, 22, 10), border_radius=3)

        if is_open:
            tray = get_dropdown_tray_rect(p_idx, is_fp)
            pygame.draw.rect(surface, (24, 27, 35), tray, border_radius=12)
            pygame.draw.rect(surface, theme["primary"], tray, width=3, border_radius=12)

            if is_fp:
                col_w = (tray.width - 18) // 2
                c1_lbl = small_font.render("PENS", True, (165, 175, 195))
                c2_lbl = small_font.render("SPECIAL ITEMS", True, (255, 220, 110))
                surface.blit(c1_lbl, c1_lbl.get_rect(center=(tray.x + 6 + col_w // 2, tray.y + 15)))
                surface.blit(c2_lbl, c2_lbl.get_rect(center=(tray.x + 12 + col_w + col_w // 2, tray.y + 15)))

            available_items = ALL_ITEMS if is_fp else CORE_PENS
            for item_i, spec in enumerate(available_items):
                slot = get_dropdown_slot_rect(p_idx, item_i, is_fp)
                is_alive = is_fp or (item_i in alive_pens[p_idx])
                s_hover = is_alive and slot.collidepoint(mouse_pos)

                slot_bg = (58, 65, 82) if s_hover else ((40, 44, 56) if is_alive else (30, 32, 39))
                pygame.draw.rect(surface, slot_bg, slot, border_radius=8)
                if s_hover:
                    pygame.draw.rect(surface, (255, 235, 110), slot, width=2, border_radius=8)

                if is_alive:
                    p_surf = render_pen_surface(spec, theme["primary"], theme["accent"], scale=0.80, cap_on=True)
                    surface.blit(p_surf, p_surf.get_rect(center=(slot.centerx, slot.y + 22)))
                    n_s = small_font.render(spec["name"], True, (240, 244, 250))
                    surface.blit(n_s, n_s.get_rect(center=(slot.centerx, slot.bottom - 14)))
                    if s_hover:
                        hovered_spec = spec
                else:
                    p_surf = render_pen_surface(spec, (80, 84, 94), (105, 110, 120), scale=0.78, cap_on=True)
                    surface.blit(p_surf, p_surf.get_rect(center=(slot.centerx, slot.y + 22)))
                    n_s = small_font.render(f"{spec['name']} (OUT)", True, (130, 110, 115))
                    surface.blit(n_s, n_s.get_rect(center=(slot.centerx, slot.bottom - 14)))

    return hovered_spec


def draw_touch_button(surface, rect, text, bg_color, border_color, text_color=(245, 245, 250)):
    pygame.draw.rect(surface, bg_color, rect, border_radius=10)
    pygame.draw.rect(surface, border_color, rect, width=2, border_radius=10)
    lbl = med_font.render(text, True, text_color)
    surface.blit(lbl, lbl.get_rect(center=rect.center))


def build_class_monitor_remark(p1_won, is_draw):
    total_flicks = term_stats[0]["flicks"] + term_stats[1]["flicks"]
    p1_flicks = term_stats[0]["flicks"]
    p2_flicks = term_stats[1]["flicks"]
    p2_name = get_p2_name()

    if is_draw:
        return "Class Monitor: Nobody won and everyone wasted desk space. Classic."
    if p1_won and opponent_mode == "backbencher":
        return "Class Monitor: You still can't beat me"
    if p1_won and opponent_mode == "topper":
        return "Class Monitor: You beat the topper. 'Great job'"
    if p1_won and opponent_mode == "regular" and p1_flicks >= 8:
        return "Class Monitor: Yawn!!!! Sorry i didn't pay attention"
    if opponent_mode == "2p" and total_flicks >= 18:
        return "Class Monitor: Yawn!!!! Sorry i didn't pay attention"
    if total_flicks <= 6:
        return "Class Monitor: You made sure to end it before the teacher came"
    if total_flicks >= 14 or abs(p1_flicks - p2_flicks) <= 2:
        return "Class Monitor: Free periods are meant for this type of shit."
    return f"Class Monitor: {p2_name} saw that flick coming from the back row."


def finalize_match_records(winner_text):
    global match_recorded, class_monitor_note, match_score_line
    if match_recorded:
        return
    match_recorded = True

    p2_lbl = get_p2_name()
    is_draw = "Draw" in winner_text
    p1_won = (not is_draw) and winner_text.startswith("Player 1")

    if game_mode == "freeplay":
        match_score_line = f"Player 1  {series_wins[0]} – {series_wins[1]}  {p2_lbl}"
    else:
        p1_rem = len(alive_pens[0])
        p2_rem = len(alive_pens[1])
        match_score_line = f"Player 1 ({p1_rem} left)  vs  {p2_lbl} ({p2_rem} left)"

    class_monitor_note = build_class_monitor_remark(p1_won, is_draw)

    annual_stats["matches_played"] += 1
    if p1_won:
        annual_stats["matches_won"] += 1
    annual_stats["flicks"] += term_stats[0]["flicks"]
    annual_stats["contacts"] += term_stats[0]["contacts"]
    annual_stats["ring_outs_forced"] += term_stats[0]["ring_outs_forced"]
    annual_stats["self_ring_outs"] += term_stats[0]["self_ring_outs"]
    annual_stats["cap_toggles"] += term_stats[0]["cap_toggles"]

    p1_best_c = term_stats[0]["best_flick_px"] / CHALK_UNIT_PX
    p1_tot_c = term_stats[0]["dist_px"] / CHALK_UNIT_PX
    if p1_best_c > annual_stats["best_flick_chalks"]:
        annual_stats["best_flick_chalks"] = round(p1_best_c, 2)
    annual_stats["total_dist_chalks"] = round(annual_stats.get("total_dist_chalks", 0.0) + p1_tot_c, 2)

    pen_rounds_map = annual_stats.setdefault("pen_rounds", {})
    pen_flicks_map = annual_stats.setdefault("pen_flicks", {})
    pen_kos_map = annual_stats.setdefault("pen_kos", {})
    pen_wins_map = annual_stats.setdefault("pen_wins", {})

    for pid, r_cnt in pen_round_session.items():
        pen_rounds_map[pid] = pen_rounds_map.get(pid, 0) + r_cnt
    for pid, f_cnt in pen_flick_session.items():
        pen_flicks_map[pid] = pen_flicks_map.get(pid, 0) + f_cnt
    for pid, k_cnt in pen_ko_session.items():
        pen_kos_map[pid] = pen_kos_map.get(pid, 0) + k_cnt
    for pid, w_cnt in pen_win_session.items():
        pen_wins_map[pid] = pen_wins_map.get(pid, 0) + w_cnt

    save_annual_stats(annual_stats)


def draw_term_report_card(surface):
    surface.fill(FLOOR_COLOR)
    p2_lbl = get_p2_name()

    card = pygame.Rect(140, 22, WIDTH - 280, HEIGHT - 92)
    pygame.draw.rect(surface, (33, 44, 41), card, border_radius=14)
    pygame.draw.rect(surface, (225, 190, 95), card, width=3, border_radius=14)

    title_s = big_font.render("TERM REPORT CARD", True, (255, 225, 110))
    surface.blit(title_s, title_s.get_rect(center=(card.centerx, card.y + 30)))

    sc_s = font.render(match_score_line, True, (245, 248, 252))
    surface.blit(sc_s, sc_s.get_rect(center=(card.centerx, card.y + 66)))

    win_s = med_font.render(match_winner or "", True, (155, 240, 185))
    surface.blit(win_s, win_s.get_rect(center=(card.centerx, card.y + 96)))

    pygame.draw.line(surface, (95, 115, 110), (card.x + 28, card.y + 116), (card.right - 28, card.y + 116), 2)

    col_p1_x = card.x + 170
    col_p2_x = card.right - 170
    surface.blit(med_font.render("PLAYER 1", True, P1_THEME["accent"]), med_font.render("PLAYER 1", True, P1_THEME["accent"]).get_rect(center=(col_p1_x, card.y + 138)))
    surface.blit(med_font.render(p2_lbl.upper(), True, P2_THEME["accent"]), med_font.render(p2_lbl.upper(), True, P2_THEME["accent"]).get_rect(center=(col_p2_x, card.y + 138)))

    p1_best_str = format_chalks(term_stats[0]["best_flick_px"] / CHALK_UNIT_PX)
    p2_best_str = format_chalks(term_stats[1]["best_flick_px"] / CHALK_UNIT_PX)
    p1_dist_str = format_chalks(term_stats[0]["dist_px"] / CHALK_UNIT_PX)
    p2_dist_str = format_chalks(term_stats[1]["dist_px"] / CHALK_UNIT_PX)

    stat_rows = [
        ("FLICKS", term_stats[0]["flicks"], term_stats[1]["flicks"]),
        ("CONTACTS", term_stats[0]["contacts"], term_stats[1]["contacts"]),
        ("RING-OUTS", term_stats[0]["ring_outs_forced"], term_stats[1]["ring_outs_forced"]),
        ("BEST FLICK", p1_best_str, p2_best_str),
        ("TOTAL DISTANCE", p1_dist_str, p2_dist_str),
    ]

    row_start_y = card.y + 166
    row_step = 42
    for idx, (label, v1, v2) in enumerate(stat_rows):
        ry = row_start_y + idx * row_step
        stripe = pygame.Rect(card.x + 36, ry - 4, card.width - 72, 34)
        if idx % 2 == 0:
            pygame.draw.rect(surface, (42, 55, 51), stripe, border_radius=6)

        lbl_s = med_font.render(label, True, (210, 220, 215))
        surface.blit(lbl_s, lbl_s.get_rect(center=(card.centerx, ry + 13)))

        n1_s = font.render(str(v1), True, (255, 255, 255))
        n2_s = font.render(str(v2), True, (255, 255, 255))
        surface.blit(n1_s, n1_s.get_rect(center=(col_p1_x, ry + 13)))
        surface.blit(n2_s, n2_s.get_rect(center=(col_p2_x, ry + 13)))

    pygame.draw.line(surface, (95, 115, 110), (card.x + 28, card.bottom - 62), (card.right - 28, card.bottom - 62), 2)

    cm_s = med_font.render(class_monitor_note, True, (255, 225, 125))
    surface.blit(cm_s, cm_s.get_rect(center=(card.centerx, card.bottom - 32)))

    draw_touch_button(surface, REPLAY_BTN_RECT, "PLAY AGAIN", (46, 155, 98), (110, 230, 160))
    draw_touch_button(surface, END_MENU_BTN_RECT, "MAIN MENU", CARD_BG, (130, 140, 160))


screen_state = "MENU"
game_mode = "freeplay"
opponent_mode = "2p"
selected_surface_idx = 0
best_of_target = 3
series_wins = [0, 0]

wipe_active = False
wipe_progress = 0.0
wipe_speed = 1.35
wipe_target_state = None
wipe_dust = []

rules_active_tab = 0

alive_pens = [[0, 1, 2, 3], [0, 1, 2, 3]]
selected_idx = [None, None]
select_queue = []
open_box_player = None
koth_holder = None

pens = []
chalk_trails = []
turn = 0
dragging = False
grab_local = Vec2(0, 0)

cpu_think_timer = 0
cpu_planned_shot = None

falling_timer = 0
out_flags = [False, False]
round_banner = None
match_winner = None
match_recorded = False
match_score_line = ""
class_monitor_note = ""

term_stats = {
    0: {"flicks": 0, "contacts": 0, "ring_outs_forced": 0, "self_ring_outs": 0, "cap_toggles": 0, "best_flick_px": 0.0, "dist_px": 0.0},
    1: {"flicks": 0, "contacts": 0, "ring_outs_forced": 0, "self_ring_outs": 0, "cap_toggles": 0, "best_flick_px": 0.0, "dist_px": 0.0},
}
active_flick_dist = {0: 0.0, 1: 0.0}

pen_round_session = {}
pen_flick_session = {}
pen_ko_session = {}
pen_win_session = {}

shot_count_in_round = 0
pen_touched_this_shot = False
active_boost_player = None
boost_notice = ""


def _duster_path_pos(t):
    y = 135.0 + t * 350.0
    x = WIDTH * 0.5 + math.sin(t * math.pi * 3.0) * (WIDTH * 0.34)
    angle = math.cos(t * math.pi * 3.0) * -14.0
    return x, y, angle


def start_duster_wipe(target_state):
    global wipe_active, wipe_progress, wipe_target_state, wipe_dust
    wipe_active = True
    wipe_progress = 0.0
    wipe_target_state = target_state
    wipe_dust = []


def update_duster_wipe(dt):
    global wipe_active, wipe_progress, screen_state, wipe_dust
    if not wipe_active:
        return

    wipe_progress += wipe_speed * dt
    t = min(1.0, wipe_progress)
    d_x, d_y, _ = _duster_path_pos(t)

    for _ in range(4):
        wipe_dust.append([
            d_x + random.uniform(-38, 38),
            d_y + random.uniform(-12, 14),
            random.uniform(-18, 18),
            random.uniform(22, 58),
            random.uniform(0.45, 0.85),
            random.uniform(3, 6.5),
        ])

    for p in wipe_dust:
        p[0] += p[2] * dt
        p[1] += p[3] * dt
        p[4] -= dt
    wipe_dust = [p for p in wipe_dust if p[4] > 0]

    if wipe_progress >= 0.50 and screen_state != wipe_target_state:
        screen_state = wipe_target_state

    if wipe_progress >= 1.0:
        wipe_active = False
        wipe_progress = 0.0
        wipe_dust = []
        screen_state = wipe_target_state


def draw_duster_overlay(surface):
    if not wipe_active:
        return
    t = min(1.0, wipe_progress)
    d_x, d_y, tilt = _duster_path_pos(t)

    trail_w, trail_h = 150, 68
    haze = pygame.Surface((trail_w, trail_h), pygame.SRCALPHA)
    pygame.draw.ellipse(haze, (238, 242, 240, 34), (0, 0, trail_w, trail_h))
    surface.blit(haze, (int(d_x - trail_w // 2), int(d_y - trail_h // 2)))

    for p in wipe_dust:
        alpha = max(0, min(195, int((p[4] / 0.85) * 195)))
        r = max(2, int(p[5]))
        ds = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
        pygame.draw.circle(ds, (238, 242, 240, alpha), (r, r), r)
        surface.blit(ds, (int(p[0] - r), int(p[1] - r)))

    draw_duster_prop(surface, (int(d_x), int(d_y)), angle_deg=tilt)


def is_cpu_turn():
    return opponent_mode != "2p" and turn == 1


def enter_mode_setup(mode_id):
    global game_mode, selected_surface_idx, best_of_target, screen_state
    game_mode = mode_id
    selected_surface_idx = 0
    best_of_target = 3
    screen_state = "SETUP"


def begin_match():
    global alive_pens, selected_idx, select_queue, open_box_player, koth_holder
    global series_wins, round_banner, match_winner, match_recorded, match_score_line, class_monitor_note
    global pens, chalk_trails, active_boost_player, boost_notice, screen_state
    global WORN_HAZARDS, falling_timer, out_flags, cpu_think_timer, cpu_planned_shot, term_stats, active_flick_dist
    global pen_round_session, pen_flick_session, pen_ko_session, pen_win_session
    WORN_HAZARDS = generate_worn_hazards()
    alive_pens = [[0, 1, 2, 3], [0, 1, 2, 3]]
    selected_idx = [None, None]
    select_queue = [0, 1]
    open_box_player = None
    koth_holder = None
    series_wins = [0, 0]
    round_banner = None
    match_winner = None
    match_recorded = False
    match_score_line = ""
    class_monitor_note = ""
    term_stats = {
        0: {"flicks": 0, "contacts": 0, "ring_outs_forced": 0, "self_ring_outs": 0, "cap_toggles": 0, "best_flick_px": 0.0, "dist_px": 0.0},
        1: {"flicks": 0, "contacts": 0, "ring_outs_forced": 0, "self_ring_outs": 0, "cap_toggles": 0, "best_flick_px": 0.0, "dist_px": 0.0},
    }
    active_flick_dist = {0: 0.0, 1: 0.0}
    pen_round_session = {}
    pen_flick_session = {}
    pen_ko_session = {}
    pen_win_session = {}
    pens = []
    chalk_trails = []
    falling_timer = 0
    out_flags = [False, False]
    active_boost_player = None
    boost_notice = ""
    cpu_think_timer = 0
    cpu_planned_shot = None
    screen_state = "SELECT"


def launch_round():
    global pens, chalk_trails, turn, dragging, round_banner, screen_state
    global shot_count_in_round, pen_touched_this_shot, active_boost_player, boost_notice
    global open_box_player, falling_timer, out_flags, cpu_think_timer, cpu_planned_shot, active_flick_dist

    p1_spec = ALL_ITEMS[selected_idx[0]]
    p2_spec = ALL_ITEMS[selected_idx[1]]

    p1_id = p1_spec["id"]
    pen_round_session[p1_id] = pen_round_session.get(p1_id, 0) + 1

    if game_mode == "knockout" and koth_holder is not None:
        w_idx = koth_holder["player"]
        loser_spec = p2_spec if w_idx == 0 else p1_spec
        pens = setup_koth_round(w_idx, koth_holder, loser_spec)
        turn = 1 - w_idx
    else:
        pens = setup_fresh_round(p1_spec, p2_spec)
        turn = 0

    chalk_trails = []
    active_flick_dist = {0: 0.0, 1: 0.0}
    shot_count_in_round = 0
    pen_touched_this_shot = False
    active_boost_player = None
    boost_notice = ""
    open_box_player = None
    dragging = False
    round_banner = None
    falling_timer = 0
    out_flags = [False, False]
    cpu_think_timer = 0
    cpu_planned_shot = None
    screen_state = "PLAY"


def handle_pen_pick(item_idx):
    global select_queue, open_box_player
    if not select_queue:
        return
    picker = select_queue[0]
    is_fp = (game_mode == "freeplay")
    max_items = len(ALL_ITEMS) if is_fp else len(CORE_PENS)
    if item_idx < 0 or item_idx >= max_items:
        return
    if not is_fp and item_idx not in alive_pens[picker]:
        return

    selected_idx[picker] = item_idx
    select_queue.pop(0)
    open_box_player = None

    if select_queue and select_queue[0] == 1 and opponent_mode != "2p":
        cpu_idx = cpu_choose_item()
        selected_idx[1] = cpu_idx
        select_queue.pop(0)

    if not select_queue:
        launch_round()


def resolve_round_outcome():
    global koth_holder, match_winner, round_banner, select_queue, open_box_player, screen_state
    p1_out, p2_out = out_flags
    open_box_player = None
    p2_lbl = get_p2_name()
    p1_pid = pens[0]["spec"]["id"]

    if p1_out:
        term_stats[0]["self_ring_outs"] += 1
        term_stats[1]["ring_outs_forced"] += 1
    if p2_out:
        term_stats[1]["self_ring_outs"] += 1
        term_stats[0]["ring_outs_forced"] += 1
        pen_ko_session[p1_pid] = pen_ko_session.get(p1_pid, 0) + 1

    if p1_out and p2_out:
        if game_mode == "freeplay":
            round_banner = "Double Ring-Out! Round Draw!"
            select_queue = [0, 1]
            screen_state = "SELECT"
        else:
            for idx in (0, 1):
                lost_idx = selected_idx[idx]
                if lost_idx in alive_pens[idx]:
                    alive_pens[idx].remove(lost_idx)

            koth_holder = None
            p1_left = len(alive_pens[0])
            p2_left = len(alive_pens[1])

            if p1_left == 0 and p2_left == 0:
                match_winner = "Match Draw! Both Players Lost All 4 Pens!"
            elif p1_left == 0:
                match_winner = f"{p2_lbl} Wins the Match! (P1 Out of Pens)"
            elif p2_left == 0:
                match_winner = f"Player 1 Wins the Match! ({p2_lbl} Out of Pens)"
            else:
                round_banner = f"Double KO! Both Pens Eliminated ({p1_left} vs {p2_left} left)"
                select_queue = [0, 1]
                screen_state = "SELECT"
        if match_winner:
            finalize_match_records(match_winner)
        return

    w_idx = 1 if p1_out else 0
    l_idx = 1 - w_idx
    if w_idx == 0:
        pen_win_session[p1_pid] = pen_win_session.get(p1_pid, 0) + 1

    if game_mode == "freeplay":
        series_wins[w_idx] += 1
        needed = (best_of_target // 2) + 1
        w_label = "Player 1" if w_idx == 0 else p2_lbl
        if series_wins[w_idx] >= needed:
            match_winner = f"{w_label} Wins Best-of-{best_of_target} ({series_wins[0]}–{series_wins[1]})!"
            finalize_match_records(match_winner)
        else:
            round_banner = f"{pens[w_idx]['name']} Won Round ({series_wins[0]}–{series_wins[1]})"
            select_queue = [0, 1]
            screen_state = "SELECT"
    else:
        lost_pen_idx = selected_idx[l_idx]
        if lost_pen_idx in alive_pens[l_idx]:
            alive_pens[l_idx].remove(lost_pen_idx)

        w_body = pens[w_idx]["body"]
        koth_holder = {
            "player": w_idx,
            "pos": (w_body.position.x, w_body.position.y),
            "angle": w_body.angle,
            "spec": pens[w_idx]["spec"],
            "cap_on": pens[w_idx]["cap_on"]
        }

        if len(alive_pens[l_idx]) == 0:
            w_label = "Player 1" if w_idx == 0 else p2_lbl
            match_winner = f"{w_label} Wins the Match! (All 4 Pens Eliminated)"
            finalize_match_records(match_winner)
        else:
            rem = len(alive_pens[l_idx])
            l_label = "Player 1" if l_idx == 0 else p2_lbl
            round_banner = f"{pens[w_idx]['name']} Won Round! ({l_label}: {rem} pen{'s' if rem > 1 else ''} left)"
            if game_mode == "knockout":
                if l_idx == 1 and opponent_mode != "2p":
                    selected_idx[1] = cpu_choose_item()
                    launch_round()
                    return
                select_queue = [l_idx]
            else:
                select_queue = [0, 1]
            screen_state = "SELECT"


MODE_W, MODE_H = 370, 290
MODE_GAP = 24
MODE_START_X = (WIDTH - (MODE_W * 3 + MODE_GAP * 2)) // 2
MODE_RECTS = [pygame.Rect(MODE_START_X + i * (MODE_W + MODE_GAP), 152, MODE_W, MODE_H) for i in range(3)]

OPP_W, OPP_H = 220, 62
OPP_GAP = 16
OPP_START_X = (WIDTH - (OPP_W * 4 + OPP_GAP * 3)) // 2 + 52
OPP_RECTS = [pygame.Rect(OPP_START_X + i * (OPP_W + OPP_GAP), 516, OPP_W, OPP_H) for i in range(4)]

REPORT_SLIP_RECT = pygame.Rect(WIDTH // 2 + 40, 24, 240, 110)
RULES_BTN_RECT = pygame.Rect(WIDTH - 246, 30, 196, 46)

REPORT_BACK_RECT = pygame.Rect(WIDTH - 244, 24, 146, 44)
RULES_BACK_RECT = pygame.Rect(44, 30, 134, 46)
TAB_W, TAB_H = 250, 44
TAB_GAP = 24
TAB_START_X = (WIDTH - (TAB_W * 3 + TAB_GAP * 2)) // 2
RULES_TAB_RECTS = [pygame.Rect(TAB_START_X + i * (TAB_W + TAB_GAP), 98, TAB_W, TAB_H) for i in range(3)]

SURF_W, SURF_H = 275, 195
SURF_GAP = 24
SURF_START_X = (WIDTH - (SURF_W * 4 + SURF_GAP * 3)) // 2
SURF_RECTS = [pygame.Rect(SURF_START_X + i * (SURF_W + SURF_GAP), 165, SURF_W, SURF_H) for i in range(4)]

BO_W, BO_H = 140, 56
BO_GAP = 22
BO_START_X = (WIDTH - (BO_W * 5 + BO_GAP * 4)) // 2
BO_RECTS = [pygame.Rect(BO_START_X + i * (BO_W + BO_GAP), 425, BO_W, BO_H) for i in range(5)]

START_BTN_RECT = pygame.Rect(WIDTH // 2 - 175, 525, 350, 64)


def main():
    global screen_state, opponent_mode, selected_surface_idx, best_of_target, rules_active_tab
    global open_box_player, dragging, grab_local, falling_timer, active_boost_player
    global boost_notice, cpu_think_timer, cpu_planned_shot, pen_touched_this_shot

    saw_finger_event = False
    mouse_pos = (WIDTH // 2, HEIGHT // 2)
    running = True
    while running:
        dt_frame = clock.tick(60) / 1000.0
        if not saw_finger_event:
            mouse_pos = to_virtual_pos(pygame.mouse.get_pos())

        update_duster_wipe(dt_frame)

        for event in pygame.event.get():
            if event.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                saw_finger_event = True
                ev_pos = (int(event.x * WIDTH), int(event.y * HEIGHT))
                mouse_pos = ev_pos
                is_press = (event.type == pygame.FINGERDOWN)
                is_release = (event.type == pygame.FINGERUP)
            elif event.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                if saw_finger_event:
                    continue
                ev_pos = to_virtual_pos(event.pos)
                mouse_pos = ev_pos
                is_press = (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1)
                is_release = (event.type == pygame.MOUSEBUTTONUP and event.button == 1)
            else:
                ev_pos = mouse_pos
                is_press = False
                is_release = False

            if event.type == pygame.QUIT:
                running = False

            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                screen_state = "MENU"
                dragging = False

            elif wipe_active:
                continue

            elif screen_state == "MENU":
                if is_press:
                    if REPORT_SLIP_RECT.collidepoint(ev_pos):
                        screen_state = "STUDENT_REPORT"
                    elif RULES_BTN_RECT.collidepoint(ev_pos):
                        rules_active_tab = 0
                        start_duster_wipe("RULES")
                    else:
                        for i, r in enumerate(OPP_RECTS):
                            if r.collidepoint(ev_pos):
                                opponent_mode = OPPONENT_OPTIONS[i]["id"]
                        for i, rect in enumerate(MODE_RECTS):
                            if rect.collidepoint(ev_pos):
                                enter_mode_setup(MODES[i]["id"])
                                break

            elif screen_state == "STUDENT_REPORT":
                if is_press and REPORT_BACK_RECT.collidepoint(ev_pos):
                    screen_state = "MENU"

            elif screen_state == "RULES":
                if is_press:
                    if RULES_BACK_RECT.collidepoint(ev_pos):
                        start_duster_wipe("MENU")
                    else:
                        for i, tr in enumerate(RULES_TAB_RECTS):
                            if tr.collidepoint(ev_pos):
                                rules_active_tab = i
                                break

            elif screen_state == "SETUP":
                if is_press:
                    if SETUP_BACK_RECT.collidepoint(ev_pos):
                        screen_state = "MENU"
                    for i, r in enumerate(SURF_RECTS):
                        if r.collidepoint(ev_pos):
                            selected_surface_idx = i
                    if game_mode == "freeplay":
                        for i, r in enumerate(BO_RECTS):
                            if r.collidepoint(ev_pos):
                                best_of_target = SERIES_OPTIONS[i]
                    if START_BTN_RECT.collidepoint(ev_pos):
                        begin_match()

            elif screen_state == "SELECT":
                picker = select_queue[0]
                if picker == 1 and opponent_mode != "2p":
                    continue
                is_fp = (game_mode == "freeplay")
                max_items = len(ALL_ITEMS) if is_fp else len(CORE_PENS)
                if is_press:
                    if MENU_BTN_RECT.collidepoint(ev_pos):
                        screen_state = "MENU"
                    elif get_box_rect(picker).collidepoint(ev_pos):
                        open_box_player = None if open_box_player == picker else picker
                    elif open_box_player == picker:
                        for item_i in range(max_items):
                            if get_dropdown_slot_rect(picker, item_i, is_fp).collidepoint(ev_pos):
                                handle_pen_pick(item_i)
                                break

            elif screen_state == "PLAY":
                can_human_act = (
                    not is_cpu_turn()
                    and falling_timer == 0
                    and match_winner is None
                    and pens_stopped(pens)
                    and not dragging
                )

                if is_press:
                    if match_winner is not None:
                        if REPLAY_BTN_RECT.collidepoint(ev_pos):
                            begin_match()
                        elif END_MENU_BTN_RECT.collidepoint(ev_pos):
                            screen_state = "MENU"
                    elif MENU_BTN_RECT.collidepoint(ev_pos):
                        screen_state = "MENU"
                        dragging = False
                    elif can_human_act:
                        if (
                            pens[turn]["spec"].get("has_cap", False)
                            and not pens[turn]["cap_toggled_this_round"]
                            and CAP_BTN_RECT.collidepoint(ev_pos)
                        ):
                            if toggle_pen_cap(pens[turn]):
                                term_stats[turn]["cap_toggles"] += 1
                        elif (
                            game_mode == "tactical"
                            and active_boost_player == turn
                            and pens[turn]["spec"]["id"] == "rubber_grip"
                            and (ROT_LEFT_RECT.collidepoint(ev_pos) or ROT_RIGHT_RECT.collidepoint(ev_pos))
                        ):
                            delta = -math.radians(8) if ROT_LEFT_RECT.collidepoint(ev_pos) else math.radians(8)
                            try_safe_rotate_pen(pens[turn], pens[1 - turn], delta)
                        else:
                            hit = get_grab_point(pens[turn], ev_pos)
                            if hit is not None:
                                dragging = True
                                grab_local = hit

                elif is_release and dragging:
                    dragging = False
                    body = pens[turn]["body"]
                    anchor_world = body.local_to_world(grab_local)
                    dx = anchor_world.x - ev_pos[0]
                    dy = anchor_world.y - ev_pos[1]
                    execute_flick(turn, grab_local, (dx, dy))

        if screen_state == "MENU":
            draw_blackboard_menu(screen, mouse_pos, MODE_RECTS, OPP_RECTS, RULES_BTN_RECT, REPORT_SLIP_RECT)

        elif screen_state == "STUDENT_REPORT":
            draw_student_report_card(screen, mouse_pos, REPORT_BACK_RECT)

        elif screen_state == "RULES":
            draw_rules_board(screen, mouse_pos, rules_active_tab, RULES_TAB_RECTS, RULES_BACK_RECT)

        elif screen_state == "SETUP":
            screen.fill(FLOOR_COLOR)
            draw_touch_button(screen, SETUP_BACK_RECT, "< MENU", CARD_BG, (95, 105, 125))

            m_title = next(m["title"] for m in MODES if m["id"] == game_mode)
            opp_title = next(o["label"] for o in OPPONENT_OPTIONS if o["id"] == opponent_mode)
            hdr = title_font.render(f"{m_title} ({opp_title})", True, (245, 245, 250))
            screen.blit(hdr, hdr.get_rect(center=(WIDTH // 2, 52)))

            s_lbl = font.render("1. Tap Desk Surface (Locked for entire match)", True, (200, 210, 225))
            screen.blit(s_lbl, s_lbl.get_rect(center=(WIDTH // 2, 122)))

            for i, surf in enumerate(SURFACES):
                r = SURF_RECTS[i]
                is_sel = (selected_surface_idx == i)
                hov = r.collidepoint(mouse_pos)
                pygame.draw.rect(screen, CARD_HOVER if (is_sel or hov) else CARD_BG, r, border_radius=14)
                pygame.draw.rect(screen, (255, 225, 95) if is_sel else (75, 82, 98), r, width=4 if is_sel else 2, border_radius=14)

                swatch = pygame.Rect(r.x + 18, r.y + 16, r.width - 36, 40)
                pygame.draw.rect(screen, surf["desk_color"], swatch, border_radius=8)
                pygame.draw.rect(screen, surf["border_color"], swatch, width=2, border_radius=8)

                n_s = med_font.render(surf["name"], True, (255, 255, 255))
                t_s = small_font.render(surf["tagline"], True, (255, 225, 110) if is_sel else (160, 175, 195))
                screen.blit(n_s, n_s.get_rect(center=(r.centerx, r.y + 82)))
                screen.blit(t_s, t_s.get_rect(center=(r.centerx, r.y + 110)))

                words = surf["desc"].split(" ")
                mid = max(1, len(words) // 2)
                line1 = " ".join(words[:mid])
                line2 = " ".join(words[mid:])
                l1_s = small_font.render(line1, True, (210, 215, 225))
                l2_s = small_font.render(line2, True, (210, 215, 225))
                screen.blit(l1_s, l1_s.get_rect(center=(r.centerx, r.y + 144)))
                screen.blit(l2_s, l2_s.get_rect(center=(r.centerx, r.y + 168)))

            if game_mode == "freeplay":
                b_lbl = font.render("2. Tap Series Length (Best Of)", True, (200, 210, 225))
                screen.blit(b_lbl, b_lbl.get_rect(center=(WIDTH // 2, 392)))
                for i, bo_val in enumerate(SERIES_OPTIONS):
                    r = BO_RECTS[i]
                    is_sel = (best_of_target == bo_val)
                    hov = r.collidepoint(mouse_pos)
                    pygame.draw.rect(screen, (55, 145, 230) if is_sel else (CARD_HOVER if hov else CARD_BG), r, border_radius=10)
                    pygame.draw.rect(screen, (255, 235, 110) if is_sel else (80, 86, 102), r, width=3 if is_sel else 2, border_radius=10)
                    txt = med_font.render(f"Best of {bo_val}", True, (255, 255, 255))
                    screen.blit(txt, txt.get_rect(center=r.center))

            s_hov = START_BTN_RECT.collidepoint(mouse_pos)
            pygame.draw.rect(screen, (60, 185, 120) if s_hov else (46, 155, 98), START_BTN_RECT, border_radius=14)
            st_txt = big_font.render("START MATCH", True, (255, 255, 255))
            screen.blit(st_txt, st_txt.get_rect(center=START_BTN_RECT.center))

        elif screen_state == "SELECT":
            screen.fill(FLOOR_COLOR)
            surf_spec = SURFACES[selected_surface_idx]
            draw_desk(screen, surf_spec, trails=[])
            draw_touch_button(screen, MENU_BTN_RECT, "MENU", CARD_BG, (95, 105, 125))

            picker = select_queue[0]
            active_theme = P1_THEME if picker == 0 else P2_THEME
            p_label = "Player 1" if picker == 0 else get_p2_name()

            if game_mode == "knockout" and koth_holder is not None:
                champ_theme = P1_THEME if koth_holder["player"] == 0 else P2_THEME
                champ_surf = render_pen_surface(
                    koth_holder["spec"],
                    champ_theme["primary"],
                    champ_theme["accent"],
                    cap_on=koth_holder.get("cap_on", True),
                )
                rotated = pygame.transform.rotate(champ_surf, -math.degrees(koth_holder["angle"]))
                rect = rotated.get_rect(center=koth_holder["pos"])
                screen.blit(rotated, rect.topleft)

            hovered_spec = draw_pencil_boxes(screen, mouse_pos, picker, open_box_player)

            if open_box_player is None:
                prompt_box = pygame.Rect(DESK_RECT.centerx - 290, DESK_RECT.centery - 68, 580, 136)
                pygame.draw.rect(screen, (30, 34, 44), prompt_box, border_radius=14)
                pygame.draw.rect(screen, active_theme["primary"], prompt_box, width=3, border_radius=14)

                if round_banner:
                    rb_s = small_font.render(round_banner, True, (255, 225, 100))
                    screen.blit(rb_s, rb_s.get_rect(center=(prompt_box.centerx, prompt_box.y + 22)))

                action_str = f"{p_label}: Tap your PENCIL BOX to open it!"
                p_hdr = font.render(action_str, True, active_theme["accent"])
                screen.blit(p_hdr, p_hdr.get_rect(center=(prompt_box.centerx, prompt_box.y + 56)))

                info_s = small_font.render(f"Surface: {surf_spec['name']} ({surf_spec['tagline']})", True, (190, 195, 210))
                screen.blit(info_s, info_s.get_rect(center=(prompt_box.centerx, prompt_box.y + 98)))
            elif hovered_spec is not None:
                stat_line = f"{hovered_spec['name']}: {hovered_spec['strength']} | {hovered_spec['weakness']}"
                info_s = small_font.render(stat_line, True, (245, 245, 250))
                screen.blit(info_s, info_s.get_rect(center=(WIDTH // 2, HEIGHT - 76)))

        elif screen_state == "PLAY":
            if match_winner is not None:
                draw_term_report_card(screen)
            else:
                surf_spec = SURFACES[selected_surface_idx]
                was_moving = not pens_stopped(pens)

                sub_dt = 1.0 / (60.0 * PHYSICS_SUBSTEPS)
                for _ in range(PHYSICS_SUBSTEPS):
                    active_sim_pens = []
                    prev_positions = [(p["body"].position.x, p["body"].position.y) for p in pens]
                    for idx, p in enumerate(pens):
                        body = p["body"]
                        if out_flags[idx]:
                            out_dx = body.position.x - DESK_RECT.centerx
                            out_dy = body.position.y - DESK_RECT.centery
                            dist_c = max(1.0, math.hypot(out_dx, out_dy))
                            body.velocity.x += (out_dx / dist_c) * 140.0 * sub_dt
                            body.velocity.y += (out_dy / dist_c) * 140.0 * sub_dt
                            body.angular_velocity += 0.04 * (1 if idx == 0 else -1)
                            body.position.x += body.velocity.x * sub_dt
                            body.position.y += body.velocity.y * sub_dt
                            body.angle += body.angular_velocity * sub_dt
                        else:
                            if p["spec"]["id"] == "chalk" and body.velocity.length > 22 and random.random() < 0.25:
                                chalk_trails.append((body.position.x, body.position.y))
                                if len(chalk_trails) > 260:
                                    chalk_trails.pop(0)
                            active_sim_pens.append(p)

                    step_desk_physics(active_sim_pens, surf_spec, sub_dt, substeps=PHYSICS_SUBSTEPS)

                    for idx, p in enumerate(pens):
                        if not out_flags[idx]:
                            step_d = math.hypot(p["body"].position.x - prev_positions[idx][0], p["body"].position.y - prev_positions[idx][1])
                            term_stats[idx]["dist_px"] += step_d
                            active_flick_dist[idx] += step_d
                            if active_flick_dist[idx] > term_stats[idx]["best_flick_px"]:
                                term_stats[idx]["best_flick_px"] = active_flick_dist[idx]

                    if not pen_touched_this_shot and pens_touching(pens[0], pens[1], padding=2.0):
                        pen_touched_this_shot = True
                        last_mover = 1 - turn
                        term_stats[last_mover]["contacts"] += 1

                    for idx in (0, 1):
                        if not out_flags[idx] and is_off_desk(pens[idx]):
                            out_flags[idx] = True
                            if falling_timer == 0:
                                falling_timer = FALL_ANIM_FRAMES

                if falling_timer > 0:
                    falling_timer -= 1
                    if falling_timer == 0:
                        resolve_round_outcome()

                elif was_moving and pens_stopped(pens) and game_mode == "tactical":
                    if shot_count_in_round >= 2 and not pen_touched_this_shot:
                        active_boost_player = turn
                        b_spec = pens[turn]["spec"]
                        b_label = "Player 1" if turn == 0 else get_p2_name()
                        boost_notice = f"NO CONTACT! {b_label} gets {b_spec['boost_desc']}"

                if screen_state == "PLAY" and falling_timer == 0 and match_winner is None and pens_stopped(pens) and is_cpu_turn():
                    if cpu_think_timer == 0:
                        cpu_think_timer = 52
                        g_pt, p_vec, do_cap = cpu_plan_shot()
                        if do_cap and toggle_pen_cap(pens[1]):
                            term_stats[1]["cap_toggles"] += 1
                        cpu_planned_shot = (g_pt, p_vec)
                    else:
                        cpu_think_timer -= 1
                        if cpu_think_timer == 0 and cpu_planned_shot is not None:
                            g_pt, p_vec = cpu_planned_shot
                            cpu_planned_shot = None
                            execute_flick(1, g_pt, p_vec)

            if screen_state == "PLAY" and match_winner is None:
                screen.fill(FLOOR_COLOR)
                draw_desk(screen, surf_spec, chalk_trails)
                draw_pencil_boxes(screen, mouse_pos, picking_player=None, open_box_player_idx=None)

                can_human_act = (
                    not is_cpu_turn()
                    and falling_timer == 0
                    and match_winner is None
                    and pens_stopped(pens)
                    and not dragging
                )

                if can_human_act:
                    body = pens[turn]["body"]
                    ring_r = int(pens[turn]["eff_length"] * 0.62)
                    ring_color = (255, 225, 75) if active_boost_player == turn else (255, 255, 255)
                    pygame.draw.circle(screen, ring_color, (int(body.position.x), int(body.position.y)), ring_r, width=3 if active_boost_player == turn else 2)

                for idx, p in enumerate(pens):
                    f_scale = 1.0
                    if out_flags[idx] and falling_timer > 0:
                        progress = 1.0 - (falling_timer / float(FALL_ANIM_FRAMES))
                        f_scale = max(0.55, 1.0 - progress * 0.45)
                    draw_pen(
                        screen,
                        p,
                        boosted=(game_mode == "tactical" and active_boost_player == idx),
                        fall_scale=f_scale,
                    )

                if dragging:
                    body = pens[turn]["body"]
                    anchor_world = body.local_to_world(grab_local)
                    dx = anchor_world.x - mouse_pos[0]
                    dy = anchor_world.y - mouse_pos[1]
                    raw_dist = math.hypot(dx, dy)
                    pull_dist = min(raw_dist, MAX_PULL)
                    angle = math.atan2(dy, dx)

                    power_ratio = pull_dist / float(MAX_PULL)
                    aim_color = (
                        int(min(255, power_ratio * 510)),
                        int(min(255, (1 - power_ratio) * 510 + 80)),
                        60
                    )

                    end_x = anchor_world.x + math.cos(angle) * (pull_dist * 1.15)
                    end_y = anchor_world.y + math.sin(angle) * (pull_dist * 1.15)
                    draw_dotted_line(screen, aim_color, (anchor_world.x, anchor_world.y), (end_x, end_y))

                    pull_x = anchor_world.x - math.cos(angle) * pull_dist
                    pull_y = anchor_world.y - math.sin(angle) * pull_dist
                    pygame.draw.line(screen, (255, 255, 255), (anchor_world.x, anchor_world.y), (pull_x, pull_y), 3)
                    pygame.draw.circle(screen, aim_color, (int(anchor_world.x), int(anchor_world.y)), 8)

                elif is_cpu_turn() and 0 < cpu_think_timer <= 34 and cpu_planned_shot is not None:
                    g_pt, p_vec = cpu_planned_shot
                    body = pens[1]["body"]
                    anchor_world = body.local_to_world(g_pt)
                    progress = 1.0 - (cpu_think_timer / 34.0)
                    cur_dx = p_vec[0] * progress
                    cur_dy = p_vec[1] * progress
                    pull_dist = math.hypot(cur_dx, cur_dy)
                    angle = math.atan2(cur_dy, cur_dx)
                    pull_x = anchor_world.x - math.cos(angle) * pull_dist
                    pull_y = anchor_world.y - math.sin(angle) * pull_dist
                    pygame.draw.line(screen, (255, 175, 175), (anchor_world.x, anchor_world.y), (pull_x, pull_y), 3)
                    pygame.draw.circle(screen, (255, 120, 120), (int(anchor_world.x), int(anchor_world.y)), 8)

                if falling_timer > 0:
                    p2_out_lbl = f"{get_p2_name().upper()} OUT!"
                    ko_txt = "DOUBLE RING-OUT!" if (out_flags[0] and out_flags[1]) else ("PLAYER 1 OUT!" if out_flags[0] else p2_out_lbl)
                    ko_surf = big_font.render(ko_txt, True, (255, 225, 95))
                    screen.blit(ko_surf, ko_surf.get_rect(center=(WIDTH // 2, 86)))
                else:
                    draw_touch_button(screen, MENU_BTN_RECT, "MENU", CARD_BG, (95, 105, 125))
                    active_pen = pens[turn]

                    if pens_stopped(pens) and not is_cpu_turn():
                        st_s = font.render(f"Turn: {active_pen['name']}", True, (240, 240, 240))
                        screen.blit(st_s, st_s.get_rect(center=(WIDTH // 2, 32)))

                    if can_human_act and active_pen["spec"].get("has_cap", False):
                        if active_pen["cap_toggled_this_round"]:
                            st_lbl = "CAP ON (Used)" if active_pen["cap_on"] else "CAP OFF (Used)"
                            draw_touch_button(screen, CAP_BTN_RECT, st_lbl, (36, 40, 50), (75, 82, 96), (135, 142, 155))
                        else:
                            st_lbl = "TAP: CAP ON -> OFF" if active_pen["cap_on"] else "TAP: CAP OFF -> ON"
                            draw_touch_button(screen, CAP_BTN_RECT, st_lbl, (48, 66, 96), (130, 185, 255), (255, 240, 140))

                    if (
                        can_human_act
                        and game_mode == "tactical"
                        and active_boost_player == turn
                        and active_pen["spec"]["id"] == "rubber_grip"
                    ):
                        draw_touch_button(screen, ROT_LEFT_RECT, "< ROTATE", (72, 62, 34), (255, 220, 90), (255, 235, 140))
                        draw_touch_button(screen, ROT_RIGHT_RECT, "ROTATE >", (72, 62, 34), (255, 220, 90), (255, 235, 140))

                    if boost_notice and active_boost_player == turn:
                        b_surf = med_font.render(boost_notice, True, (255, 225, 85))
                        screen.blit(b_surf, b_surf.get_rect(center=(WIDTH // 2, 124)))

        draw_duster_overlay(screen)

        disp = pygame.display.get_surface()
        if disp is not None:
            dw, dh = disp.get_size()
            if dw > 0 and dh > 0:
                scaled_surf = pygame.transform.scale(screen, (dw, dh))
                disp.blit(scaled_surf, (0, 0))
        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()