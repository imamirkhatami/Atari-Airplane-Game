# -*- coding: utf-8 -*-
"""
RIVER FIGHTER
بازی هواپیمای آتاری کلاسیک (الهام گرفته از Raid River)

نیازمندی:  Python 3.8+  و  pygame
نصب:       pip install pygame
اجرا:      python river_fighter.py

کنترل:
    کلیدهای جهت‌نما یا WASD  = حرکت
    Space (نگه داشتن)        = شلیک
    Escape                   = توقف / ادامه
    F11                      = تمام صفحه
"""
import os
import sys
import json
import math
import random
from array import array

import pygame

# ----------------------------------------------------------------------
#  تنظیمات کلی
# ----------------------------------------------------------------------
TITLE = "RIVER FIGHTER"
W, H = 320, 352          # رزولوشن داخلی (پیکسلی) - روی صفحه بزرگ می‌شود
HUD_H = 30               # ارتفاع نوار بالای صفحه
FPS = 60
STRIP = 2                # ارتفاع هر نوار رودخانه (پیکسل)
NSTRIPS = H // STRIP + 3

SAVE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "highscore.json")

# رنگ‌ها (ساده و شبیه آتاری)
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
YELLOW = (255, 225, 0)
RED = (220, 40, 40)
WATER = (32, 64, 200)
GRASS = (40, 150, 50)
GRASS_D = (14, 90, 28)
SAND = (214, 192, 110)
ROCK = (125, 125, 125)
ROCK_D = (85, 85, 85)

# درجه‌های سختی
DIFFS = {
    "Easy":   dict(scroll=1.30, speed=0.80, spawn=1.35, fuel=0.024, fire=0.70),
    "Normal": dict(scroll=1.50, speed=1.00, spawn=1.00, fuel=0.032, fire=1.00),
    "Hard":   dict(scroll=1.70, speed=1.30, spawn=0.72, fuel=0.045, fire=1.40),
}
DIFF_ORDER = ["Easy", "Normal", "Hard"]

# فاصله‌ی ظاهر شدن هر نوع (فریم)
INTERVAL = {"ship": 170, "heli": 240, "soldier": 120, "fuel": 440, "rock": 210}
BRIDGE_EVERY = 2800      # هر چند پیکسل پیمایش یک پل ظاهر شود


# ----------------------------------------------------------------------
#  ذخیره و بازیابی (رکورد و تنظیمات)
# ----------------------------------------------------------------------
def load_save():
    data = {"high": 0, "difficulty": "Normal", "sound": True}
    try:
        with open(SAVE_FILE, "r", encoding="utf-8") as f:
            data.update(json.load(f))
    except Exception:
        pass
    if data.get("difficulty") not in DIFFS:
        data["difficulty"] = "Normal"
    return data


