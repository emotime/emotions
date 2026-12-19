#!/usr/bin/env python3
"""Emotions Sniping Tool -- verificador de disponibilidad de usernames de Roblox.

Este archivo es la app. Lo ejecuta el launcher (EmotionsSnipingTool.exe) y se
actualiza solo desde GitHub. Solo usa la libreria estandar de Python.
Solo verifica disponibilidad: no reclama nombres ni usa cuentas.
"""
import ctypes
import json
import math
import os
import random
import shutil
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque

try:
    import msvcrt  # Windows
except ImportError:
    msvcrt = None
    import select
    import termios
    import tty

TITLE = "Emotions Sniping Tool"
SUBTITLE = "Emotions Sniping Tool"
PROGRESS_FILE = "emotions_progress.json"
FOUND_FILE = "emotions_disponibles.txt"
DICT_FILE = "words_alpha.txt"
DICT_URL = "https://raw.githubusercontent.com/dwyl/english-words/master/words_alpha.txt"

BASE_DELAY = 0.5   # segundos entre consultas (se adapta solo)
MAX_DELAY = 3.0

LET = "abcdefghijklmnopqrstuvwxyz"
DIG = "0123456789"
ALN = LET + DIG

BUILTIN_WORDS = """
good wrath blaze storm shadow ghost night frost ember viper raven wolf fox hawk
tiger lion bear shark eagle dragon phoenix knight ninja samurai pirate wizard
king queen prince royal crown sword shield arrow blade dagger spear fire water
earth wind light dark void star moon sun comet nova cosmo orbit rage fury doom
chaos havoc venom toxic rogue rebel outlaw bandit hunter slayer steel iron gold
silver bronze ruby jade onyx amber pearl coral crystal swift rapid quick turbo
nitro rocket jet blast bolt thunder lightning flash silent stealth mystic magic
spirit soul angel demon devil saint titan giant smile happy lucky brave bold
wild free proud noble legend hero myth cloud rain snow ice frozen glacier
arctic desert jungle ocean river island pixel byte code data cyber robo mecha
alpha beta omega delta sigma zero cool epic mega super ultra hyper prime elite
pro ace boss chief master
""".split()

# ------------------------------------------------------------------ colores
# Ciclo monocromo: blanco -> blanco oscuro -> gris -> gris oscuro -> blanco...
PALETTE = [(255, 255, 255), (228, 228, 228), (172, 172, 172), (108, 108, 108)]
C_ACC = (238, 238, 238)
C_TEXT = (200, 200, 200)
C_DIM = (110, 110, 110)
C_GREEN = (90, 255, 150)
C_RED = (255, 110, 110)
C_ORANGE = (255, 175, 90)

_CLOCK0 = time.time()


def clock():
    """Reloj global de animacion (para que los colores no den saltos entre pantallas)."""
    return time.time() - _CLOCK0


def rgb(c, text):
    return f"\033[38;2;{c[0]};{c[1]};{c[2]}m{text}\033[0m"


def lerp(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def scale(c, f):
    f = max(0.0, min(1.0, f))
    return tuple(int(v * f) for v in c)


def mono(phase):
    """Color del ciclo blanco/gris segun la fase (se repite cada 1.0)."""
    phase %= 1.0
    n = len(PALETTE)
    x = phase * n
    i = int(x) % n
    return lerp(PALETTE[i], PALETTE[(i + 1) % n], x - int(x))


def app_version():
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "manifest.json"), encoding="utf-8") as f:
            return str(json.load(f).get("version", "dev"))
    except Exception:
        return "dev"


# ------------------------------------------------------------------- banner
LETTERS = {
    "E": ["█████", "█    ", "████ ", "█    ", "█████"],
    "M": ["█   █", "██ ██", "█ █ █", "█   █", "█   █"],
    "O": ["█████", "█   █", "█   █", "█   █", "█████"],
    "T": ["█████", "  █  ", "  █  ", "  █  ", "  █  "],
    "I": ["█████", "  █  ", "  █  ", "  █  ", "█████"],
    "N": ["█   █", "██  █", "█ █ █", "█  ██", "█   █"],
    "S": ["█████", "█    ", "█████", "    █", "█████"],
}


