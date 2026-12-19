import pygame
import math
import random
import json
import os
import sys
import time as _time
import traceback

_NET_IMPORT_ERROR = ""
try:
    from net import NetClient as _ExternalNetClient
except Exception as _imp_exc:
    _ExternalNetClient = None
    _NET_IMPORT_ERROR = repr(_imp_exc)

pygame.init()
WIDTH, HEIGHT = 1280, 640

ONLINE_FALLBACK_URL = "wss://penfight-relay-2.onrender.com"
ONLINE_DEFAULT_URL = ONLINE_FALLBACK_URL  # replaced from penfight_settings.json once settings IO is defined
TOUCH_MOUSE_GRACE_MS = 800  # ignore synthesized mouse events this long after a real touch
ONLINE_LOBBY_BACK_RECT = pygame.Rect(24, 20, 130, 44)
ONLINE_CREATE_RECT = pygame.Rect(WIDTH // 2 - 260, 225, 240, 62)
ONLINE_JOIN_RECT = pygame.Rect(WIDTH // 2 + 20, 225, 240, 62)
ONLINE_START_RECT = pygame.Rect(WIDTH // 2 - 175, 470, 350, 60)
ONLINE_KEY_W, ONLINE_KEY_H = 62, 52
ONLINE_KEY_GAP = 10
ONLINE_KEY_START_X = (WIDTH - (ONLINE_KEY_W * 10 + ONLINE_KEY_GAP * 9)) // 2
ONLINE_KEYPAD_CHARS = list("1234567890")
ONLINE_KEY_RECTS = [
    pygame.Rect(ONLINE_KEY_START_X + i * (ONLINE_KEY_W + ONLINE_KEY_GAP), 325, ONLINE_KEY_W, ONLINE_KEY_H)
    for i in range(10)
]
ONLINE_CLR_RECT = pygame.Rect(WIDTH // 2 - 150, 392, 140, 44)
ONLINE_BKSP_RECT = pygame.Rect(WIDTH // 2 + 10, 392, 140, 44)
real_screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
screen = pygame.Surface((WIDTH, HEIGHT), 0, 32)
pygame.display.set_caption("Pen Fight")
clock = pygame.time.Clock()

CHALK_UNIT_PX = 98.0
SUPERSAMPLE = 3
CHALK_BREAK_METER_MAX = 115.0


def _base_dir():
    try:
        return os.path.dirname(os.path.abspath(__file__))
    except Exception:
        return os.getcwd()


_DEBUG_LOG_MAX = 100_000
_log_last_seen = {}


def _log_error(context, exc=None):
    """Report a swallowed error instead of hiding it (rate-limited per context)."""
    now = _time.monotonic()
    if now - _log_last_seen.get(context, -999.0) < 2.0:
        return
    _log_last_seen[context] = now
    msg = f"[penfight] {context}" + (f": {exc!r}" if exc is not None else "")
    try:
        print(msg, file=sys.stderr)
    except Exception:
        pass
    try:
        path = os.path.join(_base_dir(), "penfight_debug.log")
        mode = "w" if (os.path.exists(path) and os.path.getsize(path) > _DEBUG_LOG_MAX) else "a"
        with open(path, mode, encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        pass


def _atomic_write_json(path, data, **dump_kwargs):
    """Write to a temp file, fsync, then os.replace so a crash can't leave half a file."""
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, **dump_kwargs)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp, path)
        return True
    except Exception as exc:
        _log_error(f"could not save {os.path.basename(path)}", exc)
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def _load_json_file(path):
    """Return parsed JSON or None. A corrupt file is moved aside, never silently overwritten."""
    try:
        if not os.path.exists(path):
            return None
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except ValueError as exc:  # JSONDecodeError / UnicodeDecodeError
        _log_error(f"{os.path.basename(path)} is corrupt; keeping a copy as .corrupt", exc)
        try:
            os.replace(path, path + ".corrupt")
        except OSError:
            pass
        return None
    except Exception as exc:
        _log_error(f"could not read {os.path.basename(path)}", exc)
        return None


def get_stats_filepath():
    try:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    except Exception:
        base_dir = os.getcwd()
    return os.path.join(base_dir, "penfight_student_report.json")


def default_student_stats():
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
        "compass_toggles": 0,
        "chalk_splits": 0,
        "best_flick_chalks": 0.0,
        "total_dist_chalks": 0.0,
        "survival_runs": 0,
        "survival_waves_total": 0,
        "longest_streak": 0,
        "longest_pen_streak": 0,
        "win_streak": 0,
        "best_win_streak": 0,
        "unbeaten_streak": 0,
        "best_unbeaten_streak": 0,
        "surv_runs": 0,
        "surv_waves": 0,
        "surv_best_clean": 0,
        "surv_best_ko": 0,
        "surv_bosses": 0,
        "surv_respawns": 0,
        "surv_boosters_earned": 0,
        "surv_boosters_used": 0,
        "surv_pens_lost": 0,
        "pen_rounds": {},
        "pen_flicks": {},
        "pen_kos": {},
        "rival_pen_kos": {},
        "pen_losses": {},
        "pen_wins": {},
    }


def load_student_stats():
    path = get_stats_filepath()
    legacy_path = os.path.join(os.path.dirname(path), "penfight_annual_report.json")
    load_path = path if os.path.exists(path) else (legacy_path if os.path.exists(legacy_path) else path)
    data = default_student_stats()
    loaded = _load_json_file(load_path)
    if not isinstance(loaded, dict):
        return data

    def _num(v, cast):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        try:
            if isinstance(v, float) and not math.isfinite(v):
                return None
            return cast(v)
        except (ValueError, OverflowError):
            return None

    for k in (
        "matches_played", "matches_won", "rounds_played", "rounds_won",
        "flicks", "contacts", "ring_outs_forced", "self_ring_outs",
        "cap_toggles", "compass_toggles", "chalk_splits",
        "survival_runs", "survival_waves_total",
        "longest_streak", "longest_pen_streak",
        "win_streak", "best_win_streak", "unbeaten_streak", "best_unbeaten_streak",
        "surv_runs", "surv_waves", "surv_best_clean", "surv_best_ko", "surv_bosses",
        "surv_respawns", "surv_boosters_earned", "surv_boosters_used", "surv_pens_lost",
    ):
        v = _num(loaded.get(k), int)
        if v is not None:
            data[k] = v
    if "compass_toggles" not in loaded:
        v = _num(loaded.get("pencil_toggles"), int)
        if v is not None:
            data["compass_toggles"] = v
    for k in ("best_flick_chalks", "total_dist_chalks"):
        v = _num(loaded.get(k), float)
        if v is not None:
            data[k] = v
    for d_key in ("pen_rounds", "pen_flicks", "pen_kos", "rival_pen_kos", "pen_losses", "pen_wins"):
        if isinstance(loaded.get(d_key), dict):
            cleaned = {}
            for pid, val in loaded[d_key].items():
                iv = _num(val, int)
                if iv is not None:
                    cleaned[str(pid)] = iv
            data[d_key] = cleaned
    if "best_flick_chalks" not in loaded:
        v = _num(loaded.get("max_pull_px"), float)
        if v is not None:
            data["best_flick_chalks"] = round(v / CHALK_UNIT_PX, 1)
    return data


def save_student_stats(stats):
    _atomic_write_json(get_stats_filepath(), stats, indent=2)


def reset_student_stats_irreversibly():
    global student_stats, reset_confirm_armed, SURV_BEST
    student_stats = default_student_stats()
    SURV_BEST = {"2": 0, "4": 0}
    _save_survival_best(SURV_BEST)
    reset_confirm_armed = False
    save_student_stats(student_stats)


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
    if item_id == "pencil":
        return "Compass"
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


def get_matchup_scouting(stats):
    """In-theme summary of rival pens easily benched vs. pens that give trouble."""
    rival_kos = stats.get("rival_pen_kos", {})
    pen_losses = stats.get("pen_losses", {})
    all_pids = set(rival_kos.keys()) | set(pen_losses.keys())

    easy_str = "—"
    ko_ids = [pid for pid, k in rival_kos.items() if k > 0]
    if ko_ids:
        best_easy = max(ko_ids, key=lambda pid: (rival_kos.get(pid, 0), -pen_losses.get(pid, 0)))
        k_cnt = rival_kos.get(best_easy, 0)
        l_cnt = pen_losses.get(best_easy, 0)
        easy_str = f"{get_item_name_by_id(best_easy)} ({k_cnt} KO{'' if l_cnt == 0 else f' / {l_cnt}L'})"

    struggle_str = "—"
    tough_ids = [pid for pid in all_pids if pen_losses.get(pid, 0) > 0]
    if tough_ids:
        worst_tough = max(
            tough_ids,
            key=lambda pid: (pen_losses.get(pid, 0) - rival_kos.get(pid, 0) * 0.5, pen_losses.get(pid, 0)),
        )
        t_losses = pen_losses.get(worst_tough, 0)
        t_kos = rival_kos.get(worst_tough, 0)
        struggle_str = f"{get_item_name_by_id(worst_tough)} ({t_losses}L / {t_kos} KO)"

    return easy_str, struggle_str


def get_best_survival_wave():
    return max(int(SURV_BEST.get("2", 0)), int(SURV_BEST.get("4", 0)))


def get_student_rank(stats):
    mp = stats.get("matches_played", 0)
    mw = stats.get("matches_won", 0)
    kos = stats.get("ring_outs_forced", 0)
    s_runs = stats.get("survival_runs", 0)
    best_w = get_best_survival_wave()
    best_st = stats.get("longest_streak", 0)
    best_pen_st = stats.get("longest_pen_streak", 0)
    score = mw * 20 + kos * 5 + mp * 4 + best_w * 6 + s_runs * 3 + best_st * 4 + best_pen_st * 6
    if mp == 0 and s_runs == 0 and best_w == 0:
        return "New Transfer"
    if score >= 140 or best_w >= 25 or best_pen_st >= 12:
        return "Bench Legend"
    if score >= 80 or best_w >= 12 or best_pen_st >= 6:
        return "Desk Captain"
    if score >= 35 or best_w >= 5:
        return "Regular Flicker"
    return "Backbencher"


def get_monitor_assessment(stats):
    mp = stats.get("matches_played", 0)
    mw = stats.get("matches_won", 0)
    s_runs = stats.get("survival_runs", 0)
    best_w = get_best_survival_wave()
    best_st = stats.get("longest_streak", 0)
    best_pen_st = stats.get("longest_pen_streak", 0)
    flicks = stats.get("flicks", 0)
    contacts = stats.get("contacts", 0)
    self_kos = stats.get("self_ring_outs", 0)
    caps = stats.get("cap_toggles", 0) + stats.get("compass_toggles", 0)

    if mp == 0 and s_runs == 0 and best_w == 0:
        return (
            "Fresh Record",
            (110, 68, 36),
            "Record is clean—step up to the desk and make your mark.",
        )

    win_rate = (mw / float(mp)) if mp > 0 else 0.0
    acc_rate = (contacts / float(flicks)) if flicks > 0 else 0.0
    chaos = caps + self_kos * 2

    if best_w >= 20 or best_pen_st >= 10 or (win_rate >= 0.75 and mp >= 3):
        return (
            "Overachiever Alert",
            (170, 42, 36),
            "Takes recreational pen fighting far too seriously.",
        )
    if best_st >= 6 or best_pen_st >= 5 or (acc_rate >= 0.65 and flicks >= 6):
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
    if caps >= 3 or (mp > 0 and win_rate < 0.45):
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
    best_w = get_best_survival_wave()
    best_st = stats.get("longest_streak", 0)
    best_pen_st = stats.get("longest_pen_streak", 0)
    flicks = stats.get("flicks", 0)
    contacts = stats.get("contacts", 0)
    kos = stats.get("ring_outs_forced", 0)
    self_kos = stats.get("self_ring_outs", 0)
    caps = stats.get("cap_toggles", 0) + stats.get("compass_toggles", 0)
    best_c = stats.get("best_flick_chalks", 0.0)

    earned = []
    if best_pen_st >= 8:
        earned.append("Iron Pen")
    if best_st >= 8:
        earned.append("Streak Machine")
    if best_w >= 20:
        earned.append("Night Class Survivor")
    elif best_w >= 10:
        earned.append("Last Pen Standing")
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
chalk_rules_sub = make_font(19)
chalk_pill_font = make_font(22, bold=True)

rc_title_font = make_font(38, bold=True)
rc_hdr_font = make_font(26, bold=True)
rc_body_font = make_font(24, bold=False)
rc_body_bold = make_font(24, bold=True)
rc_small_font = make_font(21, bold=False)
rc_small_bold = make_font(21, bold=True)
rc_grade_font = make_font(40, bold=True)
rc_stamp_font = make_font(22, bold=True)

title_font = make_font(46, bold=True)
big_font = make_font(36, bold=True)
font = make_font(27, bold=True)
med_font = make_font(24, bold=True)
small_font = make_font(21)

DESK_BASE_RECT = pygame.Rect(210, 145, 860, 445)
DESK_RECT = pygame.Rect(210, 145, 860, 445)

FLOOR_COLOR = (23, 30, 42)
CARD_BG = (36, 44, 58)
CARD_HOVER = (52, 63, 82)

MAX_PULL = 148
PHYSICS_SUBSTEPS = 5
FALL_ANIM_FRAMES = 48

# --- Physics & Sudden Death Tuning Knobs ---
FLICK_POWER_SCALE = 0.80
SPIN_TORQUE_SCALE = 0.42
DESK_GRIP_EXTRA = 0.010
SUDDEN_DEATH_START_SHOTS = 18
SUDDEN_DEATH_STEP_X = 34
SUDDEN_DEATH_STEP_Y = 18
SUDDEN_DEATH_MIN_W = 320
SUDDEN_DEATH_MIN_H = 170

# --- Haptic Sensitivity & Per-Event Knobs (Android) ---
HAPTIC_SENSITIVITY = 1.0
HAPTIC_FLICK_MS = 35
HAPTIC_HIT_BASE_MS = 30
HAPTIC_HIT_MAX_MS = 70
HAPTIC_CHALK_SPLIT_MS = 70
HAPTIC_SUDDEN_DEATH_MS = 60
HAPTIC_RING_OUT_MS = 90


def _settings_filepath():
    try:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    except Exception:
        base_dir = os.getcwd()
    return os.path.join(base_dir, "penfight_settings.json")


def _read_settings():
    data = _load_json_file(_settings_filepath())
    return data if isinstance(data, dict) else {}


def _write_settings(data):
    _atomic_write_json(_settings_filepath(), data)


def _load_haptics_setting():
    v = _read_settings().get("haptics_on")
    return v if isinstance(v, bool) else True


def _save_haptics_setting(value):
    data = _read_settings()
    data["haptics_on"] = bool(value)
    _write_settings(data)


def _load_survival_notes_seen():
    v = _read_settings().get("survival_notes_seen")
    return bool(v) if isinstance(v, bool) else False


def _save_survival_notes_seen(value=True):
    data = _read_settings()
    data["survival_notes_seen"] = bool(value)
    _write_settings(data)


def _load_survival_best():
    best = {"2": 0, "4": 0}
    raw = _read_settings().get("survival_best")
    if isinstance(raw, dict):
        for k in ("2", "4"):
            if isinstance(raw.get(k), int) and raw[k] > 0:
                best[k] = raw[k]
    return best


def _save_survival_best(best):
    data = _read_settings()
    data["survival_best"] = {"2": int(best.get("2", 0)), "4": int(best.get("4", 0))}
    _write_settings(data)


def _load_relay_url():
    v = _read_settings().get("relay_url")
    if isinstance(v, str):
        v = v.strip()
        if v.startswith(("ws://", "wss://")) and len(v) < 256:
            return v
    return ONLINE_FALLBACK_URL


ONLINE_DEFAULT_URL = _load_relay_url()  # override with "relay_url" in penfight_settings.json

HAPTICS_ENABLED = _load_haptics_setting()


def toggle_haptics():
    global HAPTICS_ENABLED
    HAPTICS_ENABLED = not HAPTICS_ENABLED
    _save_haptics_setting(HAPTICS_ENABLED)
    if HAPTICS_ENABLED:
        trigger_haptic(45, 1.0)


_haptic = {"ready": False, "failed": False, "vibrator": None, "E": None, "attrs": None,
           "sdk": 0, "prims": False, "P": None, "last": 0.0, "activity": None, "fx": {}}


def _init_haptic():
    try:
        from jnius import autoclass
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        Context = autoclass("android.content.Context")
        activity = PythonActivity.mActivity
        if activity is None:
            return False
        vib = activity.getSystemService(Context.VIBRATOR_SERVICE)
        if vib is None or not vib.hasVibrator():
            _haptic["failed"] = True
            return True
        _haptic["vibrator"] = vib
        _haptic["activity"] = activity
        sdk = autoclass("android.os.Build$VERSION").SDK_INT
        _haptic["sdk"] = sdk
        if sdk >= 26:
            _haptic["E"] = autoclass("android.os.VibrationEffect")
        try:
            AA = autoclass("android.media.AudioAttributes")
            AAB = autoclass("android.media.AudioAttributes$Builder")
            _haptic["attrs"] = AAB().setUsage(AA.USAGE_MEDIA).build()
        except Exception:
            print("HAPTIC attrs failed:\n" + traceback.format_exc())
        if sdk >= 30:
            try:
                P = autoclass("android.os.VibrationEffect$Composition")
                wanted = {"click": P.PRIMITIVE_CLICK, "tick": P.PRIMITIVE_TICK,
                          "thud": P.PRIMITIVE_THUD, "low_tick": P.PRIMITIVE_LOW_TICK,
                          "quick_rise": P.PRIMITIVE_QUICK_RISE, "quick_fall": P.PRIMITIVE_QUICK_FALL}
                ok = {}
                err_logged = False
                for name, const in wanted.items():
                    supported = None
                    try:
                        supported = bool(vib.areAllPrimitivesSupported([const]))
                    except Exception:
                        if not err_logged:
                            err_logged = True
                            print("HAPTIC areAllPrimitivesSupported error:\n" + traceback.format_exc())
                    if supported is None and sdk >= 31:
                        try:
                            supported = bool(vib.arePrimitivesSupported([const])[0])
                        except Exception:
                            print("HAPTIC arePrimitivesSupported error:\n" + traceback.format_exc())
                    if supported:
                        ok[name] = const
                _haptic["P"] = ok
                _haptic["prims"] = "click" in ok
            except Exception:
                print("HAPTIC primitives check failed:\n" + traceback.format_exc())
        E = _haptic["E"]
        if E is not None:
            try:
                fx = {}
                if sdk >= 29:
                    fx["tick"] = E.createPredefined(E.EFFECT_TICK)
                    fx["click"] = E.createPredefined(E.EFFECT_CLICK)
                    fx["heavy"] = E.createPredefined(E.EFFECT_HEAVY_CLICK)
                else:
                    fx["tick"] = E.createOneShot(10, 255)
                    fx["click"] = E.createOneShot(20, 255)
                    fx["heavy"] = E.createOneShot(35, 255)
                fx["soft"] = E.createOneShot(22, 90)
                fx["rumble"] = E.createWaveform([0, 45, 25, 40], [0, 210, 0, 110], -1)
                fx["boom"] = E.createWaveform([0, 70, 30, 60, 30, 45], [0, 235, 0, 175, 0, 110], -1)
                _haptic["fx"] = fx
            except Exception:
                print("HAPTIC effect build failed:\n" + traceback.format_exc())
        _haptic["ready"] = True
        return True
    except Exception:
        print("HAPTIC INIT FAILED:\n" + traceback.format_exc())
        _haptic["failed"] = True
        return True


HAPTIC_PEN_FEEL = {
    "045_fine":    {"light": [(0, "tick")], "mid": [(0, "tick")], "hard": [(0, "click")]},
    "perm_marker": {"light": [(0, "click")], "mid": [(0, "click")], "hard": [(0, "heavy")]},
    "rubber_grip": {"light": [(0, "soft")], "mid": [(0, "click"), (70, "tick")],
                    "hard": [(0, "heavy"), (75, "click"), (150, "tick")]},
    "highlighter": {"light": [(0, "soft")], "mid": [(0, "tick")], "hard": [(0, "click")]},
    "compass":     {"light": [(0, "tick")], "mid": [(0, "tick"), (45, "tick")],
                    "hard": [(0, "click"), (50, "tick")]},
    "chalk":       {"light": [(0, "tick"), (40, "tick")],
                    "mid": [(0, "tick"), (35, "tick"), (70, "tick")],
                    "hard": [(0, "click"), (40, "tick"), (75, "tick")]},
    "eraser":      {"light": [(0, "soft")], "mid": [(0, "click")],
                    "hard": [(0, "click"), (60, "soft")]},
}

HAPTIC_EVENT_FEEL = {
    "thud":  [(0, "heavy"), (45, "rumble")],
    "crack": [(0, "heavy"), (45, "tick")],
    "desk":  [(0, "heavy"), (40, "boom")],
}


def _haptic_steps(ms, pen_id, kind):
    if kind in HAPTIC_EVENT_FEEL:
        return HAPTIC_EVENT_FEEL[kind]
    bucket = "light" if ms < 40 else ("mid" if ms < 70 else "hard")
    feel = HAPTIC_PEN_FEEL.get(pen_id)
    if feel is not None:
        return feel[bucket]
    return [(0, {"light": "tick", "mid": "click", "hard": "heavy"}[bucket])]


def _haptic_play_rest(steps):
    import time
    try:
        vib = _haptic["vibrator"]
        attrs = _haptic["attrs"]
        fx = _haptic["fx"]
        t0 = steps[0][0]
        elapsed = 0.0
        for off, key in steps[1:]:
            wait = (off - t0 - elapsed) / 1000.0
            if wait > 0:
                time.sleep(wait)
                elapsed += wait * 1000.0
            eff = fx.get(key)
            if eff is not None:
                vib.vibrate(eff, attrs) if attrs is not None else vib.vibrate(eff)
    except Exception:
        print("HAPTIC sequence failed:\n" + traceback.format_exc())


def trigger_haptic(duration_ms=25, event_scale=1.0, pen_id=None, kind=None):
    if not HAPTICS_ENABLED or HAPTIC_SENSITIVITY <= 0.0 or float(event_scale) <= 0.0:
        return
    ms = int(round(max(1.0, float(duration_ms)) * float(event_scale) * float(HAPTIC_SENSITIVITY)))
    if ms < 8:
        return
    ms = min(250, ms)
    if _haptic["failed"]:
        return
    if not _haptic["ready"]:
        _init_haptic()
        if not _haptic["ready"]:
            return
    import time
    now = time.monotonic()
    if now - _haptic["last"] < 0.03 and kind is None:
        return
    _haptic["last"] = now
    try:
        steps = _haptic_steps(ms, pen_id, kind)
        fx = _haptic["fx"]
        vib = _haptic["vibrator"]
        attrs = _haptic["attrs"]
        first = fx.get(steps[0][1])
        if first is None:
            return
        if attrs is not None:
            vib.vibrate(first, attrs)
        else:
            vib.vibrate(first)
        if len(steps) > 1:
            import threading
            threading.Thread(target=_haptic_play_rest, args=(steps,), daemon=True).start()
    except Exception:
        print("HAPTIC FAILED:\n" + traceback.format_exc())
        _haptic["failed"] = True


HAPTIC_TEST = False


def _haptic_run_test():
    import time
    try:
        waited = 0.0
        while not _haptic["ready"] and not _haptic["failed"] and waited < 20.0:
            time.sleep(0.2)
            waited += 0.2
        if not _haptic["ready"]:
            return
        vib = _haptic["vibrator"]
        attrs = _haptic["attrs"]
        E = _haptic["E"]
        time.sleep(2.0)
        tests = []
        if _haptic["sdk"] >= 29:
            tests.append(("1 system TICK", lambda: vib.vibrate(E.createPredefined(E.EFFECT_TICK), attrs)))
            tests.append(("2 system CLICK", lambda: vib.vibrate(E.createPredefined(E.EFFECT_CLICK), attrs)))
            tests.append(("3 system HEAVY_CLICK", lambda: vib.vibrate(E.createPredefined(E.EFFECT_HEAVY_CLICK), attrs)))
        for label, fn in tests:
            time.sleep(1.2)
            try:
                fn()
            except Exception:
                pass
    except Exception:
        pass


def _shade_color(color, delta):
    return (
        max(0, min(255, int(color[0] + delta))),
        max(0, min(255, int(color[1] + delta))),
        max(0, min(255, int(color[2] + delta))),
    )


def _lerp_color(c1, c2, t):
    t = max(0.0, min(1.0, float(t)))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _make_vertical_gradient(w, h, top_col, mid_col, bot_col):
    surf = pygame.Surface((max(1, w), max(1, h)), pygame.SRCALPHA)
    for y in range(h):
        t = y / float(max(1, h - 1))
        if t < 0.48:
            col = _lerp_color(top_col, mid_col, t / 0.48)
        else:
            col = _lerp_color(mid_col, bot_col, (t - 0.48) / 0.52)
        pygame.draw.line(surf, col, (0, y), (w - 1, y))
    return surf


def _build_floor_gradient():
    surf = pygame.Surface((WIDTH, HEIGHT))
    top_c = (28, 36, 48)
    bot_c = (17, 24, 33)
    for y in range(HEIGHT):
        col = _lerp_color(top_c, bot_c, y / float(max(1, HEIGHT - 1)))
        pygame.draw.line(surf, col, (0, y), (WIDTH - 1, y))
    return surf


FLOOR_BG_SURF = _build_floor_gradient()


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
        self.mass = max(0.1, float(mass))
        self.inv_mass = 1.0 / self.mass
        self.length = max(12.0, float(length))
        self.thickness = max(4.0, float(thickness))
        self.elasticity = float(elasticity)
        self.position = Vec2(0.0, 0.0)
        self.velocity = Vec2(0.0, 0.0)
        self.angle = 0.0
        self.angular_velocity = 0.0
        self.moment = 1.0
        self.inv_moment = 1.0

    def set_moment(self, moment):
        m = float(moment)
        if not math.isfinite(m) or m <= 1e-5:
            m = 1.0
        self.moment = m
        self.inv_moment = 1.0 / self.moment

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
                return False, 0.0, (0.0, 0.0)

            overlap = min(max_a, max_b) - max(min_a, min_b)
            if overlap < min_overlap:
                min_overlap = overlap
                best_axis = (nx, ny)

    if best_axis is None:
        return False, 0.0, (0.0, 0.0)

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
        return True, 0.0, (cx, cy)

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
        return True, 0.0, (cx, cy)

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

    return True, abs(j), (cx, cy)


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
        "id": "compass",
        "name": "Compass",
        "subtitle": "Geometry Compass (One-Time Pencil Removal)",
        "has_cap": False,
        "has_pencil": True,
        "strength": "+ Wide sweep & custom handling",
        "weakness": "- Removing pencil is permanent for that piece",
        "cap_off_gain": "Pencil OFF: Faster snap, slicker glide & lighter mass",
        "cap_off_loss": "Pencil ON: Heavier & wider sweep, slower speed & more drag",
        "cap_off_desc": "",
        "boost_desc": "",
        "length": 154,
        "thickness": 22,
        "mass": 1.55,
        "spin_mult": 1.15,
        "power_mult": 7.6,
        "friction_drag": 0.950,
        "elasticity": 0.66,
    },
    {
        "id": "chalk",
        "name": "Chalk Stick",
        "subtitle": "Breakable Blackboard Chalk",
        "has_cap": False,
        "has_pencil": False,
        "breakable": True,
        "strength": "+ Hidden damage builds & splits into 2 live pieces",
        "weakness": "- Fragile stick; opponent gets 2 targets once snapped",
        "cap_off_gain": "Splits into two active halves that both must fall",
        "cap_off_loss": "Both halves stay in play and you pick one per turn",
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
        "has_pencil": False,
        "strength": "+ Massive weight & bounce",
        "weakness": "- Very short range",
        "cap_off_gain": "No toggle on this item",
        "cap_off_loss": "Heavy knockback, short slide",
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
student_stats = load_student_stats()
reset_confirm_armed = False
rules_selected_item = None

SURFACES = [
    {
        "id": "fresh",
        "name": "Fresh Hard Desk",
        "tagline": "Balanced classic wood",
        "desc": "Smooth friction and clean bounces.",
        "desk_color": (198, 156, 109),
        "desk_hi": (215, 181, 139),
        "desk_lo": (185, 139, 94),
        "grain_color": (112, 75, 42, 46),
        "border_color": (121, 83, 49),
        "rim_color": (255, 235, 202, 115),
        "drag_offset": 0.0,
        "slope_pull": 0.0,
    },
    {
        "id": "worn",
        "name": "Worn-Out Desk",
        "tagline": "Streaks & Dead Zone",
        "desc": "Streaks deflect shots; gouge traps pens!",
        "desk_color": (168, 132, 92),
        "desk_hi": (186, 148, 106),
        "desk_lo": (146, 112, 76),
        "grain_color": (92, 62, 36, 52),
        "border_color": (98, 68, 42),
        "rim_color": (235, 210, 175, 95),
        "drag_offset": -0.004,
        "slope_pull": 0.0,
    },
    {
        "id": "laminated",
        "name": "Laminated Table",
        "tagline": "Slick dark slate gloss",
        "desc": "Pens glide far & spin longer!",
        "desk_color": (52, 66, 78),
        "desk_hi": (66, 84, 98),
        "desk_lo": (38, 50, 60),
        "grain_color": (90, 115, 136, 40),
        "border_color": (28, 36, 44),
        "rim_color": (160, 195, 225, 95),
        "drag_offset": 0.016,
        "slope_pull": 0.0,
    },
    {
        "id": "angled",
        "name": "Angled Desk",
        "tagline": "Bottom-edge incline",
        "desc": "Curves shots toward bottom edge & stops cleanly.",
        "desk_color": (188, 146, 102),
        "desk_hi": (206, 166, 122),
        "desk_lo": (166, 124, 82),
        "grain_color": (106, 70, 38, 46),
        "border_color": (112, 76, 44),
        "rim_color": (250, 228, 192, 105),
        "drag_offset": -0.003,
        "slope_pull": 58.0,
    },
]

MODES = [
    {
        "id": "freeplay",
        "title": "FREE PLAY",
        "tag": "Best-of Series + Special Items",
        "desc": [
            "• Best of 3, 5, 7, 9, or 11 rounds",
            "• Compass & Breakable Chalk!",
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

SURVIVAL_MODE_RULE_CARD = {
    "id": "survival",
    "title": "SURVIVAL: LAST MAN STANDING",
    "tag": "2 or 4 Pens • Endless Waves • School Tiers & Boosters",
    "desc": [
        "• Pick 2 pens (Hardcore) or 4 pens (Standard); desk surface & embedded WAVE stamp update each wave",
        "• Clear waves for streak boosters (Power Rush, Wet Desk, Protractor); 8-wave clean streak grants Instant Respawn",
        "• Fallen pens revive every 5 waves; optional Skip Ahead trades pens in a single pick to jump waves",
        "• School Periods (Class Time → Summer Camp) add hazards, obstacles, night lighting, CPU-first turns & Eraser bosses"
    ],
    "chalk_accent": (255, 225, 110)
}

OPPONENT_OPTIONS = [
    {"id": "2p", "label": "2 Players", "sub": "Pass & Play", "color": (145, 210, 255)},
    {"id": "topper", "label": "vs Topper", "sub": "Easy CPU", "color": (155, 240, 185)},
    {"id": "regular", "label": "vs Class Regular", "sub": "Medium CPU", "color": (255, 225, 125)},
    {"id": "backbencher", "label": "vs Backbencher", "sub": "Hard CPU", "color": (255, 150, 140)},
]

SERIES_OPTIONS = [3, 5, 7, 9, 11]

P1_THEME = {"primary": (40, 120, 223), "accent": (166, 210, 255), "box_bg": (26, 46, 78), "label": "Player 1"}
P2_THEME = {"primary": (216, 61, 61), "accent": (255, 170, 170), "box_bg": (76, 28, 34), "label": "Player 2"}

BOX_W, BOX_H = 210, 68
P1_BOX_RECT = pygame.Rect(16, 44, BOX_W, BOX_H)
P2_BOX_RECT = pygame.Rect(WIDTH - 16 - BOX_W, 44, BOX_W, BOX_H)

P1_SPAWN = (DESK_BASE_RECT.x + 170, DESK_BASE_RECT.centery)
P2_SPAWN = (DESK_BASE_RECT.right - 170, DESK_BASE_RECT.centery)

MENU_BTN_RECT = pygame.Rect(WIDTH // 2 - 58, HEIGHT - 46, 116, 40)
COLLECTED_BTN_RECT = pygame.Rect(WIDTH - 216, HEIGHT - 46, 192, 40)
CAP_BTN_RECT = pygame.Rect(WIDTH // 2 - 125, 62, 250, 42)
PENCIL_BTN_RECT = pygame.Rect(WIDTH // 2 - 135, 62, 270, 42)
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
    if not pen_a or not pen_b:
        return False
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


def get_effective_specs(spec, cap_on, pencil_on=True, is_split_half=False):
    l = spec["length"]
    t = spec["thickness"]
    mass = spec["mass"]
    spin_mult = spec["spin_mult"]
    power_mult = spec["power_mult"]
    drag = spec["friction_drag"]
    elast = spec["elasticity"]

    if spec.get("has_pencil", False):
        if pencil_on:
            l += 14
            t += 8
            mass *= 1.24
            power_mult *= 0.88
            spin_mult *= 0.90
            drag -= 0.014
        else:
            l -= 14
            t -= 4
            mass *= 0.82
            power_mult *= 1.14
            spin_mult *= 1.12
            drag += 0.014
        return max(44, l), max(12, t), max(0.2, mass), spin_mult, power_mult, drag, elast

    if is_split_half:
        l = max(36, int(l * 0.52))
        t = max(8, int(t * 0.92))
        mass = max(0.35, mass * 0.52)
        spin_mult *= 1.28
        power_mult *= 1.06
        return l, t, mass, spin_mult, power_mult, drag, elast

    if not spec.get("has_cap", False) or cap_on:
        return max(24, l), max(8, t), max(0.2, mass), spin_mult, power_mult, drag, elast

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

    return max(24, l), max(8, t), max(0.2, mass), spin_mult, power_mult, drag, elast


def create_pen(x, y, angle, spec, theme, player_label, cap_on=True, pencil_on=True, is_split_half=False, piece_tag=""):
    l, t, mass, spin_mult, _, _, elast = get_effective_specs(spec, cap_on, pencil_on=pencil_on, is_split_half=is_split_half)
    body = RigidPenBody(mass, l, t, elast)
    body.position = Vec2(x, y)
    body.angle = angle
    moment = (mass * (l * l + t * t) / 12.0) * spin_mult
    body.set_moment(moment)
    label_suffix = f" [{piece_tag}]" if piece_tag else ""
    return {
        "body": body,
        "spec": spec,
        "theme": theme,
        "cap_on": bool(cap_on),
        "cap_toggled_this_round": False,
        "pencil_on": bool(pencil_on),
        "pencil_gone": False,
        "is_split_half": bool(is_split_half),
        "chalk_split_done": False,
        "chalk_damage": 0.0,
        "chalk_break_limit": CHALK_BREAK_METER_MAX * random.uniform(0.88, 1.16),
        "eff_length": l,
        "eff_thickness": t,
        "name": f"{player_label} ({spec['name']}{label_suffix})"
    }


def toggle_pen_cap(pen):
    if not pen or not isinstance(pen, dict):
        return False
    spec = pen.get("spec") or {}
    if not spec.get("has_cap", False) or pen.get("cap_toggled_this_round", False):
        return False

    new_cap_on = not bool(pen.get("cap_on", True))
    l, t, mass, spin_mult, _, _, elast = get_effective_specs(
        spec, new_cap_on, pencil_on=pen.get("pencil_on", True), is_split_half=pen.get("is_split_half", False)
    )
    pen["cap_on"] = new_cap_on
    pen["cap_toggled_this_round"] = True
    pen["eff_length"] = l
    pen["eff_thickness"] = t

    body = pen.get("body")
    if body is not None:
        safe_mass = max(0.2, float(mass))
        body.mass = safe_mass
        body.inv_mass = 1.0 / safe_mass
        body.length = float(l)
        body.thickness = float(t)
        body.elasticity = float(elast)
        body.set_moment((safe_mass * (l * l + t * t) / 12.0) * spin_mult)
    return True


def toggle_compass_pencil(pen):
    if not pen or not isinstance(pen, dict):
        return False
    spec = pen.get("spec") or {}
    if not spec.get("has_pencil", False):
        return False
    if pen.get("pencil_gone", False) or not pen.get("pencil_on", True):
        return False

    pen["pencil_on"] = False
    pen["pencil_gone"] = True

    l, t, mass, spin_mult, _, _, elast = get_effective_specs(
        spec, pen.get("cap_on", True), pencil_on=False, is_split_half=False
    )
    pen["eff_length"] = l
    pen["eff_thickness"] = t

    body = pen.get("body")
    if body is not None:
        safe_mass = max(0.2, float(mass))
        body.mass = safe_mass
        body.inv_mass = 1.0 / safe_mass
        body.length = float(l)
        body.thickness = float(t)
        body.elasticity = float(elast)
        body.set_moment((safe_mass * (l * l + t * t) / 12.0) * spin_mult)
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


def generate_worn_hazards(avoid_center=None):
    hazards = []

    def clear_of_spawns_and_stamp(px, py, clearance):
        if (
            math.hypot(px - P1_SPAWN[0], py - P1_SPAWN[1]) < clearance
            or math.hypot(px - P2_SPAWN[0], py - P2_SPAWN[1]) < clearance
        ):
            return False
        if avoid_center is not None and math.hypot(px - avoid_center[0], py - avoid_center[1]) < 150:
            return False
        return True

    for _ in range(200):
        px = random.randint(DESK_BASE_RECT.left + 150, DESK_BASE_RECT.right - 150)
        py = random.randint(DESK_BASE_RECT.top + 95, DESK_BASE_RECT.bottom - 95)
        if clear_of_spawns_and_stamp(px, py, 140):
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
        px = random.randint(DESK_BASE_RECT.left + 110, DESK_BASE_RECT.right - 110)
        py = random.randint(DESK_BASE_RECT.top + 75, DESK_BASE_RECT.bottom - 75)
        if not clear_of_spawns_and_stamp(px, py, 115):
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
        px = random.randint(DESK_BASE_RECT.left + 100, DESK_BASE_RECT.right - 100)
        py = random.randint(DESK_BASE_RECT.top + 70, DESK_BASE_RECT.bottom - 70)
        if not clear_of_spawns_and_stamp(px, py, 105):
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
    p1 = create_pen(P1_SPAWN[0], P1_SPAWN[1], -math.pi / 2, p1_spec, P1_THEME, "Player 1", cap_on=True, pencil_on=True)
    p2 = create_pen(P2_SPAWN[0], P2_SPAWN[1], -math.pi / 2, p2_spec, P2_THEME, get_p2_name(), cap_on=True, pencil_on=True)
    return [p1, p2]


def setup_koth_round(winner_idx, winner_pen_data, new_loser_spec):
    wx, wy = winner_pen_data["pos"]
    w_angle = winner_pen_data["angle"]
    w_spec = winner_pen_data["spec"]
    w_cap = winner_pen_data.get("cap_on", True)
    w_pencil = winner_pen_data.get("pencil_on", True)
    p2_lbl = get_p2_name()

    if winner_idx == 0:
        p1 = create_pen(wx, wy, w_angle, w_spec, P1_THEME, "Player 1", cap_on=w_cap, pencil_on=w_pencil)
        p1["pencil_gone"] = bool(winner_pen_data.get("pencil_gone", False))
        p2 = create_pen(P2_SPAWN[0], P2_SPAWN[1], -math.pi / 2, new_loser_spec, P2_THEME, p2_lbl, cap_on=True, pencil_on=True)
    else:
        p1 = create_pen(P1_SPAWN[0], P1_SPAWN[1], -math.pi / 2, new_loser_spec, P1_THEME, "Player 1", cap_on=True, pencil_on=True)
        p2 = create_pen(wx, wy, w_angle, w_spec, P2_THEME, p2_lbl, cap_on=w_cap, pencil_on=w_pencil)
        p2["pencil_gone"] = bool(winner_pen_data.get("pencil_gone", False))

    return [p1, p2]


_PEN_BASE_CACHE = {}
_DESK_BASE_CACHE = {}

CAPART_PALETTE = {
    "045_fine": {
        "top": (145, 197, 255),
        "mid": (40, 120, 223),
        "bot": (22, 74, 156),
        "cap": (231, 237, 245),
        "cap_l": 24,
        "nib": (200, 212, 228),
        "thin": 2,
    },
    "perm_marker": {
        "top": (255, 136, 136),
        "mid": (216, 61, 61),
        "bot": (142, 23, 32),
        "cap": (220, 226, 233),
        "cap_l": 23,
        "nib": (43, 47, 54),
        "thin": 0,
        "band": (240, 200, 79),
    },
    "rubber_grip": {
        "top": (118, 217, 189),
        "mid": (22, 134, 110),
        "bot": (7, 91, 73),
        "cap": (232, 237, 242),
        "cap_l": 23,
        "nib": (200, 212, 228),
        "thin": 0,
        "grip": True,
    },
    "highlighter": {
        "top": (255, 242, 123),
        "mid": (216, 165, 29),
        "bot": (181, 138, 0),
        "cap": (231, 237, 244),
        "cap_l": 24,
        "nib": (255, 247, 176),
        "thin": 0,
        "chisel": True,
    },
}


def _draw_shaded_rrect(target, x, y, w, h, radius, grad_surf, stroke_col=(38, 49, 61), stroke_w=2):
    w = max(2, int(w))
    h = max(2, int(h))
    mask = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, w, h), border_radius=radius)
    piece = pygame.transform.smoothscale(grad_surf, (w, h))
    piece.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    target.blit(piece, (int(x), int(y)))
    if stroke_col and stroke_w > 0:
        pygame.draw.rect(target, stroke_col, (int(x), int(y), w, h), width=stroke_w, border_radius=radius)


def _build_hires_pen_surface(spec, primary_color, accent_color, cap_on=True, pencil_on=True, is_split_half=False):
    raw_l, raw_t, _, _, _, _, _ = get_effective_specs(spec, cap_on, pencil_on=pencil_on, is_split_half=is_split_half)
    base_l = max(16, int(raw_l))
    base_t = max(8, int(raw_t))
    s = SUPERSAMPLE
    l = max(16, base_l * s)
    t = max(8, base_t * s)

    pad = 8 * s
    surf = pygame.Surface((l + pad * 2, t + pad * 2), pygame.SRCALPHA)
    ox, oy = pad, pad
    pid = spec.get("id", "045_fine")
    stroke_col = (38, 49, 61)
    sw = max(2, int(1.5 * s))

    if pid in CAPART_PALETTE:
        art = CAPART_PALETTE[pid]
        grad = _make_vertical_gradient(16, max(8, t), art["top"], art["mid"], art["bot"])
        th = art["thin"] * s
        cap_l = art["cap_l"] * s
        body_w = (l - (cap_l - 7 * s)) if cap_on else (l - 7 * s)
        body_h = max(4 * s, t - th * 2)

        _draw_shaded_rrect(surf, ox, oy + th, body_w, body_h, 6 * s, grad, stroke_col=stroke_col, stroke_w=sw)
        hi_w = max(10 * s, body_w - 26 * s)
        pygame.draw.rect(surf, (255, 255, 255, 92), (ox + 6 * s, oy + th + 3 * s, hi_w, max(2, 2 * s)), border_radius=s)

        if art.get("grip"):
            g0 = ox + (l // 2 - 55 * s if cap_on else l // 2 - 40 * s)
            gw = 31 * s
            pygame.draw.rect(surf, (37, 42, 49), (g0, oy - s, gw, t + 2 * s), border_radius=3 * s)
            for gx in range(int(g0 + 4 * s), int(g0 + 28 * s), max(3, 5 * s)):
                pygame.draw.line(surf, (125, 135, 145), (gx, oy + 2 * s), (gx, oy + t - 2 * s), max(1, int(1.4 * s)))

        if cap_on:
            cap_x = ox + l - cap_l
            pygame.draw.rect(surf, art["cap"], (cap_x, oy - s, cap_l, t + 2 * s), border_radius=5 * s)
            pygame.draw.rect(surf, stroke_col, (cap_x, oy - s, cap_l, t + 2 * s), width=max(1, int(1.2 * s)), border_radius=5 * s)
            pygame.draw.rect(surf, (139, 151, 168), (cap_x + 4 * s, oy + 2 * s, max(4 * s, cap_l - 10 * s), max(2, 2 * s)), border_radius=s)
            if "band" in art:
                pygame.draw.rect(surf, art["band"], (cap_x - 7 * s, oy + s, 7 * s, max(2 * s, t - 2 * s)))
        else:
            tx = ox + l - 7 * s
            if art.get("chisel"):
                pts = [
                    (tx, oy + 3 * s),
                    (ox + l + s, oy + 7 * s),
                    (ox + l + s, oy + t - 7 * s),
                    (tx, oy + t - 3 * s),
                ]
            else:
                mid_y = oy + t // 2
                pts = [
                    (tx, oy + th + 2 * s),
                    (ox + l + 3 * s, mid_y - max(1, int(1.5 * s))),
                    (ox + l + 3 * s, mid_y + max(1, int(1.5 * s))),
                    (tx, oy + t - th - 2 * s),
                ]
            pygame.draw.polygon(surf, art["nib"], pts)
            pygame.draw.polygon(surf, stroke_col, pts, width=max(1, s))

        ring_x = ox + 12 * s
        pygame.draw.rect(surf, primary_color, (ring_x, oy + th + s, 7 * s, max(2 * s, body_h - 2 * s)), border_radius=2 * s)

    elif pid == "compass":
        cx0 = ox + int(l * 0.16)
        cy0 = oy + t // 2
        arm1_end = (ox + int(l * 0.87), oy + int(t * 0.18))
        arm2_end = (ox + int(l * 0.88), oy + int(t * 0.84))

        pygame.draw.line(surf, (157, 169, 185), (cx0, cy0), arm1_end, max(4, 9 * s))
        pygame.draw.line(surf, (225, 230, 238), (cx0, cy0), arm2_end, max(3, 5 * s))

        pygame.draw.circle(surf, (101, 115, 134), (cx0, cy0), 11 * s)
        pygame.draw.circle(surf, primary_color, (cx0, cy0), 7 * s)
        pygame.draw.circle(surf, (217, 224, 233), (cx0, cy0), 4 * s)

        pygame.draw.line(surf, (52, 62, 76), arm1_end, (ox + int(l * 0.96), oy + int(t * 0.07)), max(2, 2 * s))
        pygame.draw.line(surf, (52, 62, 76), arm2_end, (ox + int(l * 0.98), oy + int(t * 0.96)), max(2, 2 * s))

        if pencil_on:
            p_start = (ox + l // 2, oy + int(t * 0.74))
            p_end = (ox + int(l * 0.92), oy + int(t * 0.84))
            pygame.draw.line(surf, (214, 165, 44), p_start, p_end, max(3, 5 * s))
            pygame.draw.circle(surf, primary_color, p_start, max(2, 3 * s))

    elif pid == "chalk":
        grad = _make_vertical_gradient(16, max(8, t), (255, 255, 255), (240, 233, 216), (200, 195, 185))
        _draw_shaded_rrect(surf, ox, oy, l, t, 5 * s, grad, stroke_col=(170, 166, 158), stroke_w=sw)
        pygame.draw.rect(surf, (255, 255, 255, 230), (ox + 6 * s, oy + 3 * s, max(4 * s, l - 12 * s), max(2, 3 * s)), border_radius=s)
        pygame.draw.rect(surf, primary_color, (ox + int(l * 0.27), oy + 2 * s, max(4 * s, int(l * 0.12)), max(2 * s, t - 4 * s)))
        mid_x = ox + int(l * 0.52)
        for dy in range(oy + 2 * s, oy + t - 2 * s, max(3, 6 * s)):
            pygame.draw.line(surf, (184, 178, 167), (mid_x, dy), (mid_x, min(oy + t - 2 * s, dy + 3 * s)), max(1, s))

    elif pid == "eraser":
        grad = _make_vertical_gradient(16, max(8, t), (255, 240, 242), (242, 244, 248), (216, 220, 226))
        _draw_shaded_rrect(surf, ox, oy, l, t, 7 * s, grad, stroke_col=(174, 181, 191), stroke_w=sw)
        sleeve_x = ox + int(l * 0.20)
        sleeve_w = max(6 * s, int(l * 0.60))
        sleeve_col = _lerp_color((232, 137, 152), primary_color, 0.35)
        pygame.draw.rect(surf, sleeve_col, (sleeve_x, oy + s, sleeve_w, max(2 * s, t - 2 * s)), border_radius=3 * s)
        pygame.draw.rect(surf, (255, 241, 243), (ox + int(l * 0.23), oy + 4 * s, max(4 * s, int(l * 0.54)), max(2 * s, t - 8 * s)), width=max(2, 2 * s), border_radius=2 * s)
        pygame.draw.rect(surf, (185, 193, 203), (ox + 6 * s, oy + 3 * s, 4 * s, max(2 * s, t - 6 * s)))
        pygame.draw.rect(surf, (185, 193, 203), (ox + l - 10 * s, oy + 3 * s, 4 * s, max(2 * s, t - 6 * s)))

    shadow_mask = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
    alpha_mask = pygame.mask.from_surface(surf)
    shadow_img = alpha_mask.to_surface(setcolor=(0, 0, 0, 72), unsetcolor=(0, 0, 0, 0))
    shadow_mask.blit(shadow_img, (0, 5 * s))
    shadow_mask.blit(surf, (0, 0))
    return shadow_mask


def render_pen_surface(spec, primary_color, accent_color, scale=1.0, cap_on=True, pencil_on=True, is_split_half=False):
    raw_l, raw_t, _, _, _, _, _ = get_effective_specs(spec, cap_on, pencil_on=pencil_on, is_split_half=is_split_half)
    safe_scale = max(0.15, float(scale))
    pad = 8
    target_w = max(24, int((raw_l + pad * 2) * safe_scale))
    target_h = max(14, int((raw_t + pad * 2) * safe_scale))

    cache_key = (spec.get("id", "045_fine"), primary_color, accent_color, bool(cap_on), bool(pencil_on), bool(is_split_half))
    hires = _PEN_BASE_CACHE.get(cache_key)
    if hires is None:
        hires = _build_hires_pen_surface(
            spec, primary_color, accent_color, cap_on=cap_on, pencil_on=pencil_on, is_split_half=is_split_half
        )
        _PEN_BASE_CACHE[cache_key] = hires

    if target_w == hires.get_width() and target_h == hires.get_height():
        return hires
    return pygame.transform.smoothscale(hires, (target_w, target_h))


def draw_pen(surface, pen, boosted=False, fall_scale=1.0):
    if not pen or "body" not in pen:
        return
    body = pen["body"]
    cx, cy = int(body.position.x), int(body.position.y)

    if boosted and fall_scale >= 0.99:
        pulse = math.sin(pygame.time.get_ticks() / 90.0) * 3.0
        glow_r = int(pen["eff_length"] * 0.55 + pulse)
        pygame.draw.circle(surface, (255, 214, 80), (cx, cy), glow_r, width=3)

    surf = render_pen_surface(
        pen["spec"],
        pen["theme"]["primary"],
        pen["theme"]["accent"],
        scale=fall_scale,
        cap_on=pen.get("cap_on", True),
        pencil_on=pen.get("pencil_on", True),
        is_split_half=pen.get("is_split_half", False),
    )

    rotated = pygame.transform.rotate(surf, -math.degrees(body.angle))
    rect = rotated.get_rect(center=(cx, cy))
    surface.blit(rotated, rect.topleft)


def draw_dashed_circle(surface, color, center, radius, width=2, dash_deg=14, gap_deg=12):
    cx, cy = int(center[0]), int(center[1])
    r = max(4, int(radius))
    rect = pygame.Rect(cx - r, cy - r, r * 2, r * 2)
    step = dash_deg + gap_deg
    for deg in range(0, 360, step):
        a1 = math.radians(deg)
        a2 = math.radians(min(360, deg + dash_deg))
        pygame.draw.arc(surface, color, rect, a1, a2, width)


def pens_stopped(pens_list):
    for p in pens_list:
        if p and "body" in p:
            if p["body"].velocity.length > 8 or abs(p["body"].angular_velocity) > 0.22:
                return False
    return True


def get_active_desk_rect():
    if sudden_death_stage <= 0:
        return DESK_BASE_RECT
    shrink_x = min((DESK_BASE_RECT.width - SUDDEN_DEATH_MIN_W) // 2, sudden_death_stage * SUDDEN_DEATH_STEP_X)
    shrink_y = min((DESK_BASE_RECT.height - SUDDEN_DEATH_MIN_H) // 2, sudden_death_stage * SUDDEN_DEATH_STEP_Y)
    return DESK_BASE_RECT.inflate(-shrink_x * 2, -shrink_y * 2)


def is_off_desk(pen):
    pos = pen["body"].position
    return not get_active_desk_rect().collidepoint(pos.x, pos.y)


def get_grab_point(pen, touch_pos):
    if not pen or "body" not in pen:
        return None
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
    cur_desk = get_active_desk_rect()
    if not cur_desk.collidepoint(tip1.x, tip1.y) or not cur_desk.collidepoint(tip2.x, tip2.y):
        body.angle = old_angle
        return False

    return True


def spawn_chalk_split_halves(chalk_pen):
    body = chalk_pen["body"]
    spec = chalk_pen["spec"]
    theme = chalk_pen["theme"]
    player_label = "Player 1" if theme is P1_THEME else get_p2_name()

    ang = body.angle
    along_x, along_y = math.cos(ang), math.sin(ang)
    perp_x, perp_y = -along_y, along_x

    offset_dist = max(24.0, chalk_pen["eff_length"] * 0.34)
    h1 = create_pen(
        body.position.x - along_x * offset_dist + perp_x * 4.0,
        body.position.y - along_y * offset_dist + perp_y * 4.0,
        ang + 0.14,
        spec,
        theme,
        player_label,
        cap_on=True,
        pencil_on=True,
        is_split_half=True,
        piece_tag="HALF A",
    )
    h2 = create_pen(
        body.position.x + along_x * offset_dist - perp_x * 4.0,
        body.position.y + along_y * offset_dist - perp_y * 4.0,
        ang - 0.14,
        spec,
        theme,
        player_label,
        cap_on=True,
        pencil_on=True,
        is_split_half=True,
        piece_tag="HALF B",
    )

    sep_speed = 92.0
    h1["body"].velocity = Vec2(
        body.velocity.x - along_x * sep_speed + perp_x * (sep_speed * 0.65),
        body.velocity.y - along_y * sep_speed + perp_y * (sep_speed * 0.65),
    )
    h2["body"].velocity = Vec2(
        body.velocity.x + along_x * sep_speed - perp_x * (sep_speed * 0.65),
        body.velocity.y + along_y * sep_speed - perp_y * (sep_speed * 0.65),
    )
    h1["body"].angular_velocity = body.angular_velocity + 4.2
    h2["body"].angular_velocity = body.angular_velocity - 4.2

    for _ in range(18):
        chalk_trails.append((
            body.position.x + random.uniform(-22, 22),
            body.position.y + random.uniform(-22, 22),
        ))
        if len(chalk_trails) > 260:
            chalk_trails.pop(0)

    return h1, h2


def get_player_active_pens(player_idx):
    if player_idx == 0:
        if chalk_pieces:
            return [cp for cp in chalk_pieces if not cp.get("out", False)]
        return [] if out_flags[0] else ([pens[0]] if len(pens) > 0 else [])
    else:
        if chalk_pieces_p2:
            return [cp for cp in chalk_pieces_p2 if not cp.get("out", False)]
        return [] if out_flags[1] else ([pens[1]] if len(pens) > 1 else [])


def get_all_active_pens():
    all_p = []
    if chalk_pieces:
        all_p.extend([cp for cp in chalk_pieces if not cp.get("out", False)])
    elif not out_flags[0] and len(pens) > 0:
        all_p.append(pens[0])

    if chalk_pieces_p2:
        all_p.extend([cp for cp in chalk_pieces_p2 if not cp.get("out", False)])
    elif not out_flags[1] and len(pens) > 1:
        all_p.append(pens[1])

    return all_p


# ---------- survival tier effects: hazards everywhere, solid obstacles, night ----------
SURVIVAL_TIER_HAZARDS = 12
SURVIVAL_TIER_OBSTACLES = 20
SURVIVAL_TIER_NIGHT = 25
SURVIVAL_TIER_CPU_FIRST = 30
OBSTACLES = []
OBSTACLE_KINDS = {"eraser": (84, 36), "case": (124, 44), "book": (96, 62)}
_NIGHT_CACHE = {}

# Embedded desk wave stamp & blackboard duster transition state
wave_stamp_state = {
    "current_wave": 1,
    "prev_wave": None,
    "duster_active": False,
    "duster_progress": 0.0,
    "duster_speed": 1.45,
    "duster_dust": [],
}


def _desk_duster_pos(t, desk_rect):
    y = desk_rect.centery - 48.0 + t * 92.0
    x = desk_rect.centerx + math.sin(t * math.pi * 2.5) * 145.0
    angle = math.cos(t * math.pi * 2.5) * -14.0
    return x, y, angle


def trigger_desk_wave_change(new_wave):
    prev = wave_stamp_state["current_wave"]
    if new_wave != prev:
        wave_stamp_state["prev_wave"] = prev
        wave_stamp_state["current_wave"] = new_wave
        wave_stamp_state["duster_active"] = True
        wave_stamp_state["duster_progress"] = 0.0
        wave_stamp_state["duster_dust"] = []


def update_wave_stamp(dt):
    if not wave_stamp_state["duster_active"]:
        return
    wave_stamp_state["duster_progress"] += wave_stamp_state["duster_speed"] * dt
    t = min(1.0, wave_stamp_state["duster_progress"])
    d_x, d_y, _ = _desk_duster_pos(t, DESK_BASE_RECT)
    dust = wave_stamp_state["duster_dust"]
    for _ in range(4):
        dust.append([
            d_x + random.uniform(-34, 34),
            d_y + random.uniform(-10, 12),
            random.uniform(-18, 18),
            random.uniform(18, 52),
            random.uniform(0.45, 0.85),
            random.uniform(3.0, 6.5),
        ])
    for p in dust:
        p[0] += p[2] * dt
        p[1] += p[3] * dt
        p[4] -= dt
    wave_stamp_state["duster_dust"] = [p for p in dust if p[4] > 0]
    if wave_stamp_state["duster_progress"] >= 1.0:
        wave_stamp_state["duster_active"] = False
        wave_stamp_state["duster_progress"] = 0.0
        wave_stamp_state["duster_dust"] = []
        wave_stamp_state["prev_wave"] = None


def survival_effect_active(min_wave):
    return game_mode == "survival" and surv["cleared"] + 1 >= min_wave


def desk_hazards_active(surf_spec):
    return surf_spec["id"] == "worn" or survival_effect_active(SURVIVAL_TIER_HAZARDS)


def _build_obstacle_surface(kind, w, h):
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    if kind == "eraser":
        pygame.draw.rect(surf, (238, 152, 174), (0, 0, w, h), border_radius=8)
        pygame.draw.rect(surf, (58, 88, 168), (w // 3, 0, w // 3, h))
        pygame.draw.rect(surf, (196, 108, 132), (0, 0, w, h), width=2, border_radius=8)
    elif kind == "case":
        pygame.draw.rect(surf, (62, 104, 168), (0, 0, w, h), border_radius=10)
        pygame.draw.line(surf, (205, 218, 240), (12, h // 2), (w - 12, h // 2), 3)
        pygame.draw.rect(surf, (235, 238, 245), (w - 26, h // 2 - 6, 12, 12), border_radius=3)
        pygame.draw.rect(surf, (38, 70, 120), (0, 0, w, h), width=2, border_radius=10)
    else:
        pygame.draw.rect(surf, (176, 58, 58), (0, 0, w, h), border_radius=5)
        pygame.draw.rect(surf, (120, 34, 34), (0, 0, 12, h), border_top_left_radius=5, border_bottom_left_radius=5)
        pygame.draw.rect(surf, (242, 234, 212), (14, h - 9, w - 20, 5))
        pygame.draw.rect(surf, (92, 24, 24), (0, 0, w, h), width=2, border_radius=5)
    return surf


def make_obstacle(kind, x, y, angle):
    w, h = OBSTACLE_KINDS[kind]
    body = RigidPenBody(1000.0, w, h, 0.7)
    body.position = Vec2(x, y)
    body.angle = angle
    body.inv_mass = 0.0
    body.inv_moment = 0.0
    img = pygame.transform.rotate(_build_obstacle_surface(kind, w, h), -math.degrees(angle))
    shadow = img.copy()
    shadow.fill((0, 0, 0, 90), special_flags=pygame.BLEND_RGBA_MULT)
    return {"pen": {"body": body}, "kind": kind, "img": img, "shadow": shadow}


def generate_survival_obstacles(avoid_points, count):
    OBSTACLES.clear()
    desk = DESK_BASE_RECT
    margin = 70
    min_clear = 105
    tries = 0
    kinds = list(OBSTACLE_KINDS.keys())
    stamp_center = (desk.centerx, desk.centery - 6)
    avoid = list(avoid_points) if avoid_points else []

    def _blocked(x, y):
        if abs(x - stamp_center[0]) < 140 and abs(y - stamp_center[1]) < 58:
            return True
        if any(math.hypot(x - ax, y - ay) < min_clear for ax, ay in avoid):
            return True
        if any(math.hypot(x - o["pen"]["body"].position.x, y - o["pen"]["body"].position.y) < min_clear for o in OBSTACLES):
            return True
        return False

    while len(OBSTACLES) < count and tries < 800:
        tries += 1
        x = random.uniform(desk.left + margin, desk.right - margin)
        y = random.uniform(desk.top + margin, desk.bottom - margin)
        if _blocked(x, y):
            continue
        OBSTACLES.append(make_obstacle(random.choice(kinds), x, y, random.uniform(0.0, math.pi)))

    # Fallback anchors if random placement could not fit enough objects
    if len(OBSTACLES) < count:
        anchors = [
            (desk.centerx - 180, desk.centery + 70),
            (desk.centerx + 180, desk.centery - 70),
            (desk.centerx, desk.centery + 100),
            (desk.centerx - 220, desk.centery - 40),
            (desk.centerx + 220, desk.centery + 40),
        ]
        for ax, ay in anchors:
            if len(OBSTACLES) >= count:
                break
            if _blocked(ax, ay):
                continue
            OBSTACLES.append(make_obstacle(random.choice(kinds), ax, ay, random.uniform(-0.4, 0.4)))


def active_obstacles():
    if not OBSTACLES:
        return []
    rect = get_active_desk_rect()
    return [o for o in OBSTACLES if rect.collidepoint(o["pen"]["body"].position.x, o["pen"]["body"].position.y)]


def step_desk_physics(sim_pens, surf_spec, dt, substeps=PHYSICS_SUBSTEPS):
    hz_scale = dt * 60.0 * substeps
    for p in sim_pens:
        body = p["body"]
        spec = p["spec"]
        is_rubber_grip = (spec["id"] == "rubber_grip")
        speed = body.velocity.length

        slope_start_speed = 42.0
        if surf_spec["slope_pull"] > 0 and speed > slope_start_speed:
            active_desk = get_active_desk_rect()
            dist_to_bottom = active_desk.bottom - body.position.y
            if dist_to_bottom > 28.0:
                speed_fade = min(1.0, (speed - slope_start_speed) / 95.0)
                edge_fade = min(1.0, max(0.0, (dist_to_bottom - 28.0) / 70.0))
                slope_factor = 0.55 if is_rubber_grip else 0.85
                broadside = 0.72 + 0.35 * abs(math.cos(body.angle))
                body.velocity.y += (surf_spec["slope_pull"] * slope_factor * broadside * speed_fade * edge_fade) * dt
                body.velocity.x += (body.angular_velocity * body.velocity.y * 0.015) * dt

        _, _, _, _, _, native_drag, _ = get_effective_specs(
            spec, p["cap_on"], pencil_on=p.get("pencil_on", True), is_split_half=p.get("is_split_half", False)
        )
        base_drag = min(0.985, max(0.82, native_drag + surf_spec["drag_offset"] - DESK_GRIP_EXTRA))
        if p.get("glide_boost"):
            base_drag = min(0.985, base_drag + 0.03)

        if desk_hazards_active(surf_spec) and speed > 8:
            for h in WORN_HAZARDS:
                if point_in_oriented_ellipse((body.position.x, body.position.y), h):
                    if h["kind"] == "deadzone":
                        base_drag -= 0.068
                        body.angular_velocity *= 0.85 ** hz_scale
                    elif h["kind"] == "streak":
                        base_drag -= 0.016
                        twist = 0.025 if is_rubber_grip else 0.062
                        body.angular_velocity += twist * hz_scale * (1 if math.sin(h["angle"]) >= 0 else -1)
                    else:
                        base_drag -= 0.015
                        jolt = 0.014 if is_rubber_grip else 0.032
                        body.angular_velocity += jolt * hz_scale * (1 if (int(h["pos"][0]) % 2 == 0) else -1)
                    break

        sub_drag = max(0.80, base_drag) ** (dt * 60.0)
        body.velocity.x *= sub_drag
        body.velocity.y *= sub_drag
        body.angular_velocity *= sub_drag

        body.position.x += body.velocity.x * dt
        body.position.y += body.velocity.y * dt
        body.angle += body.angular_velocity * dt

        if body.velocity.length < 9.5 and abs(body.angular_velocity) < 0.24:
            body.velocity.x = 0.0
            body.velocity.y = 0.0
            body.angular_velocity = 0.0

    for i in range(len(sim_pens)):
        for j in range(i + 1, len(sim_pens)):
            resolve_obb_collision(sim_pens[i], sim_pens[j])

    if OBSTACLES:
        for ob in active_obstacles():
            for p in sim_pens:
                resolve_obb_collision(p, ob["pen"])


def execute_flick_on_pen(active_pen, player_idx, grab_pt, target_pull_vec):
    global pen_touched_this_shot, shot_count_in_round, active_boost_player, boost_notice, turn
    global online_shot_seq, online_last_shooter, online_snapshot_ok_seq
    if not active_pen or "body" not in active_pen:
        return False
    body = active_pen["body"]
    spec = active_pen["spec"]
    anchor_world = body.local_to_world(grab_pt)

    dx, dy = target_pull_vec
    pull_dist = math.hypot(dx, dy)
    if pull_dist <= 12:
        return False

    clamped_pull = min(pull_dist, MAX_PULL)
    if player_idx in term_stats:
        term_stats[player_idx]["flicks"] += 1
        active_flick_dist[player_idx] = 0.0
        if player_idx == 0:
            pid = spec["id"]
            pen_flick_session[pid] = pen_flick_session.get(pid, 0) + 1

    is_boosted = (game_mode == "tactical" and active_boost_player == player_idx)
    _, _, _, _, power_mult, _, _ = get_effective_specs(
        spec, active_pen["cap_on"], pencil_on=active_pen.get("pencil_on", True), is_split_half=active_pen.get("is_split_half", False)
    )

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

    if player_idx == 0 and game_mode == "survival" and surv["armed"]:
        used = list(surv["armed"])
        if "power" in used:
            power_mult *= 1.5
            body.mass *= 1.45
            body.inv_mass = 1.0 / body.mass
        if "speed" in used:
            power_mult *= 1.25
            active_pen["glide_boost"] = True
        survival_consume_boosters(used)
        fx_used = [k for k in used if k in BOOST_FX_COLORS]
        if fx_used:
            active_pen["boost_fx"] = fx_used
            fx_boost_burst((body.position.x, body.position.y), fx_used)

    power = clamped_pull * power_mult * FLICK_POWER_SCALE
    angle = math.atan2(dy, dx)
    impulse = (math.cos(angle) * power, math.sin(angle) * power)
    orig_inv_moment = body.inv_moment
    body.inv_moment = orig_inv_moment * SPIN_TORQUE_SCALE
    body.apply_impulse_at_world_point(impulse, anchor_world)
    body.inv_moment = orig_inv_moment

    pen_touched_this_shot = False
    shot_count_in_round += 1
    online_shot_seq += 1
    online_last_shooter = player_idx
    online_snapshot_ok_seq = online_shot_seq
    if is_boosted:
        active_boost_player = None
        boost_notice = ""

    trigger_haptic(HAPTIC_FLICK_MS, event_scale=min(1.5, 0.75 + (clamped_pull / float(MAX_PULL)) * 0.75))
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
        pencil_on=p0_src.get("pencil_on", True),
    )
    sim_p1 = create_pen(
        p1_src["body"].position.x,
        p1_src["body"].position.y,
        p1_src["body"].angle,
        p1_src["spec"],
        P2_THEME,
        "CPU",
        cap_on=cap_on_state,
        pencil_on=p1_src.get("pencil_on", True),
    )
    sim_pens = [sim_p0, sim_p1]

    is_boosted = (game_mode == "tactical" and active_boost_player == 1)
    _, _, _, _, power_mult, _, _ = get_effective_specs(sim_p1["spec"], cap_on_state, pencil_on=sim_p1.get("pencil_on", True))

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
            hit_now, _, _ = resolve_obb_collision(sim_p0, sim_p1)
            if not touched and (hit_now or pens_touching(sim_p0, sim_p1, padding=2.0)):
                touched = True

        active_desk = get_active_desk_rect()
        if not active_desk.collidepoint(sim_p0["body"].position.x, sim_p0["body"].position.y):
            p0_out = True
        if not active_desk.collidepoint(sim_p1["body"].position.x, sim_p1["body"].position.y):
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

    active_desk = get_active_desk_rect()
    p0x, p0y = sim_p0["body"].position.x, sim_p0["body"].position.y
    p0_edge_margin = min(
        p0x - active_desk.left,
        active_desk.right - p0x,
        p0y - active_desk.top,
        active_desk.bottom - p0y,
    )
    score += max(0.0, (230.0 - p0_edge_margin)) * 1.65

    p1x, p1y = sim_p1["body"].position.x, sim_p1["body"].position.y
    p1_edge_margin = min(
        p1x - active_desk.left,
        active_desk.right - p1x,
        p1y - active_desk.top,
        active_desk.bottom - p1y,
    )
    if p1_edge_margin < 55.0:
        score -= (55.0 - p1_edge_margin) * 4.5

    if desk_hazards_active(surf_spec):
        for h in WORN_HAZARDS:
            if h["kind"] == "deadzone" and point_in_oriented_ellipse((p1x, p1y), h):
                score -= 280.0

    final_dist = math.hypot(p0x - p1x, p0y - p1y)
    score -= final_dist * 0.12

    return score


def cpu_choose_item():
    is_fp = (game_mode == "freeplay") and not online_mode_active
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
        elif is_fp and sid in ("compass", "chalk", "eraser"):
            w = 1.7
        weights.append(w)

    return random.choices(pool, weights=weights, k=1)[0]


def cpu_plan_shot():
    active_p1 = get_player_active_pens(0)
    active_p2 = get_player_active_pens(1)
    cpu_pen = active_p2[0] if active_p2 else pens[1]
    hum_pen = active_p1[0] if active_p1 else pens[0]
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
        return cpu_pen, grab_pt, (math.cos(ang) * pull, math.sin(ang) * pull), False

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
        slope_offsets = [0.0, -28.0] if SURFACES[selected_surface_idx]["slope_pull"] > 0 else [0.0]
    else:
        grab_offsets = [0.0, 0.26]
        power_candidates = [75.0, 112.0, 146.0]
        slope_offsets = [0.0]

    for cap_state in cap_states_to_test:
        eff_l, _, _, _, _, _, _ = get_effective_specs(spec, cap_state, pencil_on=cpu_pen.get("pencil_on", True))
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

    return cpu_pen, g_pt, (math.cos(ang) * mag, math.sin(ang) * mag), do_cap


def _clamp_point_to_screen(x, y, margin_x=115, margin_y=55):
    cx = max(margin_x, min(WIDTH - margin_x, float(x)))
    cy = max(margin_y, min(HEIGHT - margin_y, float(y)))
    return cx, cy


fx_state = {"parts": [], "texts": [], "shake": 0.0}


def fx_burst(x, y, count, color, spd=260.0):
    for _ in range(int(count)):
        a = random.uniform(0.0, math.tau)
        v = spd * (0.3 + random.random())
        fx_state["parts"].append({
            "x": float(x),
            "y": float(y),
            "vx": math.cos(a) * v,
            "vy": math.sin(a) * v,
            "life": 0.45 + random.random() * 0.4,
            "color": color,
            "r": 2.0 + random.random() * 3.0,
        })


BOOST_FX_COLORS = {"power": (255, 150, 190), "speed": (130, 215, 255)}


def fx_bubbles(x, y, count, colors, spd, r_lo, r_hi, rise=0.0):
    for _ in range(int(count)):
        a = random.uniform(0.0, math.tau)
        v = spd * (0.3 + random.random())
        fx_state["parts"].append({
            "x": float(x) + random.uniform(-6, 6), "y": float(y) + random.uniform(-6, 6),
            "vx": math.cos(a) * v, "vy": math.sin(a) * v - rise,
            "life": 0.55 + random.random() * 0.5,
            "color": random.choice(colors),
            "r": random.uniform(r_lo, r_hi),
            "ring": True,
        })


def fx_boost_burst(pos, kinds):
    x, y = pos
    if "power" in kinds:
        fx_bubbles(x, y, 20, [(255, 150, 190), (255, 224, 120), (255, 255, 255)], 300.0, 4.0, 9.0, rise=30.0)
        fx_state["shake"] = max(fx_state["shake"], 7.0)
    if "speed" in kinds:
        fx_bubbles(x, y, 14, [(130, 215, 255), (190, 235, 255)], 220.0, 3.0, 6.0, rise=10.0)


def fx_boost_trail(pen):
    kinds = pen.get("boost_fx")
    if not kinds:
        return
    body = pen["body"]
    for kind in kinds:
        if kind == "power":
            fx_bubbles(body.position.x, body.position.y, 1, [(255, 150, 190), (255, 224, 120)], 40.0, 3.0, 7.0, rise=22.0)
        elif kind == "speed":
            fx_bubbles(body.position.x, body.position.y, 2, [(130, 215, 255), (190, 235, 255)], 30.0, 2.0, 4.0, rise=12.0)


def fx_floater(text, x, y, color=(255, 233, 168), life=2.65):
    fx_state["texts"].append({
        "text": str(text),
        "x": float(x),
        "y": float(y),
        "life": float(life),
        "color": color,
    })


def fx_on_hit(cx, cy, hit_impulse, pen_a, pen_b):
    hit_val = hit_impulse * 4.5
    if hit_val < 0.6:
        return
    same_owner = (pen_a["theme"] is pen_b["theme"])
    col = (255, 255, 255) if same_owner else (255, 217, 138)

    if hit_val < 28.0:
        t = hit_val / 28.0
        count = 2 if t < 0.5 else 3
        spd = 65.0 + t * 55.0
        for _ in range(count):
            a = random.uniform(0.0, math.tau)
            v = spd * (0.4 + random.random() * 0.6)
            fx_state["parts"].append({
                "x": float(cx),
                "y": float(cy),
                "vx": math.cos(a) * v,
                "vy": math.sin(a) * v,
                "life": 0.18 + random.random() * 0.18,
                "color": col,
                "r": 1.5 + random.random() * 1.1,
            })
    else:
        count = min(16, int(4 + hit_val / 28.0))
        fx_burst(cx, cy, count, col, spd=185.0 + min(275.0, hit_val))
        fx_state["shake"] = min(9.0, fx_state["shake"] + hit_val / 58.0)
        hit_ms = min(HAPTIC_HIT_MAX_MS, int(HAPTIC_HIT_BASE_MS + hit_val / 18.0))
        _ma = pen_a["spec"].get("mass", 0.0)
        _mb = pen_b["spec"].get("mass", 0.0)
        _pid = (pen_a if _ma >= _mb else pen_b)["spec"].get("id")
        trigger_haptic(hit_ms, event_scale=1.0 if not same_owner else 0.75, pen_id=_pid)


def fx_on_knock(pen):
    bx, by = pen["body"].position.x, pen["body"].position.y
    fx_burst(bx, by, 22, pen["theme"]["primary"], spd=380.0)
    fx_state["shake"] = 10.0
    trigger_haptic(HAPTIC_RING_OUT_MS, event_scale=1.0, kind="thud")


def create_comic_ringout_bubble(world_pos, is_self_out=False, is_double_out=False, is_half_chalk=False):
    if is_double_out:
        word = random.choice(["DOUBLE KO!", "DOUBLE OUT!", "BOTH BENCHED!"])
        fill_col = (255, 226, 115)
        txt_col = (145, 28, 24)
    elif is_half_chalk:
        word = random.choice(["HALF GONE!", "1 LEFT!"])
        fill_col = (246, 238, 212)
        txt_col = (32, 48, 72)
    elif is_self_out:
        word = random.choice(["OOPS!", "SLIPPED!", "SELF-OUT!"])
        fill_col = (252, 234, 178)
        txt_col = (158, 52, 34)
    else:
        word = random.choice(["WHACK!", "SLAM!", "BENCHED!", "OUTTA HERE!"])
        fill_col = (248, 240, 214)
        txt_col = (28, 36, 52)

    bx, by = _clamp_point_to_screen(world_pos[0], world_pos[1] - 24, margin_x=110, margin_y=52)
    return {
        "word": word,
        "x": bx,
        "y": by,
        "tail_x": float(world_pos[0]),
        "tail_y": float(world_pos[1]),
        "tilt_deg": random.uniform(-6.5, 6.5),
        "fill": fill_col,
        "text_color": txt_col,
        "life": 1.15,
        "max_life": 1.15,
    }


def step_and_draw_fx(surface, bubbles_list, dt, bubble_surface=None):
    target_bubbles = bubble_surface if bubble_surface is not None else surface

    damp = 0.92 ** (dt * 60.0)
    kept_parts = []
    for p in fx_state["parts"]:
        p["x"] += p["vx"] * dt
        p["y"] += p["vy"] * dt
        p["vx"] *= damp
        p["vy"] *= damp
        p["life"] -= dt
        if p["life"] > 0:
            kept_parts.append(p)
            fade = max(0.25, min(1.0, p["life"] * 2.0))
            r = max(1, int(round(p["r"] * fade)))
            c = p["color"][:3]
            draw_c = (int(c[0] * fade), int(c[1] * fade), int(c[2] * fade))
            if p.get("ring"):
                pygame.draw.circle(surface, draw_c, (int(p["x"]), int(p["y"])), r + 2, width=2)
            else:
                pygame.draw.circle(surface, draw_c, (int(p["x"]), int(p["y"])), r)
    fx_state["parts"] = kept_parts

    kept_texts = []
    for t in fx_state["texts"]:
        t["y"] -= 14.0 * dt
        t["life"] -= dt
        if t["life"] > 0:
            kept_texts.append(t)
            outline_s = med_font.render(t["text"], True, (10, 14, 20))
            fill_s = med_font.render(t["text"], True, t["color"])
            cx, cy = int(t["x"]), int(t["y"])
            for ox, oy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                surface.blit(outline_s, outline_s.get_rect(center=(cx + ox, cy + oy)))
            surface.blit(fill_s, fill_s.get_rect(center=(cx, cy)))
    fx_state["texts"] = kept_texts

    kept_bubbles = []
    for b in bubbles_list:
        b["life"] -= dt
        if b["life"] <= 0:
            continue

        t = 1.0 - max(0.0, min(1.0, b["life"] / max(0.01, b["max_life"])))
        pop_scale = 1.12 - 0.12 * t if t < 0.25 else max(0.85, 1.0 - (t - 0.25) * 0.2)

        lbl = chalk_sub_font.render(b["word"], True, b["text_color"])
        pad_x = int(20 * pop_scale)
        pad_y = int(10 * pop_scale)
        bw = max(84, lbl.get_width() + pad_x * 2)
        bh = max(42, lbl.get_height() + pad_y * 2)

        pts = []
        spikes = 12
        rx = bw * 0.5
        ry = bh * 0.5
        for i in range(spikes * 2):
            ang = (math.pi * i) / spikes
            r_mult = 1.16 if i % 2 == 0 else 0.88
            px = rx + math.cos(ang) * rx * r_mult
            py = ry + math.sin(ang) * ry * r_mult
            pts.append((px, py))

        bsurf = pygame.Surface((bw + 24, bh + 24), pygame.SRCALPHA)
        off_x, off_y = 12, 12
        shifted_pts = [(px + off_x, py + off_y) for px, py in pts]
        shadow_pts = [(px + 3, py + 4) for px, py in shifted_pts]

        pygame.draw.polygon(bsurf, (15, 18, 24, 150), shadow_pts)
        pygame.draw.polygon(bsurf, b["fill"], shifted_pts)
        pygame.draw.polygon(bsurf, (22, 24, 28), shifted_pts, width=3)

        pygame.draw.line(bsurf, (205, 120, 115, 140), (off_x + 12, off_y + 10), (off_x + bw - 12, off_y + 10), 1)
        bsurf.blit(lbl, lbl.get_rect(center=(off_x + rx, off_y + ry)))

        rot_b = pygame.transform.rotate(bsurf, b["tilt_deg"])
        b_rect = rot_b.get_rect(center=(b["x"], b["y"]))

        tail_target = _clamp_point_to_screen(b["tail_x"], b["tail_y"], margin_x=16, margin_y=16)
        tail_poly = [
            (b_rect.centerx - 9, b_rect.centery + 4),
            (b_rect.centerx + 9, b_rect.centery + 4),
            tail_target,
        ]
        pygame.draw.polygon(target_bubbles, b["fill"], tail_poly)
        pygame.draw.line(target_bubbles, (22, 24, 28), tail_poly[0], tail_poly[2], 3)
        pygame.draw.line(target_bubbles, (22, 24, 28), tail_poly[1], tail_poly[2], 3)

        target_bubbles.blit(rot_b, b_rect.topleft)
        kept_bubbles.append(b)

    bubbles_list[:] = kept_bubbles

    fx_state["shake"] = max(0.0, fx_state["shake"] - dt * 40.0)
    if fx_state["shake"] > 0.1:
        return (random.random() - 0.5) * fx_state["shake"], (random.random() - 0.5) * fx_state["shake"]
    return 0.0, 0.0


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


def _fit_line_to_width(text, font_obj, max_width):
    if max_width <= 8 or font_obj.size(text)[0] <= max_width:
        return text
    ell = "…"
    trimmed = text
    while trimmed and font_obj.size(trimmed + ell)[0] > max_width:
        trimmed = trimmed[:-1].rstrip()
    return (trimmed + ell) if trimmed else ell


def draw_wrapped_chalk_text(surface, text, font_obj, color, x, y, max_width, line_height=24, max_bottom=None):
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
            current = w if font_obj.size(w)[0] <= max_width else _fit_line_to_width(w, font_obj, max_width)
    if current:
        lines.append(current)

    drawn_h = 0
    for i, line in enumerate(lines):
        ly = y + i * line_height
        if max_bottom is not None and ly + line_height > max_bottom:
            break
        safe_line = _fit_line_to_width(line, font_obj, max_width)
        surf = font_obj.render(safe_line, True, color)
        surface.blit(surf, (x, ly))
        drawn_h += line_height
    return drawn_h


def draw_board_frame(surface):
    surface.blit(FLOOR_BG_SURF, (0, 0))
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

    mp = student_stats.get("matches_played", 0)
    mw = student_stats.get("matches_won", 0)
    ml = max(0, mp - mw)
    best_w = get_best_survival_wave()

    hdr_s = chalk_rules_sub.render("STUDENT REPORT CARD", True, (85, 65, 42))
    wlp_s = chalk_rules_sub.render(f"W:{mw} L:{ml} P:{mp} • WAVE {best_w}", True, (28, 34, 38))
    cta_s = chalk_rules_sub.render("OPEN REPORT CARD →", True, (30, 95, 165) if hovered else (45, 110, 175))

    surface.blit(hdr_s, (rect.x + 14, rect.y + 13))
    surface.blit(wlp_s, (rect.x + 14, rect.y + 45))
    surface.blit(cta_s, (rect.x + 14, rect.y + 79))


online_mode_active = False
online_net = None
online_room_input = ""
online_status_msg = "4 core pens • Fresh Hard Desk only"
online_peer_ready = False
online_local_slot = 0
online_pending_picks = {}


online_connected = False
online_connect_started_ms = 0
online_shot_seq = 0              # shots executed this match (identical on both clients)
online_last_shooter = None       # slot that took the latest shot = authority for the settle snapshot
online_snapshot_ok_seq = -1      # seq a snapshot may be applied for; -1 once the round is reset
online_settle_sent_seq = -1      # seq we already sent a snapshot for
ONLINE_FIXED_SUBDT = 1.0 / (60.0 * PHYSICS_SUBSTEPS)
_SYNC_LIMITS = (20000.0, 20000.0, 10000.0, 50000.0, 50000.0, 5000.0)


def _create_online_client(url=ONLINE_DEFAULT_URL):
    if _ExternalNetClient is not None:
        try:
            return _ExternalNetClient(url)
        except Exception as exc:
            _log_error("could not create online client", exc)
    return None


def _shutdown_online_net():
    """Stop the relay client (if any) so threads/sockets don't outlive the lobby."""
    global online_net, online_connected
    net = online_net
    online_net = None
    online_connected = False
    if net is None:
        return
    for name in ("stop", "close", "shutdown", "disconnect"):
        fn = getattr(net, name, None)
        if callable(fn):
            try:
                fn()
            except Exception as exc:
                _log_error(f"online_net.{name}() failed", exc)
            break


def _as_int(v, default=None):
    if isinstance(v, bool):
        return default
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(f) or f != int(f):
        return default
    return int(f)


def _finite_pair(v, limit=20000.0):
    if not isinstance(v, (list, tuple)) or len(v) < 2:
        return None
    out = []
    for item in v[:2]:
        if isinstance(item, bool):
            return None
        try:
            f = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(f) or abs(f) > limit:
            return None
        out.append(f)
    return (out[0], out[1])


def _pack_pen_sync_state(pen):
    if not pen or "body" not in pen:
        return None
    b = pen["body"]
    return [
        round(float(b.position.x), 2),
        round(float(b.position.y), 2),
        round(float(b.angle), 4),
        round(float(b.velocity.x), 2),
        round(float(b.velocity.y), 2),
        round(float(b.angular_velocity), 4),
    ]


def _parse_pen_sync_state(state):
    """Validate a remote pen snapshot. Returns 6 floats or None (all-or-nothing)."""
    if not isinstance(state, (list, tuple)) or len(state) < 6:
        return None
    vals = []
    for v, lim in zip(state[:6], _SYNC_LIMITS):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        f = float(v)
        if not math.isfinite(f) or abs(f) > lim:
            return None
        vals.append(f)
    return vals


def _apply_pen_sync_state(pen, vals):
    if not pen or "body" not in pen or vals is None:
        return
    b = pen["body"]
    b.position.x, b.position.y, b.angle = vals[0], vals[1], vals[2]
    b.velocity.x, b.velocity.y, b.angular_velocity = vals[3], vals[4], vals[5]


def _online_send_settle():
    """Only the player who took the shot is authoritative; the other client applies it."""
    global online_settle_sent_seq
    if not (online_mode_active and online_net is not None and len(pens) >= 2):
        return
    if online_last_shooter is None or online_last_shooter != online_local_slot:
        return
    if online_settle_sent_seq == online_shot_seq:
        return
    online_settle_sent_seq = online_shot_seq
    try:
        online_net.send({
            "type": "settle",
            "player": online_local_slot,
            "seq": online_shot_seq,
            "p0": _pack_pen_sync_state(pens[0]),
            "p1": _pack_pen_sync_state(pens[1]),
            "out": [bool(out_flags[0]), bool(out_flags[1])],
            "sd_stage": sudden_death_stage,
        })
    except Exception as exc:
        _log_error("could not send settle snapshot", exc)


def _online_apply_settle(nmsg):
    """Apply the shooter's snapshot, but only for the current shot of the current round."""
    global falling_timer, sudden_death_stage
    if screen_state != "PLAY" or len(pens) < 2 or match_winner is not None:
        return
    seq = _as_int(nmsg.get("seq"))
    sender = _as_int(nmsg.get("player"))
    if seq is None or sender is None:
        return
    if sender == online_local_slot or sender != online_last_shooter:
        return
    if seq != online_shot_seq or seq != online_snapshot_ok_seq:
        return  # stale: a newer shot or a new round has started locally
    s0 = _parse_pen_sync_state(nmsg.get("p0"))
    s1 = _parse_pen_sync_state(nmsg.get("p1"))
    if s0 is None or s1 is None:
        return
    remote_out = nmsg.get("out")
    flags = None
    if isinstance(remote_out, (list, tuple)) and len(remote_out) >= 2:
        flags = (bool(remote_out[0]), bool(remote_out[1]))
    remote_sd = max(0, min(_as_int(nmsg.get("sd_stage"), 0), 12))

    guard = 0
    while sudden_death_stage < remote_sd and guard < 12:
        guard += 1
        if not trigger_sudden_death_edge_break(SURFACES[selected_surface_idx]):
            sudden_death_stage = remote_sd
            break

    _apply_pen_sync_state(pens[0], s0)
    _apply_pen_sync_state(pens[1], s1)
    if flags is not None:
        out_flags[0], out_flags[1] = flags
        if (flags[0] or flags[1]) and falling_timer == 0:
            falling_timer = FALL_ANIM_FRAMES
        elif not (flags[0] or flags[1]) and falling_timer > 0:
            falling_timer = 0  # shooter says nobody fell; drop our own false ring-out


def draw_online_lobby(surface, mouse_pos):
    surface.blit(FLOOR_BG_SURF, (0, 0))
    draw_touch_button(surface, ONLINE_LOBBY_BACK_RECT, "< MENU", CARD_BG, (95, 105, 125))

    hdr = title_font.render("ONLINE 1V1 LOBBY", True, (245, 245, 250))
    surface.blit(hdr, hdr.get_rect(center=(WIDTH // 2, 52)))

    sub = small_font.render(
        f"Scope: 4 Core Pens • Fresh Hard Desk   |   Relay: {ONLINE_DEFAULT_URL}",
        True,
        (175, 210, 235),
    )
    surface.blit(sub, sub.get_rect(center=(WIDTH // 2, 92)))

    code_box = pygame.Rect(WIDTH // 2 - 190, 122, 380, 74)
    pygame.draw.rect(surface, (26, 34, 48), code_box, border_radius=12)
    pygame.draw.rect(surface, (255, 225, 110), code_box, width=2, border_radius=12)
    shown_code = online_net.room if (online_net and online_net.room) else (online_room_input or "----")
    code_lbl = small_font.render("ROOM CODE", True, (165, 180, 200))
    code_val = big_font.render(shown_code, True, (255, 235, 130))
    surface.blit(code_lbl, code_lbl.get_rect(center=(code_box.centerx, code_box.y + 18)))
    surface.blit(code_val, code_val.get_rect(center=(code_box.centerx, code_box.y + 48)))

    c_hov = ONLINE_CREATE_RECT.collidepoint(mouse_pos)
    j_hov = ONLINE_JOIN_RECT.collidepoint(mouse_pos)
    draw_touch_button(surface, ONLINE_CREATE_RECT, "CREATE ROOM", (46, 120, 195) if c_hov else (34, 92, 155), (145, 210, 255))
    draw_touch_button(surface, ONLINE_JOIN_RECT, "JOIN CODE", (46, 155, 98) if j_hov else (34, 118, 74), (110, 230, 160))

    for idx, ch in enumerate(ONLINE_KEYPAD_CHARS):
        kr = ONLINE_KEY_RECTS[idx]
        draw_touch_button(surface, kr, ch, CARD_HOVER if kr.collidepoint(mouse_pos) else CARD_BG, (130, 150, 180))

    draw_touch_button(surface, ONLINE_CLR_RECT, "CLEAR", CARD_BG, (130, 140, 160))
    draw_touch_button(surface, ONLINE_BKSP_RECT, "BACKSPACE", CARD_BG, (130, 140, 160))

    st_s = med_font.render(_fit_line_to_width(online_status_msg, med_font, WIDTH - 80), True, (255, 225, 110))
    surface.blit(st_s, st_s.get_rect(center=(WIDTH // 2, 446)))

    can_start = bool(online_peer_ready and online_net and online_net.player_idx == 0)
    s_hov = can_start and ONLINE_START_RECT.collidepoint(mouse_pos)
    start_lbl = "START ONLINE MATCH" if can_start else ("WAITING FOR HOST..." if online_peer_ready else "WAITING FOR 2ND PLAYER")
    draw_touch_button(
        surface,
        ONLINE_START_RECT,
        start_lbl,
        (60, 185, 120) if s_hov else ((46, 155, 98) if can_start else (36, 42, 54)),
        (110, 230, 160) if can_start else (80, 88, 104),
        (255, 255, 255) if can_start else (140, 148, 162),
    )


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

    h_on = HAPTICS_ENABLED
    h_hov = HAPTIC_BTN_RECT.collidepoint(mouse_pos)
    h_col = (255, 225, 110) if h_hov else (chalk_white if h_on else (150, 160, 155))
    if h_hov:
        hl2 = pygame.Surface((HAPTIC_BTN_RECT.width, HAPTIC_BTN_RECT.height), pygame.SRCALPHA)
        hl2.fill((255, 255, 255, 20))
        surface.blit(hl2, HAPTIC_BTN_RECT.topleft)
    draw_chalk_rect(surface, HAPTIC_BTN_RECT, h_col, width=3 if h_hov else 2)
    h_lbl = chalk_rules_sub.render("HAPTICS: ON" if h_on else "HAPTICS: OFF", True, h_col)
    h_rect = h_lbl.get_rect(center=HAPTIC_BTN_RECT.center)
    surface.blit(h_lbl, h_rect)
    if not h_on:
        pygame.draw.line(surface, h_col, (h_rect.left - 4, h_rect.centery + 1), (h_rect.right + 4, h_rect.centery - 1), 2)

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
            used_h = draw_wrapped_chalk_text(surface, line, chalk_rules_body, chalk_white, rect.x + 16, cur_y, inner_max_w, line_height=24, max_bottom=rect.bottom - 54)
            cur_y += used_h + 6

        btn = pygame.Rect(rect.x + 36, rect.bottom - 48, rect.width - 72, 36)
        draw_chalk_rect(surface, btn, accent if hovered else chalk_dim, width=2)
        play_lbl = chalk_sub_font.render("PLAY", True, accent if hovered else chalk_white)
        surface.blit(play_lbl, play_lbl.get_rect(center=btn.center))

    s_rect = SURVIVAL_RECT
    s_hov = s_rect.collidepoint(mouse_pos)
    s_acc = (255, 225, 110)
    if s_hov:
        hl3 = pygame.Surface((s_rect.width, s_rect.height), pygame.SRCALPHA)
        hl3.fill((255, 255, 255, 18))
        surface.blit(hl3, s_rect.topleft)
    draw_chalk_rect(surface, s_rect, s_acc if s_hov else chalk_dim, width=3 if s_hov else 2)
    s_btn = pygame.Rect(s_rect.right - 92, s_rect.y + 10, 78, 36)
    s_txt_max_w = max(40, s_btn.x - (s_rect.x + 14) - 8)
    st = chalk_pill_font.render(_fit_line_to_width("SURVIVAL: LAST MAN STANDING", chalk_pill_font, s_txt_max_w), True, chalk_white)
    surface.blit(st, (s_rect.x + 14, s_rect.y + 7))
    stag_line = f"Best 2p:{SURV_BEST['2']} • 4p:{SURV_BEST['4']}  •  2 or 4 pens"
    stag = chalk_rules_sub.render(_fit_line_to_width(stag_line, chalk_rules_sub, s_txt_max_w), True, s_acc)
    surface.blit(stag, (s_rect.x + 14, s_rect.y + 32))
    draw_chalk_rect(surface, s_btn, s_acc if s_hov else chalk_dim, width=2)
    s_play = chalk_sub_font.render("PLAY", True, s_acc if s_hov else chalk_white)
    surface.blit(s_play, s_play.get_rect(center=s_btn.center))

    o_rect = ONLINE_MENU_BTN_RECT
    o_hov = o_rect.collidepoint(mouse_pos)
    o_acc = (145, 210, 255)
    if o_hov:
        hl4 = pygame.Surface((o_rect.width, o_rect.height), pygame.SRCALPHA)
        hl4.fill((255, 255, 255, 18))
        surface.blit(hl4, o_rect.topleft)
    draw_chalk_rect(surface, o_rect, o_acc if o_hov else chalk_dim, width=3 if o_hov else 2)
    o_btn = pygame.Rect(o_rect.right - 92, o_rect.y + 10, 78, 36)
    o_txt_max_w = max(40, o_btn.x - (o_rect.x + 14) - 8)
    ot = chalk_pill_font.render(_fit_line_to_width("ONLINE 1V1", chalk_pill_font, o_txt_max_w), True, chalk_white)
    surface.blit(ot, (o_rect.x + 14, o_rect.y + 7))
    otag = chalk_rules_sub.render(_fit_line_to_width("4-digit code • 4 core pens • Hard Desk", chalk_rules_sub, o_txt_max_w), True, o_acc)
    surface.blit(otag, (o_rect.x + 14, o_rect.y + 32))
    draw_chalk_rect(surface, o_btn, o_acc if o_hov else chalk_dim, width=2)
    o_go = chalk_sub_font.render("LOBBY", True, o_acc if o_hov else chalk_white)
    surface.blit(o_go, o_go.get_rect(center=o_btn.center))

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


def draw_student_report_card(surface, mouse_pos, back_rect, reset_btn_rect, confirm_wipe_rect, cancel_wipe_rect):
    surface.blit(FLOOR_BG_SURF, (0, 0))

    sheet = pygame.Rect(64, 14, WIDTH - 128, HEIGHT - 28)
    pygame.draw.rect(surface, (15, 18, 24), sheet.move(6, 8), border_radius=10)
    pygame.draw.rect(surface, (245, 237, 212), sheet, border_radius=10)
    pygame.draw.rect(surface, (142, 116, 80), sheet, width=3, border_radius=10)

    pygame.draw.rect(surface, (32, 48, 72), (sheet.x + 16, sheet.y + 14, sheet.width - 32, 62), border_radius=6)
    title_s = rc_title_font.render("STUDENT REPORT CARD", True, (252, 244, 218))
    surface.blit(title_s, (sheet.x + 28, sheet.y + 27))

    rank_str = f"Rank: {get_student_rank(student_stats)}"
    rank_s = rc_small_bold.render(rank_str, True, (255, 225, 125))
    surface.blit(rank_s, (sheet.x + 410, sheet.y + 35))

    pg_hov = REPORT_PAGE_BTN_RECT.collidepoint(mouse_pos)
    pygame.draw.rect(surface, (82, 108, 142) if pg_hov else (54, 76, 106), REPORT_PAGE_BTN_RECT, border_radius=8)
    pygame.draw.rect(surface, (250, 236, 188), REPORT_PAGE_BTN_RECT, width=2, border_radius=8)
    pg_lbl = rc_hdr_font.render("< OVERALL" if report_page == 1 else "SURVIVAL >", True, (255, 255, 255))
    surface.blit(pg_lbl, pg_lbl.get_rect(center=REPORT_PAGE_BTN_RECT.center))

    b_hov = back_rect.collidepoint(mouse_pos)
    r_draw = pygame.Rect(sheet.right - 16 - back_rect.width, sheet.y + 23, back_rect.width, back_rect.height)
    pygame.draw.rect(surface, (82, 108, 142) if b_hov else (54, 76, 106), r_draw, border_radius=8)
    pygame.draw.rect(surface, (250, 236, 188), r_draw, width=2, border_radius=8)
    b_lbl = rc_hdr_font.render("< BACK", True, (255, 255, 255))
    surface.blit(b_lbl, b_lbl.get_rect(center=r_draw.center))

    mp = student_stats.get("matches_played", 0)
    mw = student_stats.get("matches_won", 0)
    ml = max(0, mp - mw)
    flicks = student_stats.get("flicks", 0)
    contacts = student_stats.get("contacts", 0)
    kos = student_stats.get("ring_outs_forced", 0)
    self_kos = student_stats.get("self_ring_outs", 0)
    caps = student_stats.get("cap_toggles", 0) + student_stats.get("compass_toggles", 0)
    splits = student_stats.get("chalk_splits", 0)
    best_flick_c = student_stats.get("best_flick_chalks", 0.0)
    total_dist_c = student_stats.get("total_dist_chalks", 0.0)

    win_rate = (mw / float(mp)) if mp > 0 else 0.0
    acc_rate = (contacts / float(flicks)) if flicks > 0 else 0.0
    ko_rate = min(1.0, kos / float(max(1, mp * 2)))
    cap_rate = min(1.0, caps / float(max(1, mp * 3)))
    overall_grade = grade_from_ratio(win_rate) if mp > 0 else "—"

    summary_box = pygame.Rect(sheet.x + 20, sheet.y + 84, sheet.width - 40, 50)
    pygame.draw.rect(surface, (234, 223, 192), summary_box, border_radius=6)
    pygame.draw.rect(surface, (168, 146, 108), summary_box, width=2, border_radius=6)

    best2, best4 = SURV_BEST.get("2", 0), SURV_BEST.get("4", 0)
    surv_runs_cnt = max(int(student_stats.get("surv_runs", 0)), int(student_stats.get("survival_runs", 0)))
    surv_waves_cnt = max(int(student_stats.get("surv_waves", 0)), int(student_stats.get("survival_waves_total", 0)))
    if report_page == 1:
        s1 = rc_body_bold.render(f"Survival Runs: {surv_runs_cnt}", True, (30, 38, 48))
        s2 = rc_body_bold.render(f"Best: {best2} (2-pen) • {best4} (4-pen)", True, (30, 38, 48))
        s3 = rc_body_bold.render(f"Waves Cleared: {surv_waves_cnt}", True, (30, 38, 48))
    else:
        s1 = rc_body_bold.render(f"Overall Grade: {overall_grade}", True, (30, 38, 48))
        s2 = rc_body_bold.render(f"Record: {mw}W – {ml}L ({mp}P)", True, (30, 38, 48))
        s3 = rc_body_bold.render(f"Accuracy: {int(acc_rate * 100)}%", True, (30, 38, 48))
    surface.blit(s1, (summary_box.x + 18, summary_box.y + 13))
    surface.blit(s2, (summary_box.x + 245, summary_box.y + 13))
    surface.blit(s3, (summary_box.x + 515, summary_box.y + 13))

    promoted = (mp >= 2 and win_rate >= 0.5)
    stamp_txt = "HONOR STANDING" if promoted else ("FRESH FILE" if mp == 0 else "IN PROGRESS")
    stamp_col = (34, 118, 66) if promoted else ((70, 90, 120) if mp == 0 else (172, 54, 44))
    if report_page == 1:
        best_any = max(best2, best4)
        stamp_txt = "NO RUNS YET" if surv_runs_cnt == 0 else survival_tier(best_any + 1)
        stamp_col = (70, 90, 120) if surv_runs_cnt == 0 else ((34, 118, 66) if best_any >= 19 else (172, 54, 44))
    stamp_rect = pygame.Rect(summary_box.right - 210, summary_box.y + 7, 192, 36)
    pygame.draw.rect(surface, (250, 245, 232), stamp_rect, border_radius=5)
    pygame.draw.rect(surface, stamp_col, stamp_rect, width=2, border_radius=5)
    st_s = rc_stamp_font.render(stamp_txt, True, stamp_col)
    surface.blit(st_s, st_s.get_rect(center=stamp_rect.center))

    mid_top = sheet.y + 142
    mid_h = 316
    left_w = 620
    right_x = sheet.x + 20 + left_w + 16
    right_w = (sheet.width - 40) - left_w - 16

    if report_page == 0:
        subj_box = pygame.Rect(sheet.x + 20, mid_top, left_w, mid_h)
        pygame.draw.rect(surface, (236, 226, 196), subj_box, border_radius=8)
        pygame.draw.rect(surface, (168, 146, 108), subj_box, width=2, border_radius=8)

        surface.blit(rc_hdr_font.render("SUBJECTS & GRADES", True, (36, 44, 54)), (subj_box.x + 20, subj_box.y + 10))
        pygame.draw.line(surface, (168, 146, 108), (subj_box.x + 18, subj_box.y + 40), (subj_box.right - 18, subj_box.y + 40), 2)

        subjects = [
            ("Flick Marksmanship", f"{contacts}/{flicks} hits", grade_from_ratio(acc_rate) if flicks > 0 else "—", (45, 115, 225)),
            ("Ring-Out & KO Craft", f"{kos} forced / {self_kos} self", grade_from_ratio(ko_rate) if mp > 0 else "—", (210, 70, 62)),
            ("Cap & Gear Tactics", f"{caps} flips • {splits} splits", grade_from_ratio(cap_rate) if mp > 0 else "—", (44, 145, 92)),
            ("Match Record", f"{mw}W – {ml}L ({mp} played)", grade_from_ratio(win_rate) if mp > 0 else "—", (145, 95, 35)),
        ]

        for idx, (s_name, s_stat, s_grade, marker_col) in enumerate(subjects):
            ry = subj_box.y + 48 + idx * 65
            row_rect = pygame.Rect(subj_box.x + 14, ry, subj_box.width - 28, 56)
            row_bg = (247, 240, 218) if idx % 2 == 0 else (230, 218, 186)
            pygame.draw.rect(surface, row_bg, row_rect, border_radius=6)

            pygame.draw.circle(surface, marker_col, (row_rect.x + 16, row_rect.centery), 6)
            surface.blit(rc_body_bold.render(s_name, True, (28, 34, 42)), (row_rect.x + 32, row_rect.y + 15))
            surface.blit(rc_small_font.render(_fit_line_to_width(s_stat, rc_small_font, 195), True, (82, 70, 54)), (row_rect.x + 275, row_rect.y + 16))

            g_badge = pygame.Rect(row_rect.right - 74, row_rect.y + 6, 62, 44)
            g_col = (165, 42, 36) if s_grade in ("A+", "A") else ((34, 112, 68) if s_grade in ("C", "D") else (36, 76, 142))
            pygame.draw.rect(surface, (252, 248, 236), g_badge, border_radius=6)
            pygame.draw.rect(surface, g_col, g_badge, width=2, border_radius=6)
            g_surf = rc_grade_font.render(s_grade, True, g_col)
            surface.blit(g_surf, g_surf.get_rect(center=g_badge.center))

        perf_box = pygame.Rect(right_x, mid_top, right_w, mid_h)
        pygame.draw.rect(surface, (236, 226, 196), perf_box, border_radius=8)
        pygame.draw.rect(surface, (168, 146, 108), perf_box, width=2, border_radius=8)

        assess_title, assess_col, _ = get_monitor_assessment(student_stats)
        surface.blit(rc_hdr_font.render("STUDENT PROFILE", True, (36, 44, 54)), (perf_box.x + 18, perf_box.y + 10))
        pygame.draw.line(surface, (168, 146, 108), (perf_box.x + 16, perf_box.y + 40), (perf_box.right - 16, perf_box.y + 40), 2)

        surface.blit(rc_hdr_font.render(_fit_line_to_width(assess_title, rc_hdr_font, perf_box.width - 36), True, assess_col), (perf_box.x + 18, perf_box.y + 46))

        earned_titles = get_earned_titles(student_stats)
        if earned_titles:
            title_line = "Earned: " + ", ".join(earned_titles[:2])
            surface.blit(rc_small_font.render(_fit_line_to_width(title_line, rc_small_font, perf_box.width - 36), True, (42, 74, 128)), (perf_box.x + 18, perf_box.y + 73))
            rec_top_y = perf_box.y + 100
        else:
            rec_top_y = perf_box.y + 78

        pygame.draw.line(surface, (192, 174, 138), (perf_box.x + 16, rec_top_y), (perf_box.right - 16, rec_top_y), 1)
        surface.blit(rc_small_bold.render("ALL-TIME RECORDS", True, (36, 44, 54)), (perf_box.x + 18, rec_top_y + 6))

        fav_pen_str = get_favourite_pen_summary(student_stats)
        best_perf_str = get_best_performer_summary(student_stats)

        easy_pen_str, struggle_pen_str = get_matchup_scouting(student_stats)
        career_rows = [
            ("Best Flick", format_chalks(best_flick_c)),
            ("Win / Unbeaten", f"{student_stats.get('best_win_streak', 0)}W / {student_stats.get('best_unbeaten_streak', 0)}U"),
            ("Favourite Pen", fav_pen_str),
            ("Best Performer", best_perf_str),
            ("Easily Benches", easy_pen_str),
            ("Struggles vs.", struggle_pen_str),
        ]
        for i, (c_lbl, c_val) in enumerate(career_rows):
            cy = rec_top_y + 26 + i * 27
            surface.blit(rc_small_font.render(c_lbl, True, (42, 48, 56)), (perf_box.x + 18, cy))
            v_s = rc_small_bold.render(_fit_line_to_width(c_val, rc_small_bold, perf_box.width - 145), True, (26, 32, 40))
            surface.blit(v_s, (perf_box.right - 18 - v_s.get_width(), cy))

    else:
        _draw_report_survival_mid(surface, mid_top, mid_h, sheet, left_w, right_x, right_w)

    rem_box = pygame.Rect(sheet.x + 20, sheet.y + 466, sheet.width - 40, 130)
    pygame.draw.rect(surface, (236, 226, 196), rem_box, border_radius=8)
    pygame.draw.rect(surface, (168, 146, 108), rem_box, width=2, border_radius=8)

    surface.blit(rc_hdr_font.render("CLASS MONITOR REMARKS", True, (36, 44, 54)), (rem_box.x + 20, rem_box.y + 10))

    if not reset_confirm_armed:
        r_hov = reset_btn_rect.collidepoint(mouse_pos)
        pygame.draw.rect(surface, (165, 46, 42) if r_hov else (130, 38, 36), reset_btn_rect, border_radius=6)
        pygame.draw.rect(surface, (245, 190, 185), reset_btn_rect, width=2, border_radius=6)
        rl = rc_small_bold.render("RESET STATS", True, (255, 250, 245))
        surface.blit(rl, rl.get_rect(center=reset_btn_rect.center))
    else:
        warn_s = rc_small_bold.render("PERMANENT! Cannot be undone:", True, (165, 36, 32))
        surface.blit(warn_s, (confirm_wipe_rect.x - 245, confirm_wipe_rect.y + 7))

        cw_hov = confirm_wipe_rect.collidepoint(mouse_pos)
        pygame.draw.rect(surface, (195, 38, 34) if cw_hov else (155, 30, 28), confirm_wipe_rect, border_radius=6)
        pygame.draw.rect(surface, (255, 220, 215), confirm_wipe_rect, width=2, border_radius=6)
        cwl = rc_small_bold.render("CONFIRM WIPE", True, (255, 255, 255))
        surface.blit(cwl, cwl.get_rect(center=confirm_wipe_rect.center))

        cn_hov = cancel_wipe_rect.collidepoint(mouse_pos)
        pygame.draw.rect(surface, (72, 82, 98) if cn_hov else (52, 60, 74), cancel_wipe_rect, border_radius=6)
        pygame.draw.rect(surface, (220, 225, 235), cancel_wipe_rect, width=2, border_radius=6)
        cnl = rc_small_bold.render("CANCEL", True, (245, 248, 252))
        surface.blit(cnl, cnl.get_rect(center=cancel_wipe_rect.center))

    _, _, assess_note = get_monitor_assessment(student_stats)
    combined_remark = (
        f"“{assess_note}”"
        if mp == 0
        else f"“{assess_note}” ({format_chalks(total_dist_c)} logged across {mp} {'match' if mp == 1 else 'matches'})"
    )
    if report_page == 1:
        combined_remark = f"“{survival_report_remark()}”"
    draw_wrapped_chalk_text(surface, combined_remark, rc_body_font, (28, 34, 42), rem_box.x + 20, rem_box.y + 46, rem_box.width - 40, line_height=26, max_bottom=rem_box.bottom - 8)


def survival_report_remark():
    best = max(SURV_BEST.get("2", 0), SURV_BEST.get("4", 0))
    runs = max(int(student_stats.get("surv_runs", 0)), int(student_stats.get("survival_runs", 0)))
    if runs == 0:
        return "No survival runs on file. The desk is waiting for its first brave student."
    if best < 5:
        return "Still warming up the desk. A few more waves and the revives start to matter."
    if best < 12:
        return "Solid survival instincts. The hazards are about to get interesting."
    if best < 19:
        return "Clearing real waves now. Extra Class is only a few desks away."
    if best < 34:
        return "Extra Class is in session, and you are still standing. The Eraser noticed."
    if best < 59:
        return "After hours and still flicking. The caretaker is starting to worry."
    return "A legend of the late shift. They are writing your wave numbers on the wall."


def _draw_report_survival_mid(surface, mid_top, mid_h, sheet, left_w, right_x, right_w):
    st = student_stats
    subj_box = pygame.Rect(sheet.x + 20, mid_top, left_w, mid_h)
    pygame.draw.rect(surface, (236, 226, 196), subj_box, border_radius=8)
    pygame.draw.rect(surface, (168, 146, 108), subj_box, width=2, border_radius=8)
    surface.blit(rc_hdr_font.render("SURVIVAL RECORDS", True, (36, 44, 54)), (subj_box.x + 20, subj_box.y + 10))
    pygame.draw.line(surface, (168, 146, 108), (subj_box.x + 18, subj_box.y + 40), (subj_box.right - 18, subj_box.y + 40), 2)
    easy_p, tough_p = get_matchup_scouting(st)
    rows = [
        ("Longest Clean Streak", f"{st.get('surv_best_clean', 0)} waves without losing a pen", (45, 115, 225)),
        ("Longest KO Streak", f"{st.get('surv_best_ko', 0)} knockouts in a row", (210, 70, 62)),
        ("Boss Waves Beaten", f"{st.get('surv_bosses', 0)} Long Eraser bosses", (44, 145, 92)),
        ("Boosters / Respawns", f"{st.get('surv_boosters_earned', 0)} earned • {st.get('surv_respawns', 0)} respawns", (145, 95, 35)),
        ("Waves Cleared", f"{max(int(st.get('surv_waves', 0)), int(st.get('survival_waves_total', 0)))} in total", (150, 90, 190)),
        ("Easily Benches", easy_p, (34, 118, 66)),
        ("Struggles Against", tough_p, (172, 54, 44)),
    ]
    for i, (lbl, val, col) in enumerate(rows):
        row = pygame.Rect(subj_box.x + 14, subj_box.y + 48 + i * 37, subj_box.width - 28, 33)
        pygame.draw.rect(surface, (247, 240, 218) if i % 2 == 0 else (230, 218, 186), row, border_radius=6)
        pygame.draw.circle(surface, col, (row.x + 14, row.centery), 6)
        surface.blit(rc_body_bold.render(lbl, True, (28, 34, 42)), (row.x + 30, row.y + 6))
        v = rc_small_bold.render(_fit_line_to_width(val, rc_small_bold, 300), True, (26, 32, 40))
        surface.blit(v, (row.right - 14 - v.get_width(), row.y + 8))

    perf_box = pygame.Rect(right_x, mid_top, right_w, mid_h)
    pygame.draw.rect(surface, (236, 226, 196), perf_box, border_radius=8)
    pygame.draw.rect(surface, (168, 146, 108), perf_box, width=2, border_radius=8)
    surface.blit(rc_hdr_font.render("TIER LADDER", True, (36, 44, 54)), (perf_box.x + 18, perf_box.y + 10))
    pygame.draw.line(surface, (168, 146, 108), (perf_box.x + 16, perf_box.y + 40), (perf_box.right - 16, perf_box.y + 40), 2)
    best = max(SURV_BEST.get("2", 0), SURV_BEST.get("4", 0))
    runs_cnt = max(int(st.get("surv_runs", 0)), int(st.get("survival_runs", 0)))
    for i, (threshold, name) in enumerate(reversed(SURVIVAL_TIERS)):
        reached = best >= threshold - 1 and runs_cnt > 0
        ry = perf_box.y + 48 + i * 33
        surface.blit(rc_small_bold.render(name.title(), True, (28, 34, 42) if reached else (140, 130, 112)), (perf_box.x + 20, ry))
        surface.blit(rc_small_font.render(f"wave {threshold}", True, (82, 70, 54)), (perf_box.x + 250, ry + 1))
        tag = "REACHED" if reached else "locked"
        tcol = (34, 118, 66) if reached else (150, 140, 120)
        t_s = rc_small_bold.render(tag, True, tcol)
        surface.blit(t_s, (perf_box.right - 20 - t_s.get_width(), ry))
    pygame.draw.line(surface, (192, 174, 138), (perf_box.x + 16, perf_box.y + 256), (perf_box.right - 16, perf_box.y + 256), 1)
    surface.blit(rc_small_bold.render(f"Best 2-pen run: {SURV_BEST.get('2', 0)}", True, (36, 44, 54)), (perf_box.x + 20, perf_box.y + 266))
    surface.blit(rc_small_bold.render(f"Best 4-pen run: {SURV_BEST.get('4', 0)}", True, (36, 44, 54)), (perf_box.x + 20, perf_box.y + 288))


def get_rules_item_card_rects(board_inner):
    content_top = 152
    content_h = board_inner.bottom - content_top - 12
    col_w = (board_inner.width - 48) // 2
    row_h = content_h // 4
    rects = []
    for idx in range(len(ALL_ITEMS)):
        r_col = idx // 4
        r_row = idx % 4
        rx = board_inner.x + 16 + r_col * (col_w + 16)
        ry = content_top + r_row * row_h
        rects.append(pygame.Rect(rx, ry + 2, col_w, row_h - 4))
    return rects


def get_rules_modal_layout():
    modal_rect = pygame.Rect(190, 96, WIDTH - 380, HEIGHT - 160)
    close_rect = pygame.Rect(modal_rect.right - 130, modal_rect.bottom - 54, 108, 38)
    return modal_rect, close_rect


def draw_rules_item_modal(surface, mouse_pos, sp):
    dim = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    dim.fill((8, 10, 14, 185))
    surface.blit(dim, (0, 0))

    modal_rect, close_rect = get_rules_modal_layout()
    pygame.draw.rect(surface, (28, 38, 36), modal_rect, border_radius=14)
    draw_chalk_rect(surface, modal_rect, (255, 225, 110), width=3)

    ps = render_pen_surface(sp, (40, 120, 223), (166, 210, 255), scale=1.05, cap_on=True, pencil_on=True)
    if ps.get_width() > 210:
        sf = 210.0 / ps.get_width()
        ps = pygame.transform.smoothscale(ps, (210, max(12, int(ps.get_height() * sf))))
    preview_box = pygame.Rect(modal_rect.x + 24, modal_rect.y + 22, 224, 92)
    pygame.draw.rect(surface, (22, 30, 28), preview_box, border_radius=10)
    draw_chalk_rect(surface, preview_box, (145, 210, 255), width=2)
    surface.blit(ps, ps.get_rect(center=preview_box.center))

    tx = preview_box.right + 20
    tw = modal_rect.right - tx - 24
    surface.blit(chalk_card_title.render(_fit_line_to_width(sp["name"], chalk_card_title, tw), True, (255, 225, 110)), (tx, modal_rect.y + 24))
    surface.blit(chalk_rules_body.render(_fit_line_to_width(sp["subtitle"], chalk_rules_body, tw), True, (210, 225, 220)), (tx, modal_rect.y + 58))
    kind_lbl = "FREE PLAY SPECIAL ITEM" if sp in SPECIAL_ITEMS else "CORE PENCIL BOX PEN"
    surface.blit(chalk_rules_sub.render(kind_lbl, True, (155, 240, 185)), (tx, modal_rect.y + 86))

    pygame.draw.line(surface, (95, 115, 110), (modal_rect.x + 24, modal_rect.y + 128), (modal_rect.right - 24, modal_rect.y + 128), 2)

    lines = [
        f"• Strength: {sp['strength']}",
        f"• Weakness: {sp['weakness']}",
    ]
    if sp.get("has_cap", False):
        lines.append(f"• Cap Off Gain: {sp['cap_off_gain']}")
        lines.append(f"• Cap Off Trade-off: {sp['cap_off_loss']}")
    elif sp.get("has_pencil", False):
        lines.append("• Pencil ON: Wider sweep & heavier mass, but slower launch and higher drag.")
        lines.append("• Pencil OFF: Faster snap & slicker glide, lighter impact. One-time removal—once off, it stays off.")
    elif sp.get("breakable", False):
        lines.append("• Hidden Impact Meter: Opponent hits build hidden chalk damage—no self-damage.")
        lines.append("• Surprise Split: Snaps into two live pieces when full; both must fall off the desk to eliminate you.")
    else:
        lines.append("• Heavy Brick: Packs high knockback and bounce across a short slide distance.")

    cur_y = modal_rect.y + 144
    for ln in lines:
        used = draw_wrapped_chalk_text(
            surface,
            ln,
            chalk_rules_body,
            (242, 245, 243),
            modal_rect.x + 26,
            cur_y,
            modal_rect.width - 52,
            line_height=26,
            max_bottom=close_rect.top - 10,
        )
        cur_y += used + 8

    c_hov = close_rect.collidepoint(mouse_pos)
    pygame.draw.rect(surface, (75, 115, 95) if c_hov else (48, 76, 62), close_rect, border_radius=8)
    draw_chalk_rect(surface, close_rect, (255, 225, 110) if c_hov else (242, 244, 240), width=2)
    cl = chalk_pill_font.render("CLOSE", True, (255, 255, 255))
    surface.blit(cl, cl.get_rect(center=close_rect.center))


def draw_rules_board(surface, mouse_pos, active_tab, tab_rects, back_rect):
    board_inner = draw_board_frame(surface)
    chalk_white = (242, 244, 240)
    chalk_dim = (195, 205, 200)

    b_hov = back_rect.collidepoint(mouse_pos)
    draw_chalk_rect(surface, back_rect, (255, 225, 110) if b_hov else chalk_white, width=3 if b_hov else 2)
    b_lbl = chalk_pill_font.render("< BACK", True, (255, 225, 110) if b_hov else chalk_white)
    surface.blit(b_lbl, b_lbl.get_rect(center=back_rect.center))

    hdr = chalk_title_font.render("CLASS RULES", True, chalk_white)
    surface.blit(hdr, hdr.get_rect(center=(WIDTH // 2, 46)))

    tab_labels = ["MODES", "SURFACES", "PENS & ITEMS"]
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
        top_h = int(content_h * 0.54)
        bot_y = content_top + top_h + 12
        bot_h = content_h - top_h - 12
        col_w = (board_inner.width - 64) // 3
        for idx, m in enumerate(MODES):
            cx = board_inner.x + 16 + idx * (col_w + 16)
            box = pygame.Rect(cx, content_top, col_w, top_h)
            draw_chalk_rect(surface, box, m["chalk_accent"], width=2)
            text_w = box.width - 28
            surface.blit(chalk_rules_hdr.render(_fit_line_to_width(m["title"], chalk_rules_hdr, text_w), True, chalk_white), (box.x + 14, box.y + 10))
            surface.blit(chalk_rules_sub.render(_fit_line_to_width(m["tag"], chalk_rules_sub, text_w), True, m["chalk_accent"]), (box.x + 14, box.y + 36))
            pygame.draw.line(surface, chalk_dim, (box.x + 12, box.y + 60), (box.right - 12, box.y + 60), 1)
            yy = box.y + 68
            for ln in m["desc"]:
                used = draw_wrapped_chalk_text(surface, ln, chalk_rules_sub, chalk_white, box.x + 14, yy, text_w, line_height=22, max_bottom=box.bottom - 6)
                yy += used + 6

        s_box = pygame.Rect(board_inner.x + 16, bot_y, board_inner.width - 32, bot_h)
        s_acc = SURVIVAL_MODE_RULE_CARD["chalk_accent"]
        draw_chalk_rect(surface, s_box, s_acc, width=2)
        surface.blit(chalk_rules_hdr.render(SURVIVAL_MODE_RULE_CARD["title"], True, chalk_white), (s_box.x + 16, s_box.y + 10))
        tag_s = chalk_rules_sub.render(SURVIVAL_MODE_RULE_CARD["tag"], True, s_acc)
        surface.blit(tag_s, (s_box.right - 16 - tag_s.get_width(), s_box.y + 13))
        pygame.draw.line(surface, chalk_dim, (s_box.x + 14, s_box.y + 38), (s_box.right - 14, s_box.y + 38), 1)

        half_w = (s_box.width - 44) // 2
        for idx, ln in enumerate(SURVIVAL_MODE_RULE_CARD["desc"]):
            col_i = idx % 2
            row_i = idx // 2
            lx = s_box.x + 16 + col_i * (half_w + 14)
            ly = s_box.y + 46 + row_i * 58
            draw_wrapped_chalk_text(surface, ln, chalk_rules_sub, chalk_white, lx, ly, half_w, line_height=22, max_bottom=s_box.bottom - 6)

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

            hdr_max_w = box.width - 106
            surface.blit(chalk_rules_hdr.render(_fit_line_to_width(sf["name"], chalk_rules_hdr, hdr_max_w), True, chalk_white), (box.x + 92, box.y + 14))
            surface.blit(chalk_rules_sub.render(_fit_line_to_width(sf["tagline"], chalk_rules_sub, hdr_max_w), True, (255, 225, 125)), (box.x + 92, box.y + 42))
            draw_wrapped_chalk_text(surface, sf["desc"], chalk_rules_body, chalk_white, box.x + 14, box.y + 74, box.width - 28, line_height=26, max_bottom=box.bottom - 10)

    else:
        col_w = (board_inner.width - 48) // 2
        row_h = content_h // 4
        card_rects = get_rules_item_card_rects(board_inner)

        for idx, sp in enumerate(ALL_ITEMS):
            box = card_rects[idx]
            hov = box.collidepoint(mouse_pos)
            if hov:
                hl = pygame.Surface((box.width, box.height), pygame.SRCALPHA)
                hl.fill((255, 255, 255, 16))
                surface.blit(hl, box.topleft)
            draw_chalk_rect(surface, box, (255, 225, 110) if hov else chalk_dim, width=2 if hov else 1)

            icon_x = box.x + 56
            text_x = box.x + 112
            text_max_w = box.right - text_x - 10

            ps = render_pen_surface(sp, (40, 120, 223), (166, 210, 255), scale=0.58, cap_on=True, pencil_on=True)
            if ps.get_width() > 96:
                scale_fix = 96.0 / ps.get_width()
                ps = pygame.transform.smoothscale(ps, (96, max(8, int(ps.get_height() * scale_fix))))
            surface.blit(ps, ps.get_rect(center=(icon_x, box.centery)))

            title_line = _fit_line_to_width(f"{sp['name']} ({sp['subtitle']})", chalk_rules_sub, text_max_w)
            sw_line = _fit_line_to_width(f"{sp['strength']} | {sp['weakness']}", chalk_rules_sub, text_max_w)
            surface.blit(chalk_rules_sub.render(title_line, True, chalk_white), (text_x, box.y + 5))
            surface.blit(chalk_rules_sub.render(sw_line, True, (145, 210, 255)), (text_x, box.y + 24))
            surface.blit(chalk_rules_sub.render("Tap box to expand details →", True, (255, 225, 110) if hov else (185, 200, 195)), (text_x, box.y + 46))

        slot8_r_col = len(ALL_ITEMS) // 4
        slot8_r_row = len(ALL_ITEMS) % 4
        tip_box = pygame.Rect(
            board_inner.x + 16 + slot8_r_col * (col_w + 16),
            content_top + slot8_r_row * row_h + 2,
            col_w,
            row_h - 4,
        )
        draw_chalk_rect(surface, tip_box, (145, 210, 255), width=1)
        surface.blit(chalk_rules_sub.render("INSPECT ANY ITEM", True, (255, 225, 125)), (tip_box.x + 16, tip_box.y + 8))
        draw_wrapped_chalk_text(
            surface,
            "Tap any pen or special item card to open a larger dialogue box with full mechanics.",
            chalk_rules_sub,
            chalk_white,
            tip_box.x + 16,
            tip_box.y + 28,
            tip_box.width - 32,
            line_height=19,
            max_bottom=tip_box.bottom - 6,
        )

        if rules_selected_item is not None and 0 <= rules_selected_item < len(ALL_ITEMS):
            draw_rules_item_modal(surface, mouse_pos, ALL_ITEMS[rules_selected_item])


def _build_jagged_desk_polygon(w, h, stage):
    if stage <= 0:
        return None
    rng = random.Random(700 + stage * 97)
    pts = []
    step = 26
    amp = min(9, 4 + stage)
    for x in range(14, w - 14, step):
        pts.append((x, rng.randint(1, amp)))
    for y in range(14, h - 14, step):
        pts.append((w - 1 - rng.randint(1, amp), y))
    for x in range(w - 14, 14, -step):
        pts.append((x, h - 1 - rng.randint(1, amp)))
    for y in range(h - 14, 14, -step):
        pts.append((rng.randint(1, amp), y))
    return pts


def _get_cached_desk_surface(surf_spec, desk_w=None, desk_h=None, stage=0):
    w = int(desk_w if desk_w is not None else DESK_BASE_RECT.width)
    h = int(desk_h if desk_h is not None else DESK_BASE_RECT.height)
    sid = surf_spec["id"]
    cache_key = (sid, w, h, int(stage))
    cached = _DESK_BASE_CACHE.get(cache_key)
    if cached is not None:
        return cached

    desk_surf = pygame.Surface((w, h), pygame.SRCALPHA)

    hi = surf_spec["desk_hi"]
    mid = surf_spec["desk_color"]
    lo = surf_spec["desk_lo"]
    grad_img = pygame.Surface((w, h), pygame.SRCALPHA)
    denom = float(max(1, (w - 1) + (h - 1)))
    for y in range(h):
        t_y = y / denom
        c_left = _lerp_color(hi, mid, min(1.0, t_y * 2.0)) if t_y < 0.5 else _lerp_color(mid, lo, (t_y - 0.5) * 2.0)
        t_r = (w - 1 + y) / denom
        c_right = _lerp_color(hi, mid, min(1.0, t_r * 2.0)) if t_r < 0.5 else _lerp_color(mid, lo, (t_r - 0.5) * 2.0)
        for x in range(0, w, 4):
            col = _lerp_color(c_left, c_right, x / float(max(1, w - 1)))
            pygame.draw.line(grad_img, col, (x, y), (min(w - 1, x + 3), y))

    jagged_pts = _build_jagged_desk_polygon(w, h, stage)
    mask = pygame.Surface((w, h), pygame.SRCALPHA)
    if jagged_pts:
        pygame.draw.polygon(mask, (255, 255, 255, 255), jagged_pts)
    else:
        pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, w, h), border_radius=16)
    grad_img.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    desk_surf.blit(grad_img, (0, 0))

    grain_layer = pygame.Surface((w, h), pygame.SRCALPHA)
    if sid in ("fresh", "worn", "angled"):
        for gy in range(34, h - 12, 46):
            pygame.draw.line(grain_layer, surf_spec["grain_color"], (12, gy), (w - 12, gy), 2)
            pygame.draw.line(grain_layer, (255, 245, 225, 24), (12, gy + 2), (w - 12, gy + 2), 1)

    if sid == "fresh":
        for px in (w // 4, w // 2, (w * 3) // 4):
            pygame.draw.line(grain_layer, (112, 75, 42, 34), (px, 10), (px, h - 10), 2)
    elif sid == "laminated":
        pygame.draw.polygon(grain_layer, (255, 255, 255, 20), [(65, 10), (min(w - 10, 245), 10), (min(w - 10, 145), h - 10), (25, h - 10)])
        pygame.draw.polygon(grain_layer, (255, 255, 255, 12), [(min(w - 20, 285), 10), (min(w - 10, 355), 10), (min(w - 10, 255), h - 10), (min(w - 20, 185), h - 10)])
    elif sid == "angled":
        pygame.draw.rect(grain_layer, (0, 0, 0, 32), (0, max(0, h - 76), w, min(76, h)))
        for cx in (max(40, w // 6), w // 2, max(60, w - w // 6)):
            for cy in (max(35, h // 5), h // 2, max(50, h - h // 5)):
                pygame.draw.lines(grain_layer, (146, 106, 68, 170), False, [(cx - 16, cy - 7), (cx, cy + 8), (cx + 16, cy - 7)], 3)

    if stage > 0 and jagged_pts:
        crng = random.Random(1300 + stage * 53)
        crack_col = _shade_color(surf_spec["border_color"], -26)
        for idx in range(0, len(jagged_pts), 2):
            bx, by = jagged_pts[idx]
            ang_in = math.atan2((h * 0.5) - by, (w * 0.5) - bx) + crng.uniform(-0.45, 0.45)
            clen = crng.randint(14, 30)
            mx = bx + math.cos(ang_in) * (clen * 0.55) + crng.uniform(-4, 4)
            my = by + math.sin(ang_in) * (clen * 0.55) + crng.uniform(-4, 4)
            ex = bx + math.cos(ang_in) * clen
            ey = by + math.sin(ang_in) * clen
            pygame.draw.lines(grain_layer, (*crack_col, 195), False, [(bx, by), (mx, my), (ex, ey)], 2)

    inner_mask = pygame.Surface((w, h), pygame.SRCALPHA)
    if jagged_pts:
        pygame.draw.polygon(inner_mask, (255, 255, 255, 255), jagged_pts)
    else:
        pygame.draw.rect(inner_mask, (255, 255, 255, 255), (7, 7, w - 14, h - 14), border_radius=12)
    grain_layer.blit(inner_mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    desk_surf.blit(grain_layer, (0, 0))

    if jagged_pts:
        splinter_col = _shade_color(surf_spec["desk_lo"], -34)
        pygame.draw.polygon(desk_surf, splinter_col, jagged_pts, width=7)
        pygame.draw.polygon(desk_surf, surf_spec["border_color"], jagged_pts, width=3)
    else:
        pygame.draw.rect(desk_surf, surf_spec["border_color"], (0, 0, w, h), width=8, border_radius=16)
        rim_layer = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(rim_layer, surf_spec["rim_color"], (8, 8, w - 16, h - 16), width=2, border_radius=11)
        desk_surf.blit(rim_layer, (0, 0))

    _DESK_BASE_CACHE[cache_key] = desk_surf
    return desk_surf


def _draw_embedded_wave_stamp(surface, desk_rect, wave_num, is_laminated):
    stamp_center = (desk_rect.centerx, desk_rect.centery - 6)
    ink_col = (195, 228, 248) if is_laminated else (92, 62, 34)
    sub_col = (155, 202, 230) if is_laminated else (118, 82, 46)

    d_active = wave_stamp_state["duster_active"]
    t = min(1.0, wave_stamp_state["duster_progress"]) if d_active else 1.0
    prev_w = wave_stamp_state["prev_wave"]

    display_wave = prev_w if (d_active and prev_w is not None and t < 0.50) else wave_num

    stamp_surf = pygame.Surface((280, 96), pygame.SRCALPHA)
    pygame.draw.line(stamp_surf, (*sub_col, 56), (34, 20), (246, 20), 2)
    pygame.draw.line(stamp_surf, (*sub_col, 56), (34, 76), (246, 76), 2)
    t_cur = chalk_title_font.render(f"WAVE {display_wave}", True, (*ink_col, 78))
    stamp_surf.blit(t_cur, t_cur.get_rect(center=(140, 48)))
    surface.blit(stamp_surf, (stamp_center[0] - 140, stamp_center[1] - 48))

    if d_active:
        d_x, d_y, tilt = _desk_duster_pos(t, desk_rect)
        trail_w, trail_h = 150, 68
        haze = pygame.Surface((trail_w, trail_h), pygame.SRCALPHA)
        pygame.draw.ellipse(haze, (238, 242, 240, 38), (0, 0, trail_w, trail_h))
        surface.blit(haze, (int(d_x - trail_w // 2), int(d_y - trail_h // 2)))

        for p in wave_stamp_state["duster_dust"]:
            alpha = max(0, min(195, int((p[4] / 0.85) * 195)))
            r = max(2, int(p[5]))
            ds = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
            pygame.draw.circle(ds, (238, 242, 240, alpha), (r, r), r)
            surface.blit(ds, (int(p[0] - r), int(p[1] - r)))

        draw_duster_prop(surface, (int(d_x), int(d_y)), angle_deg=tilt)


def draw_desk(surface, surf_spec, trails):
    stage = sudden_death_stage if screen_state == "PLAY" else 0
    is_lam = (surf_spec["id"] == "laminated")
    shadow_surf = pygame.Surface((DESK_RECT.width, DESK_RECT.height), pygame.SRCALPHA)
    jagged_pts = _build_jagged_desk_polygon(DESK_RECT.width, DESK_RECT.height, stage)
    if jagged_pts:
        pygame.draw.polygon(shadow_surf, (0, 0, 0, 88), jagged_pts)
    else:
        pygame.draw.rect(shadow_surf, (0, 0, 0, 82), (0, 0, DESK_RECT.width, DESK_RECT.height), border_radius=18)
    surface.blit(shadow_surf, (DESK_RECT.x + 9, DESK_RECT.y + 14))

    desk_img = _get_cached_desk_surface(surf_spec, DESK_RECT.width, DESK_RECT.height, stage=stage)
    surface.blit(desk_img, DESK_RECT.topleft)

    if game_mode == "survival" and screen_state == "PLAY":
        cur_w = surv["cleared"] + 1
        trigger_desk_wave_change(cur_w)
        _draw_embedded_wave_stamp(surface, DESK_RECT, cur_w, is_lam)

    if desk_hazards_active(surf_spec):
        active_rect = get_active_desk_rect() if screen_state == "PLAY" else DESK_BASE_RECT
        dx = DESK_RECT.x - active_rect.x
        dy = DESK_RECT.y - active_rect.y
        for h in WORN_HAZARDS:
            hpos = (h["pos"][0] + dx, h["pos"][1] + dy)
            if active_rect.collidepoint(h["pos"][0], h["pos"][1]):
                if h["kind"] == "deadzone":
                    if is_lam:
                        fill_c, edge_c, inner_c, txt_c = (24, 34, 46), (78, 114, 142), (18, 26, 36), (132, 182, 214)
                    else:
                        fill_c, edge_c, inner_c, txt_c = (92, 66, 44), (66, 46, 28), (76, 54, 35), (168, 136, 102)
                    draw_rotated_ellipse(surface, fill_c, edge_c, hpos, h["rx"], h["ry"], h["angle"])
                    draw_rotated_ellipse(surface, inner_c, None, hpos, int(h["rx"] * 0.72), int(h["ry"] * 0.72), h["angle"])
                    dz_lbl = small_font.render("DEAD ZONE", True, txt_c)
                    surface.blit(dz_lbl, dz_lbl.get_rect(center=hpos))
                elif h["kind"] == "streak":
                    fill_c, edge_c = ((72, 104, 128), (112, 156, 188)) if is_lam else ((122, 92, 62), (102, 74, 48))
                    draw_rotated_ellipse(surface, fill_c, edge_c, hpos, h["rx"], h["ry"], h["angle"])
                else:
                    fill_c, edge_c = ((84, 122, 148), (128, 176, 208)) if is_lam else ((136, 104, 72), (114, 84, 56))
                    draw_rotated_ellipse(surface, fill_c, edge_c, hpos, h["rx"], h["ry"], h["angle"])

    if OBSTACLES:
        a_rect = get_active_desk_rect() if screen_state == "PLAY" else DESK_BASE_RECT
        odx = DESK_RECT.x - a_rect.x
        ody = DESK_RECT.y - a_rect.y
        for ob in OBSTACLES:
            ob_b = ob["pen"]["body"]
            if not a_rect.collidepoint(ob_b.position.x, ob_b.position.y):
                continue
            ocx, ocy = ob_b.position.x + odx, ob_b.position.y + ody
            surface.blit(ob["shadow"], ob["shadow"].get_rect(center=(ocx + 5, ocy + 8)))
            surface.blit(ob["img"], ob["img"].get_rect(center=(ocx, ocy)))

    if survival_effect_active(SURVIVAL_TIER_NIGHT):
        n_key = (id(desk_img), desk_img.get_size())
        night = _NIGHT_CACHE.get(n_key)
        if night is None:
            if len(_NIGHT_CACHE) > 8:
                _NIGHT_CACHE.clear()
            night = pygame.Surface(desk_img.get_size(), pygame.SRCALPHA)
            night.fill((8, 12, 34, 150))
            night.blit(desk_img, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
            _NIGHT_CACHE[n_key] = night
        surface.blit(night, DESK_RECT.topleft)

    clip_rect = DESK_RECT.inflate(-10, -10)
    for dot in trails:
        if clip_rect.collidepoint(dot[0], dot[1]):
            pygame.draw.circle(surface, (255, 250, 240), (int(dot[0]), int(dot[1])), 4)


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
        elif game_mode == "survival":
            if p_idx == 0:
                owned = len(surv["box"]) - len(surv["traded"])
                if surv["phase"] == "box":
                    hdr_txt = f"{p_name} • Draft: pick {surv['draft_left']} more"
                elif surv["phase"] == "keep":
                    hdr_txt = f"{p_name} • Keep: pick {surv['keep_left']} more"
                else:
                    hdr_txt = f"{p_name} • WAVE {surv['cleared'] + 1} • Pens {len(alive_pens[0])}/{owned}" + (f" (+{len(surv['traded'])} traded)" if surv["traded"] else "")
            else:
                hdr_txt = f"{p_name} • WAVE {surv['cleared'] + 1}" + (f" • Box {len(alive_pens[1])}/{surv['cpu_total']}" if surv["cpu_total"] > 1 else "")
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
            if game_mode == "survival" and p_idx == 1:
                if pip_i >= surv["cpu_total"]:
                    continue
                alive = pip_i < len(alive_pens[1])
            else:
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
                    p_surf = render_pen_surface(spec, theme["primary"], theme["accent"], scale=0.68, cap_on=True, pencil_on=True)
                    if p_surf.get_width() > slot.width - 14:
                        sf = (slot.width - 14) / float(p_surf.get_width())
                        p_surf = pygame.transform.smoothscale(p_surf, (slot.width - 14, max(6, int(p_surf.get_height() * sf))))
                    surface.blit(p_surf, p_surf.get_rect(center=(slot.centerx, slot.y + 22)))
                    n_s = small_font.render(spec["name"], True, (240, 244, 250))
                    surface.blit(n_s, n_s.get_rect(center=(slot.centerx, slot.bottom - 14)))
                    if s_hover:
                        hovered_spec = spec
                else:
                    p_surf = render_pen_surface(spec, (80, 84, 94), (105, 110, 120), scale=0.68, cap_on=True, pencil_on=True)
                    surface.blit(p_surf, p_surf.get_rect(center=(slot.centerx, slot.y + 22)))
                    n_s = small_font.render(f"{spec['name']} (OUT)", True, (130, 110, 115))
                    surface.blit(n_s, n_s.get_rect(center=(slot.centerx, slot.bottom - 14)))

    return hovered_spec


def get_collected_tray_rect():
    tray_w = 320
    tray_h = 204
    tray_x = COLLECTED_BTN_RECT.right - tray_w
    tray_y = COLLECTED_BTN_RECT.top - tray_h - 6
    return pygame.Rect(tray_x, tray_y, tray_w, tray_h)


def _get_item_spec_by_id(item_id):
    for sp in ALL_ITEMS:
        if sp["id"] == item_id:
            return sp
    return CORE_PENS[0]


def _get_grouped_collected_pens(items):
    grouped = []
    index_by_id = {}
    for item_id in items:
        if item_id in index_by_id:
            grouped[index_by_id[item_id]][1] += 1
        else:
            index_by_id[item_id] = len(grouped)
            grouped.append([item_id, 1])
    return grouped


def draw_collected_pens_hud(surface, mouse_pos, tray_open):
    """Match-only Collected Pens pill + grouped sprite pop-up tray along the bottom bar."""
    cnt = len(collected_pens)
    hov = COLLECTED_BTN_RECT.collidepoint(mouse_pos)
    bg = (54, 68, 92) if (tray_open or hov) else (28, 36, 50)
    border = (255, 225, 110) if (tray_open or hov) else (120, 165, 215)
    pygame.draw.rect(surface, bg, COLLECTED_BTN_RECT, border_radius=10)
    pygame.draw.rect(surface, border, COLLECTED_BTN_RECT, width=2 if not tray_open else 3, border_radius=10)
    lbl = small_font.render(f"COLLECTED ({cnt})", True, (255, 235, 140) if tray_open else (235, 242, 250))
    surface.blit(lbl, lbl.get_rect(center=COLLECTED_BTN_RECT.center))

    if not tray_open:
        return

    tray = get_collected_tray_rect()
    pygame.draw.rect(surface, (22, 27, 36), tray, border_radius=12)
    pygame.draw.rect(surface, (255, 225, 110), tray, width=2, border_radius=12)

    close_hint = small_font.render("TAP TO CLOSE", True, (175, 185, 200))
    close_x = tray.right - close_hint.get_width() - 12
    hdr_max_w = max(40, close_x - (tray.x + 12) - 8)
    hdr_txt = _fit_line_to_width(f"COLLECTED ({cnt})", med_font, hdr_max_w)
    hdr = med_font.render(hdr_txt, True, (255, 225, 110))
    surface.blit(hdr, (tray.x + 12, tray.y + 9))
    surface.blit(close_hint, (close_x, tray.y + 12))
    pygame.draw.line(surface, (75, 88, 108), (tray.x + 12, tray.y + 34), (tray.right - 12, tray.y + 34), 1)

    grouped = _get_grouped_collected_pens(collected_pens)
    if not grouped:
        empty_s = small_font.render("No defeated pens collected yet.", True, (175, 185, 200))
        surface.blit(empty_s, empty_s.get_rect(center=tray.center))
        return

    shown = grouped[:6]
    col_w = (tray.width - 30) // 2
    row_h = 46
    for idx, (item_id, type_count) in enumerate(shown):
        col = idx % 2
        row = idx // 2
        sx = tray.x + 12 + col * (col_w + 6)
        sy = tray.y + 42 + row * (row_h + 5)
        slot = pygame.Rect(sx, sy, col_w, row_h)
        pygame.draw.rect(surface, (36, 44, 58), slot, border_radius=8)
        pygame.draw.rect(surface, (95, 115, 145), slot, width=1, border_radius=8)

        spec = _get_item_spec_by_id(item_id)
        max_sprite_w = col_w - (58 if type_count > 1 else 20)
        p_surf = render_pen_surface(spec, P2_THEME["primary"], P2_THEME["accent"], scale=0.64, cap_on=True, pencil_on=True)
        if p_surf.get_width() > max(24, max_sprite_w):
            sf = max(24, max_sprite_w) / float(p_surf.get_width())
            p_surf = pygame.transform.smoothscale(p_surf, (max(24, max_sprite_w), max(8, int(p_surf.get_height() * sf))))
        sprite_center_x = slot.x + 12 + p_surf.get_width() // 2
        surface.blit(p_surf, p_surf.get_rect(center=(sprite_center_x, slot.centery)))

        if type_count > 1:
            badge = pygame.Rect(slot.right - 44, slot.y + 11, 36, 24)
            pygame.draw.rect(surface, (255, 215, 85), badge, border_radius=6)
            cs = small_font.render(f"x{type_count}", True, (24, 28, 36))
            surface.blit(cs, cs.get_rect(center=badge.center))


def draw_touch_button(surface, rect, text, bg_color, border_color, text_color=(245, 245, 250)):
    pygame.draw.rect(surface, bg_color, rect, border_radius=10)
    pygame.draw.rect(surface, border_color, rect, width=2, border_radius=10)
    lbl = med_font.render(_fit_line_to_width(text, med_font, rect.width - 12), True, text_color)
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
    # Online forfeit: local always gets "You win — … chickened out"
    local_forfeit_win = "chickened out" in (winner_text or "").lower()
    p1_won = local_forfeit_win or ((not is_draw) and winner_text.startswith("Player 1"))

    if game_mode == "survival":
        size_key = str(surv["box_size"])
        played = max(0, surv["cleared"] - surv["skip_waves"])
        student_stats["survival_runs"] = student_stats.get("survival_runs", 0) + 1
        student_stats["survival_waves_total"] = student_stats.get("survival_waves_total", 0) + played
        best_st = max(int(student_stats.get("longest_streak", 0)), int(surv.get("best_streak", surv.get("streak", 0))))
        best_pen_st = max(int(student_stats.get("longest_pen_streak", 0)), int(surv.get("best_pen_streak", surv.get("pen_streak", 0))))
        run_d = surv.get("run", {})
        student_stats["longest_streak"] = best_st
        student_stats["longest_pen_streak"] = best_pen_st
        student_stats["surv_waves"] = max(int(student_stats.get("surv_waves", 0)), int(student_stats.get("survival_waves_total", 0)))
        student_stats["surv_best_clean"] = max(int(student_stats.get("surv_best_clean", 0)), int(run_d.get("best_clean", 0)), best_st)
        student_stats["surv_best_ko"] = max(int(student_stats.get("surv_best_ko", 0)), int(run_d.get("best_ko", 0)), best_pen_st)
        if played > SURV_BEST.get(size_key, 0):
            SURV_BEST[size_key] = played
            _save_survival_best(SURV_BEST)
        skip_note = f" (+{surv['skip_waves']} skipped)" if surv["skip_waves"] else ""
        tier_lbl = survival_tier(max(1, surv["cleared"]))
        match_score_line = f"Survival ({surv['box_size']} pens): {played} waves{skip_note}  •  Tier: {tier_lbl}  •  1-Pen Streak: {surv.get('best_pen_streak', 0)}"
    elif game_mode == "freeplay":
        match_score_line = f"Player 1  {series_wins[0]} – {series_wins[1]}  {p2_lbl}"
    else:
        p1_rem = len(alive_pens[0])
        p2_rem = len(alive_pens[1])
        match_score_line = f"Player 1 ({p1_rem} left)  vs  {p2_lbl} ({p2_rem} left)"

    if game_mode == "survival":
        c = max(0, surv["cleared"] - surv["skip_waves"])
        if c == 0:
            class_monitor_note = "Class Monitor: You didn't even clear the first wave. Bold."
        elif c < 5:
            class_monitor_note = "Class Monitor: Warm-up's over. Try again before the bell."
        elif c < 10:
            class_monitor_note = "Class Monitor: Not bad. The back row noticed."
        else:
            class_monitor_note = "Class Monitor: Okay, now the whole class is watching."
    else:
        class_monitor_note = build_class_monitor_remark(p1_won, is_draw)

    if game_mode != "survival":
        student_stats["matches_played"] += 1
        if p1_won:
            student_stats["matches_won"] += 1
        if p1_won:
            student_stats["win_streak"] = student_stats.get("win_streak", 0) + 1
            student_stats["unbeaten_streak"] = student_stats.get("unbeaten_streak", 0) + 1
        elif is_draw:
            student_stats["win_streak"] = 0
            student_stats["unbeaten_streak"] = student_stats.get("unbeaten_streak", 0) + 1
        else:
            student_stats["win_streak"] = 0
            student_stats["unbeaten_streak"] = 0
        student_stats["best_win_streak"] = max(student_stats.get("best_win_streak", 0), student_stats["win_streak"])
        student_stats["best_unbeaten_streak"] = max(student_stats.get("best_unbeaten_streak", 0), student_stats["unbeaten_streak"])
    else:
        student_stats["surv_runs"] = student_stats.get("surv_runs", 0) + 1
    student_stats["flicks"] += term_stats[0]["flicks"]
    student_stats["contacts"] += term_stats[0]["contacts"]
    student_stats["ring_outs_forced"] += term_stats[0]["ring_outs_forced"]
    student_stats["self_ring_outs"] += term_stats[0]["self_ring_outs"]
    student_stats["cap_toggles"] += term_stats[0]["cap_toggles"]
    student_stats["compass_toggles"] += term_stats[0].get("compass_toggles", 0)
    student_stats["chalk_splits"] += term_stats[0].get("chalk_splits", 0)

    p1_best_c = term_stats[0]["best_flick_px"] / CHALK_UNIT_PX
    p1_tot_c = term_stats[0]["dist_px"] / CHALK_UNIT_PX
    if p1_best_c > student_stats["best_flick_chalks"]:
        student_stats["best_flick_chalks"] = round(p1_best_c, 2)
    student_stats["total_dist_chalks"] = round(student_stats.get("total_dist_chalks", 0.0) + p1_tot_c, 2)

    pen_rounds_map = student_stats.setdefault("pen_rounds", {})
    pen_flicks_map = student_stats.setdefault("pen_flicks", {})
    pen_kos_map = student_stats.setdefault("pen_kos", {})
    rival_kos_map = student_stats.setdefault("rival_pen_kos", {})
    pen_losses_map = student_stats.setdefault("pen_losses", {})
    pen_wins_map = student_stats.setdefault("pen_wins", {})

    for pid, r_cnt in pen_round_session.items():
        pen_rounds_map[pid] = pen_rounds_map.get(pid, 0) + r_cnt
    for pid, f_cnt in pen_flick_session.items():
        pen_flicks_map[pid] = pen_flicks_map.get(pid, 0) + f_cnt
    for pid, k_cnt in pen_ko_session.items():
        pen_kos_map[pid] = pen_kos_map.get(pid, 0) + k_cnt
    for pid, rk_cnt in rival_ko_session.items():
        rival_kos_map[pid] = rival_kos_map.get(pid, 0) + rk_cnt
    for pid, l_cnt in pen_loss_session.items():
        pen_losses_map[pid] = pen_losses_map.get(pid, 0) + l_cnt
    for pid, w_cnt in pen_win_session.items():
        pen_wins_map[pid] = pen_wins_map.get(pid, 0) + w_cnt

    save_student_stats(student_stats)


def draw_term_report_card(surface):
    surface.blit(FLOOR_BG_SURF, (0, 0))
    p2_lbl = get_p2_name()

    card = pygame.Rect(130, 18, WIDTH - 260, HEIGHT - 84)
    pygame.draw.rect(surface, (33, 44, 41), card, border_radius=14)
    pygame.draw.rect(surface, (225, 190, 95), card, width=3, border_radius=14)

    title_s = big_font.render("SURVIVAL REPORT CARD" if game_mode == "survival" else "TERM REPORT CARD", True, (255, 225, 110))
    surface.blit(title_s, title_s.get_rect(center=(card.centerx - 55, card.y + 28)))

    p1_fl = term_stats[0]["flicks"]
    p1_ct = term_stats[0]["contacts"]
    p1_acc = (p1_ct / float(p1_fl)) if p1_fl > 0 else 0.0
    if game_mode == "survival":
        played_w = max(0, surv["cleared"] - surv["skip_waves"])
        term_grade = grade_from_ratio(min(1.0, played_w / 20.0))
    else:
        term_grade = grade_from_ratio(p1_acc if p1_fl > 0 else (0.75 if "Player 1" in (match_winner or "") else 0.40))

    badge = pygame.Rect(card.right - 122, card.y + 14, 92, 42)
    pygame.draw.rect(surface, (46, 62, 56), badge, border_radius=8)
    pygame.draw.rect(surface, (255, 225, 110), badge, width=2, border_radius=8)
    b_txt = font.render(f"GR {term_grade}", True, (255, 225, 110))
    surface.blit(b_txt, b_txt.get_rect(center=badge.center))

    sc_s = font.render(_fit_line_to_width(match_score_line, font, card.width - 150), True, (245, 248, 252))
    surface.blit(sc_s, sc_s.get_rect(center=(card.centerx, card.y + 62)))

    win_s = med_font.render(match_winner or "", True, (155, 240, 185))
    surface.blit(win_s, win_s.get_rect(center=(card.centerx, card.y + 90)))

    pygame.draw.line(surface, (95, 115, 110), (card.x + 28, card.y + 110), (card.right - 28, card.y + 110), 2)

    col_p1_x = card.x + 175
    col_p2_x = card.right - 175
    surface.blit(med_font.render("PLAYER 1", True, P1_THEME["accent"]), med_font.render("PLAYER 1", True, P1_THEME["accent"]).get_rect(center=(col_p1_x, card.y + 130)))
    surface.blit(med_font.render("RUN SUMMARY" if game_mode == "survival" else p2_lbl.upper(), True, (255, 225, 110) if game_mode == "survival" else P2_THEME["accent"]), med_font.render("RUN SUMMARY" if game_mode == "survival" else p2_lbl.upper(), True, (255, 225, 110) if game_mode == "survival" else P2_THEME["accent"]).get_rect(center=(col_p2_x, card.y + 130)))

    p1_best_str = format_chalks(term_stats[0]["best_flick_px"] / CHALK_UNIT_PX)
    p2_best_str = format_chalks(term_stats[1]["best_flick_px"] / CHALK_UNIT_PX)
    p1_dist_str = format_chalks(term_stats[0]["dist_px"] / CHALK_UNIT_PX)
    p2_dist_str = format_chalks(term_stats[1]["dist_px"] / CHALK_UNIT_PX)
    p1_acc_str = f"{int(round(p1_acc * 100))}%" if p1_fl > 0 else "—"
    p2_fl = term_stats[1]["flicks"]
    p2_acc_str = f"{int(round((term_stats[1]['contacts'] / float(p2_fl)) * 100))}%" if p2_fl > 0 else "—"

    if game_mode == "survival":
        played_w = max(0, surv["cleared"] - surv["skip_waves"])
        best_st = surv.get("best_streak", surv.get("streak", 0))
        best_pen_st = surv.get("best_pen_streak", surv.get("pen_streak", 0))
        stat_rows = [
            ("WAVES CLEARED", played_w, f"Reached WAVE {surv['cleared']}"),
            ("UNBEATEN 1-PEN", f"{best_pen_st} waves", f"Clean streak: {best_st} waves"),
            ("CONTACTS (ACC)", f"{term_stats[0]['contacts']} ({p1_acc_str})", f"Box: {surv['box_size']} pens"),
            ("RING-OUTS", term_stats[0]["ring_outs_forced"], f"Self-outs: {term_stats[0]['self_ring_outs']}"),
            ("BEST FLICK", p1_best_str, f"Tier: {survival_tier(max(1, surv['cleared']))}"),
            ("TOTAL DISTANCE", p1_dist_str, f"Flips/Splits: {term_stats[0]['cap_toggles'] + term_stats[0].get('compass_toggles', 0)}/{term_stats[0].get('chalk_splits', 0)}"),
        ]
    else:
        stat_rows = [
            ("FLICKS", term_stats[0]["flicks"], term_stats[1]["flicks"]),
            ("CONTACTS (ACC)", f"{term_stats[0]['contacts']} ({p1_acc_str})", f"{term_stats[1]['contacts']} ({p2_acc_str})"),
            ("RING-OUTS", term_stats[0]["ring_outs_forced"], term_stats[1]["ring_outs_forced"]),
            ("BEST FLICK", p1_best_str, p2_best_str),
            ("TOTAL DISTANCE", p1_dist_str, p2_dist_str),
            ("GEAR FLIPS / SPLITS", f"{term_stats[0]['cap_toggles'] + term_stats[0].get('compass_toggles', 0)} / {term_stats[0].get('chalk_splits', 0)}", f"{term_stats[1]['cap_toggles'] + term_stats[1].get('compass_toggles', 0)} / {term_stats[1].get('chalk_splits', 0)}"),
        ]

    row_start_y = card.y + 154
    row_step = 35
    for idx, (label, v1, v2) in enumerate(stat_rows):
        ry = row_start_y + idx * row_step
        stripe = pygame.Rect(card.x + 36, ry - 3, card.width - 72, 30)
        if idx % 2 == 0:
            pygame.draw.rect(surface, (42, 55, 51), stripe, border_radius=6)

        lbl_s = med_font.render(label, True, (210, 220, 215))
        surface.blit(lbl_s, lbl_s.get_rect(center=(card.centerx, ry + 11)))

        n1_s = med_font.render(_fit_line_to_width(str(v1), med_font, 260), True, (255, 255, 255))
        n2_s = med_font.render(_fit_line_to_width(str(v2), med_font, 260), True, (255, 255, 255))
        surface.blit(n1_s, n1_s.get_rect(center=(col_p1_x, ry + 11)))
        surface.blit(n2_s, n2_s.get_rect(center=(col_p2_x, ry + 11)))

    if game_mode == "survival":
        run = surv.get("run", {})
        played_w = max(0, surv["cleared"] - surv["skip_waves"])
        best_clean_val = max(
            int(run.get("best_clean", 0)),
            int(surv.get("best_streak", 0)),
            int(surv.get("streak", 0)),
            int(student_stats.get("surv_best_clean", 0)),
            int(student_stats.get("longest_streak", 0)),
        )
        best_ko_val = max(
            int(run.get("best_ko", 0)),
            int(surv.get("best_pen_streak", 0)),
            int(surv.get("pen_streak", 0)),
            int(surv.get("defeated_pens", 0)),
            int(student_stats.get("surv_best_ko", 0)),
            int(student_stats.get("longest_pen_streak", 0)),
        )
        survival_lines = [
            (f"WAVES {played_w}   •   REACHED: {survival_tier(surv['cleared'] + 1)}   •   BEST {SURV_BEST.get(str(surv['box_size']), 0)}", (255, 225, 110)),
            (f"LONGEST CLEAN STREAK {best_clean_val}   •   LONGEST KO STREAK {best_ko_val}", (210, 225, 220)),
            (f"BOSSES {run.get('bosses', 0)}   •   RESPAWNS {run.get('respawns', 0)}   •   BOOSTERS {run.get('boost_earned', 0)} EARNED / {run.get('boost_used', 0)} USED   •   PENS LOST {run.get('pens_lost', 0)}", (210, 225, 220)),
        ]
        for li, (ln, col) in enumerate(survival_lines):
            ls = small_font.render(_fit_line_to_width(ln, small_font, card.width - 60), True, col)
            surface.blit(ls, ls.get_rect(center=(card.centerx, row_start_y + 6 * row_step + 14 + li * 28)))

    pygame.draw.line(surface, (95, 115, 110), (card.x + 28, card.bottom - 68), (card.right - 28, card.bottom - 68), 2)

    cm_s = med_font.render(_fit_line_to_width(class_monitor_note, med_font, card.width - 56), True, (255, 225, 125))
    surface.blit(cm_s, cm_s.get_rect(center=(card.centerx, card.bottom - 48)))

    easy_p, tough_p = get_matchup_scouting(student_stats)
    if game_mode == "survival":
        target_line = f"Next Target: beat your best of {SURV_BEST.get(str(surv['box_size']), 0)} waves with {surv['box_size']} pens."
    elif easy_p != "—" or tough_p != "—":
        target_line = f"Scouting: Easy bench vs {easy_p}  •  Struggles vs {tough_p}."
    else:
        target_line = (
            f"Next Target: Land hits on {int(min(90, max(55, (p1_acc * 100) + 10)))}% of flicks without self-ring-outs."
            if p1_fl > 0 else "Next Target: Flick cleanly toward your opponent's pen to set your term baseline."
        )
    nt_s = small_font.render(_fit_line_to_width(target_line, small_font, card.width - 56), True, (175, 215, 200))
    surface.blit(nt_s, nt_s.get_rect(center=(card.centerx, card.bottom - 20)))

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
collected_pens_by_player = {0: [], 1: []}
collected_pens = []
collected_tray_open = False

pens = []
chalk_pieces = []
chalk_pieces_p2 = []
active_flick_pen = None
chalk_trails = []
comic_bubbles = []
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
    0: {"flicks": 0, "contacts": 0, "ring_outs_forced": 0, "self_ring_outs": 0, "cap_toggles": 0, "compass_toggles": 0, "chalk_splits": 0, "best_flick_px": 0.0, "dist_px": 0.0},
    1: {"flicks": 0, "contacts": 0, "ring_outs_forced": 0, "self_ring_outs": 0, "cap_toggles": 0, "compass_toggles": 0, "chalk_splits": 0, "best_flick_px": 0.0, "dist_px": 0.0},
}
active_flick_dist = {0: 0.0, 1: 0.0}

pen_round_session = {}
pen_flick_session = {}
pen_ko_session = {}
rival_ko_session = {}
pen_loss_session = {}
pen_win_session = {}

shot_count_in_round = 0
pen_touched_this_shot = False
active_boost_player = None
boost_notice = ""
sudden_death_stage = 0


def trigger_sudden_death_edge_break(surf_spec):
    global sudden_death_stage
    prev_rect = get_active_desk_rect()
    if prev_rect.width <= SUDDEN_DEATH_MIN_W and prev_rect.height <= SUDDEN_DEATH_MIN_H:
        return False

    sudden_death_stage += 1
    new_rect = get_active_desk_rect()
    if new_rect == prev_rect:
        return False

    wood_cols = [
        surf_spec["desk_color"],
        surf_spec["desk_lo"],
        surf_spec["border_color"],
        _shade_color(surf_spec["desk_color"], -22),
    ]
    for x in range(prev_rect.left + 16, prev_rect.right - 16, 48):
        fx_burst(x, (prev_rect.top + new_rect.top) * 0.5, 3, random.choice(wood_cols), spd=175.0)
        fx_burst(x, (prev_rect.bottom + new_rect.bottom) * 0.5, 3, random.choice(wood_cols), spd=175.0)
    for y in range(new_rect.top + 16, new_rect.bottom - 16, 48):
        fx_burst((prev_rect.left + new_rect.left) * 0.5, y, 3, random.choice(wood_cols), spd=175.0)
        fx_burst((prev_rect.right + new_rect.right) * 0.5, y, 3, random.choice(wood_cols), spd=175.0)

    fx_state["shake"] = max(fx_state["shake"], 9.5)
    trigger_haptic(HAPTIC_SUDDEN_DEATH_MS, event_scale=min(1.4, 0.9 + sudden_death_stage * 0.1), kind="desk")
    if sudden_death_stage == 1:
        fx_floater("SUDDEN DEATH! DESK BREAKING!", WIDTH // 2, new_rect.top - 18, (255, 115, 95))
    else:
        fx_floater(f"DESK CRUMBLES! (STAGE {sudden_death_stage})", WIDTH // 2, new_rect.top - 18, (255, 155, 105))
    return True


def _duster_path_pos(t):
    y = 135.0 + t * 350.0
    x = WIDTH * 0.5 + math.sin(t * math.pi * 3.0) * (WIDTH * 0.34)
    angle = math.cos(t * math.pi * 3.0) * -14.0
    return x, y, angle


def start_duster_wipe(target_state):
    global wipe_active, wipe_progress, wipe_target_state, wipe_dust, rules_selected_item
    rules_selected_item = None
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
    global game_mode, selected_surface_idx, best_of_target, screen_state, sudden_death_stage, current_mode, online_mode_active
    online_mode_active = False
    sudden_death_stage = 0
    current_mode = make_mode(mode_id)
    game_mode = current_mode.id
    selected_surface_idx = 0
    best_of_target = 3
    screen_state = "SETUP"
    # First time into Survival setup: show Monitor's Notes (explain only)
    if mode_id == "survival" and not surv_notes_seen:
        open_survival_notes(mark_seen=True)


# =============== SURVIVAL: LAST MAN STANDING ===============
SURVIVAL_REVIVE_EVERY = 5
SURVIVAL_BOOST_PENS = 3
SURVIVAL_RESPAWN_PENS = 8
SURVIVAL_TRADE_RETURN_WAVES = 10
SURVIVAL_SPECIAL_FROM_WAVE = 13
SURVIVAL_SKIP = {4: (15, 2), 2: (10, 1)}
BOOSTER_KINDS = ("power", "speed", "position")
BOOSTER_NAMES = {"power": "POWER RUSH", "speed": "WET DESK", "position": "PROTRACTOR"}
SURVIVAL_TIERS = [(100, "SUMMER CAMP"), (60, "SUSPENSION"), (45, "NIGHT CLASS"),
                  (35, "AFTER SCHOOL HOURS"), (20, "EXTRA CLASS"), (1, "CLASS TIME")]


def survival_tier(wave):
    for threshold, name in SURVIVAL_TIERS:
        if wave >= threshold:
            return name
    return SURVIVAL_TIERS[-1][1]


def _fresh_surv_run_counters():
    return {
        "best_clean": 0,
        "best_ko": 0,
        "bosses": 0,
        "respawns": 0,
        "boost_earned": 0,
        "boost_used": 0,
        "pens_lost": 0,
    }


surv = {
    "cleared": 0, "box": [], "box_size": 4, "draft_left": 0, "saved_opp": None,
    "phase": None, "keep_left": 0, "keep": [], "skip_on": False, "skip_waves": 0,
    "traded": [], "since_trade": 0, "streak": 0, "best_streak": 0,
    "pen_streak": 0, "best_pen_streak": 0,
    "defeated_pens": 0,       # lifetime KOs this run (HUD / best_ko)
    "respawn_charge": 0,      # progress toward Instant Respawn (0..8)
    "booster_charge": 0,      # progress toward next booster; zeros when you fall
    "boosters": [], "armed": [], "protractor_rotated": False,
    "lost_this_wave": False,
    "cpu_total": 1, "cpu_first_pending": False, "boss_idx": None,
    "run": _fresh_surv_run_counters(),
}
SURV_BEST = _load_survival_best()
SURV_RUN_INFO = {}

# Monitor's Notes overlay (explains existing Survival rules — does not change them)
surv_notes_open = False
surv_notes_seen = _load_survival_notes_seen()
SURV_NOTES_BTN_RECT = pygame.Rect(WIDTH // 2 + 6, HEIGHT - 46, 116, 40)


def get_play_bottom_rects():
    """Return (quit_rect, notes_rect_or_None). Quit replaces the old bare MENU."""
    gap = 12
    btn_w = 116
    btn_h = 40
    btn_y = HEIGHT - 46
    if game_mode == "survival":
        total_w = btn_w * 2 + gap
        start_x = WIDTH // 2 - total_w // 2
        quit_r = pygame.Rect(start_x, btn_y, btn_w, btn_h)
        notes_r = pygame.Rect(start_x + btn_w + gap, btn_y, btn_w, btn_h)
        return quit_r, notes_r
    quit_r = pygame.Rect(WIDTH // 2 - btn_w // 2, btn_y, btn_w, btn_h)
    return quit_r, None


# Quit confirmation (all modes) — school-desk snark, not a sterile system dialog
quit_confirm_open = False
quit_confirm_line = ""
QUIT_SNARK_LINES = [
    "Sneaking out before the bell?",
    "Desk's still warm. Bail anyway?",
    "Class Monitor will notice. Leave the match?",
    "Pens down for good? Really?",
    "Walk away mid-flick? Bold strategy.",
    "The back row is watching. Quit the match?",
]
QUIT_STAY_RECT = pygame.Rect(WIDTH // 2 - 220, HEIGHT // 2 + 70, 200, 48)
QUIT_LEAVE_RECT = pygame.Rect(WIDTH // 2 + 20, HEIGHT // 2 + 70, 200, 48)


def open_quit_confirm():
    global quit_confirm_open, quit_confirm_line
    quit_confirm_open = True
    quit_confirm_line = random.choice(QUIT_SNARK_LINES)


def close_quit_confirm():
    global quit_confirm_open
    quit_confirm_open = False


def execute_confirmed_quit():
    """Leave match after confirm. Online: send leave (forfeit for opponent), then drop relay."""
    global quit_confirm_open, screen_state, sudden_death_stage, dragging, online_mode_active
    quit_confirm_open = False
    sudden_death_stage = 0
    dragging = False
    if online_mode_active and online_net is not None:
        try:
            if hasattr(online_net, "send_leave"):
                online_net.send_leave()
            else:
                online_net.send({"type": "leave", "player": online_local_slot})
        except Exception as exc:
            _log_error("could not send leave", exc)
        # Brief moment so leave can flush before socket teardown
        try:
            _time.sleep(0.08)
        except Exception:
            pass
        _shutdown_online_net()
        online_mode_active = False
    screen_state = "MENU"


def draw_quit_confirm(surface, mouse_pos):
    veil = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    veil.fill((12, 16, 22, 175))
    surface.blit(veil, (0, 0))
    card = pygame.Rect(WIDTH // 2 - 280, HEIGHT // 2 - 120, 560, 250)
    pygame.draw.rect(surface, (34, 52, 42), card, border_radius=12)
    pygame.draw.rect(surface, (210, 220, 195), card, width=3, border_radius=12)
    title = chalk_card_title.render("PASSING A NOTE TO THE MONITOR", True, (245, 248, 230))
    surface.blit(title, title.get_rect(center=(card.centerx, card.y + 36)))
    body = med_font.render(_fit_line_to_width(quit_confirm_line or QUIT_SNARK_LINES[0], med_font, card.width - 48), True, (230, 235, 220))
    surface.blit(body, body.get_rect(center=(card.centerx, card.y + 95)))
    sub = small_font.render("This ends the match on your side.", True, (180, 200, 170))
    surface.blit(sub, sub.get_rect(center=(card.centerx, card.y + 130)))
    stay_hov = QUIT_STAY_RECT.collidepoint(mouse_pos)
    leave_hov = QUIT_LEAVE_RECT.collidepoint(mouse_pos)
    draw_touch_button(surface, QUIT_STAY_RECT, "KEEP FLICKING", (46, 120, 90) if stay_hov else (36, 96, 72), (155, 240, 185))
    draw_touch_button(surface, QUIT_LEAVE_RECT, "I'M OUT", (140, 55, 55) if leave_hov else (110, 42, 42), (255, 170, 170))


def apply_online_opponent_chickened_out():
    """Peer left on purpose → local win + stats."""
    global match_winner, screen_state, dragging, online_peer_ready, match_recorded, class_monitor_note
    online_peer_ready = False
    dragging = False
    if match_winner is not None or match_recorded:
        screen_state = "ONLINE_LOBBY"
        return
    match_winner = "You win — opponent chickened out!"
    finalize_match_records(match_winner)
    class_monitor_note = "Class Monitor: They folded faster than a pop quiz. Win stands."
    screen_state = "PLAY"  # term report card draws when match_winner set


def apply_online_disruption():
    """Connection died → no stats, themed abort back to lobby."""
    global screen_state, dragging, online_peer_ready, online_connected, online_status_msg, online_mode_active
    online_connected = False
    online_peer_ready = False
    dragging = False
    online_status_msg = "Caught by the teacher — line went dead. No mark on the record. Play again."
    if match_winner is None:
        # Do not finalize_match_records — disruption is not a result
        screen_state = "ONLINE_LOBBY"


SURV_NOTES_SETUP_BTN_RECT = pygame.Rect(WIDTH - 168, 20, 140, 44)
SURV_NOTES_CLOSE_RECT = pygame.Rect(0, 0, 0, 0)  # filled when drawn


def open_survival_notes(mark_seen=True):
    global surv_notes_open, surv_notes_seen
    surv_notes_open = True
    if mark_seen and not surv_notes_seen:
        surv_notes_seen = True
        _save_survival_notes_seen(True)


def close_survival_notes():
    global surv_notes_open
    surv_notes_open = False


def draw_survival_monitor_notes(surface, mouse_pos):
    """Chalkboard slip explaining boosters, skip/trade, streaks. Rules unchanged."""
    global SURV_NOTES_CLOSE_RECT
    # Dim the desk like a teacher walked in
    veil = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    veil.fill((12, 16, 22, 170))
    surface.blit(veil, (0, 0))

    card = pygame.Rect(WIDTH // 2 - 340, 48, 680, 544)
    pygame.draw.rect(surface, (34, 52, 42), card, border_radius=10)
    pygame.draw.rect(surface, (210, 220, 195), card, width=3, border_radius=10)
    # chalk dust edge
    pygame.draw.rect(surface, (55, 78, 62), card.inflate(-14, -14), width=1, border_radius=8)

    title = chalk_card_title.render("MONITOR'S NOTES — SURVIVAL", True, (245, 248, 230))
    surface.blit(title, title.get_rect(center=(card.centerx, card.y + 28)))
    sub = chalk_rules_sub.render("Same rules as always. Just so nobody claims they weren't told.", True, (180, 200, 170))
    surface.blit(sub, sub.get_rect(center=(card.centerx, card.y + 54)))

    lines = [
        ("BOOSTERS (CLEAN KOs ONLY)", (255, 225, 110)),
        (f"{SURVIVAL_BOOST_PENS} KOs without falling earns a booster.", (230, 235, 220)),
        ("Fall and the booster meter resets — no reward for trading hits.", (220, 228, 210)),
        ("POWER RUSH / WET DESK / PROTRACTOR — arm, then flick.", (220, 228, 210)),
        ("", (230, 235, 220)),
        ("SKIP AHEAD / TRADED PENS", (255, 225, 110)),
        ("Optional at run start: jump waves by trading pens away.", (230, 235, 220)),
        ("Traded pens sit out, then return after 10 waves cleared.", (220, 228, 210)),
        ("", (230, 235, 220)),
        ("8-PEN RESPAWN & THE BOX", (255, 225, 110)),
        (f"Bank {SURVIVAL_RESPAWN_PENS} KOs for Instant Respawn when you fall.", (230, 235, 220)),
        ("Spend resets the charge — a same-round KO still counts.", (220, 228, 210)),
        ("Fallen pens return every 5 waves. Empty box = run over.", (220, 228, 210)),
        ("Desk surface and school tier change as waves climb.", (200, 210, 195)),
    ]
    y = card.y + 86
    for text, col in lines:
        if not text:
            y += 10
            continue
        is_hdr = col == (255, 225, 110)
        fnt = chalk_rules_hdr if is_hdr else chalk_rules_body
        surface.blit(fnt.render(text, True, col), (card.x + 36, y))
        y += 28 if is_hdr else 24

    close_r = pygame.Rect(card.centerx - 90, card.bottom - 54, 180, 40)
    SURV_NOTES_CLOSE_RECT = close_r
    hov = close_r.collidepoint(mouse_pos)
    pygame.draw.rect(surface, (72, 96, 78) if hov else (48, 70, 56), close_r, border_radius=8)
    pygame.draw.rect(surface, (230, 235, 200), close_r, width=2, border_radius=8)
    c_s = med_font.render("GOT IT", True, (245, 248, 230))
    surface.blit(c_s, c_s.get_rect(center=close_r.center))


def survival_level_for_wave(wave):
    if wave <= 3:
        return "topper"
    if wave <= 7:
        return "regular"
    return "backbencher"


SURVIVAL_TIER_NOTES = {12: "HAZARDS ON EVERY DESK", 20: "SOLID OBSTACLES APPEAR", 25: "LIGHTS DIMMED",
                       30: "CPU ALWAYS FLICKS FIRST", 350: "EVERYTHING AT ONCE - GOOD LUCK"}


def survival_prepare_desk(avoid_points):
    global WORN_HAZARDS
    stamp_center = (DESK_BASE_RECT.centerx, DESK_BASE_RECT.centery - 6)
    WORN_HAZARDS = generate_worn_hazards(avoid_center=stamp_center)
    OBSTACLES.clear()
    if survival_effect_active(SURVIVAL_TIER_OBSTACLES):
        generate_survival_obstacles(avoid_points, 3 if survival_effect_active(SURVIVAL_TIER_NIGHT) else 2)


BOSS_ITEM_ID = "eraser"
SURVIVAL_BOSS_FIRST_WAVE = 20
SURVIVAL_BOSS_EVERY = 5


def survival_is_boss_wave(wave):
    return wave >= SURVIVAL_BOSS_FIRST_WAVE and wave % SURVIVAL_BOSS_EVERY == 0


def _item_index(item_id):
    for i, it in enumerate(ALL_ITEMS):
        if it["id"] == item_id:
            return i
    return None


def survival_cpu_pick():
    boss = surv.get("boss_idx")
    pool = list(alive_pens[1])
    if boss is not None and boss in pool and len(pool) > 1:
        saved = alive_pens[1]
        alive_pens[1] = [i for i in pool if i != boss]
        try:
            return cpu_choose_item()
        finally:
            alive_pens[1] = saved
    return cpu_choose_item()


def survival_cpu_box_size(wave):
    if wave < 10:
        return 1
    if wave < 20:
        return 2
    if wave < 25:
        return 3
    return 4


def survival_new_cpu_pen():
    global opponent_mode
    wave = surv["cleared"] + 1
    opponent_mode = survival_level_for_wave(wave)
    n_core = len(CORE_PENS)
    size = survival_cpu_box_size(wave)
    chance = 0.0 if wave < SURVIVAL_SPECIAL_FROM_WAVE else (0.30 if wave < 20 else (0.45 if wave < 30 else 0.60))
    boss_idx = _item_index(BOSS_ITEM_ID)
    box = []
    surv["boss_idx"] = None
    if survival_is_boss_wave(wave) and boss_idx is not None:
        box.append(boss_idx)
        surv["boss_idx"] = boss_idx
    while len(box) < size:
        if chance > 0 and random.random() < chance:
            pool = [i for i in range(n_core, len(ALL_ITEMS)) if i not in box and i != boss_idx]
            if pool:
                box.append(random.choice(pool))
                continue
        pool = [i for i in range(n_core) if i not in box]
        if not pool:
            break
        box.append(random.choice(pool))
    alive_pens[1] = box
    surv["cpu_total"] = len(box)
    selected_idx[1] = survival_cpu_pick()


def _survival_start_keep_phase():
    global round_banner, open_box_player
    waves, n_trade = SURVIVAL_SKIP[surv["box_size"]]
    surv["phase"] = "keep"
    surv["keep"] = []
    surv["keep_left"] = surv["box_size"] - n_trade
    alive_pens[0] = list(surv["box"])
    open_box_player = None
    round_banner = f"Skip to WAVE {waves + 1}: single pick of {surv['keep_left']} pen{'s' if surv['keep_left'] != 1 else ''} to KEEP"


def begin_survival():
    global round_banner, open_box_player
    if surv["saved_opp"] is None:
        surv["saved_opp"] = opponent_mode
    begin_match()
    n = len(CORE_PENS)
    size = surv["box_size"]
    surv.update(
        cleared=0, streak=0, best_streak=0, pen_streak=0, best_pen_streak=0,
        defeated_pens=0, respawn_charge=0, booster_charge=0,
        boosters=[], armed=[], protractor_rotated=False,
        traded=[], since_trade=0, lost_this_wave=False,
        cpu_first_pending=False, skip_waves=0, phase=None, keep_left=0,
        keep=[], draft_left=0, box=[], run=_fresh_surv_run_counters()
    )
    wave_stamp_state["current_wave"] = 1
    wave_stamp_state["prev_wave"] = None
    wave_stamp_state["duster_active"] = False
    wave_stamp_state["duster_progress"] = 0.0
    wave_stamp_state["duster_dust"] = []
    alive_pens[0] = list(range(n))
    open_box_player = None
    skip_ok = surv["skip_on"] and size in SURVIVAL_SKIP
    if size >= n:
        surv["box"] = list(range(n))
        if skip_ok:
            _survival_start_keep_phase()
        else:
            round_banner = "WAVE 1 - pick your first pen!"
    else:
        surv["phase"] = "box"
        surv["draft_left"] = size
        round_banner = f"Draft your pens (0/{size})"
    survival_new_cpu_pen()
    # Place desk hazards/obstacles for the starting wave (skip applies after keep phase)
    if surv["phase"] is None:
        survival_prepare_desk([P1_SPAWN, P2_SPAWN])


def survival_draft_pick(item_idx):
    global open_box_player, round_banner
    if item_idx not in alive_pens[0]:
        return
    alive_pens[0].remove(item_idx)
    open_box_player = None
    size = surv["box_size"]
    if surv["phase"] == "box":
        surv["box"].append(item_idx)
        surv["draft_left"] -= 1
        if surv["draft_left"] <= 0:
            alive_pens[0] = list(surv["box"])
            if surv["skip_on"] and size in SURVIVAL_SKIP:
                _survival_start_keep_phase()
            else:
                surv["phase"] = None
                survival_prepare_desk([P1_SPAWN, P2_SPAWN])
                round_banner = "WAVE 1 - pick your first pen!"
        else:
            round_banner = f"Draft your pens ({len(surv['box'])}/{size})"
    elif surv["phase"] == "keep":
        surv["keep"].append(item_idx)
        surv["keep_left"] -= 1
        if surv["keep_left"] <= 0:
            waves, _ = SURVIVAL_SKIP[size]
            surv["traded"] = [p for p in surv["box"] if p not in surv["keep"]]
            alive_pens[0] = list(surv["keep"])
            surv["cleared"] = waves
            surv["skip_waves"] = waves
            surv["since_trade"] = 0
            surv["phase"] = None
            open_box_player = None
            survival_new_cpu_pen()
            trigger_desk_wave_change(waves + 1)
            survival_prepare_desk([P1_SPAWN, P2_SPAWN])
            round_banner = f"Skipped to WAVE {waves + 1}! Pick your first pen."
        else:
            round_banner = f"Skip ahead: pick {surv['keep_left']} more pen{'s' if surv['keep_left'] != 1 else ''} to KEEP"


def survival_grant_booster():
    missing = [k for k in BOOSTER_KINDS if k not in surv["boosters"]]
    if not missing:
        return None
    kind = random.choice(missing)
    surv["boosters"].append(kind)
    run_d = surv.setdefault("run", _fresh_surv_run_counters())
    run_d["boost_earned"] = int(run_d.get("boost_earned", 0)) + 1
    student_stats["surv_boosters_earned"] = int(student_stats.get("surv_boosters_earned", 0)) + 1
    return kind


def survival_consume_boosters(kinds):
    used_n = 0
    for kind in kinds:
        if kind in surv["boosters"]:
            surv["boosters"].remove(kind)
            used_n += 1
    if used_n > 0:
        run_d = surv.setdefault("run", _fresh_surv_run_counters())
        run_d["boost_used"] = int(run_d.get("boost_used", 0)) + used_n
        student_stats["surv_boosters_used"] = int(student_stats.get("surv_boosters_used", 0)) + used_n
    surv["armed"] = []
    if "position" in kinds:
        surv["protractor_rotated"] = False
    fx_floater(" + ".join(BOOSTER_NAMES.get(k, k) for k in kinds) + "!", DESK_BASE_RECT.centerx, DESK_BASE_RECT.top + 30, (255, 210, 74), life=2.7)


def survival_booster_click(pos):
    for kind, rect in SURV_BOOSTER_RECTS.items():
        if rect.collidepoint(pos):
            if kind in surv["boosters"]:
                if kind in surv["armed"]:
                    if kind == "position" and surv.get("protractor_rotated", False):
                        fx_floater("PROTRACTOR LOCKED IN!", DESK_BASE_RECT.centerx, DESK_BASE_RECT.top + 30, (255, 195, 110), life=1.8)
                        return True
                    surv["armed"].remove(kind)
                else:
                    surv["armed"].append(kind)
                    if kind == "position":
                        surv["protractor_rotated"] = False
            return True
    return False


def survival_rotate_pen(pen, others, delta):
    body = pen["body"]
    old = body.angle
    body.angle = old + delta
    ok = not any(pens_touching(pen, op, padding=1.0) for op in others)
    if ok:
        half_l = pen["eff_length"] * 0.45
        desk = get_active_desk_rect()
        for end in (half_l, -half_l):
            pt = body.local_to_world((end, 0))
            if not desk.collidepoint(pt.x, pt.y):
                ok = False
                break
    if not ok:
        body.angle = old
    return ok


def _resolve_survival_inner(p1_out, p2_out, p1_pid):
    global koth_holder, match_winner, round_banner, select_queue, screen_state, turn
    global selected_surface_idx, open_box_player
    open_box_player = None
    player_pen = selected_idx[0]
    cpu_pen = selected_idx[1]
    surv["armed"] = []
    surv["protractor_rotated"] = False
    notes = []
    respawned = False

    if p2_out:
        # Lifetime KO tally (never wiped by respawn)
        surv["defeated_pens"] = surv.get("defeated_pens", 0) + 1
        surv["respawn_charge"] = surv.get("respawn_charge", 0) + 1
        # Booster charge only for KOs when you stay up — rewards clean play
        if not p1_out:
            surv["booster_charge"] = surv.get("booster_charge", 0) + 1
            if surv["booster_charge"] >= SURVIVAL_BOOST_PENS:
                kind = survival_grant_booster()
                surv["booster_charge"] = 0
                notes.append(f"BOOSTER EARNED (3 clean KOs): {BOOSTER_NAMES[kind]}" if kind else "Booster slots full")
        if cpu_pen in alive_pens[1]:
            alive_pens[1].remove(cpu_pen)
        if not p1_out:
            pen_win_session[p1_pid] = pen_win_session.get(p1_pid, 0) + 1

    run_d = surv.setdefault("run", _fresh_surv_run_counters())
    if p1_out:
        surv["lost_this_wave"] = True
        surv["pen_streak"] = 0
        # Getting handed a defeat always burns booster progress
        surv["booster_charge"] = 0
        run_d["pens_lost"] = int(run_d.get("pens_lost", 0)) + 1
        student_stats["surv_pens_lost"] = int(student_stats.get("surv_pens_lost", 0)) + 1
        if surv.get("respawn_charge", 0) >= SURVIVAL_RESPAWN_PENS:
            respawned = True
            # Spend the respawn charge; keep a same-round KO if you also benched them
            surv["respawn_charge"] = 1 if p2_out else 0
            run_d["respawns"] = int(run_d.get("respawns", 0)) + 1
            student_stats["surv_respawns"] = int(student_stats.get("surv_respawns", 0)) + 1
            notes.append("INSTANT RESPAWN!" + (" (this KO still counts)" if p2_out else ""))
        elif player_pen in alive_pens[0]:
            alive_pens[0].remove(player_pen)
        surv["streak"] = 0

    wave_cleared = p2_out and not alive_pens[1]

    if wave_cleared:
        if surv.get("boss_idx") is not None:
            run_d["bosses"] = int(run_d.get("bosses", 0)) + 1
            student_stats["surv_bosses"] = int(student_stats.get("surv_bosses", 0)) + 1
        surv["cleared"] += 1
        if surv["traded"]:
            surv["since_trade"] += 1
        if not p1_out:
            surv["pen_streak"] = surv.get("pen_streak", 0) + 1
            if surv["pen_streak"] > surv.get("best_pen_streak", 0):
                surv["best_pen_streak"] = surv["pen_streak"]
        if not surv["lost_this_wave"]:
            surv["streak"] += 1
            if surv["streak"] > surv.get("best_streak", 0):
                surv["best_streak"] = surv["streak"]
        run_d["best_clean"] = max(int(run_d.get("best_clean", 0)), int(surv.get("best_streak", 0)), int(surv.get("streak", 0)))
        run_d["best_ko"] = max(int(run_d.get("best_ko", 0)), int(surv.get("defeated_pens", 0)), int(surv.get("best_pen_streak", 0)))

    if p1_out and p2_out:
        koth_holder = None
    else:
        w_idx = 0 if p2_out else 1
        w_body = pens[w_idx]["body"]
        koth_holder = {
            "player": w_idx,
            "pos": (w_body.position.x, w_body.position.y),
            "angle": w_body.angle,
            "spec": pens[w_idx]["spec"],
            "cap_on": pens[w_idx]["cap_on"],
            "pencil_on": pens[w_idx].get("pencil_on", True),
            "pencil_gone": pens[w_idx].get("pencil_gone", False),
        }

    cleared = surv["cleared"]
    played = cleared - surv["skip_waves"]
    if wave_cleared and survival_tier(cleared + 1) != survival_tier(cleared):
        tier_name = survival_tier(cleared + 1)
        notes.append(f"{tier_name} BEGINS!")
        for threshold, name in SURVIVAL_TIERS:
            if name == tier_name and threshold in SURVIVAL_TIER_NOTES:
                notes.append(SURVIVAL_TIER_NOTES[threshold])
    if not alive_pens[0]:
        koth_holder = None
        match_winner = f"Run Over! {played} wave{'s' if played != 1 else ''} cleared"
        finalize_match_records(match_winner)
        return

    if p2_out:
        if wave_cleared:
            if surv["traded"] and surv["since_trade"] >= SURVIVAL_TRADE_RETURN_WAVES:
                alive_pens[0] = list(surv["box"])
                surv["traded"] = []
                notes.append("TRADED PENS ARE BACK!")
            elif cleared % SURVIVAL_REVIVE_EVERY == 0:
                keepers = [p for p in surv["box"] if p not in surv["traded"]]
                if len(alive_pens[0]) < len(keepers):
                    alive_pens[0] = keepers
                    notes.append("FALLEN PENS ARE BACK!")
            choices = [i for i in range(len(SURFACES)) if i != selected_surface_idx]
            selected_surface_idx = random.choice(choices)
            survival_new_cpu_pen()
            surv["lost_this_wave"] = False
            trigger_desk_wave_change(cleared + 1)
            avoid = [P1_SPAWN, P2_SPAWN] + [(p["body"].position.x, p["body"].position.y) for p in pens]
            if koth_holder is not None:
                avoid.append(koth_holder["pos"])
            survival_prepare_desk(avoid)
            cpu_name = ALL_ITEMS[selected_idx[1]]["name"]
            special = selected_idx[1] >= len(CORE_PENS)
            box_n = surv["cpu_total"]
            brings = f"a box of {box_n}" if box_n > 1 else f"{'the ' if special else 'a '}{cpu_name}"
            round_banner = f"WAVE {cleared} cleared!  " + "  ".join(notes) + f"  WAVE {cleared + 1}: {get_p2_name()} brings {brings}"
            popups = list(notes)
            if special and box_n == 1:
                popups.append(f"{cpu_name.upper()} INCOMING!")
            elif box_n > 1:
                popups.append(f"THEIR BOX: {box_n} ITEMS")
            if surv.get("boss_idx") is not None:
                popups.append("BOSS WAVE: " + ALL_ITEMS[surv["boss_idx"]]["name"].upper() + " IS COMING")
        else:
            selected_idx[1] = survival_cpu_pick()
            left = len(alive_pens[1])
            nm = ALL_ITEMS[selected_idx[1]]["name"]
            round_banner = f"Pen down! {left} left in their box - next: {nm}"
            popups = [f"PEN DOWN - {left} LEFT"] + notes
            if selected_idx[1] == surv.get("boss_idx"):
                popups.append("BOSS: " + nm.upper() + "!")
        if koth_holder is not None or respawned:
            launch_round()
            if wave_cleared and survival_effect_active(SURVIVAL_TIER_CPU_FIRST):
                turn = 1
            for i, txt in enumerate(popups):
                fx_floater(txt, DESK_BASE_RECT.centerx, DESK_BASE_RECT.centery - 80 + i * 34, (255, 225, 110) if i == 0 else (155, 240, 185), life=3.2)
            return
    else:
        rem = len(alive_pens[0])
        if respawned:
            launch_round()
            fx_floater("INSTANT RESPAWN!", DESK_BASE_RECT.centerx, DESK_BASE_RECT.centery - 50, (255, 225, 110), life=2.8)
            return
        round_banner = f"{pens[1]['name']} Won Round! You: {rem} pen{'s' if rem != 1 else ''} left (WAVE {cleared + 1})"
    select_queue = [0]
    screen_state = "SELECT"
    surv["cpu_first_pending"] = bool(wave_cleared and survival_effect_active(SURVIVAL_TIER_CPU_FIRST))


def _survival_run_valid(d):
    try:
        n_all, n_core = len(ALL_ITEMS), len(CORE_PENS)
        ints = lambda seq, hi: isinstance(seq, list) and all(isinstance(i, int) and 0 <= i < hi for i in seq)
        return (
            isinstance(d, dict)
            and isinstance(d["cleared"], int) and 0 <= d["cleared"] < 100000
            and d["box_size"] in (2, 4) and isinstance(d["skip_waves"], int) and 0 <= d["skip_waves"] <= d["cleared"]
            and ints(d["box"], n_core) and ints(d["alive0"], n_core) and set(d["alive0"]) <= set(d["box"]) and len(d["alive0"]) > 0
            and ints(d["traded"], n_core) and ints(d["alive1"], n_all) and ints([d["cpu_idx"]], n_all)
            and d["cpu_idx"] in d["alive1"] and len(d["alive1"]) > 0
            and isinstance(d["streak"], int) and d["streak"] >= 0 and isinstance(d["since_trade"], int)
            and isinstance(d.get("defeated_pens", 0), int) and d.get("defeated_pens", 0) >= 0
            and isinstance(d.get("respawn_charge", 0), int) and d.get("respawn_charge", 0) >= 0
            and isinstance(d.get("booster_charge", 0), int) and d.get("booster_charge", 0) >= 0
            and isinstance(d["boosters"], list) and all(b in BOOSTER_KINDS for b in d["boosters"])
            and len(set(d["boosters"])) == len(d["boosters"])
            and ints([d["surface"]], len(SURFACES))
        )
    except Exception:
        return False


def survival_save_run():
    snap = {
        "cleared": surv["cleared"], "box": list(surv["box"]), "box_size": surv["box_size"],
        "defeated_pens": surv.get("defeated_pens", 0),
        "respawn_charge": surv.get("respawn_charge", 0),
        "booster_charge": surv.get("booster_charge", 0),
        "skip_on": bool(surv["skip_on"]), "skip_waves": surv["skip_waves"], "traded": list(surv["traded"]),
        "since_trade": surv["since_trade"], "streak": surv["streak"],
        "best_streak": surv.get("best_streak", surv["streak"]),
        "pen_streak": surv.get("pen_streak", 0),
        "best_pen_streak": surv.get("best_pen_streak", surv.get("pen_streak", 0)),
        "boosters": list(surv["boosters"]), "alive0": list(alive_pens[0]), "alive1": list(alive_pens[1]),
        "cpu_idx": selected_idx[1], "cpu_total": surv["cpu_total"], "boss_idx": surv.get("boss_idx"),
        "surface": selected_surface_idx, "lost_this_wave": bool(surv["lost_this_wave"]), "run": dict(surv.get("run", _fresh_surv_run_counters())),
        "cpu_first_pending": bool(surv["cpu_first_pending"]),
    }
    data = _read_settings()
    data["survival_run"] = snap
    _write_settings(data)
    SURV_RUN_INFO.clear()
    SURV_RUN_INFO["wave"] = snap["cleared"] + 1


def survival_clear_run():
    data = _read_settings()
    if "survival_run" in data:
        del data["survival_run"]
        _write_settings(data)
    SURV_RUN_INFO.clear()


def survival_load_run():
    d = _read_settings().get("survival_run")
    return d if _survival_run_valid(d) else None


def survival_resume_run():
    global opponent_mode, round_banner, selected_surface_idx, game_mode, screen_state, open_box_player, current_mode, online_mode_active
    online_mode_active = False
    d = survival_load_run()
    if d is None:
        survival_clear_run()
        return False
    current_mode = make_mode("survival")
    game_mode = current_mode.id
    if surv["saved_opp"] is None:
        surv["saved_opp"] = opponent_mode
    begin_match()
    surv.update(
        cleared=d["cleared"], box=list(d["box"]), box_size=d["box_size"], skip_on=d["skip_on"],
        skip_waves=d["skip_waves"], traded=list(d["traded"]), since_trade=d["since_trade"],
        streak=d["streak"], best_streak=d.get("best_streak", d["streak"]),
        pen_streak=d.get("pen_streak", 0), best_pen_streak=d.get("best_pen_streak", d.get("pen_streak", 0)),
        defeated_pens=d.get("defeated_pens", 0),
        respawn_charge=d.get("respawn_charge", 0),
        booster_charge=d.get("booster_charge", 0),
        boosters=list(d["boosters"]), armed=[], protractor_rotated=False, phase=None, keep_left=0, keep=[],
        draft_left=0, cpu_total=d["cpu_total"], boss_idx=d.get("boss_idx"),
        lost_this_wave=d["lost_this_wave"], cpu_first_pending=d["cpu_first_pending"], run={**_fresh_surv_run_counters(), **(d.get("run") if isinstance(d.get("run"), dict) else {})},
    )
    wave_stamp_state["current_wave"] = d["cleared"] + 1
    wave_stamp_state["prev_wave"] = None
    wave_stamp_state["duster_active"] = False
    wave_stamp_state["duster_progress"] = 0.0
    wave_stamp_state["duster_dust"] = []
    alive_pens[0] = list(d["alive0"])
    alive_pens[1] = list(d["alive1"])
    selected_idx[1] = d["cpu_idx"]
    selected_surface_idx = d["surface"]
    opponent_mode = survival_level_for_wave(d["cleared"] + 1)
    survival_prepare_desk([P1_SPAWN, P2_SPAWN])
    open_box_player = None
    select_queue[:] = [0]
    screen_state = "SELECT"
    round_banner = f"Run resumed - WAVE {d['cleared'] + 1}. Pick a pen!"
    return True


def resolve_survival_outcome(p1_out, p2_out, p1_pid):
    _resolve_survival_inner(p1_out, p2_out, p1_pid)
    if match_winner is None:
        survival_save_run()
    else:
        survival_clear_run()


_saved_run_at_start = _read_settings().get("survival_run")
if _saved_run_at_start is not None:
    if _survival_run_valid(_saved_run_at_start):
        SURV_RUN_INFO["wave"] = _saved_run_at_start["cleared"] + 1


# =============== MODE LAYER (owns mode-specific rules & state) ===============
# Shared PLAY-loop state (pens, physics, turn, out_flags, FX, etc.) stays global.
# Each mode owns its match rules and any data only that mode needs.


class BaseMode:
    id = "base"

    def uses_special_items(self):
        return False

    def uses_koth_hold(self):
        """Winner stays on desk between rounds."""
        return False

    def uses_tactical_boosts(self):
        return False

    def is_survival(self):
        return False

    def begin(self):
        """Start a fresh match/run for this mode."""
        begin_match()

    def resolve_outcome(self, p1_out, p2_out, p1_pid):
        raise NotImplementedError

    def handle_draft_pick(self, item_idx):
        """Return True if this mode fully handled the pick (e.g. Survival draft)."""
        return False

    def after_both_picked(self):
        """Hook after select_queue empties and launch_round is about to run / has run."""
        pass

    def cpu_pick_item(self):
        return cpu_choose_item()


class FreePlayMode(BaseMode):
    id = "freeplay"

    def uses_special_items(self):
        return True

    def resolve_outcome(self, p1_out, p2_out, p1_pid):
        global match_winner, round_banner, select_queue, screen_state
        p2_lbl = get_p2_name()

        if p1_out and p2_out:
            round_banner = "Double Ring-Out! Round Draw!"
            select_queue = [0, 1]
            screen_state = "SELECT"
            return

        w_idx = 1 if p1_out else 0
        if w_idx == 0:
            pen_win_session[p1_pid] = pen_win_session.get(p1_pid, 0) + 1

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


class ArcadeBoxMode(BaseMode):
    """Shared elimination-box logic for Knockout and Tactical."""

    def uses_koth_hold(self):
        return True

    def resolve_outcome(self, p1_out, p2_out, p1_pid):
        global koth_holder, match_winner, round_banner, select_queue, screen_state
        p2_lbl = get_p2_name()

        if p1_out and p2_out:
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

        lost_pen_idx = selected_idx[l_idx]
        if lost_pen_idx in alive_pens[l_idx]:
            alive_pens[l_idx].remove(lost_pen_idx)

        w_body = pens[w_idx]["body"]
        koth_holder = {
            "player": w_idx,
            "pos": (w_body.position.x, w_body.position.y),
            "angle": w_body.angle,
            "spec": pens[w_idx]["spec"],
            "cap_on": pens[w_idx]["cap_on"],
            "pencil_on": pens[w_idx].get("pencil_on", True),
            "pencil_gone": pens[w_idx].get("pencil_gone", False),
        }

        if len(alive_pens[l_idx]) == 0:
            w_label = "Player 1" if w_idx == 0 else p2_lbl
            match_winner = f"{w_label} Wins the Match! (All 4 Pens Eliminated)"
            finalize_match_records(match_winner)
        else:
            rem = len(alive_pens[l_idx])
            l_label = "Player 1" if l_idx == 0 else p2_lbl
            round_banner = f"{pens[w_idx]['name']} Won Round! ({l_label}: {rem} pen{'s' if rem > 1 else ''} left)"
            self._after_elimination(l_idx)

    def _after_elimination(self, l_idx):
        """Knockout vs Tactical differ only in who picks next."""
        global select_queue, screen_state
        select_queue = [0, 1]
        screen_state = "SELECT"


class KnockoutMode(ArcadeBoxMode):
    id = "knockout"

    def _after_elimination(self, l_idx):
        global select_queue, screen_state
        if l_idx == 1 and opponent_mode != "2p" and not online_mode_active:
            selected_idx[1] = cpu_choose_item()
            launch_round()
            return
        select_queue = [l_idx]
        screen_state = "SELECT"


class TacticalMode(ArcadeBoxMode):
    id = "tactical"

    def uses_tactical_boosts(self):
        return True


class SurvivalMode(BaseMode):
    id = "survival"

    def uses_koth_hold(self):
        return True

    def is_survival(self):
        return True

    def begin(self):
        begin_survival()

    def resolve_outcome(self, p1_out, p2_out, p1_pid):
        resolve_survival_outcome(p1_out, p2_out, p1_pid)

    def handle_draft_pick(self, item_idx):
        if surv["phase"] is not None:
            survival_draft_pick(item_idx)
            return True
        return False

    def after_both_picked(self):
        global turn
        if surv["cpu_first_pending"]:
            turn = 1
            surv["cpu_first_pending"] = False

    def cpu_pick_item(self):
        return survival_cpu_pick()


def make_mode(mode_id):
    if mode_id == "freeplay":
        return FreePlayMode()
    if mode_id == "knockout":
        return KnockoutMode()
    if mode_id == "tactical":
        return TacticalMode()
    if mode_id == "survival":
        return SurvivalMode()
    return FreePlayMode()


current_mode = make_mode("freeplay")


def start_new_match():
    current_mode.begin()


def begin_match():
    OBSTACLES.clear()
    global online_pending_picks
    online_pending_picks = {}
    global alive_pens, selected_idx, select_queue, open_box_player, koth_holder
    global series_wins, round_banner, match_winner, match_recorded, match_score_line, class_monitor_note
    global pens, chalk_pieces, chalk_pieces_p2, active_flick_pen, chalk_trails, comic_bubbles
    global active_boost_player, boost_notice, screen_state
    global WORN_HAZARDS, falling_timer, out_flags, cpu_think_timer, cpu_planned_shot, term_stats, active_flick_dist
    global pen_round_session, pen_flick_session, pen_ko_session, pen_win_session
    global collected_pens_by_player, collected_pens, collected_tray_open, rival_ko_session, pen_loss_session, sudden_death_stage
    global online_shot_seq, online_last_shooter, online_snapshot_ok_seq, online_settle_sent_seq
    WORN_HAZARDS = generate_worn_hazards()
    alive_pens = [[0, 1, 2, 3], [0, 1, 2, 3]]
    selected_idx = [None, None]
    select_queue = [0, 1]
    open_box_player = None
    koth_holder = None
    collected_pens_by_player = {0: [], 1: []}
    collected_pens = []
    collected_tray_open = False
    series_wins = [0, 0]
    round_banner = None
    match_winner = None
    match_recorded = False
    match_score_line = ""
    class_monitor_note = ""
    term_stats = {
        0: {"flicks": 0, "contacts": 0, "ring_outs_forced": 0, "self_ring_outs": 0, "cap_toggles": 0, "compass_toggles": 0, "chalk_splits": 0, "best_flick_px": 0.0, "dist_px": 0.0},
        1: {"flicks": 0, "contacts": 0, "ring_outs_forced": 0, "self_ring_outs": 0, "cap_toggles": 0, "compass_toggles": 0, "chalk_splits": 0, "best_flick_px": 0.0, "dist_px": 0.0},
    }
    active_flick_dist = {0: 0.0, 1: 0.0}
    pen_round_session = {}
    pen_flick_session = {}
    pen_ko_session = {}
    rival_ko_session = {}
    pen_loss_session = {}
    pen_win_session = {}
    pens = []
    chalk_pieces = []
    chalk_pieces_p2 = []
    active_flick_pen = None
    chalk_trails = []
    comic_bubbles = []
    fx_state["parts"] = []
    fx_state["texts"] = []
    fx_state["shake"] = 0.0
    falling_timer = 0
    out_flags = [False, False]
    active_boost_player = None
    boost_notice = ""
    cpu_think_timer = 0
    cpu_planned_shot = None
    sudden_death_stage = 0
    online_shot_seq = 0
    online_last_shooter = None
    online_snapshot_ok_seq = -1
    online_settle_sent_seq = -1
    screen_state = "SELECT"


def launch_round():
    global pens, chalk_pieces, chalk_pieces_p2, active_flick_pen, chalk_trails, comic_bubbles
    global turn, dragging, round_banner, screen_state
    global shot_count_in_round, pen_touched_this_shot, active_boost_player, boost_notice
    global open_box_player, falling_timer, out_flags, cpu_think_timer, cpu_planned_shot, active_flick_dist
    global sudden_death_stage, online_snapshot_ok_seq

    p1_spec = ALL_ITEMS[selected_idx[0]]
    p2_spec = ALL_ITEMS[selected_idx[1]]

    p1_id = p1_spec["id"]
    pen_round_session[p1_id] = pen_round_session.get(p1_id, 0) + 1

    if current_mode.uses_koth_hold() and koth_holder is not None:
        w_idx = koth_holder["player"]
        loser_spec = p2_spec if w_idx == 0 else p1_spec
        pens = setup_koth_round(w_idx, koth_holder, loser_spec)
        turn = 1 - w_idx
    else:
        pens = setup_fresh_round(p1_spec, p2_spec)
        turn = 0

    chalk_pieces = []
    chalk_pieces_p2 = []
    active_flick_pen = pens[0] if len(pens) > 0 else None
    chalk_trails = []
    comic_bubbles = []
    fx_state["parts"] = []
    fx_state["texts"] = []
    fx_state["shake"] = 0.0
    active_flick_dist = {0: 0.0, 1: 0.0}
    shot_count_in_round = 0
    sudden_death_stage = 0
    online_snapshot_ok_seq = -1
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
    global open_box_player
    if not select_queue:
        return
    picker = select_queue[0]
    is_fp = current_mode.uses_special_items() and not online_mode_active
    max_items = len(ALL_ITEMS) if is_fp else len(CORE_PENS)
    if item_idx < 0 or item_idx >= max_items:
        return
    if not is_fp and item_idx not in alive_pens[picker]:
        return

    open_box_player = None

    if current_mode.handle_draft_pick(item_idx):
        return

    selected_idx[picker] = item_idx
    select_queue.pop(0)

    if select_queue and select_queue[0] == 1 and opponent_mode != "2p":
        selected_idx[1] = current_mode.cpu_pick_item()
        select_queue.pop(0)

    if not select_queue:
        launch_round()
        current_mode.after_both_picked()



def resolve_round_outcome():
    global open_box_player, sudden_death_stage, collected_tray_open
    sudden_death_stage = 0
    collected_tray_open = False
    p1_out, p2_out = out_flags
    open_box_player = None
    p1_pid = pens[0]["spec"]["id"]

    p2_pid = pens[1]["spec"]["id"] if len(pens) > 1 and pens[1].get("spec") else None
    if p1_out:
        term_stats[0]["self_ring_outs"] += 1
        term_stats[1]["ring_outs_forced"] += 1
        if p1_pid:
            collected_pens_by_player[1].append(p1_pid)
        if p2_pid and opponent_mode != "2p":
            pen_loss_session[p2_pid] = pen_loss_session.get(p2_pid, 0) + 1
    if p2_out:
        term_stats[1]["self_ring_outs"] += 1
        term_stats[0]["ring_outs_forced"] += 1
        pen_ko_session[p1_pid] = pen_ko_session.get(p1_pid, 0) + 1
        if p2_pid:
            collected_pens_by_player[0].append(p2_pid)
        if p2_pid and opponent_mode != "2p":
            rival_ko_session[p2_pid] = rival_ko_session.get(p2_pid, 0) + 1
    view_slot = online_local_slot if online_mode_active else 0
    collected_pens[:] = list(collected_pens_by_player.get(view_slot, []))

    current_mode.resolve_outcome(p1_out, p2_out, p1_pid)


MODE_W, MODE_H = 370, 290
MODE_GAP = 24
MODE_START_X = (WIDTH - (MODE_W * 3 + MODE_GAP * 2)) // 2
_BANNER_FULL_W = MODE_W * 3 + MODE_GAP * 2
_BANNER_GAP = 16
_BANNER_HALF_W = (_BANNER_FULL_W - _BANNER_GAP) // 2
MODE_RECTS = [pygame.Rect(MODE_START_X + i * (MODE_W + MODE_GAP), 152, MODE_W, MODE_H) for i in range(3)]

OPP_W, OPP_H = 220, 62
OPP_GAP = 16
OPP_START_X = (WIDTH - (OPP_W * 4 + OPP_GAP * 3)) // 2 + 52
OPP_RECTS = [pygame.Rect(OPP_START_X + i * (OPP_W + OPP_GAP), 516, OPP_W, OPP_H) for i in range(4)]

SURVIVAL_RECT = pygame.Rect(MODE_START_X, 450, _BANNER_HALF_W, 56)
ONLINE_MENU_BTN_RECT = pygame.Rect(MODE_START_X + _BANNER_HALF_W + _BANNER_GAP, 450, _BANNER_HALF_W, 56)
SURV_BOX_RECTS = [pygame.Rect(WIDTH // 2 - 262, 425, 250, 56), pygame.Rect(WIDTH // 2 + 12, 425, 250, 56)]
SURV_SKIP_RECT = pygame.Rect(WIDTH // 2 - 262, 488, 524, 32)
SURV_RESUME_RECT = pygame.Rect(SURVIVAL_RECT.right - 258, SURVIVAL_RECT.y + 10, 140, 36)
SURV_BOOSTER_RECTS = {
    "power": pygame.Rect(16, 218, 180, 46),
    "speed": pygame.Rect(16, 270, 180, 46),
    "position": pygame.Rect(16, 322, 180, 46),
}

REPORT_SLIP_RECT = pygame.Rect(WIDTH // 2 + 40, 24, 240, 110)
RULES_BTN_RECT = pygame.Rect(WIDTH - 246, 30, 196, 46)
HAPTIC_BTN_RECT = pygame.Rect(WIDTH - 246, 86, 196, 40)

REPORT_BACK_RECT = pygame.Rect(WIDTH - 244, 24, 148, 44)
REPORT_PAGE_BTN_RECT = pygame.Rect(776, 36, 196, 42)
report_page = 0
RESET_STATS_BTN_RECT = pygame.Rect(WIDTH - 252, 490, 152, 34)
CONFIRM_WIPE_BTN_RECT = pygame.Rect(WIDTH - 262, 490, 156, 34)
CANCEL_WIPE_BTN_RECT = pygame.Rect(WIDTH - 426, 490, 150, 34)

RULES_BACK_RECT = pygame.Rect(44, 24, 134, 44)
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


def run_game():
    global screen_state, opponent_mode, selected_surface_idx, best_of_target, rules_active_tab
    global open_box_player, dragging, grab_local, active_flick_pen, falling_timer, collected_tray_open
    global chalk_pieces, chalk_pieces_p2, active_boost_player, boost_notice
    global cpu_think_timer, cpu_planned_shot, pen_touched_this_shot, reset_confirm_armed, rules_selected_item, report_page
    global DESK_RECT, sudden_death_stage, game_mode, current_mode, online_mode_active, online_net, online_room_input, online_status_msg, online_peer_ready, online_local_slot, online_pending_picks
    global online_connected, online_connect_started_ms

    last_finger_ms = -100000
    online_phys_accum = 0.0
    mouse_pos = (WIDTH // 2, HEIGHT // 2)
    running = True
    while running:
        dt_frame = clock.tick(60) / 1000.0
        frame_steps = max(1, int(round(min(dt_frame, 0.1) * 60.0)))
        if (pygame.time.get_ticks() - last_finger_ms) > TOUCH_MOUSE_GRACE_MS:
            mouse_pos = to_virtual_pos(pygame.mouse.get_pos())

        if online_net is not None:
            try:
                _net_msgs = list(online_net.poll() or [])
            except Exception as exc:
                _log_error("net poll failed", exc)
                _net_msgs = []
            for nmsg in _net_msgs:
                if not isinstance(nmsg, dict):
                    continue
                try:
                    ntype = nmsg.get("type")
                    if ntype == "connected":
                        online_connected = True
                        online_status_msg = "Connected. Create or join a 4-digit room."
                    elif ntype == "created":
                        online_room_input = str(nmsg.get("room", ""))[:8]
                        online_local_slot = 0
                        online_peer_ready = False
                        online_status_msg = f"Room {online_room_input} created. Share code with Player 2."
                    elif ntype == "ready":
                        online_room_input = str(nmsg.get("room", online_room_input))[:8]
                        _slot = _as_int(nmsg.get("player"), 1)
                        online_local_slot = _slot if _slot in (0, 1) else 1
                        collected_pens[:] = list(collected_pens_by_player.get(online_local_slot, []))
                        online_peer_ready = True
                        online_status_msg = f"Both players in room {online_room_input}! Host can start."
                    elif ntype == "round_start":
                        opponent_mode = "2p"
                        current_mode = make_mode("knockout")
                        game_mode = current_mode.id
                        selected_surface_idx = 0
                        begin_match()
                    elif ntype == "error":
                        online_status_msg = f"Relay error: {str(nmsg.get('message', 'unknown'))[:80]}"
                    elif ntype == "peer_left":
                        reason = str(nmsg.get("reason", "quit")).lower()
                        if screen_state in ("PLAY", "SELECT") and match_winner is None:
                            if reason == "drop":
                                # Peer lost network / app died — no forfeit stats
                                apply_online_disruption()
                            else:
                                # Clean leave / quit button
                                apply_online_opponent_chickened_out()
                        else:
                            online_peer_ready = False
                            online_status_msg = (
                                "Caught by the teacher — opponent dropped."
                                if reason == "drop"
                                else "Opponent left the room."
                            )
                            if screen_state not in ("PLAY", "SELECT"):
                                screen_state = "ONLINE_LOBBY"
                            dragging = False
                    elif ntype in ("disconnected", "closed"):
                        # Our own socket died (not peer_left). No forfeit awarded to us.
                        if screen_state in ("PLAY", "SELECT") and match_winner is None:
                            apply_online_disruption()
                        else:
                            online_connected = False
                            online_peer_ready = False
                            online_status_msg = "Lost connection to the relay. Tap < MENU and try again."
                            if screen_state in ("PLAY", "SELECT"):
                                screen_state = "ONLINE_LOBBY"
                            dragging = False
                    elif ntype == "pick":
                        p_slot = _as_int(nmsg.get("player"))
                        pid_val = nmsg.get("pen_id")
                        if p_slot in (0, 1) and p_slot != online_local_slot:
                            pick_pool = CORE_PENS if online_mode_active else ALL_ITEMS
                            p_idx = next((i for i, sp in enumerate(pick_pool) if sp["id"] == pid_val), None)
                            if p_idx is not None:
                                if screen_state == "SELECT" and select_queue and select_queue[0] == p_slot:
                                    handle_pen_pick(p_idx)
                                else:
                                    online_pending_picks[p_slot] = p_idx
                    elif ntype == "cap_toggle":
                        p_slot = _as_int(nmsg.get("player"))
                        if screen_state == "PLAY" and p_slot in (0, 1) and p_slot != online_local_slot and p_slot == turn:
                            turn_pieces = get_player_active_pens(p_slot)
                            if turn_pieces and toggle_pen_cap(turn_pieces[0]):
                                term_stats[p_slot]["cap_toggles"] += 1
                    elif ntype == "shot":
                        p_slot = _as_int(nmsg.get("player"))
                        grab_xy = _finite_pair(nmsg.get("grab"))
                        pull_xy = _finite_pair(nmsg.get("pull"))
                        if (
                            screen_state == "PLAY"
                            and p_slot in (0, 1)
                            and p_slot != online_local_slot
                            and p_slot == turn
                            and grab_xy is not None
                            and pull_xy is not None
                        ):
                            turn_pieces = get_player_active_pens(p_slot)
                            t_pen = turn_pieces[0] if turn_pieces else None
                            if t_pen is not None:
                                _b = t_pen["body"]
                                _gx = max(-_b.length, min(_b.length, grab_xy[0]))
                                _gy = max(-_b.thickness * 2.0, min(_b.thickness * 2.0, grab_xy[1]))
                                active_flick_pen = t_pen
                                execute_flick_on_pen(t_pen, p_slot, Vec2(_gx, _gy), pull_xy)
                    elif ntype == "settle":
                        _online_apply_settle(nmsg)
                except Exception as exc:
                    _log_error(f"bad net message {nmsg.get('type')!r}", exc)

        if screen_state == "MENU" and online_net is not None:
            _shutdown_online_net()
            online_mode_active = False
        elif (
            screen_state == "ONLINE_LOBBY"
            and online_net is not None
            and not online_connected
            and online_status_msg.startswith(("Connecting", "Waking", "Couldn't reach"))
        ):
            _waited = (pygame.time.get_ticks() - online_connect_started_ms) / 1000.0
            if _waited < 8:
                online_status_msg = "Connecting to relay..."
            elif _waited < 75:
                online_status_msg = f"Waking up the relay (free hosting can take ~1 min)... {int(_waited)}s"
            else:
                online_status_msg = "Couldn't reach the relay. Tap < MENU and try again."
        update_duster_wipe(dt_frame)
        if online_mode_active and screen_state == "SELECT" and select_queue:
            cur_picker = select_queue[0]
            if cur_picker in online_pending_picks:
                buffered_idx = online_pending_picks.pop(cur_picker)
                handle_pen_pick(buffered_idx)
        if screen_state != "PLAY":
            collected_tray_open = False
        update_wave_stamp(dt_frame)

        if screen_state == "MENU" and surv["saved_opp"] is not None:
            opponent_mode = surv["saved_opp"]
            surv["saved_opp"] = None

        for event in pygame.event.get():
            if event.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                last_finger_ms = pygame.time.get_ticks()
                ev_pos = (int(event.x * WIDTH), int(event.y * HEIGHT))
                mouse_pos = ev_pos
                is_press = (event.type == pygame.FINGERDOWN)
                is_release = (event.type == pygame.FINGERUP)
            elif event.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                if getattr(event, "touch", False) or (pygame.time.get_ticks() - last_finger_ms) <= TOUCH_MOUSE_GRACE_MS:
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
                if quit_confirm_open:
                    close_quit_confirm()
                elif collected_tray_open:
                    collected_tray_open = False
                elif surv_notes_open:
                    close_survival_notes()
                elif screen_state == "RULES" and rules_selected_item is not None:
                    rules_selected_item = None
                elif screen_state in ("PLAY", "SELECT") and match_winner is None:
                    open_quit_confirm()
                else:
                    reset_confirm_armed = False
                    rules_selected_item = None
                    sudden_death_stage = 0
                    online_mode_active = False
                    screen_state = "MENU"
                    dragging = False

            elif wipe_active:
                continue

            elif quit_confirm_open:
                if is_press:
                    if QUIT_STAY_RECT.collidepoint(ev_pos):
                        close_quit_confirm()
                    elif QUIT_LEAVE_RECT.collidepoint(ev_pos):
                        execute_confirmed_quit()
                    # tap outside stays on dialog (must choose)
                continue

            elif surv_notes_open:
                if is_press:
                    close_survival_notes()
                continue

            elif screen_state == "ONLINE_LOBBY":
                if is_press:
                    if ONLINE_LOBBY_BACK_RECT.collidepoint(ev_pos):
                        _shutdown_online_net()
                        online_mode_active = False
                        screen_state = "MENU"
                    elif ONLINE_CREATE_RECT.collidepoint(ev_pos) and online_net:
                        online_net.create_room()
                        online_status_msg = "Creating room..."
                    elif ONLINE_JOIN_RECT.collidepoint(ev_pos):
                        if online_net and len(online_room_input) == 4:
                            online_net.join_room(online_room_input)
                            online_status_msg = f"Joining room {online_room_input}..."
                        else:
                            online_status_msg = "Enter a 4-digit room code first."
                    elif ONLINE_CLR_RECT.collidepoint(ev_pos):
                        online_room_input = ""
                    elif ONLINE_BKSP_RECT.collidepoint(ev_pos):
                        online_room_input = online_room_input[:-1]
                    elif online_peer_ready and online_net and online_net.player_idx == 0 and ONLINE_START_RECT.collidepoint(ev_pos):
                        opponent_mode = "2p"
                        current_mode = make_mode("knockout")
                        game_mode = current_mode.id
                        selected_surface_idx = 0
                        online_pending_picks = {}
                        begin_match()
                        online_net.send({"type": "round_start", "round": 1, "first_turn": 0})
                    else:
                        for i, kr in enumerate(ONLINE_KEY_RECTS):
                            if kr.collidepoint(ev_pos) and len(online_room_input) < 4:
                                online_room_input += ONLINE_KEYPAD_CHARS[i]
                                break

            elif screen_state == "MENU":
                if is_press:
                    if REPORT_SLIP_RECT.collidepoint(ev_pos):
                        reset_confirm_armed = False
                        report_page = 0
                        screen_state = "STUDENT_REPORT"
                    elif ONLINE_MENU_BTN_RECT.collidepoint(ev_pos):
                        online_mode_active = True
                        selected_surface_idx = 0
                        online_peer_ready = False
                        online_pending_picks = {}
                        if online_net is None:
                            online_net = _create_online_client(ONLINE_DEFAULT_URL)
                        if online_net is not None:
                            try:
                                online_net.start()
                            except Exception as exc:
                                _log_error("online_net.start() failed", exc)
                                _shutdown_online_net()
                        if online_net is not None:
                            online_connected = False
                            online_connect_started_ms = pygame.time.get_ticks()
                            online_status_msg = "Connecting to relay..."
                            screen_state = "ONLINE_LOBBY"
                        else:
                            online_mode_active = False
                            online_status_msg = ("Online unavailable: " + (_NET_IMPORT_ERROR or "net.py / websockets not found."))[:90]
                    elif RULES_BTN_RECT.collidepoint(ev_pos):
                        rules_active_tab = 0
                        rules_selected_item = None
                        start_duster_wipe("RULES")
                    elif HAPTIC_BTN_RECT.collidepoint(ev_pos):
                        toggle_haptics()
                    elif SURV_RUN_INFO and SURV_RESUME_RECT.collidepoint(ev_pos):
                        survival_resume_run()
                    elif SURVIVAL_RECT.collidepoint(ev_pos):
                        enter_mode_setup("survival")
                    else:
                        for i, r in enumerate(OPP_RECTS):
                            if r.collidepoint(ev_pos):
                                opponent_mode = OPPONENT_OPTIONS[i]["id"]
                        for i, rect in enumerate(MODE_RECTS):
                            if rect.collidepoint(ev_pos):
                                enter_mode_setup(MODES[i]["id"])
                                break

            elif screen_state == "STUDENT_REPORT":
                if is_press:
                    if REPORT_PAGE_BTN_RECT.collidepoint(ev_pos):
                        report_page = 1 - report_page
                    elif pygame.Rect(WIDTH - 64 - 16 - REPORT_BACK_RECT.width, 14 + 23, REPORT_BACK_RECT.width, REPORT_BACK_RECT.height).collidepoint(ev_pos):
                        reset_confirm_armed = False
                        screen_state = "MENU"
                    elif not reset_confirm_armed and RESET_STATS_BTN_RECT.collidepoint(ev_pos):
                        reset_confirm_armed = True
                    elif reset_confirm_armed and CONFIRM_WIPE_BTN_RECT.collidepoint(ev_pos):
                        reset_student_stats_irreversibly()
                    elif reset_confirm_armed and CANCEL_WIPE_BTN_RECT.collidepoint(ev_pos):
                        reset_confirm_armed = False

            elif screen_state == "RULES":
                if is_press:
                    if rules_selected_item is not None:
                        modal_rect, close_rect = get_rules_modal_layout()
                        if close_rect.collidepoint(ev_pos) or not modal_rect.collidepoint(ev_pos):
                            rules_selected_item = None
                    else:
                        if RULES_BACK_RECT.collidepoint(ev_pos):
                            start_duster_wipe("MENU")
                        else:
                            for i, tr in enumerate(RULES_TAB_RECTS):
                                if tr.collidepoint(ev_pos):
                                    rules_active_tab = i
                                    break
                            if rules_active_tab == 2:
                                board_inner = pygame.Rect(34, 22, WIDTH - 68, HEIGHT - 48)
                                card_rects = get_rules_item_card_rects(board_inner)
                                for idx, cr in enumerate(card_rects):
                                    if cr.collidepoint(ev_pos):
                                        rules_selected_item = idx
                                        break

            elif screen_state == "SETUP":
                if is_press:
                    if SETUP_BACK_RECT.collidepoint(ev_pos):
                        close_survival_notes()
                        screen_state = "MENU"
                    elif game_mode == "survival" and SURV_NOTES_SETUP_BTN_RECT.collidepoint(ev_pos):
                        open_survival_notes(mark_seen=True)
                    for i, r in enumerate(SURF_RECTS):
                        if r.collidepoint(ev_pos):
                            selected_surface_idx = i
                    if game_mode == "freeplay":
                        for i, r in enumerate(BO_RECTS):
                            if r.collidepoint(ev_pos):
                                best_of_target = SERIES_OPTIONS[i]
                    if game_mode == "survival":
                        for i, r in enumerate(SURV_BOX_RECTS):
                            if r.collidepoint(ev_pos):
                                surv["box_size"] = (2, 4)[i]
                        if SURV_SKIP_RECT.collidepoint(ev_pos):
                            surv["skip_on"] = not surv["skip_on"]
                    if START_BTN_RECT.collidepoint(ev_pos):
                        close_survival_notes()
                        start_new_match()

            elif screen_state == "SELECT":
                if not select_queue:
                    launch_round()
                    continue
                picker = select_queue[0]
                if online_mode_active and picker != online_local_slot:
                    continue
                if picker == 1 and opponent_mode != "2p":
                    continue
                is_fp = (game_mode == "freeplay") and not online_mode_active
                max_items = len(ALL_ITEMS) if is_fp else len(CORE_PENS)
                if is_press:
                    if get_play_bottom_rects()[0].collidepoint(ev_pos) or MENU_BTN_RECT.collidepoint(ev_pos):
                        open_quit_confirm()
                    elif open_box_player == picker:
                        picked_slot = False
                        for item_i in range(max_items):
                            if get_dropdown_slot_rect(picker, item_i, is_fp).collidepoint(ev_pos):
                                picked_slot = True
                                _pick_pool = ALL_ITEMS if is_fp else CORE_PENS
                                _picked_spec = _pick_pool[item_i] if item_i < len(_pick_pool) else CORE_PENS[0]
                                handle_pen_pick(item_i)
                                if online_mode_active and online_net:
                                    online_net.send_pick(_picked_spec["id"])
                                break
                        if not picked_slot and get_box_rect(picker).collidepoint(ev_pos):
                            open_box_player = None
                    elif get_box_rect(picker).collidepoint(ev_pos):
                        open_box_player = picker

            elif screen_state == "PLAY":
                all_active = get_all_active_pens()
                online_my_turn = (not online_mode_active) or (turn == online_local_slot)
                can_human_act = (
                    not is_cpu_turn()
                    and online_my_turn
                    and falling_timer == 0
                    and match_winner is None
                    and pens_stopped(all_active)
                    and not dragging
                )

                if is_press:
                    if match_winner is not None:
                        if REPLAY_BTN_RECT.collidepoint(ev_pos):
                            if online_mode_active or "chickened out" in (match_winner or "").lower():
                                _shutdown_online_net()
                                online_mode_active = False
                                screen_state = "ONLINE_LOBBY"
                                online_status_msg = "Room closed. Create or join again."
                            else:
                                start_new_match()
                        elif END_MENU_BTN_RECT.collidepoint(ev_pos):
                            sudden_death_stage = 0
                            _shutdown_online_net()
                            online_mode_active = False
                            screen_state = "MENU"
                    elif COLLECTED_BTN_RECT.collidepoint(ev_pos):
                        collected_tray_open = not collected_tray_open
                    elif collected_tray_open:
                        if not get_collected_tray_rect().collidepoint(ev_pos):
                            collected_tray_open = False
                    elif get_play_bottom_rects()[0].collidepoint(ev_pos):
                        open_quit_confirm()
                    elif get_play_bottom_rects()[1] is not None and get_play_bottom_rects()[1].collidepoint(ev_pos):
                        open_survival_notes(mark_seen=True)
                    elif can_human_act:
                        turn_pieces = get_player_active_pens(turn)
                        cur_pen = active_flick_pen if active_flick_pen in turn_pieces else (turn_pieces[0] if turn_pieces else None)
                        active_flick_pen = cur_pen

                        if cur_pen is not None and cur_pen["spec"].get("has_pencil", False) and PENCIL_BTN_RECT.collidepoint(ev_pos):
                            if toggle_compass_pencil(cur_pen):
                                term_stats[turn]["compass_toggles"] += 1
                        elif (
                            cur_pen is not None
                            and cur_pen["spec"].get("has_cap", False)
                            and not cur_pen.get("cap_toggled_this_round", False)
                            and CAP_BTN_RECT.collidepoint(ev_pos)
                        ):
                            if toggle_pen_cap(cur_pen):
                                term_stats[turn]["cap_toggles"] += 1
                                if online_mode_active and online_net:
                                    online_net.send_cap_toggle()
                        elif (
                            cur_pen is not None
                            and game_mode == "tactical"
                            and active_boost_player == turn
                            and cur_pen["spec"]["id"] == "rubber_grip"
                            and (ROT_LEFT_RECT.collidepoint(ev_pos) or ROT_RIGHT_RECT.collidepoint(ev_pos))
                        ):
                            delta = -math.radians(8) if ROT_LEFT_RECT.collidepoint(ev_pos) else math.radians(8)
                            other_pool = get_player_active_pens(1 - turn)
                            blocked = any(try_safe_rotate_pen(cur_pen, op, delta) is False for op in other_pool)
                            if blocked:
                                cur_pen["body"].angle -= delta
                        elif game_mode == "survival" and survival_booster_click(ev_pos):
                            pass
                        elif (
                            cur_pen is not None
                            and game_mode == "survival"
                            and "position" in surv["armed"]
                            and (ROT_LEFT_RECT.collidepoint(ev_pos) or ROT_RIGHT_RECT.collidepoint(ev_pos))
                        ):
                            rot_delta = -math.radians(8) if ROT_LEFT_RECT.collidepoint(ev_pos) else math.radians(8)
                            rot_blockers = list(get_player_active_pens(1 - turn)) + [o["pen"] for o in active_obstacles()]
                            if survival_rotate_pen(cur_pen, rot_blockers, rot_delta):
                                surv["protractor_rotated"] = True
                                fx_burst(cur_pen["body"].position.x, cur_pen["body"].position.y, 5, (255, 225, 110), spd=110.0)
                        else:
                            picked_own = None
                            for tp in turn_pieces:
                                if get_grab_point(tp, ev_pos) is not None:
                                    picked_own = tp
                                    break
                            if picked_own is not None:
                                active_flick_pen = picked_own
                                hit = get_grab_point(picked_own, ev_pos)
                                if hit is not None:
                                    dragging = True
                                    grab_local = hit

                elif is_release and dragging:
                    dragging = False
                    mover_idx = turn
                    turn_pieces = get_player_active_pens(mover_idx)
                    target_pen = active_flick_pen if active_flick_pen in turn_pieces else (turn_pieces[0] if turn_pieces else None)
                    if target_pen is not None:
                        body = target_pen["body"]
                        anchor_world = body.local_to_world(grab_local)
                        dx = anchor_world.x - ev_pos[0]
                        dy = anchor_world.y - ev_pos[1]
                        if execute_flick_on_pen(target_pen, mover_idx, grab_local, (dx, dy)):
                            if online_mode_active and online_net:
                                online_net.send_shot((grab_local.x, grab_local.y), (dx, dy))

        if screen_state == "ONLINE_LOBBY":
            draw_online_lobby(screen, mouse_pos)

        elif screen_state == "MENU":
            draw_blackboard_menu(screen, mouse_pos, MODE_RECTS, OPP_RECTS, RULES_BTN_RECT, REPORT_SLIP_RECT)

        elif screen_state == "STUDENT_REPORT":
            draw_student_report_card(
                screen,
                mouse_pos,
                REPORT_BACK_RECT,
                RESET_STATS_BTN_RECT,
                CONFIRM_WIPE_BTN_RECT,
                CANCEL_WIPE_BTN_RECT,
            )

        elif screen_state == "RULES":
            draw_rules_board(screen, mouse_pos, rules_active_tab, RULES_TAB_RECTS, RULES_BACK_RECT)

        elif screen_state == "SETUP":
            screen.blit(FLOOR_BG_SURF, (0, 0))
            draw_touch_button(screen, SETUP_BACK_RECT, "< MENU", CARD_BG, (95, 105, 125))

            if game_mode == "survival":
                hdr_str = "SURVIVAL: LAST MAN STANDING"
            else:
                m_title = next(m["title"] for m in MODES if m["id"] == game_mode)
                opp_title = next(o["label"] for o in OPPONENT_OPTIONS if o["id"] == opponent_mode)
                hdr_str = f"{m_title} ({opp_title})"
            hdr = title_font.render(hdr_str, True, (245, 245, 250))
            screen.blit(hdr, hdr.get_rect(center=(WIDTH // 2, 52)))

            s_lbl = font.render("1. Tap Starting Desk (it changes every wave)" if game_mode == "survival" else "1. Tap Desk Surface (Locked for entire match)", True, (200, 210, 225))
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

            if game_mode == "survival":
                b_lbl = font.render(f"2. Tap Pencil Box Size   (best run: {SURV_BEST[str(surv['box_size'])]} waves)", True, (200, 210, 225))
                screen.blit(b_lbl, b_lbl.get_rect(center=(WIDTH // 2, 392)))
                for i, (n_pens, tag) in enumerate(((2, "Hardcore"), (4, "Standard"))):
                    r = SURV_BOX_RECTS[i]
                    is_sel = (surv["box_size"] == n_pens)
                    hov = r.collidepoint(mouse_pos)
                    pygame.draw.rect(screen, (55, 145, 230) if is_sel else (CARD_HOVER if hov else CARD_BG), r, border_radius=10)
                    pygame.draw.rect(screen, (255, 235, 110) if is_sel else (80, 86, 102), r, width=3 if is_sel else 2, border_radius=10)
                    txt = med_font.render(f"{n_pens} PENS  •  {tag}", True, (255, 255, 255))
                    screen.blit(txt, txt.get_rect(center=r.center))
                sk_waves, sk_trade = SURVIVAL_SKIP[surv["box_size"]]
                sk_on = surv["skip_on"]
                pygame.draw.rect(screen, (55, 145, 230) if sk_on else (CARD_HOVER if SURV_SKIP_RECT.collidepoint(mouse_pos) else CARD_BG), SURV_SKIP_RECT, border_radius=10)
                pygame.draw.rect(screen, (255, 235, 110) if sk_on else (80, 86, 102), SURV_SKIP_RECT, width=3 if sk_on else 2, border_radius=10)
                sk_txt = small_font.render(
                    f"SKIP AHEAD: {'ON' if sk_on else 'OFF'}  •  WAVE {sk_waves + 1} start, trade {sk_trade} pen{'s' if sk_trade > 1 else ''} (back in 10 waves)",
                    True, (255, 255, 255)
                )
                screen.blit(sk_txt, sk_txt.get_rect(center=SURV_SKIP_RECT.center))
                draw_touch_button(screen, SURV_NOTES_SETUP_BTN_RECT, "NOTES", (48, 70, 56), (210, 220, 195))

            if game_mode == "survival" and SURV_RUN_INFO:
                warn = small_font.render(f"Starting a new run replaces your saved run (WAVE {SURV_RUN_INFO['wave']}).", True, (255, 175, 120))
                screen.blit(warn, warn.get_rect(center=(WIDTH // 2, HEIGHT - 22)))

            s_hov = START_BTN_RECT.collidepoint(mouse_pos)
            pygame.draw.rect(screen, (60, 185, 120) if s_hov else (46, 155, 98), START_BTN_RECT, border_radius=14)
            st_txt = big_font.render("START RUN" if game_mode == "survival" else "START MATCH", True, (255, 255, 255))
            screen.blit(st_txt, st_txt.get_rect(center=START_BTN_RECT.center))

        elif screen_state == "SELECT":
            screen.blit(FLOOR_BG_SURF, (0, 0))
            surf_spec = SURFACES[selected_surface_idx]
            draw_desk(screen, surf_spec, trails=[])
            draw_touch_button(screen, get_play_bottom_rects()[0], "QUIT", CARD_BG, (95, 105, 125))

            if not select_queue:
                launch_round()
                continue
            picker = select_queue[0]
            active_theme = P1_THEME if picker == 0 else P2_THEME
            p_label = "Player 1" if picker == 0 else get_p2_name()

            if game_mode in ("knockout", "survival") and koth_holder is not None:
                champ_theme = P1_THEME if koth_holder["player"] == 0 else P2_THEME
                champ_surf = render_pen_surface(
                    koth_holder["spec"],
                    champ_theme["primary"],
                    champ_theme["accent"],
                    cap_on=koth_holder.get("cap_on", True),
                    pencil_on=koth_holder.get("pencil_on", True),
                )
                rotated = pygame.transform.rotate(champ_surf, -math.degrees(koth_holder["angle"]))
                rect = rotated.get_rect(center=koth_holder["pos"])
                screen.blit(rotated, rect.topleft)

            hovered_spec = draw_pencil_boxes(screen, mouse_pos, picker, open_box_player)

            if open_box_player is None:
                prompt_box = pygame.Rect(DESK_BASE_RECT.centerx - 290, DESK_BASE_RECT.centery - 68, 580, 136)
                pygame.draw.rect(screen, (26, 32, 44), prompt_box, border_radius=14)
                pygame.draw.rect(screen, active_theme["primary"], prompt_box, width=3, border_radius=14)

                if round_banner:
                    rb_s = small_font.render(_fit_line_to_width(round_banner, small_font, prompt_box.width - 24), True, (255, 225, 100))
                    screen.blit(rb_s, rb_s.get_rect(center=(prompt_box.centerx, prompt_box.y + 22)))

                action_str = f"{p_label}: Tap your PENCIL BOX to open it!"
                p_hdr = font.render(action_str, True, active_theme["accent"])
                screen.blit(p_hdr, p_hdr.get_rect(center=(prompt_box.centerx, prompt_box.y + 56)))

                info_s = small_font.render(f"Surface: {surf_spec['name']} ({surf_spec['tagline']})", True, (190, 195, 210))
                screen.blit(info_s, info_s.get_rect(center=(prompt_box.centerx, prompt_box.y + 98)))
            elif hovered_spec is not None:
                stat_line = f"{hovered_spec['name']}: {hovered_spec['strength']} | {hovered_spec['weakness']}"
                info_s = small_font.render(_fit_line_to_width(stat_line, small_font, WIDTH - 40), True, (245, 245, 250))
                screen.blit(info_s, info_s.get_rect(center=(WIDTH // 2, HEIGHT - 76)))

        elif screen_state == "PLAY":
            if match_winner is not None:
                draw_term_report_card(screen)
            else:
                surf_spec = SURFACES[selected_surface_idx]
                all_active_before = get_all_active_pens()
                was_moving = not pens_stopped(all_active_before)

                clamped_dt = min(dt_frame, 1.0 / 15.0)
                if online_mode_active:
                    # Fixed step so both clients integrate identically regardless of frame rate.
                    online_phys_accum = min(online_phys_accum + clamped_dt, 0.25)
                    n_sub = int(online_phys_accum / ONLINE_FIXED_SUBDT)
                    online_phys_accum -= n_sub * ONLINE_FIXED_SUBDT
                    sub_dt = ONLINE_FIXED_SUBDT
                else:
                    online_phys_accum = 0.0
                    n_sub = max(PHYSICS_SUBSTEPS, int(math.ceil(clamped_dt * 60.0 * PHYSICS_SUBSTEPS - 0.01)))
                    sub_dt = clamped_dt / n_sub
                for _ in range(n_sub):
                    p1_pool = chalk_pieces if chalk_pieces else [pens[0]]
                    p2_pool = chalk_pieces_p2 if chalk_pieces_p2 else [pens[1]]

                    active_sim_pens = []
                    for cp in p1_pool:
                        if cp.get("out", False):
                            b = cp["body"]
                            dx_c = b.position.x - DESK_BASE_RECT.centerx
                            dy_c = b.position.y - DESK_BASE_RECT.centery
                            dc = max(1.0, math.hypot(dx_c, dy_c))
                            b.velocity.x += (dx_c / dc) * 140.0 * sub_dt
                            b.velocity.y += (dy_c / dc) * 140.0 * sub_dt
                            b.position.x += b.velocity.x * sub_dt
                            b.position.y += b.velocity.y * sub_dt
                        else:
                            active_sim_pens.append(cp)

                    for cp in p2_pool:
                        if cp.get("out", False):
                            b = cp["body"]
                            dx_c = b.position.x - DESK_BASE_RECT.centerx
                            dy_c = b.position.y - DESK_BASE_RECT.centery
                            dc = max(1.0, math.hypot(dx_c, dy_c))
                            b.velocity.x += (dx_c / dc) * 140.0 * sub_dt
                            b.velocity.y += (dy_c / dc) * 140.0 * sub_dt
                            b.position.x += b.velocity.x * sub_dt
                            b.position.y += b.velocity.y * sub_dt
                        else:
                            active_sim_pens.append(cp)

                    prev_pos_map = {id(p): (p["body"].position.x, p["body"].position.y) for p in active_sim_pens}
                    step_desk_physics(active_sim_pens, surf_spec, sub_dt, substeps=PHYSICS_SUBSTEPS)

                    for p in active_sim_pens:
                        if p["spec"]["id"] == "chalk" and p["body"].velocity.length > 22 and random.random() < 0.25:
                            chalk_trails.append((p["body"].position.x, p["body"].position.y))
                            if len(chalk_trails) > 260:
                                chalk_trails.pop(0)
                        owner_i = 0 if p in p1_pool else 1
                        prev_xy = prev_pos_map[id(p)]
                        step_d = math.hypot(p["body"].position.x - prev_xy[0], p["body"].position.y - prev_xy[1])
                        term_stats[owner_i]["dist_px"] += step_d
                        active_flick_dist[owner_i] += step_d
                        if active_flick_dist[owner_i] > term_stats[owner_i]["best_flick_px"]:
                            term_stats[owner_i]["best_flick_px"] = active_flick_dist[owner_i]

                    for i_a in range(len(active_sim_pens)):
                        for i_b in range(i_a + 1, len(active_sim_pens)):
                            pa = active_sim_pens[i_a]
                            pb = active_sim_pens[i_b]
                            owner_a = 0 if pa in p1_pool else 1
                            owner_b = 0 if pb in p1_pool else 1
                            if owner_a != owner_b and pens_touching(pa, pb, padding=2.0):
                                if not pen_touched_this_shot:
                                    pen_touched_this_shot = True
                                    last_mover = 1 - turn
                                    term_stats[last_mover]["contacts"] += 1

                                _, imp_mag, contact_pt = resolve_obb_collision(pa, pb)
                                if imp_mag > 0.05:
                                    cx, cy = contact_pt
                                    if cx == 0.0 and cy == 0.0:
                                        cx = (pa["body"].position.x + pb["body"].position.x) * 0.5
                                        cy = (pa["body"].position.y + pb["body"].position.y) * 0.5
                                    fx_on_hit(cx, cy, imp_mag, pa, pb)

                                    if (
                                        pa["spec"].get("breakable", False)
                                        and not pa.get("is_split_half", False)
                                        and not pa.get("chalk_split_done", False)
                                        and pb["body"].velocity.length > 18.0
                                    ):
                                        pa["chalk_damage"] = pa.get("chalk_damage", 0.0) + imp_mag * 0.65
                                        if pa["chalk_damage"] >= pa.get("chalk_break_limit", CHALK_BREAK_METER_MAX):
                                            pa["chalk_split_done"] = True
                                            px_a, py_a = pa["body"].position.x, pa["body"].position.y
                                            fx_burst(px_a, py_a, 18, (255, 250, 240), spd=240.0)
                                            fx_floater("SNAP! 2 pieces", px_a, py_a - 36, (255, 250, 240), life=2.6)
                                            fx_state["shake"] = max(fx_state["shake"], 7.0)
                                            trigger_haptic(HAPTIC_CHALK_SPLIT_MS, event_scale=1.0, kind="crack")
                                            h1, h2 = spawn_chalk_split_halves(pa)
                                            for h in (h1, h2):
                                                h["out"] = False
                                            if owner_a == 0:
                                                chalk_pieces = [h1, h2]
                                                out_flags[0] = False
                                            else:
                                                chalk_pieces_p2 = [h1, h2]
                                                out_flags[1] = False
                                            term_stats[owner_a]["chalk_splits"] += 1
                                            break

                                    if (
                                        pb["spec"].get("breakable", False)
                                        and not pb.get("is_split_half", False)
                                        and not pb.get("chalk_split_done", False)
                                        and pa["body"].velocity.length > 18.0
                                    ):
                                        pb["chalk_damage"] = pb.get("chalk_damage", 0.0) + imp_mag * 0.65
                                        if pb["chalk_damage"] >= pb.get("chalk_break_limit", CHALK_BREAK_METER_MAX):
                                            pb["chalk_split_done"] = True
                                            px_b, py_b = pb["body"].position.x, pb["body"].position.y
                                            fx_burst(px_b, py_b, 18, (255, 250, 240), spd=240.0)
                                            fx_floater("SNAP! 2 pieces", px_b, py_b - 36, (255, 250, 240), life=2.6)
                                            fx_state["shake"] = max(fx_state["shake"], 7.0)
                                            trigger_haptic(HAPTIC_CHALK_SPLIT_MS, event_scale=1.0, kind="crack")
                                            h1, h2 = spawn_chalk_split_halves(pb)
                                            for h in (h1, h2):
                                                h["out"] = False
                                            if owner_b == 0:
                                                chalk_pieces = [h1, h2]
                                                out_flags[0] = False
                                            else:
                                                chalk_pieces_p2 = [h1, h2]
                                                out_flags[1] = False
                                            term_stats[owner_b]["chalk_splits"] += 1
                                            break

                    newly_out_p1 = False
                    newly_out_p2 = False

                    if chalk_pieces:
                        for cp in chalk_pieces:
                            if not cp.get("out", False) and is_off_desk(cp):
                                cp["out"] = True
                                fx_on_knock(cp)
                                any_left = any(not other.get("out", False) for other in chalk_pieces)
                                comic_bubbles.append(
                                    create_comic_ringout_bubble(
                                        (cp["body"].position.x, cp["body"].position.y),
                                        is_self_out=(turn == 0),
                                        is_half_chalk=any_left,
                                    )
                                )
                        if all(cp.get("out", False) for cp in chalk_pieces) and not out_flags[0]:
                            out_flags[0] = True
                            newly_out_p1 = True
                    else:
                        if not out_flags[0] and is_off_desk(pens[0]):
                            out_flags[0] = True
                            newly_out_p1 = True
                            fx_on_knock(pens[0])

                    if chalk_pieces_p2:
                        for cp in chalk_pieces_p2:
                            if not cp.get("out", False) and is_off_desk(cp):
                                cp["out"] = True
                                fx_on_knock(cp)
                                any_left = any(not other.get("out", False) for other in chalk_pieces_p2)
                                comic_bubbles.append(
                                    create_comic_ringout_bubble(
                                        (cp["body"].position.x, cp["body"].position.y),
                                        is_self_out=(turn == 1),
                                        is_half_chalk=any_left,
                                    )
                                )
                        if all(cp.get("out", False) for cp in chalk_pieces_p2) and not out_flags[1]:
                            out_flags[1] = True
                            newly_out_p2 = True
                    else:
                        if not out_flags[1] and is_off_desk(pens[1]):
                            out_flags[1] = True
                            newly_out_p2 = True
                            fx_on_knock(pens[1])

                    if newly_out_p1 or newly_out_p2:
                        p1_pos = (
                            (chalk_pieces[-1]["body"].position.x, chalk_pieces[-1]["body"].position.y)
                            if chalk_pieces else (pens[0]["body"].position.x, pens[0]["body"].position.y)
                        )
                        p2_pos = (
                            (chalk_pieces_p2[-1]["body"].position.x, chalk_pieces_p2[-1]["body"].position.y)
                            if chalk_pieces_p2 else (pens[1]["body"].position.x, pens[1]["body"].position.y)
                        )
                        if newly_out_p1 and newly_out_p2:
                            mid_out = ((p1_pos[0] + p2_pos[0]) * 0.5, (p1_pos[1] + p2_pos[1]) * 0.5)
                            comic_bubbles.append(
                                create_comic_ringout_bubble(mid_out, is_self_out=False, is_double_out=True)
                            )
                        elif newly_out_p1:
                            comic_bubbles.append(
                                create_comic_ringout_bubble(p1_pos, is_self_out=(turn == 0), is_double_out=False)
                            )
                        elif newly_out_p2:
                            comic_bubbles.append(
                                create_comic_ringout_bubble(p2_pos, is_self_out=(turn == 1), is_double_out=False)
                            )
                        if falling_timer == 0:
                            falling_timer = FALL_ANIM_FRAMES
                        _online_send_settle()

                if falling_timer > 0:
                    falling_timer = max(0, falling_timer - frame_steps)
                    if falling_timer == 0:
                        resolve_round_outcome()

                elif was_moving and pens_stopped(get_all_active_pens()):
                    for _gp in get_all_active_pens():
                        _gp["glide_boost"] = False
                        _gp["boost_fx"] = None
                    if game_mode == "tactical" and shot_count_in_round >= 2 and not pen_touched_this_shot:
                        active_boost_player = turn
                        b_spec = pens[turn]["spec"]
                        b_label = "Player 1" if turn == 0 else get_p2_name()
                        boost_notice = f"NO CONTACT! {b_label} gets {b_spec['boost_desc']}"
                        fx_floater(f"WHIFF! {b_label} BOOSTED", WIDTH // 2, get_active_desk_rect().top + 38, (255, 210, 74), life=2.6)

                    if shot_count_in_round >= SUDDEN_DEATH_START_SHOTS and (shot_count_in_round - SUDDEN_DEATH_START_SHOTS) % 2 == 0:
                        trigger_sudden_death_edge_break(surf_spec)
                        sd_out_p1 = False
                        sd_out_p2 = False
                        if chalk_pieces:
                            for cp in chalk_pieces:
                                if not cp.get("out", False) and is_off_desk(cp):
                                    cp["out"] = True
                                    fx_on_knock(cp)
                                    any_left = any(not other.get("out", False) for other in chalk_pieces)
                                    comic_bubbles.append(
                                        create_comic_ringout_bubble(
                                            (cp["body"].position.x, cp["body"].position.y),
                                            is_self_out=False,
                                            is_half_chalk=any_left,
                                        )
                                    )
                            if all(cp.get("out", False) for cp in chalk_pieces) and not out_flags[0]:
                                out_flags[0] = True
                                sd_out_p1 = True
                        elif not out_flags[0] and is_off_desk(pens[0]):
                            out_flags[0] = True
                            sd_out_p1 = True
                            fx_on_knock(pens[0])

                        if chalk_pieces_p2:
                            for cp in chalk_pieces_p2:
                                if not cp.get("out", False) and is_off_desk(cp):
                                    cp["out"] = True
                                    fx_on_knock(cp)
                                    any_left = any(not other.get("out", False) for other in chalk_pieces_p2)
                                    comic_bubbles.append(
                                        create_comic_ringout_bubble(
                                            (cp["body"].position.x, cp["body"].position.y),
                                            is_self_out=False,
                                            is_half_chalk=any_left,
                                        )
                                    )
                            if all(cp.get("out", False) for cp in chalk_pieces_p2) and not out_flags[1]:
                                out_flags[1] = True
                                sd_out_p2 = True
                        elif not out_flags[1] and is_off_desk(pens[1]):
                            out_flags[1] = True
                            sd_out_p2 = True
                            fx_on_knock(pens[1])

                        if sd_out_p1 or sd_out_p2:
                            p1_pos = (
                                (chalk_pieces[-1]["body"].position.x, chalk_pieces[-1]["body"].position.y)
                                if chalk_pieces else (pens[0]["body"].position.x, pens[0]["body"].position.y)
                            )
                            p2_pos = (
                                (chalk_pieces_p2[-1]["body"].position.x, chalk_pieces_p2[-1]["body"].position.y)
                                if chalk_pieces_p2 else (pens[1]["body"].position.x, pens[1]["body"].position.y)
                            )
                            if sd_out_p1 and sd_out_p2:
                                mid_out = ((p1_pos[0] + p2_pos[0]) * 0.5, (p1_pos[1] + p2_pos[1]) * 0.5)
                                comic_bubbles.append(create_comic_ringout_bubble(mid_out, is_double_out=True))
                            elif sd_out_p1:
                                comic_bubbles.append(create_comic_ringout_bubble(p1_pos, is_self_out=False))
                            elif sd_out_p2:
                                comic_bubbles.append(create_comic_ringout_bubble(p2_pos, is_self_out=False))
                            if falling_timer == 0:
                                falling_timer = FALL_ANIM_FRAMES

                    _online_send_settle()

                if screen_state == "PLAY" and falling_timer == 0 and match_winner is None and pens_stopped(get_all_active_pens()) and is_cpu_turn():
                    if cpu_think_timer == 0:
                        cpu_think_timer = 52
                        c_pen, g_pt, p_vec, do_cap = cpu_plan_shot()
                        active_flick_pen = c_pen
                        if do_cap and toggle_pen_cap(c_pen):
                            term_stats[1]["cap_toggles"] += 1
                        cpu_planned_shot = (c_pen, g_pt, p_vec)
                    else:
                        cpu_think_timer = max(0, cpu_think_timer - frame_steps)
                        if cpu_think_timer == 0 and cpu_planned_shot is not None:
                            c_pen, g_pt, p_vec = cpu_planned_shot
                            cpu_planned_shot = None
                            execute_flick_on_pen(c_pen, 1, g_pt, p_vec)

            if screen_state == "PLAY" and match_winner is None:
                screen.blit(FLOOR_BG_SURF, (0, 0))

                shake_dx, shake_dy = 0.0, 0.0
                if fx_state["shake"] > 0.1:
                    shake_dx = (random.random() - 0.5) * fx_state["shake"]
                    shake_dy = (random.random() - 0.5) * fx_state["shake"]

                active_desk_rect = get_active_desk_rect()
                DESK_RECT = active_desk_rect.move(int(round(shake_dx)), int(round(shake_dy)))
                draw_desk(screen, surf_spec, chalk_trails)
                DESK_RECT = DESK_BASE_RECT.copy()

                draw_pencil_boxes(screen, mouse_pos, picking_player=None, open_box_player_idx=None)

                turn_pieces = get_player_active_pens(turn)
                if active_flick_pen not in turn_pieces and turn_pieces:
                    active_flick_pen = turn_pieces[0]

                all_active_now = get_all_active_pens()
                can_human_act = (
                    not is_cpu_turn()
                    and falling_timer == 0
                    and match_winner is None
                    and pens_stopped(all_active_now)
                    and not dragging
                )

                if can_human_act and active_flick_pen is not None:
                    pulse = math.sin(pygame.time.get_ticks() / 200.0) * 2.0
                    for tp in turn_pieces:
                        is_sel_half = (tp is active_flick_pen)
                        ring_r = int(tp["eff_length"] * 0.54 + 10 + pulse)
                        ring_color = (90, 160, 255) if (turn == 0 and is_sel_half) else ((255, 100, 100) if is_sel_half else (155, 240, 185))
                        draw_dashed_circle(screen, ring_color, (tp["body"].position.x, tp["body"].position.y), ring_r, width=3 if is_sel_half else 2)

                draw_list = []
                if chalk_pieces:
                    for cp in chalk_pieces:
                        if not cp.get("out", False) or falling_timer > 0:
                            draw_list.append((0, cp))
                elif not out_flags[0] or falling_timer > 0:
                    draw_list.append((0, pens[0]))

                if chalk_pieces_p2:
                    for cp in chalk_pieces_p2:
                        if not cp.get("out", False) or falling_timer > 0:
                            draw_list.append((1, cp))
                elif not out_flags[1] or falling_timer > 0:
                    draw_list.append((1, pens[1]))

                for owner_i, p in draw_list:
                    f_scale = 1.0
                    is_falling_piece = p.get("out", False) if p.get("is_split_half", False) else out_flags[owner_i]
                    if is_falling_piece and falling_timer > 0:
                        progress = 1.0 - (falling_timer / float(FALL_ANIM_FRAMES))
                        f_scale = max(0.55, 1.0 - progress * 0.45)
                    if p.get("boost_fx") and p["body"].velocity.length > 30 and f_scale >= 0.99:
                        aura_pulse = math.sin(pygame.time.get_ticks() / 90.0) * 3.0
                        for ai, akind in enumerate(p["boost_fx"]):
                            pygame.draw.circle(
                                screen, BOOST_FX_COLORS[akind],
                                (int(p["body"].position.x), int(p["body"].position.y)),
                                int(p["eff_length"] * 0.5 + ai * 5 + aura_pulse), width=3,
                            )
                        fx_boost_trail(p)
                    draw_pen(
                        screen,
                        p,
                        boosted=(game_mode == "tactical" and active_boost_player == owner_i),
                        fall_scale=f_scale,
                    )

                fx_overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA) if comic_bubbles else None
                step_and_draw_fx(screen, comic_bubbles, dt_frame, bubble_surface=fx_overlay)
                if fx_overlay is not None:
                    screen.blit(fx_overlay, (0, 0))

                if dragging and active_flick_pen is not None:
                    body = active_flick_pen["body"]
                    anchor_world = body.local_to_world(grab_local)
                    dx = anchor_world.x - mouse_pos[0]
                    dy = anchor_world.y - mouse_pos[1]
                    raw_dist = math.hypot(dx, dy)
                    pull_dist = min(raw_dist, MAX_PULL)
                    angle = math.atan2(dy, dx)

                    power_ratio = pull_dist / float(MAX_PULL)
                    end_x = anchor_world.x + math.cos(angle) * (pull_dist * 1.15)
                    end_y = anchor_world.y + math.sin(angle) * (pull_dist * 1.15)
                    draw_dotted_line(screen, (255, 244, 204), (anchor_world.x, anchor_world.y), (end_x, end_y))

                    pull_x = anchor_world.x - math.cos(angle) * pull_dist
                    pull_y = anchor_world.y - math.sin(angle) * pull_dist
                    pygame.draw.line(screen, (248, 230, 168), (anchor_world.x, anchor_world.y), (pull_x, pull_y), 3)
                    pygame.draw.circle(screen, (255, 205, 105), (int(pull_x), int(pull_y)), int(6 + power_ratio * 5))
                    pygame.draw.circle(screen, (255, 242, 202), (int(anchor_world.x), int(anchor_world.y)), 5)

                elif is_cpu_turn() and 0 < cpu_think_timer <= 34 and cpu_planned_shot is not None:
                    c_pen, g_pt, p_vec = cpu_planned_shot
                    body = c_pen["body"]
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

                if falling_timer == 0:
                    draw_touch_button(screen, get_play_bottom_rects()[0], "QUIT", CARD_BG, (95, 105, 125))
                    active_pen = active_flick_pen if active_flick_pen is not None else pens[turn]

                    if sudden_death_stage > 0:
                        sd_tag = small_font.render(f"SUDDEN DEATH • DESK BREAKING (STAGE {sudden_death_stage})", True, (255, 130, 105))
                        screen.blit(sd_tag, sd_tag.get_rect(center=(WIDTH // 2, 114)))

                    if pens_stopped(all_active_now) and not is_cpu_turn():
                        extra_hint = " (Tap half to switch)" if len(turn_pieces) > 1 else ""
                        st_s = font.render(_fit_line_to_width(f"Turn: {active_pen['name']}{extra_hint}", font, WIDTH - 80), True, (240, 240, 240))
                        screen.blit(st_s, st_s.get_rect(center=(WIDTH // 2, 32)))

                    if can_human_act and active_pen["spec"].get("has_pencil", False):
                        if active_pen.get("pencil_gone", False) or not active_pen.get("pencil_on", True):
                            draw_touch_button(screen, PENCIL_BTN_RECT, "PENCIL GONE (1-Time)", (38, 42, 50), (80, 86, 98), (140, 146, 158))
                        else:
                            draw_touch_button(screen, PENCIL_BTN_RECT, "TAP: REMOVE PENCIL (1x)", (82, 66, 34), (255, 220, 95), (255, 248, 200))

                    elif can_human_act and active_pen["spec"].get("has_cap", False):
                        if active_pen.get("cap_toggled_this_round", False):
                            st_lbl = "CAP ON (Used)" if active_pen.get("cap_on", True) else "CAP OFF (Used)"
                            draw_touch_button(screen, CAP_BTN_RECT, st_lbl, (36, 40, 50), (75, 82, 96), (135, 142, 155))
                        else:
                            st_lbl = "TAP: CAP ON -> OFF" if active_pen.get("cap_on", True) else "TAP: CAP OFF -> ON"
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
                        b_surf = med_font.render(_fit_line_to_width(boost_notice, med_font, WIDTH - 80), True, (255, 225, 85))
                        screen.blit(b_surf, b_surf.get_rect(center=(WIDTH // 2, 124)))

                if game_mode == "survival":
                    owned_n = len(surv["box"]) - len(surv["traded"])
                    hud_txt = f"WAVE {surv['cleared'] + 1}  •  vs {get_p2_name()}  •  Pens {len(alive_pens[0])}/{owned_n}" + (f" (+{len(surv['traded'])} traded)" if surv["traded"] else "")
                    hud_s = small_font.render(hud_txt, True, (255, 225, 110))
                    hud_bg = hud_s.get_rect(midleft=(36, HEIGHT - 26)).inflate(24, 10)
                    pygame.draw.rect(screen, (26, 32, 44), hud_bg, border_radius=10)
                    pygame.draw.rect(screen, (255, 225, 110), hud_bg, width=2, border_radius=10)
                    screen.blit(hud_s, hud_s.get_rect(center=hud_bg.center))

                    act_now = (not is_cpu_turn()) and falling_timer == 0 and pens_stopped(get_all_active_pens()) and not dragging
                    def_n = surv.get("defeated_pens", 0)
                    b_ch = surv.get("booster_charge", 0)
                    r_ch = surv.get("respawn_charge", 0)
                    to_boost = max(1, SURVIVAL_BOOST_PENS - b_ch)
                    panel_lines = [
                        (survival_tier(surv["cleared"] + 1) if surv["cleared"] + 1 >= SURVIVAL_TIERS[-2][0] else "BOOSTERS", (255, 225, 110)),
                        (f"Defeated: {def_n} pen{'s' if def_n != 1 else ''}", (240, 244, 250)),
                        (f"Booster: {b_ch}/{SURVIVAL_BOOST_PENS} clean" + (f" (in {to_boost})" if b_ch < SURVIVAL_BOOST_PENS else ""), (190, 200, 215)),
                        (
                            "Respawn READY" if r_ch >= SURVIVAL_RESPAWN_PENS else f"Respawn: {r_ch}/{SURVIVAL_RESPAWN_PENS}",
                            (155, 240, 185) if r_ch >= SURVIVAL_RESPAWN_PENS else (190, 200, 215),
                        ),
                    ]
                    for li, (txt, col) in enumerate(panel_lines):
                        surface_txt = small_font.render(_fit_line_to_width(txt, small_font, 190), True, col)
                        screen.blit(surface_txt, (20, 128 + li * 21))
                    for kind, rect in SURV_BOOSTER_RECTS.items():
                        held = kind in surv["boosters"]
                        armed = (kind in surv["armed"])
                        locked_rot = (kind == "position" and armed and surv.get("protractor_rotated", False))
                        bg = (88, 72, 30) if armed else ((46, 54, 70) if held else (30, 34, 44))
                        border = (255, 225, 110) if (held and act_now) or armed else ((120, 128, 145) if held else (60, 66, 80))
                        pygame.draw.rect(screen, bg, rect, border_radius=10)
                        pygame.draw.rect(screen, border, rect, width=3 if armed else 2, border_radius=10)
                        suffix = " LOCKED" if locked_rot else (" ON" if armed else ("" if held else " (empty)"))
                        label = BOOSTER_NAMES[kind] + suffix
                        lbl_col = (255, 245, 200) if armed else ((240, 244, 250) if held else (110, 118, 132))
                        l_s = small_font.render(label, True, lbl_col)
                        screen.blit(l_s, l_s.get_rect(center=rect.center))
                    if "position" in surv["armed"] and act_now:
                        draw_touch_button(screen, ROT_LEFT_RECT, "< ROTATE", (72, 62, 34), (255, 220, 90), (255, 235, 140))
                        draw_touch_button(screen, ROT_RIGHT_RECT, "ROTATE >", (72, 62, 34), (255, 220, 90), (255, 235, 140))
                    draw_touch_button(screen, get_play_bottom_rects()[1], "NOTES", (48, 70, 56), (210, 220, 195))

                draw_collected_pens_hud(screen, mouse_pos, collected_tray_open)

        if surv_notes_open:
            draw_survival_monitor_notes(screen, mouse_pos)

        if quit_confirm_open:
            draw_quit_confirm(screen, mouse_pos)

        draw_duster_overlay(screen)

        disp = pygame.display.get_surface()
        if disp is not None:
            dw, dh = disp.get_size()
            if dw > 0 and dh > 0:
                scaled_surf = pygame.transform.scale(screen, (dw, dh))
                disp.blit(scaled_surf, (0, 0))
        pygame.display.flip()

    _shutdown_online_net()
    pygame.quit()


def main():
    print("PENFIGHT build v21 (monitor notes overlay + mode layer) starting")
    _init_haptic()
    if HAPTIC_TEST:
        import threading
        threading.Thread(target=_haptic_run_test, daemon=True).start()
    try:
        run_game()
    except Exception:
        err_msg = traceback.format_exc()
        print(err_msg)
        try:
            err_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "penfight_error.log")
            with open(err_path, "w", encoding="utf-8") as f:
                f.write(err_msg)
        except Exception as exc:
            _log_error("could not write penfight_error.log", exc)
        _shutdown_online_net()
        pygame.quit()


if __name__ == "__main__":
    main()