def write_save(data):
    try:
        with open(SAVE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except OSError:
        pass


# ----------------------------------------------------------------------
#  صدا (بدون فایل خارجی - بوق‌های ساده‌ی آتاری)
# ----------------------------------------------------------------------
class Sfx:
    def __init__(self):
        self.on = True
        self.snd = {}
        try:
            fm = pygame.mixer.get_init()
            if not fm or fm[1] not in (-16, 32784):
                return
            self.rate, _, self.ch = fm
            self.snd = {
                "shoot": self._tone(1000, 350, 0.07, 0.15, "sq"),
                "hit":   self._tone(220, 120, 0.06, 0.20, "sq"),
                "boom":  self._tone(160, 40, 0.45, 0.35, "noise"),
                "fuel":  self._tone(500, 800, 0.05, 0.15, "sq"),
                "low":   self._tone(440, 440, 0.12, 0.15, "sq"),
                "menu":  self._tone(600, 600, 0.04, 0.12, "sq"),
                "over":  self._tone(400, 60, 0.80, 0.25, "sq"),
            }
        except Exception:
            self.snd = {}

    def _tone(self, f0, f1, dur, vol, kind):
        n = int(self.rate * dur)
        buf = array("h")
        phase = 0.0
        val = 0.0
        cnt = 0
        for i in range(n):
            t = i / n
            f = f0 + (f1 - f0) * t
            if kind == "noise":
                cnt -= 1
                if cnt <= 0:
                    val = random.uniform(-1, 1)
                    cnt = max(1, int(self.rate / (f * 6)))
                v = val
            else:
                phase += f / self.rate
                v = 1.0 if (phase % 1.0) < 0.5 else -1.0
            sample = int(32767 * vol * v * (1 - t))
            for _ in range(self.ch):
                buf.append(sample)
        return pygame.mixer.Sound(buffer=buf.tobytes())

    def play(self, name):
        if self.on and name in self.snd:
            try:
                self.snd[name].play()
            except Exception:
                pass


# ----------------------------------------------------------------------
#  رودخانه و محیط (اسکرول عمودی)
# ----------------------------------------------------------------------
class World:
    """
    رودخانه از تعدادی نوار افقی ساخته شده. هر نوار:
    (کنار چپ، کنار راست، جزیره چپ، جزیره راست، تزئینات)
    نوار جدید از بالا اضافه می‌شود و همه چیز به پایین حرکت می‌کند.
    """

    def __init__(self):
        self.reset()

    def reset(self):
        self.center = W / 2
        self.width = 160.0
        self.tc = W / 2          # مرکز هدف
        self.tw = 160.0          # عرض هدف
        self.isl_rows = 0
        self.isl_total = 0
        self.isl_w = 0
        self.isl_off = 0
        self.isl_cd = 60
        self.calm = NSTRIPS + 10  # در ابتدا رودخانه صاف است
        self.stage = 1
        self.offset = 0.0
        self.strips = []
        for _ in range(NSTRIPS):
            self.strips.insert(0, self._new_strip())

    def _new_strip(self):
        st = self.stage
        calm = self.calm > 0
        if calm:
            self.calm -= 1

        if not calm:
            if abs(self.tc - self.center) < 1.0 or random.random() < 0.004:
                lo = 16 + self.width / 2
                hi = W - 16 - self.width / 2
                self.tc = random.uniform(lo, hi)
            if abs(self.tw - self.width) < 1.0:
                wmin = max(96, 150 - 7 * (st - 1))
                wmax = max(wmin + 40, 236 - 9 * (st - 1))
                if self.isl_rows > 0:
                    wmin = max(wmin, 175)
                self.tw = random.uniform(wmin, wmax)
            step = min(1.3, 0.55 + 0.09 * st)
            self.center += max(-step, min(step, self.tc - self.center))
            self.width += max(-0.5, min(0.5, self.tw - self.width))

        half = self.width / 2
        self.center = max(16 + half, min(W - 16 - half, self.center))
        l = int(self.center - half)
        r = int(self.center + half)

        # جزیره
        il = ir = -1
        if self.isl_rows > 0:
            p = self.isl_total - self.isl_rows
            t = min(1.0, min(p + 1, self.isl_rows) / 7.0)
            iw = min(self.isl_w * t, self.width - 150)
            if iw >= 4:
                ic = self.center + self.isl_off
                ic = max(l + 75 + iw / 2, min(r - 75 - iw / 2, ic))
                il = int(ic - iw / 2)
                ir = int(ic + iw / 2)
            self.isl_rows -= 1
            if self.isl_rows == 0:
                self.isl_cd = random.randint(120, 260)
        elif not calm:
            self.isl_cd -= 1
            if self.isl_cd <= 0 and self.width >= 165:
                self.isl_total = self.isl_rows = random.randint(28, 60)
                self.isl_w = random.randint(18, 38)
                self.isl_off = random.uniform(-14, 14)
                self.tw = max(self.tw, 180)

        # تزئینات (درخت، سنگ، کوه)
        decor = []
        if random.random() < 0.07:
            side = random.choice((0, 1))
            kind = random.choices(("tree", "rock", "mount"), (6, 3, 2))[0]
            if side == 0:
                need = 42 if kind == "mount" else 20
                if l >= need:
                    hi = l - (38 if kind == "mount" else 16)
                    decor.append((random.randint(4, hi), kind))
            else:
                need = 40 if kind == "mount" else 24
                if r <= W - need:
                    lo = r + (14 if kind == "mount" else 10)
                    hi = W - (26 if kind == "mount" else 14)
                    if lo <= hi:
                        decor.append((random.randint(lo, hi), kind))
        return (l, r, il, ir, decor)

    def scroll(self, sp):
        self.offset += sp
        while self.offset >= STRIP:
            self.offset -= STRIP
            self.strips.insert(0, self._new_strip())
            self.strips.pop()

    def at(self, y):
        """اطلاعات رودخانه در ارتفاع y از صفحه"""
        i = int((y - self.offset) // STRIP) + 1
        i = max(0, min(NSTRIPS - 1, i))
        return self.strips[i]

    def draw(self, s):
        s.fill(WATER)
        off = self.offset
        for i, (l, r, il, ir, dec) in enumerate(self.strips):
            y = int((i - 1) * STRIP + off)
            s.fill(GRASS, (0, y, l, STRIP))
            s.fill(GRASS, (r, y, W - r, STRIP))
            s.fill(SAND, (l - 2, y, 2, STRIP))
            s.fill(SAND, (r, y, 2, STRIP))
            if il >= 0:
                s.fill(SAND, (il - 2, y, ir - il + 4, STRIP))
                s.fill(GRASS, (il, y, ir - il, STRIP))
        for i, st in enumerate(self.strips):
            if st[4]:
                y = int((i - 1) * STRIP + off)
                for x, kind in st[4]:
                    self._decor(s, x, y, kind)

    @staticmethod
    def _decor(s, x, y, kind):
        if kind == "tree":
            s.fill((100, 60, 20), (x + 3, y - 3, 2, 3))
            s.fill(GRASS_D, (x + 1, y - 9, 6, 7))
            s.fill(GRASS_D, (x + 2, y - 11, 4, 2))
        elif kind == "rock":
            pygame.draw.polygon(s, ROCK, [(x, y), (x + 3, y - 6), (x + 8, y - 7), (x + 11, y)])
            pygame.draw.polygon(s, ROCK_D, [(x + 8, y - 7), (x + 11, y), (x + 6, y)])
        else:
            pygame.draw.polygon(s, ROCK, [(x, y), (x + 11, y - 18), (x + 22, y)])
            pygame.draw.polygon(s, ROCK_D, [(x + 11, y - 18), (x + 22, y), (x + 11, y)])
            pygame.draw.polygon(s, WHITE, [(x + 8, y - 12), (x + 11, y - 18), (x + 14, y - 12)])


# ----------------------------------------------------------------------
#  هواپیمای بازیکن
# ----------------------------------------------------------------------
def draw_plane(s, x, y):
    Y = YELLOW
    D = (190, 140, 0)
    s.fill(Y, (x + 9, y, 2, 3))
    s.fill(Y, (x + 8, y + 2, 4, 18))
    s.fill(Y, (x + 5, y + 7, 10, 2))
    s.fill(Y, (x, y + 10, 20, 4))
    s.fill(Y, (x + 5, y + 18, 10, 3))
    s.fill(D, (x, y + 13, 3, 1))
    s.fill(D, (x + 17, y + 13, 3, 1))
    s.fill(D, (x + 9, y + 20, 2, 2))
    s.fill((20, 20, 140), (x + 9, y + 5, 2, 5))


class Plane:
    w, h = 20, 22
    SPEED = 2.0

    def __init__(self):
        self.x = W / 2 - self.w / 2
        self.y = float(H - 60)
        self.vx = 0.0
        self.vy = 0.0

    @property
    def hit(self):
        return pygame.Rect(int(self.x) + 5, int(self.y) + 3, 10, 17)

    def update(self, keys):
        dx = (keys[pygame.K_RIGHT] or keys[pygame.K_d]) - (keys[pygame.K_LEFT] or keys[pygame.K_a])
        dy = (keys[pygame.K_DOWN] or keys[pygame.K_s]) - (keys[pygame.K_UP] or keys[pygame.K_w])
        self.vx += (dx * self.SPEED - self.vx) * 0.35
        self.vy += (dy * self.SPEED - self.vy) * 0.35
        self.x = max(0, min(W - self.w, self.x + self.vx))
        self.y = max(HUD_H + 4, min(H - self.h - 2, self.y + self.vy))

    def draw(self, s):
        draw_plane(s, int(self.x), int(self.y))


# ----------------------------------------------------------------------
#  گلوله و انفجار
# ----------------------------------------------------------------------
class Shot:
    def __init__(self, x, y, vx, vy, w, h, color):
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.w, self.h, self.color = w, h, color

    @property
    def rect(self):
        return pygame.Rect(int(self.x), int(self.y), self.w, self.h)

    def update(self):
        self.x += self.vx
        self.y += self.vy

    def draw(self, s):
        s.fill(self.color, self.rect)


class Explosion:
    def __init__(self, x, y, big=False):
        self.x, self.y = x, y
        self.t = 0
        self.dur = 40 if big else 20
        self.mr = 26 if big else 12
        self.parts = [(random.uniform(0, 6.283), random.uniform(0.6, 1.3))
                      for _ in range(10 if big else 6)]

    def update(self, g):
        self.y += g.speed
        self.t += 1

    def draw(self, s):
        k = self.t / self.dur
        r = int(2 + self.mr * k)
        x, y = int(self.x), int(self.y)
        if k < 0.75:
            s.fill((255, 140, 0) if (self.t // 2) % 2 == 0 else (255, 60, 0),
                   (x - r, y - r, 2 * r, 2 * r))
            r2 = max(1, r // 2)
            s.fill((255, 240, 80), (x - r2, y - r2, 2 * r2, 2 * r2))
        else:
            pygame.draw.rect(s, (230, 50, 30), (x - r, y - r, 2 * r, 2 * r), 2)
        for ang, sp in self.parts:
            d = self.mr * 1.5 * k * sp
            px = x + int(math.cos(ang) * d)
            py = y + int(math.sin(ang) * d)
            s.fill(WHITE if self.t % 4 < 2 else (255, 120, 0), (px, py, 2, 2))


# ----------------------------------------------------------------------
#  دشمنان و اشیاء
# ----------------------------------------------------------------------
class Thing:
    kind = ""
    w = h = 10
    hp = 1
    pts = 0
    fire = (100, 200)
    aimed = True

    def __init__(self, x, y, sf=1.0, side=0):
        self.x = float(x)
        self.y = float(y)
        self.flash = 0
        self.cd = random.randint(*self.fire)

    @property
    def rect(self):
        return pygame.Rect(int(self.x), int(self.y), self.w, self.h)

    def col(self, c):
        return WHITE if self.flash > 0 else c

    def damage(self, n=1):
        self.hp -= n
        self.flash = 4
        return self.hp <= 0

    def update(self, g):
        self.y += g.speed
        if self.flash > 0:
            self.flash -= 1

    def keep_in_river(self, g):
        """نگه داشتن شی داخل آب و دور از جزیره؛ جهت برخورد را برمی‌گرداند"""
        l, r, il, ir, _ = g.world.at(self.y + self.h / 2)
        b = 0
        if self.x < l + 3:
            self.x = l + 3
            b = 1
        elif self.x + self.w > r - 3:
            self.x = r - 3 - self.w
            b = -1
        if il >= 0 and self.x + self.w > il - 4 and self.x < ir + 4:
            if self.x + self.w / 2 < (il + ir) / 2:
                self.x = il - 4 - self.w
                b = -1
            else:
                self.x = ir + 4
                b = 1
        return b

    def draw(self, s):
        pass


class Ship(Thing):
    kind = "ship"
    w, h, hp, pts = 28, 11, 2, 30
    fire = (110, 230)

    def __init__(self, x, y, sf=1.0, side=0):
        super().__init__(x, y)
        self.dir = random.choice((-1, 1))
        self.sp = 0.55 * sf

    def update(self, g):
        super().update(g)
        self.x += self.dir * self.sp
        b = self.keep_in_river(g)
        if b:
            self.dir = b
        g.enemy_fire(self)

    def draw(self, s):
        x, y, c = int(self.x), int(self.y), self.col
        s.fill(c((60, 60, 72)), (x, y + 6, 28, 5))
        s.fill(c((130, 130, 160)), (x + 2, y + 4, 24, 2))
        s.fill(c((210, 40, 40)), (x + 9, y + 1, 10, 3))
        s.fill(c((225, 225, 225)), (x + 12, y, 4, 2))
        s.fill(c((35, 35, 45)), (x + 3, y + 3, 3, 2))
        s.fill(c((35, 35, 45)), (x + 22, y + 3, 3, 2))


class Heli(Thing):
    kind = "heli"
    w, h, hp, pts = 22, 13, 1, 60
    fire = (120, 260)
    aimed = False

    def __init__(self, x, y, sf=1.0, side=0):
        super().__init__(x, y)
        self.dir = random.choice((-1, 1))
        self.sp = 1.0 * sf

    def update(self, g):
        super().update(g)
        l, r, _, _, _ = g.world.at(self.y + self.h / 2)
        lo = max(2, l - 10)
        hi = min(W - 2, r + 10)
        self.x += self.dir * self.sp
        if self.x < lo:
            self.x = lo
            self.dir = 1
        if self.x + self.w > hi:
            self.x = hi - self.w
            self.dir = -1
        g.enemy_fire(self)

    def draw(self, s):
        x, y, c = int(self.x), int(self.y), self.col
        s.fill(c((225, 110, 20)), (x + 5, y + 4, 13, 6))
        if self.dir > 0:      # دماغه سمت راست
            s.fill(c((225, 110, 20)), (x, y + 5, 6, 2))
            s.fill(c((225, 110, 20)), (x, y + 3, 2, 5))
            s.fill(c((140, 220, 255)), (x + 15, y + 5, 3, 3))
        else:
            s.fill(c((225, 110, 20)), (x + 17, y + 5, 5, 2))
            s.fill(c((225, 110, 20)), (x + 20, y + 3, 2, 5))
            s.fill(c((140, 220, 255)), (x + 5, y + 5, 3, 3))
        s.fill(c(WHITE), (x + 11, y + 2, 1, 2))
        if (pygame.time.get_ticks() // 60) % 2:
            s.fill(c(WHITE), (x + 1, y + 1, 20, 1))
        else:
            s.fill(c(WHITE), (x + 5, y + 1, 12, 1))
        s.fill(c((170, 170, 170)), (x + 6, y + 11, 11, 1))


class Soldier(Thing):
    kind = "soldier"
    w, h, hp, pts = 8, 12, 1, 40
    fire = (80, 200)

    def __init__(self, x, y, sf=1.0, side=0):
        super().__init__(x, y)
        self.side = side

    def update(self, g):
        super().update(g)
        l, r, _, _, _ = g.world.at(self.y + self.h / 2)
        if self.side == 0:
            self.x = min(self.x, l - self.w - 3)
        else:
            self.x = max(self.x, r + 3)
        g.enemy_fire(self)

    def draw(self, s):
        x, y, c = int(self.x), int(self.y), self.col
        s.fill(c((240, 190, 150)), (x + 2, y + 1, 4, 3))
        s.fill(c((170, 30, 30)), (x + 1, y, 6, 2))
        s.fill(c((215, 185, 90)), (x + 1, y + 4, 6, 5))
        s.fill(c((100, 60, 20)), (x + 1, y + 9, 2, 3))
        s.fill(c((100, 60, 20)), (x + 5, y + 9, 2, 3))
        s.fill(c((30, 30, 30)), (x + 6, y + 5, 3, 1))


class Fuel(Thing):
    kind = "fuel"
    w, h, hp, pts = 14, 24, 1, 80

    def update(self, g):
        super().update(g)
        self.keep_in_river(g)

    def draw(self, s):
        x, y, c = int(self.x), int(self.y), self.col
        for k in range(6):
            s.fill(c(RED if k % 2 == 0 else (240, 240, 240)), (x, y + k * 4, 14, 4))
        pygame.draw.rect(s, c(BLACK), (x, y, 14, 24), 1)


class Rock(Thing):
    kind = "rock"
    w, h, hp = 14, 11, 999

    def update(self, g):
        super().update(g)
        self.keep_in_river(g)

    def draw(self, s):
        x, y = int(self.x), int(self.y)
        pts = [(x, y + 10), (x + 3, y + 3), (x + 7, y), (x + 11, y + 4), (x + 13, y + 10)]
        pygame.draw.polygon(s, ROCK, pts)
        pygame.draw.polygon(s, ROCK_D, pts, 1)


class Bridge(Thing):
    kind = "bridge"
    w, h, hp, pts = W, 14, 4, 500

    def draw(self, s):
        y, c = int(self.y), self.col
        s.fill(c((70, 50, 30)), (0, y, W, 2))
        s.fill(c((165, 120, 70)), (0, y + 2, W, 9))
        s.fill(c((70, 50, 30)), (0, y + 11, W, 3))
        for x in range(4, W, 14):
            s.fill(c((210, 170, 110)), (x, y + 6, 6, 1))


# ----------------------------------------------------------------------
#  منطق بازی
# ----------------------------------------------------------------------
class Game:
    def __init__(self, diff, sfx):
        self.d = diff
        self.sfx = sfx
        self.world = World()
        self.plane = Plane()
        self.things = []
        self.shots = []
        self.eshots = []
        self.fx = []
        self.score = 0
        self.fuel = 100.0
        self.lives = 3
        self.dist = 0.0
        self.stage = 1
        self.speed = diff["scroll"]
        self.cd = {"ship": 90, "heli": 260, "soldier": 40, "fuel": 160, "rock": 330}
        self.next_bridge = 2400
        self.next_life = 3000
        self.shoot_cd = 0
        self.inv = 0
        self.dying = 0
        self.over = False
        self.tick = 0

    # ---------- به‌روزرسانی ----------
    def update(self, keys):
        self.tick += 1
        self.stage = 1 + int(self.dist // 4500)
        self.world.stage = self.stage
        base = self.d["scroll"] + min(0.7, 0.07 * (self.stage - 1))
        self.speed = base * (0.3 if self.dying > 0 else 1.0)
        self.world.scroll(self.speed)
        if self.dying == 0:
            self.dist += self.speed

        for t in self.things:
            t.update(self)
        self.things = [t for t in self.things if t.y < H + 10]
        for f in self.fx:
            f.update(self)
        self.fx = [f for f in self.fx if f.t < f.dur]
        for s in self.shots:
            s.update()
        for s in self.eshots:
            s.update()
        self.shots = [s for s in self.shots if s.y > -10]
        self.eshots = [s for s in self.eshots if -10 < s.y < H + 10 and -10 < s.x < W + 10]

        if self.dying > 0:
            self.dying -= 1
            if self.dying == 0:
                if self.lives > 0:
                    self.respawn()
                else:
                    self.over = True
            return

        self.plane.update(keys)
        if self.inv > 0:
            self.inv -= 1
        if self.shoot_cd > 0:
            self.shoot_cd -= 1

        # شلیک بازیکن
        if keys[pygame.K_SPACE] and self.shoot_cd == 0 and len(self.shots) < 6:
            p = self.plane
            self.shots.append(Shot(p.x + p.w / 2 - 1, p.y - 5, 0, -5.5, 2, 6, YELLOW))
            self.shoot_cd = 11
            self.sfx.play("shoot")

        # سوخت
        self.fuel -= self.d["fuel"]
        if self.fuel < 25 and self.tick % 30 == 0:
            self.sfx.play("low")
        if self.fuel <= 0:
            self.fuel = 0
            self.crash(fuel_out=True)
            return

        self.do_spawns()
        self.shot_hits()
        self.plane_hits()

    # ---------- ظاهر شدن دشمنان ----------
    def do_spawns(self):
        for k in self.cd:
            self.cd[k] -= 1
            if self.cd[k] <= 0:
                self.spawn(k)
                f = max(0.5, 1 - 0.06 * (self.stage - 1))
                mult = 1.0 if k == "fuel" else self.d["spawn"] * f
                self.cd[k] = int(INTERVAL[k] * random.uniform(0.8, 1.25) * mult)
        if self.dist >= self.next_bridge:
            self.next_bridge += BRIDGE_EVERY
            self.things = [t for t in self.things if t.y > 10]
            self.things.append(Bridge(0, -16))

    def spawn(self, kind):
        if len(self.things) >= 14:
            return
        sf = self.d["speed"] * (1 + 0.05 * (self.stage - 1))
        y = -26
        l, r, il, ir, _ = self.world.at(y)
        classes = {"ship": Ship, "heli": Heli, "fuel": Fuel, "rock": Rock}
        for _ in range(6):
            if kind in classes:
                cls = classes[kind]
                if kind == "heli":
                    segs = [(max(3, l - 8), min(W - 3, r + 8))]
                elif il < 0:
                    segs = [(l + 4, r - 4)]
                else:
                    segs = [(l + 4, il - 5), (ir + 5, r - 4)]
                segs = [sg for sg in segs if sg[1] - sg[0] >= cls.w + 2]
                if not segs:
                    return
                a, b = random.choice(segs)
                t = cls(random.uniform(a, b - cls.w), y, sf)
            else:  # سرباز
                opts = []
                if l >= 22:
                    opts.append((3, l - 12, 0))
                if r <= W - 22:
                    opts.append((r + 6, W - 11, 1))
                if not opts:
                    return
                a, b, side = random.choice(opts)
                t = Soldier(random.uniform(a, b), y, sf, side)
            if all(not t.rect.colliderect(o.rect.inflate(22, 30)) for o in self.things):
                self.things.append(t)
                return

    # ---------- شلیک دشمن ----------
    def enemy_fire(self, t):
        if self.dying > 0:
            return
        t.cd -= 1
        if t.cd > 0:
            return
        t.cd = max(20, int(random.randint(*t.fire) / self.d["fire"]))
        p = self.plane
        if t.y < HUD_H - 4 or t.y + t.h > p.y - 14:
            return
        cx = t.x + t.w / 2
        cy = t.y + t.h
        v = 1.7
        if t.aimed:
            dx = p.x + p.w / 2 - cx
            dy = p.y + p.h / 2 - cy
            d = math.hypot(dx, dy) or 1
            vx, vy = dx / d * v, dy / d * v
        else:
            vx, vy = 0.0, v
        self.eshots.append(Shot(cx - 1, cy, vx, vy, 3, 3, (255, 70, 40)))

    # ---------- برخوردها ----------
    def shot_hits(self):
        for s in list(self.shots):
            sr = s.rect
            for t in self.things:
                if not sr.colliderect(t.rect):
                    continue
                self.shots.remove(s)
                if t.kind == "rock":
                    self.sfx.play("hit")
                elif t.damage():
                    self.destroy(t)
                else:
                    self.sfx.play("hit")
                break

    def destroy(self, t):
        if t in self.things:
            self.things.remove(t)
        self.add_score(t.pts)
        r = t.rect
        self.fx.append(Explosion(r.centerx, r.centery, t.kind == "bridge"))
        if t.kind == "bridge":
            for k in range(1, 6):
                self.fx.append(Explosion(k * W / 6, r.centery, False))
        self.sfx.play("boom")

    def add_score(self, n):
        self.score += n
        if self.score >= self.next_life:
            self.next_life += 3000
            if self.lives < 5:
                self.lives += 1

    def plane_hits(self):
        hb = self.plane.hit
        refuel = False
        for t in self.things:
            if hb.colliderect(t.rect):
                if t.kind == "fuel":
                    refuel = True
                elif self.inv == 0:
                    self.crash()
                    return
        if refuel:
            self.fuel = min(100.0, self.fuel + 1.0)
            if self.tick % 6 == 0:
                self.sfx.play("fuel")
        if self.inv > 0:
            return
        for s in self.eshots:
            if hb.colliderect(s.rect):
                self.crash()
                return
        for yy in (hb.top, hb.centery, hb.bottom - 1):
            l, r, il, ir, _ = self.world.at(yy)
            if hb.left < l or hb.right > r:
                self.crash()
                return
            if il >= 0 and hb.right > il - 2 and hb.left < ir + 2:
                self.crash()
                return

    def crash(self, fuel_out=False):
        p = self.plane
        self.fx.append(Explosion(p.x + p.w / 2, p.y + p.h / 2, True))
        self.lives = 0 if fuel_out else self.lives - 1
        self.dying = 110
        self.sfx.play("boom")

    def respawn(self):
        self.fuel = 100.0
        self.eshots.clear()
        self.shots.clear()
        p = self.plane
        p.y = float(H - 60)
        p.vx = p.vy = 0.0
        l, r, il, ir, _ = self.world.at(p.y + p.h / 2)
        if il >= 0:
            a, b = max([(l, il - 2), (ir + 2, r)], key=lambda sg: sg[1] - sg[0])
        else:
            a, b = l, r
        p.x = (a + b) / 2 - p.w / 2
        zone = pygame.Rect(0, int(p.y) - 110, W, 180)
        self.things = [t for t in self.things if not t.rect.colliderect(zone)]
        self.inv = 150

    # ---------- رسم ----------
    def draw(self, s):
        self.world.draw(s)
        for t in self.things:
            t.draw(s)
        if self.dying == 0 and not (self.inv > 0 and (self.inv // 5) % 2):
            self.plane.draw(s)
        for b in self.shots:
            b.draw(s)
        for b in self.eshots:
            b.draw(s)
        for f in self.fx:
            f.draw(s)


# ----------------------------------------------------------------------
#  برنامه اصلی (منو، تنظیمات، حلقه اصلی)
# ----------------------------------------------------------------------
class App:
    def __init__(self):
        pygame.display.set_caption(TITLE)
        try:
            dw, dh = pygame.display.get_desktop_sizes()[0]
        except Exception:
            info = pygame.display.Info()
            dw, dh = info.current_w, info.current_h
        f = (dh - 120) / H
        f = int(f) if f >= 2 else max(1.4, f)
        f = min(f, 3)
        pygame.display.set_mode((int(W * f), int(H * f)), pygame.RESIZABLE)
        pygame.mouse.set_visible(False)

        self.canvas = pygame.Surface((W, H))
        self.clock = pygame.time.Clock()
        names = "consolas,couriernew,lucidaconsole,monospace"
        self.f_s = pygame.font.SysFont(names, 12, bold=True)
        self.f_m = pygame.font.SysFont(names, 16, bold=True)
        self.f_l = pygame.font.SysFont(names, 28, bold=True)

        self.save = load_save()
        self.sfx = Sfx()
        self.sfx.on = bool(self.save["sound"])
        self.state = "menu"
        self.sel = 0
        self.mworld = World()
        self.game = None
        self.new_record = False

    # ---------- ابزار ----------
    def text(self, msg, font, color, x, y, align="center", shadow=True):
        img = font.render(msg, False, color)
        r = img.get_rect()
        if align == "center":
            r.midtop = (x, y)
        elif align == "left":
            r.topleft = (x, y)
        else:
            r.topright = (x, y)
        if shadow:
            self.canvas.blit(font.render(msg, False, BLACK), r.move(1, 1))
        self.canvas.blit(img, r)

    def items(self, labels, y0, gap=22):
        for i, it in enumerate(labels):
            if i == self.sel:
                self.text("> " + it + " <", self.f_m, YELLOW, W // 2, y0 + i * gap)
            else:
                self.text(it, self.f_m, WHITE, W // 2, y0 + i * gap)

    def move_sel(self, key, n):
        if key == pygame.K_UP:
            self.sel = (self.sel - 1) % n
            self.sfx.play("menu")
        elif key == pygame.K_DOWN:
            self.sel = (self.sel + 1) % n
            self.sfx.play("menu")

    def goto(self, state):
        self.state = state
        self.sel = 0
        self.sfx.play("menu")

    def present(self):
        win = pygame.display.get_surface()
        ww, wh = win.get_size()
        sc = min(ww / W, wh / H)
        tw, th = max(1, int(W * sc)), max(1, int(H * sc))
        scaled = pygame.transform.scale(self.canvas, (tw, th))
        win.fill(BLACK)
        win.blit(scaled, ((ww - tw) // 2, (wh - th) // 2))
        pygame.display.flip()

    def quit(self):
        self.commit_score()
        write_save(self.save)
        pygame.quit()
        sys.exit()

    def commit_score(self):
        if self.game and self.game.score > self.save["high"]:
            self.save["high"] = self.game.score
            self.new_record = True
            write_save(self.save)

    def start_game(self):
        self.game = Game(DIFFS[self.save["difficulty"]], self.sfx)
        self.new_record = False
        self.state = "play"
        self.sel = 0

    # ---------- کلیدها ----------
    def on_key(self, key):
        st = self.state
        enter = key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)

        if st == "menu":
            self.move_sel(key, 4)
            if enter:
                if self.sel == 0:
                    self.start_game()
                elif self.sel == 1:
                    self.goto("settings")
                elif self.sel == 2:
                    self.goto("scores")
                else:
                    self.quit()

        elif st == "settings":
            self.move_sel(key, 3)
            if key == pygame.K_ESCAPE:
                self.goto("menu")
            elif self.sel == 0 and (enter or key in (pygame.K_LEFT, pygame.K_RIGHT)):
                i = DIFF_ORDER.index(self.save["difficulty"])
                i += -1 if key == pygame.K_LEFT else 1
                self.save["difficulty"] = DIFF_ORDER[i % 3]
                write_save(self.save)
                self.sfx.play("menu")
            elif self.sel == 1 and (enter or key in (pygame.K_LEFT, pygame.K_RIGHT)):
                self.save["sound"] = not self.save["sound"]
                self.sfx.on = self.save["sound"]
                write_save(self.save)
                self.sfx.play("menu")
            elif self.sel == 2 and enter:
                self.goto("menu")

        elif st == "scores":
            if enter or key == pygame.K_ESCAPE:
                self.goto("menu")

        elif st == "play":
            if key == pygame.K_ESCAPE:
                self.state = "pause"
                self.sel = 0

        elif st == "pause":
            self.move_sel(key, 3)
            if key == pygame.K_ESCAPE:
                self.state = "play"
            elif enter:
                if self.sel == 0:
                    self.state = "play"
                elif self.sel == 1:
                    self.commit_score()
                    self.goto("menu")
                else:
                    self.quit()

        elif st == "over":
            self.move_sel(key, 3)
            if enter:
                if self.sel == 0:
                    self.start_game()
                elif self.sel == 1:
                    self.goto("menu")
                else:
                    self.quit()

    # ---------- رسم صفحه‌ها ----------
    def draw_hud(self, g):
        c = self.canvas
        c.fill(BLACK, (0, 0, W, HUD_H))
        c.fill((90, 90, 90), (0, HUD_H - 1, W, 1))
        self.text("SCORE %06d" % g.score, self.f_s, WHITE, 4, 2, "left", False)
        self.text("HI %06d" % max(self.save["high"], g.score), self.f_s, YELLOW, W - 4, 2, "right", False)
        self.text("FUEL", self.f_s, WHITE, 4, 16, "left", False)
        frac = max(0.0, g.fuel / 100.0)
        col = (60, 220, 60) if frac > 0.5 else (240, 220, 40) if frac > 0.25 else RED
        if frac <= 0.25 and (g.tick // 10) % 2:
            col = (120, 20, 20)
        pygame.draw.rect(c, WHITE, (36, 16, 102, 10), 1)
        c.fill(col, (37, 17, int(100 * frac), 8))
        self.text("STAGE %d" % g.stage, self.f_s, WHITE, 146, 16, "left", False)
        for i in range(g.lives):
            x = W - 6 - (i + 1) * 11
            c.fill(YELLOW, (x + 3, 16, 2, 8))
            c.fill(YELLOW, (x, 19, 8, 2))
            c.fill(YELLOW, (x + 2, 22, 4, 2))

    def draw_game(self):
        self.game.draw(self.canvas)
        self.draw_hud(self.game)

    def dim(self, alpha):
        ov = pygame.Surface((W, H), pygame.SRCALPHA)
        ov.fill((0, 0, 0, alpha))
        self.canvas.blit(ov, (0, 0))

    def draw_menu_bg(self):
        self.mworld.scroll(0.8)
        self.mworld.draw(self.canvas)
        draw_plane(self.canvas, W // 2 - 10, H - 56)

    def draw_title(self):
        self.text(TITLE, self.f_l, YELLOW, W // 2, 36)
        self.text("CLASSIC ATARI STYLE", self.f_s, WHITE, W // 2, 70)

    # ---------- هر حالت ----------
    def tick_state(self):
        st = self.state
        if st == "menu":
            self.draw_menu_bg()
            self.dim(80)
            self.draw_title()
            self.items(["Start Game", "Settings", "High Score", "Exit"], 120, 26)
            self.text("ARROWS: MOVE   SPACE: FIRE", self.f_s, WHITE, W // 2, H - 90)
            self.text("ESC: PAUSE   ENTER: SELECT", self.f_s, WHITE, W // 2, H - 76)

        elif st == "settings":
            self.draw_menu_bg()
            self.dim(120)
            self.text("SETTINGS", self.f_l, YELLOW, W // 2, 36)
            self.items(["Difficulty: < %s >" % self.save["difficulty"],
                        "Sound: %s" % ("ON" if self.save["sound"] else "OFF"),
                        "Back"], 120, 28)
            self.text("LEFT/RIGHT: CHANGE", self.f_s, WHITE, W // 2, H - 60)

        elif st == "scores":
            self.draw_menu_bg()
            self.dim(120)
            self.text("HIGH SCORE", self.f_l, YELLOW, W // 2, 36)
            self.text("%06d" % self.save["high"], self.f_l, WHITE, W // 2, 140)
            self.text("PRESS ENTER OR ESC", self.f_s, WHITE, W // 2, H - 60)

        elif st in ("play", "pause", "over"):
            if st == "play":
                keys = pygame.key.get_pressed()
                self.game.update(keys)
                if self.game.over:
                    self.commit_score()
                    self.sfx.play("over")
                    self.state = "over"
                    self.sel = 0
            self.draw_game()
            if st == "pause":
                self.dim(140)
                self.text("PAUSED", self.f_l, YELLOW, W // 2, 70)
                self.items(["Resume", "Main Menu", "Exit"], 130, 26)
            elif st == "over":
                self.dim(150)
                self.text("GAME OVER", self.f_l, RED, W // 2, 50)
                self.text("SCORE  %06d" % self.game.score, self.f_m, WHITE, W // 2, 100)
                self.text("BEST   %06d" % self.save["high"], self.f_m, YELLOW, W // 2, 124)
                if self.new_record:
                    self.text("NEW RECORD!", self.f_m, (80, 255, 80), W // 2, 150)
                self.items(["Restart", "Main Menu", "Exit"], 190, 26)

    def run(self):
        while True:
            for e in pygame.event.get():
                if e.type == pygame.QUIT:
                    self.quit()
                elif e.type == pygame.KEYDOWN:
                    if e.key == pygame.K_F11:
                        pygame.display.toggle_fullscreen()
                    else:
                        self.on_key(e.key)
            self.tick_state()
            self.present()
            self.clock.tick(FPS)


def main():
    pygame.mixer.pre_init(22050, -16, 1, 512)
    pygame.init()
    App().run()


if __name__ == "__main__":
    main()