def _build_grid(text, gap=1):
    rows = []
    for r in range(5):
        row = (" " * gap).join(LETTERS[ch][r] for ch in text)
        rows.append([c == "█" for c in row])
    return rows


GRID = _build_grid("EMOTIONS")


def banner_cw():
    """Ancho de cada 'pixel' del banner: 2 caracteres si la ventana es ancha."""
    return 2 if shutil.get_terminal_size((120, 30)).columns >= 102 else 1


def _shade(c, w, r, t):
    x = c / max(1, w - 1)
    col = mono(x * 0.9 - t * 0.22)
    return scale(col, 1 - r * 0.06)


def banner_cells(t, cw):
    h, w = len(GRID), len(GRID[0])
    rows = []
    for r in range(h + 1):
        row = []
        for c in range(w + 1):
            filled = r < h and c < w and GRID[r][c]
            if filled:
                cell = ("█", _shade(c, w, r, t))
            elif r > 0 and c > 0 and GRID[r - 1][c - 1]:
                cell = ("░", (55, 55, 55))
            else:
                cell = (" ", None)
            row.extend([cell] * cw)
        rows.append(row)
    return rows


def cells_to_str(cells):
    out, buf, cur = [], [], None
    for ch, col in cells:
        if col != cur:
            if buf:
                s = "".join(buf)
                out.append(s if cur is None else rgb(cur, s))
            buf, cur = [], col
        buf.append(ch)
    if buf:
        s = "".join(buf)
        out.append(s if cur is None else rgb(cur, s))
    return "".join(out)


def banner_lines(t):
    return ["  " + cells_to_str(r) for r in banner_cells(t, banner_cw())]


def wave_text(text, t, bright=1.0):
    return "".join(rgb(scale(mono(i * 0.03 - t * 0.22), bright), ch) for i, ch in enumerate(text))


MOTDS = [
    "» fast, clean roblox username checker",
    "» green = available, grab it before someone else does",
    "» press Q anytime to stop and see your list",
    "» progress is saved, resume whenever you want",
    "» made by @u_u",
]


def motd_line(local_t, color_t):
    period = 4.5
    k = int(local_t // period) % len(MOTDS)
    local = local_t % period
    msg = MOTDS[k]
    n = int(local * 20)
    shown = msg[:n]
    if n < len(msg) and int(local_t * 3) % 2 == 0:
        shown += "▌"
    return "  " + wave_text(shown, color_t, 0.85)


# -------------------------------------------------------------- terminal / io
def set_title():
    try:
        if os.name == "nt":
            ctypes.windll.kernel32.SetConsoleTitleW(TITLE)
    except Exception:
        pass
    try:
        sys.stdout.write(f"\033]0;{TITLE}\007")
    except Exception:
        pass


def init_console():
    if os.name == "nt":
        try:
            k = ctypes.windll.kernel32
            h = k.GetStdHandle(-11)
            mode = ctypes.c_ulong()
            if k.GetConsoleMode(h, ctypes.byref(mode)):
                k.SetConsoleMode(h, mode.value | 0x0004)  # ANSI/VT
        except Exception:
            pass
        os.system("chcp 65001 >nul")
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    set_title()
    sys.stdout.write("\033[?25l")
    sys.stdout.flush()


class Term:
    def __enter__(self):
        self.old = None
        if not msvcrt:
            try:
                self.fd = sys.stdin.fileno()
                self.old = termios.tcgetattr(self.fd)
                tty.setcbreak(self.fd)
            except Exception:
                self.old = None
        return self

    def __exit__(self, *a):
        if self.old is not None:
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old)
        sys.stdout.write("\033[?25h\033[0m")
        sys.stdout.flush()


def poll_key(timeout):
    """Devuelve una tecla o None si no se toco nada en `timeout` segundos."""
    if msvcrt:
        end = time.time() + timeout
        while time.time() < end:
            if msvcrt.kbhit():
                ch = msvcrt.getwch()
                if ch in ("\x00", "\xe0"):
                    msvcrt.getwch()
                    return ""
                return ch
            time.sleep(0.01)
        return None
    r, _, _ = select.select([sys.stdin], [], [], timeout)
    if r:
        data = os.read(sys.stdin.fileno(), 1)  # sin el buffer de sys.stdin
        if not data:
            time.sleep(timeout)
            return None
        return data.decode("utf-8", "ignore")
    return None


def clear_screen():
    if os.name == "nt":
        os.system("cls")  # limpia tambien lo que quedo "scrolleado" arriba
    sys.stdout.write("\033[2J\033[3J\033[H\033[?25l")
    sys.stdout.flush()


def draw(lines):
    sys.stdout.write("\033[H" + "\n".join(l + "\033[K" for l in lines) + "\033[J")
    sys.stdout.flush()


# -------------------------------------------------------------------- intro
def intro():
    """Animacion de entrada: burbujas que suben y el banner se 'infla' desde el centro."""
    size = shutil.get_terminal_size((120, 30))
    cw = banner_cw()
    W = max(60, min(size.columns - 1, 112))
    H = max(14, min(size.lines - 1, 26))
    dur = 3.6
    rnd = random.Random()

    def spawn(initial):
        return {
            "x": rnd.uniform(3, W - 4),
            "y": rnd.uniform(0, H + 6) if initial else H + rnd.uniform(0, 5),
            "vy": rnd.uniform(3.0, 7.5),
            "sz": rnd.choice((0, 0, 1, 1, 2)),
            "ph": rnd.uniform(0, 6.28),
            "amp": rnd.uniform(0.6, 2.4),
            "fq": rnd.uniform(1.0, 2.4),
        }

    bubbles = [spawn(True) for _ in range(30)]
    clear_screen()
    t0 = last = time.time()
    shades = {0: (115, 115, 115), 1: (165, 165, 165), 2: (220, 220, 220)}
    while True:
        now = time.time()
        t = now - t0
        dt = now - last
        last = now
        if t >= dur:
            break
        ct = clock()
        grid = [[(" ", None)] * W for _ in range(H)]
        fade = max(0.0, min(1.0, (dur - t) / 0.8))

        alive = []
        for b in bubbles:
            b["y"] -= b["vy"] * dt
            if b["y"] < -1:
                if t < 2.4:
                    b.update(spawn(False))
                    alive.append(b)
                continue
            alive.append(b)
        bubbles = alive
        for b in bubbles:
            px = int(b["x"] + math.sin(t * b["fq"] + b["ph"]) * b["amp"])
            py = int(b["y"])
            if not (0 <= py < H):
                continue
            col = scale(shades[b["sz"]], fade * (0.75 + 0.25 * math.sin(t * 4 + b["ph"])))
            glyph = {0: ".", 1: "o", 2: "(o)"}[b["sz"]]
            off = 1 if b["sz"] == 2 else 0
            for i, ch in enumerate(glyph):
                x = px - off + i
                if 0 <= x < W:
                    grid[py][x] = (ch, col)

        p = min(1.0, t / 1.5)
        p = 1 - (1 - p) ** 3
        wcells = len(GRID[0])
        rows = banner_cells(ct, cw)
        for r, row in enumerate(rows):
            if r >= H:
                break
            for x, (ch, col) in enumerate(row):
                gx = 2 + x
                if gx >= W:
                    break
                if ch == " ":
                    continue
                d = abs(x // cw - wcells / 2) / (wcells / 2)
                f = max(0.0, min(1.0, (p * 1.4 - d) * 3))
                if f > 0:
                    grid[r][gx] = (ch, scale(col, f))

        sub_row = len(rows)
        if sub_row + 1 < H:
            if t > 1.2:
                for i, ch in enumerate(SUBTITLE[: int((t - 1.2) * 26)]):
                    grid[sub_row][2 + i] = (ch, mono(i * 0.03 - ct * 0.22))
            if t > 1.8:
                for i, ch in enumerate("» initializing..."[: int((t - 1.8) * 22)]):
                    grid[sub_row + 1][2 + i] = (ch, (150, 150, 150))
        draw([cells_to_str(r) for r in grid])
        if poll_key(0.03) is not None:  # cualquier tecla salta la intro
            break


# --------------------------------------------------------------------- menu
OPTIONS = [
    ("1", "English words (full dictionary)"),
    ("2", "Random letters & numbers (custom)"),
    ("3", "Random letters only (custom)"),
    ("4", "Random numbers only (custom)"),
    ("5", "Reset saved progress"),
    ("0", "Exit"),
]


def make_box(title, rows, inner, t=0.0, fade=1.0):
    n = len(rows) + 3
    lines = []

    def add(txt):
        k = len(lines)
        lines.append("  " + rgb(scale(mono(k / n * 0.7 - t * 0.22), fade), txt))

    add("╔" + "═" * inner + "╗")
    add("║" + title.center(inner) + "║")
    add("╠" + "═" * inner + "╣")
    for r in rows:
        add("║" + (" " + r).ljust(inner) + "║")
    add("╚" + "═" * inner + "╝")
    return lines


def menu_screen(notice="", fade_in=False):
    valid = {o[0] for o in OPTIONS}
    rows = [f"» {n}) {label}" for n, label in OPTIONS]
    ver = app_version()
    buf = ""
    msg = notice
    msg_until = time.time() + 4 if notice else 0
    if not fade_in:
        clear_screen()
    t0 = time.time()
    last_title = 0
    while True:
        now = time.time()
        lt = now - t0
        ct = clock()
        f = min(1.0, lt / 0.8) if fade_in else 1.0
        if now - last_title > 2:
            set_title()
            last_title = now
        lines = banner_lines(ct)
        lines.append("  " + wave_text(SUBTITLE, ct) + "  " + rgb(C_DIM, f"v{ver}"))
        lines.append(motd_line(lt, ct))
        lines.append("")
        lines += make_box("OPTIONS", rows, 56, ct, f)
        lines.append("")
        lines.append("  " + rgb(scale(C_TEXT, f), "You can get rate-limited, so go easy. The tool slows down by itself."))
        if msg and now < msg_until:
            lines.append("  " + rgb(C_RED if "nvalid" in msg else C_GREEN, msg))
        else:
            lines.append("")
        cursor = "_" if int(lt * 2) % 2 == 0 else " "
        lines.append("  " + rgb(C_ACC, "Select Option ") + rgb((255, 255, 255), "» ") + buf + cursor)
        draw(lines)

        k = poll_key(0.05)
        if k is None:
            continue
        if k == "\x03":
            return "0"
        if k in ("\r", "\n"):
            if buf in valid:
                return buf
            msg, msg_until, buf = "Invalid option", time.time() + 2, ""
        elif k in ("\x08", "\x7f"):
            buf = buf[:-1]
        elif k.isdigit() and len(buf) < 2:
            buf += k


# ----------------------------------------------------- preguntas (random)
def _prompt_screen(title, prompt_line, hint, msg, footer, ct, lt):
    lines = banner_lines(ct)
    lines.append("  " + wave_text(SUBTITLE, ct))
    lines.append("")
    lines.append("  " + rgb(C_TEXT, title))
    lines.append("")
    lines.append(prompt_line)
    lines.append("  " + rgb(C_DIM, hint) if hint else "")
    lines.append("  " + rgb(C_RED, msg) if msg else "")
    lines.append("")
    lines.append("  " + rgb(C_DIM, footer))
    draw(lines)


def ask_number(question, lo, hi, hint="", title="RANDOM"):
    """Pide un numero entre lo y hi. Devuelve None si se cancela (Esc)."""
    buf = ""
    msg = ""
    msg_until = 0.0
    clear_screen()
    t0 = time.time()
    while True:
        now = time.time()
        lt = now - t0
        cursor = "_" if int(lt * 2) % 2 == 0 else " "
        prompt = "  " + rgb(C_ACC, f"{question} ({lo}-{hi}) ") + rgb((255, 255, 255), "» ") + buf + cursor
        _prompt_screen(title, prompt, hint, msg if now < msg_until else "",
                       "Enter = confirm   Esc = back", clock(), lt)
        k = poll_key(0.05)
        if k is None:
            continue
        if k in ("\x1b", "\x03"):
            return None
        if k in ("\r", "\n"):
            if buf.isdigit() and lo <= int(buf) <= hi:
                return int(buf)
            msg, msg_until, buf = f"Enter a number between {lo} and {hi}", time.time() + 2, ""
        elif k in ("\x08", "\x7f"):
            buf = buf[:-1]
        elif k.isdigit() and len(buf) < 5:
            buf += k


def ask_yes_no(question, hint="", title="RANDOM"):
    """True / False, o None si se cancela (Esc)."""
    msg = ""
    msg_until = 0.0
    clear_screen()
    t0 = time.time()
    while True:
        now = time.time()
        lt = now - t0
        cursor = "_" if int(lt * 2) % 2 == 0 else " "
        prompt = "  " + rgb(C_ACC, f"{question} [Y/N] ") + rgb((255, 255, 255), "» ") + cursor
        _prompt_screen(title, prompt, hint, msg if now < msg_until else "",
                       "Y = yes   N = no   Esc = back", clock(), lt)
        k = poll_key(0.05)
        if k is None:
            continue
        if k in ("\x1b", "\x03"):
            return None
        kl = k.lower()
        if kl in ("y", "s"):
            return True
        if kl == "n":
            return False
        if k in ("\r", "\n"):
            msg, msg_until = "Press Y for yes or N for no", time.time() + 2


# ------------------------------------------------------------ combinaciones
def random_capacity(length, charset, underscore, one_letter=False):
    """Cuantos nombres distintos existen (para no pedir mas de los posibles)."""
    L = length
    if charset is DIG:
        if one_letter:  # exactamente una letra en cualquier posicion
            total = L * 26 * 10 ** (L - 1)
            if underscore and L >= 3:
                total += (L - 2) * (L - 1) * 26 * 10 ** (L - 2)
        else:
            total = 10 ** L
            if underscore and L >= 3:
                total += (L - 2) * 10 ** (L - 1)
        return total
    base = len(charset)
    total = base ** L
    if charset is ALN:
        total -= 10 ** L  # nunca solo numeros
    if underscore and L >= 3:
        total += (L - 2) * base ** (L - 1)
    return total


def make_random(length, count, underscore=False, charset=ALN, one_letter=False):
    """`count` nombres unicos al azar con los caracteres de `charset`.
    - underscore: ~la mitad lleva un '_' (nunca al inicio ni al final).
    - one_letter (solo con numeros): TODOS llevan exactamente una letra al azar,
      en cualquier posicion (inicio, medio o final).
    Con letras+numeros nunca salen nombres de solo numeros."""
    count = min(count, random_capacity(length, charset, underscore, one_letter))
    no_digit_only = charset is ALN
    seen = set()
    names = []
    tries = 0
    limit = count * 60 + 20000  # seguro contra bucles si se piden casi todos
    while len(names) < count and tries < limit:
        tries += 1
        use_us = underscore and length >= 3 and random.random() < 0.5
        if charset is DIG:
            chars = [random.choice(DIG) for _ in range(length)]
            free = list(range(length))
            if use_us:
                u = random.randint(1, length - 2)
                chars[u] = "_"
                free.remove(u)
            if one_letter:
                chars[random.choice(free)] = random.choice(LET)
            n = "".join(chars)
        elif use_us:
            body = "".join(random.choice(charset) for _ in range(length - 1))
            pos = random.randint(1, length - 2)
            n = body[:pos] + "_" + body[pos:]
        else:
            n = "".join(random.choice(charset) for _ in range(length))
            if no_digit_only and n.isdigit():
                continue
        if n in seen:
            continue
        seen.add(n)
        names.append(n)
    return len(names), (lambda i, w=names: w[i])


def make_stride(n):
    """Paso coprimo con n: recorre TODAS las combinaciones en orden disperso."""
    if n < 3:
        return 1
    s = int(n * 0.6180339887) | 1
    while math.gcd(s, n) != 1:
        s += 2
    return s % n or 1


def load_words():
    note = ""
    if not os.path.exists(DICT_FILE):
        try:
            sys.stdout.write("\033[2J\033[H  Downloading English dictionary (one time)...\n")
            sys.stdout.flush()
            req = urllib.request.Request(DICT_URL, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=40) as r:
                data = r.read()
            with open(DICT_FILE, "wb") as f:
                f.write(data)
        except Exception:
            note = f"dictionary download failed - using small built-in list (put {DICT_FILE} in the data folder)"
    words = set(BUILTIN_WORDS) if not os.path.exists(DICT_FILE) else set()
    for fname in (DICT_FILE, "words.txt"):
        if os.path.exists(fname):
            with open(fname, encoding="utf-8", errors="ignore") as f:
                for line in f:
                    w = line.strip().lower()
                    if w.isascii() and w.isalpha() and 3 <= len(w) <= 20:
                        words.add(w)
    return sorted(words), note


# ------------------------------------------------------------------- chequeo
def check(name):
    qs = urllib.parse.urlencode({"Username": name, "Birthday": "2000-01-01", "Context": "Signup"})
    url = "https://auth.roblox.com/v1/usernames/validate?" + qs
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            d = json.loads(r.read().decode())
            return "ok", d.get("code"), d.get("message", "")
    except urllib.error.HTTPError as e:
        return ("rate", None, "") if e.code == 429 else ("err", e.code, "")
    except Exception as e:
        return "err", None, str(e)


class Scan:
    def __init__(self, key, label, total, fn, start):
        self.key, self.label, self.total, self.fn = key, label, total, fn
        self.i = self.start_i = start
        self.stride = make_stride(total)
        self.off = total // 3
        self.lock = threading.Lock()
        self.found = []
        self.feed = deque(maxlen=8)
        self.taken = self.blocked = self.invalid = self.errors = 0
        self.session = 0
        self.status = "starting"
        self.rate_until = 0.0
        self.delay = BASE_DELAY
        self.current = ""
        self.warn = ""
        self.invalid_streak = 0
        self.stop = threading.Event()
        self.t0 = time.time()

    def name_at(self, i):
        return self.fn((i * self.stride + self.off) % self.total)


def worker(s):
    backoff = 5
    ok = 0
    while not s.stop.is_set() and s.i < s.total:
        name = s.name_at(s.i)
        s.current = name
        kind, code, msg = check(name)
        if kind == "rate":
            s.delay = min(s.delay * 1.5, MAX_DELAY)
            s.rate_until = time.time() + backoff
            s.status = "rate"
            s.stop.wait(backoff)
            backoff = min(backoff * 2, 60)
            continue
        if kind == "err":
            s.errors += 1
            s.status = "connection issue - retrying"
            s.stop.wait(3)
            continue
        backoff = 5
        s.status = "running"
        with s.lock:
            if code == 0:
                s.found.append(name)
                s.feed.append(("ok", name))
                s.invalid_streak = 0
                s.warn = ""
                try:
                    with open(FOUND_FILE, "a", encoding="utf-8") as f:
                        f.write(name + "\n")
                except Exception:
                    pass
            elif code == 1:
                s.taken += 1
                s.invalid_streak = 0
                s.feed.append(("taken", name))
            elif code == 2:
                s.blocked += 1
                s.invalid_streak = 0
                s.feed.append(("blocked", name))
            else:
                s.invalid += 1
                s.invalid_streak += 1
                s.feed.append(("invalid", name))
                if s.invalid_streak >= 15:
                    s.warn = f"Roblox keeps rejecting these as invalid: {msg or 'code ' + str(code)}"
            s.i += 1
            s.session += 1
        ok += 1
        if ok % 50 == 0:
            s.delay = max(BASE_DELAY, s.delay * 0.9)
        s.stop.wait(s.delay)
    s.status = "finished" if s.i >= s.total else "stopped"


# ----------------------------------------------------------------- progreso
def load_progress():
    try:
        with open(PROGRESS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_progress(key, i):
    if key == "rand":  # las listas aleatorias no se reanudan
        return
    p = load_progress()
    p[key] = i
    try:
        with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
            json.dump(p, f)
    except Exception:
        pass


# ---------------------------------------------------------------- dashboard
def fmt_dur(sec):
    if sec is None or sec != sec or sec == float("inf"):
        return "--"
    sec = int(sec)
    d, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    m, sc = divmod(rem, 60)
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m}m"
    if m:
        return f"{m}m {sc}s"
    return f"{sc}s"


FEED_STYLE = {
    "ok": (C_GREEN, "[+] AVAILABLE "),
    "taken": (C_DIM, "[-] taken     "),
    "blocked": (C_RED, "[x] blocked   "),
    "invalid": (C_ORANGE, "[!] invalid   "),
}


def dash_lines(s, t):
    term_lines = shutil.get_terminal_size((120, 30)).lines
    feed_n = max(3, min(8, term_lines - 22))
    now = time.time()
    elapsed = max(0.001, now - s.t0)
    with s.lock:
        feed = list(s.feed)[-feed_n:]
        found = list(s.found[-12:])
        nfound = len(s.found)
    L = banner_lines(t)
    L.append("  " + wave_text(SUBTITLE, t))
    L.append("")
    L.append("  " + rgb(C_TEXT, f"mode      {s.label}   |   total {s.total:,}   |   resumed at {s.start_i:,}"))
    barw = 44
    filled = int(barw * s.i / s.total)
    bar = "".join(rgb(lerp((255, 255, 255), (130, 130, 130), k / barw), "█") for k in range(filled))
    bar += rgb((50, 50, 50), "░" * (barw - filled))
    L.append("  " + rgb(C_TEXT, "progress  ") + bar + rgb(C_TEXT, f" {s.i / s.total * 100:.4f}%"))
    speed = s.session / elapsed
    eta = (s.total - s.i) / speed if s.session >= 3 and speed > 0 else None
    L.append("  " + rgb(C_TEXT, f"checked   {s.i:,}/{s.total:,}   |   {speed:.2f}/s   |   elapsed {fmt_dur(elapsed)}   |   eta {fmt_dur(eta)}"))
    L.append("  " + rgb(C_GREEN, f"available {nfound}") + rgb(C_TEXT, f"   taken {s.taken}   blocked {s.blocked}   invalid {s.invalid}   errors {s.errors}"))
    remaining = max(0, s.rate_until - now)
    if s.warn:
        st = rgb(C_ORANGE, s.warn)
    elif s.status == "rate" and remaining > 0:
        st = rgb(C_ORANGE, f"rate limited - resuming in {int(remaining) + 1}s")
    else:
        st = rgb(C_TEXT, f"{s.status}   delay {s.delay:.2f}s   now: {s.current}")
    L.append("  " + rgb(C_TEXT, "status    ") + st)
    L.append("")
    L.append("  " + rgb(C_ACC, "AVAILABLE FOUND"))
    if found:
        L.append("  " + "  ".join(rgb(C_GREEN, n) for n in found[:6]))
        L.append("  " + "  ".join(rgb(C_GREEN, n) for n in found[6:12]))
    else:
        L.append("  " + rgb(C_DIM, "none yet..."))
        L.append("")
    L.append("")
    L.append("  " + rgb(C_ACC, "LIVE FEED"))
    for kind, name in feed:
        col, tag = FEED_STYLE[kind]
        L.append("  " + rgb(col, tag + name))
    for _ in range(feed_n - len(feed)):
        L.append("")
    L.append("")
    L.append("  " + rgb(C_DIM, "press Q to stop and show your list"))
    return L


def grid_lines(names):
    w = max(len(n) for n in names) + 4
    cols = max(1, min(6, 100 // (w + 1)))
    lines = []
    rows = [names[k:k + cols] for k in range(0, len(names), cols)]
    border = (205, 205, 205)
    for ri, chunk in enumerate(rows):
        chunk = chunk + [""] * (cols - len(chunk))
        left, mid, right = ("┌", "┬", "┐") if ri == 0 else ("├", "┼", "┤")
        lines.append("  " + rgb(border, left + mid.join("─" * w for _ in chunk) + right))
        cells = [rgb(C_GREEN, n.center(w)) if n else " " * w for n in chunk]
        lines.append("  " + rgb(border, "│") + rgb(border, "│").join(cells) + rgb(border, "│"))
    lines.append("  " + rgb(border, "└" + "┴".join("─" * w for _ in range(cols)) + "┘"))
    return lines


def summary(s):
    clear_screen()
    ct = clock()
    L = banner_lines(ct)
    L.append("  " + wave_text(SUBTITLE, ct))
    L.append("")
    elapsed = time.time() - s.t0
    L.append("  " + rgb(C_TEXT, f"mode: {s.label}   |   checked this session: {s.session:,}   |   time: {fmt_dur(elapsed)}"))
    L.append("")
    if s.found:
        L.append("  " + rgb(C_GREEN, f"AVAILABLE NAMES ({len(s.found)})") + rgb(C_DIM, f"   saved in {FOUND_FILE}"))
        L.append("")
        L += grid_lines(s.found)
    else:
        L.append("  " + rgb(C_TEXT, "No available names found this session."))
    L.append("")
    L.append("  " + rgb(C_DIM, "press Enter to go back to the menu"))
    sys.stdout.write("\n".join(L) + "\n")
    sys.stdout.flush()
    while True:
        k = poll_key(0.2)
        if k in ("\r", "\n", "\x03"):
            break


def run_scan(s):
    th = threading.Thread(target=worker, args=(s,), daemon=True)
    th.start()
    clear_screen()
    last_save = last_title = 0.0
    try:
        while th.is_alive():
            now = time.time()
            draw(dash_lines(s, clock()))
            if now - last_save > 3:
                save_progress(s.key, s.i)
                last_save = now
            if now - last_title > 2:
                set_title()
                last_title = now
            k = poll_key(0.1)
            if k and (k.lower() == "q" or k == "\x03"):
                break
    except KeyboardInterrupt:
        pass
    s.stop.set()
    th.join(timeout=15)
    save_progress(s.key, s.i)


def build_words_scan():
    progress = load_progress()
    words, _note = load_words()
    total = len(words)
    start = int(progress.get("words", 0))
    if start >= total:
        start = 0
    return Scan("words", "English words", total, (lambda i, w=words: w[i]), start)


RANDOM_MODES = {
    "2": ("RANDOM LETTERS & NUMBERS", "Random letters & numbers", ALN, True),
    "3": ("RANDOM LETTERS", "Random letters", LET, True),
    "4": ("RANDOM NUMBERS", "Random numbers", DIG, False),
}


def ask_random(choice):
    """Hace las preguntas de una opcion aleatoria y devuelve el Scan (o None si cancela)."""
    title, label, charset, can_us = RANDOM_MODES[choice]
    hint = "Roblox usernames need at least 3 characters"
    if charset is DIG:
        hint += "  -  Roblox may reject names made only of numbers"
    length = ask_number("Characters per name", 3, 10, hint, title)
    if length is None:
        return None

    us_q = ("Include underscore (_) in some names?",
            "Yes = about half of the names get one _ (never at the start or end)")
    letter_q = ("Add one random letter to every name?",
                "Yes = each name gets exactly one letter (a-z) in a random position: start, middle or end")
    us = letter = False
    if charset is DIG:  # aqui las preguntas van antes: cambian cuantos nombres existen
        us = ask_yes_no(us_q[0], us_q[1], title)
        if us is None:
            return None
        letter = ask_yes_no(letter_q[0], letter_q[1], title)
        if letter is None:
            return None

    cap = random_capacity(length, charset, us, letter)
    top = min(9999, cap)
    count = ask_number("How many names to generate", 1, top,
                       f"Only {cap:,} different names exist with these options" if cap < 9999 else "",
                       title)
    if count is None:
        return None

    if charset is not DIG and can_us:
        us = ask_yes_no(us_q[0], us_q[1], title)
        if us is None:
            return None

    total, fn = make_random(length, count, us, charset, letter)
    tags = "".join([", with _" if us else "", ", +1 letter" if letter else ""])
    return Scan("rand", f"{label} ({length} chars{tags})", total, fn, 0)


def main():
    init_console()
    notice = ""
    with Term():
        try:
            intro()
            first = True
            while True:
                choice = menu_screen(notice, fade_in=first)
                first = False
                notice = ""
                if choice == "0":
                    break
                if choice == "5":
                    try:
                        os.remove(PROGRESS_FILE)
                    except OSError:
                        pass
                    notice = "Saved progress reset"
                    continue
                if choice in RANDOM_MODES:
                    s = ask_random(choice)
                    if s is None:
                        continue
                else:
                    s = build_words_scan()
                run_scan(s)
                summary(s)
        except KeyboardInterrupt:
            pass
    clear_screen()


if __name__ == "__main__":
    main()
