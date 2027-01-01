"""哈利波特骑长扫帚追足球：方向键 / WASD 飞行，空格加速冲刺，P 暂停，R 重新开始。"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

import pygame

# 窗口与魁地奇球场网格
CELL_SIZE = 30
GRID_COLS = 24
GRID_ROWS = 20
HUD_HEIGHT = 52
WINDOW_WIDTH = GRID_COLS * CELL_SIZE  # 720
WINDOW_HEIGHT = GRID_ROWS * CELL_SIZE + HUD_HEIGHT  # 652

FPS = 60
BASE_MOVE_INTERVAL_MS = 135  # 初始移动间隔（毫秒）
MIN_MOVE_INTERVAL_MS = 65  # 最快基础移动间隔
BOOST_FACTOR = 0.52  # 按住空格加速倍率
FOOTBALL_MOVE_BASE_TICKS = 9  # 足球每隔多少步逃跑一次
SNITCH_LIFETIME_TICKS = 48  # 金色飞贼停留步数
SNITCH_SPAWN_CHANCE = 0.25  # 抓到足球后出现金色飞贼的概率

# 霍格沃茨 & 格兰芬多配色
SKY_TOP = (12, 16, 40)
SKY_BOTTOM = (28, 36, 72)
GRID_COLOR = (60, 74, 118, 52)
HUD_BG = (14, 16, 32, 225)
GOLD = (238, 192, 68)
GOLD_LIGHT = (255, 232, 138)
CRIMSON = (168, 30, 42)
CRIMSON_LIGHT = (212, 52, 64)
WOOD_DARK = (74, 42, 22)
WOOD_LIGHT = (146, 86, 42)
BRISTLE_DARK = (158, 116, 44)
BRISTLE_LIGHT = (224, 180, 82)
CLOAK_COLOR = (26, 28, 42)
HAIR_COLOR = (22, 18, 22)
SKIN_COLOR = (246, 206, 174)
TEXT_COLOR = (242, 238, 222)
SUBTEXT_COLOR = (192, 198, 220)
MOON_COLOR = (248, 240, 206)
CASTLE_COLOR = (10, 12, 26)
WINDOW_GLOW = (252, 210, 108)
BALL_WHITE = (248, 248, 250)
BALL_DARK = (32, 36, 44)

# 跨平台中文字体候选（macOS / Windows / Linux）
FONT_CANDIDATES = (
    "pingfangsc",
    "hiraginosansgb",
    "stheiti",
    "microsoftyahei",
    "simhei",
    "notosanscjksc",
    "wenquanyimicrohei",
)

KEY_DIRECTIONS = {
    pygame.K_UP: (0, -1),
    pygame.K_w: (0, -1),
    pygame.K_DOWN: (0, 1),
    pygame.K_s: (0, 1),
    pygame.K_LEFT: (-1, 0),
    pygame.K_a: (-1, 0),
    pygame.K_RIGHT: (1, 0),
    pygame.K_d: (1, 0),
}

_FONT_CACHE: dict[int, pygame.font.Font] = {}
_BACKGROUND_CACHE: pygame.Surface | None = None
_STARS_CACHE: list[tuple[int, int, float, float, float]] | None = None


@dataclass
class Particle:
    """魔法星尘与粒子特效。"""

    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    color: tuple[int, int, int]
    size: float


@dataclass
class FloatingText:
    """得分飘字提示。"""

    x: float
    y: float
    text: str
    color: tuple[int, int, int]
    life: float
    max_life: float = 0.9


@dataclass
class GameState:
    """蛇身列表代表哈利波特与长扫帚轨迹，首元素是哈利（扫帚前端），尾元素是扫帚刷头。"""

    snake: list[tuple[int, int]]
    direction: tuple[int, int]
    next_direction: tuple[int, int]
    food: tuple[int, int] | None  # 魔法足球坐标
    snitch: tuple[int, int] | None = None  # 金色飞贼彩蛋坐标
    snitch_ttl: int = 0
    score: int = 0
    football_count: int = 0
    high_score: int = 0
    tick_count: int = 0
    football_dodge_counter: int = 0
    started: bool = False
    paused: bool = False
    game_over: bool = False
    won: bool = False
    death_reason: str = ""
    boosting: bool = False
    particles: list[Particle] = field(default_factory=list)
    floating_texts: list[FloatingText] = field(default_factory=list)
    move_accumulator_ms: float = 0.0
    time_ms: int = 0


def _get_font(size: int) -> pygame.font.Font:
    """获取并缓存支持中文的字体，兼容 macOS / Windows / Linux。"""
    if size not in _FONT_CACHE:
        font = None
        for name in FONT_CANDIDATES:
            matched = pygame.font.match_font(name)
            if matched:
                try:
                    font = pygame.font.Font(matched, size)
                    break
                except pygame.error:
                    continue
        if font is None:
            font = pygame.font.Font(None, size)
        _FONT_CACHE[size] = font
    return _FONT_CACHE[size]


def _cell_center(cell: tuple[int, int]) -> tuple[int, int]:
    """将网格坐标 (col, row) 转换为屏幕像素中心点。"""
    col, row = cell
    return (
        col * CELL_SIZE + CELL_SIZE // 2,
        HUD_HEIGHT + row * CELL_SIZE + CELL_SIZE // 2,
    )


def _get_move_interval_ms(state: GameState) -> float:
    """根据得分与是否按住空格冲刺，计算当前每步移动间隔。"""
    level = state.football_count // 4
    interval = max(MIN_MOVE_INTERVAL_MS, BASE_MOVE_INTERVAL_MS - level * 8)
    if state.boosting:
        interval = max(45.0, interval * BOOST_FACTOR)
    return float(interval)


def _get_football_dodge_interval(state: GameState) -> int:
    """足球逃跑频率随抓取数量略微加快。"""
    level = state.football_count // 5
    return max(5, FOOTBALL_MOVE_BASE_TICKS - level)


def _init_stars() -> list[tuple[int, int, float, float, float]]:
    """生成固定位置的夜空星星：(x, y, base_radius, phase, speed)。"""
    rng = random.Random(9_34)  # 9又3/4站台彩蛋种子
    stars = []
    for _ in range(72):
        x = rng.randint(10, WINDOW_WIDTH - 10)
        y = rng.randint(HUD_HEIGHT + 8, WINDOW_HEIGHT - 120)
        radius = rng.uniform(1.0, 2.3)
        phase = rng.uniform(0.0, math.tau)
        speed = rng.uniform(0.0018, 0.0045)
        stars.append((x, y, radius, phase, speed))
    return stars


def _build_background() -> pygame.Surface:
    """预渲染霍格沃茨夜空、满月、城堡剪影与魁地奇球环。"""
    surface = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT))

    # 夜空垂直渐变
    for y in range(WINDOW_HEIGHT):
        t = y / max(1, WINDOW_HEIGHT - 1)
        r = int(SKY_TOP[0] + (SKY_BOTTOM[0] - SKY_TOP[0]) * t)
        g = int(SKY_TOP[1] + (SKY_BOTTOM[1] - SKY_TOP[1]) * t)
        b = int(SKY_TOP[2] + (SKY_BOTTOM[2] - SKY_TOP[2]) * t)
        pygame.draw.line(surface, (r, g, b), (0, y), (WINDOW_WIDTH, y))

    # 柔和满月与平滑光晕（多层低透明度渐变）
    moon_center = (WINDOW_WIDTH - 115, HUD_HEIGHT + 92)
    halo = pygame.Surface((240, 240), pygame.SRCALPHA)
    for radius in range(106, 32, -4):
        t = (106 - radius) / 74.0
        alpha = int(3 + 12 * (t ** 2))
        pygame.draw.circle(halo, (250, 236, 185, alpha), (120, 120), radius)
    surface.blit(halo, (moon_center[0] - 120, moon_center[1] - 120))
    pygame.draw.circle(surface, MOON_COLOR, moon_center, 31)
    # 轻微月面阴影
    pygame.draw.circle(surface, (232, 220, 180), (moon_center[0] - 8, moon_center[1] - 6), 6)
    pygame.draw.circle(surface, (232, 220, 180), (moon_center[0] + 10, moon_center[1] + 8), 5)

    # 远景霍格沃茨城堡剪影（底部低对比度，不干扰前景视线）
    base_y = WINDOW_HEIGHT
    castle_layer = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
    # 丘陵轮廓
    hill_points = [
        (0, base_y),
        (0, base_y - 34),
        (110, base_y - 52),
        (240, base_y - 40),
        (370, base_y - 58),
        (520, base_y - 42),
        (640, base_y - 60),
        (WINDOW_WIDTH, base_y - 38),
        (WINDOW_WIDTH, base_y),
    ]
    pygame.draw.polygon(castle_layer, (12, 16, 34, 190), hill_points)

    # 城堡主楼与尖塔
    towers = [
        (78, 92, 34, True),
        (112, 68, 56, False),
        (168, 118, 28, True),
        (196, 82, 42, False),
        (238, 134, 30, True),
        (268, 62, 60, False),
        (540, 74, 48, False),
        (588, 112, 26, True),
        (614, 86, 36, False),
    ]
    for tx, th, tw, pointed in towers:
        top_y = base_y - th
        pygame.draw.rect(castle_layer, (*CASTLE_COLOR, 185), (tx, top_y, tw, th))
        if pointed:
            spire = [(tx - 4, top_y + 2), (tx + tw // 2, top_y - 38), (tx + tw + 4, top_y + 2)]
            pygame.draw.polygon(castle_layer, (*CASTLE_COLOR, 185), spire)
        # 温暖小窗灯火
        for wy in range(top_y + 18, base_y - 26, 22):
            for wx in range(tx + 8, tx + tw - 8, 14):
                if (wx * 7 + wy * 3) % 5 != 0:
                    pygame.draw.rect(castle_layer, (*WINDOW_GLOW, 95), (wx, wy, 4, 7), border_radius=1)

    # 左右两侧隐约的魁地奇三个圆环
    hoop_color = (212, 174, 78, 65)
    for side_x in (34, WINDOW_WIDTH - 34):
        for offset_y, h in ((-76, 150), (0, 195), (76, 150)):
            hx = side_x + (offset_y // 3 if side_x < WINDOW_WIDTH // 2 else -offset_y // 3)
            hy = HUD_HEIGHT + (GRID_ROWS * CELL_SIZE) // 2 + offset_y
            pygame.draw.line(castle_layer, hoop_color, (hx, hy + 20), (hx, hy + h), 3)
            pygame.draw.ellipse(castle_layer, hoop_color, (hx - 14, hy - 20, 28, 40), 3)

    surface.blit(castle_layer, (0, 0))

    # 细微的球场网格线（透明叠加）
    grid_layer = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
    for col in range(1, GRID_COLS):
        x = col * CELL_SIZE
        pygame.draw.line(grid_layer, GRID_COLOR, (x, HUD_HEIGHT), (x, WINDOW_HEIGHT))
    for row in range(1, GRID_ROWS):
        y = HUD_HEIGHT + row * CELL_SIZE
        pygame.draw.line(grid_layer, GRID_COLOR, (0, y), (WINDOW_WIDTH, y))
    surface.blit(grid_layer, (0, 0))

    # 球场边界金线
    border_rect = (0, HUD_HEIGHT, WINDOW_WIDTH, WINDOW_HEIGHT - HUD_HEIGHT)
    pygame.draw.rect(surface, GOLD, border_rect, width=2)

    return surface


def _spawn_burst(
    state: GameState,
    x: float,
    y: float,
    colors: list[tuple[int, int, int]],
    count: int = 16,
    speed_range: tuple[float, float] = (45.0, 150.0),
) -> None:
    """在指定像素位置产生一组爆裂魔法火花。"""
    for _ in range(count):
        angle = random.uniform(0.0, math.tau)
        speed = random.uniform(*speed_range)
        life = random.uniform(0.32, 0.72)
        state.particles.append(
            Particle(
                x=x,
                y=y,
                vx=math.cos(angle) * speed,
                vy=math.sin(angle) * speed,
                life=life,
                max_life=life,
                color=random.choice(colors),
                size=random.uniform(2.0, 4.2),
            )
        )


def _spawn_broom_spark(state: GameState) -> None:
    """从扫帚尾端持续散发金色星尘。"""
    if len(state.snake) < 2:
        return
    tail = state.snake[-1]
    prev = state.snake[-2]
    tx, ty = _cell_center(tail)
    bx = tail[0] - prev[0]
    by = tail[1] - prev[1]
    spark_x = tx + bx * 14 + random.uniform(-4, 4)
    spark_y = ty + by * 14 + random.uniform(-4, 4)
    life = random.uniform(0.25, 0.55)
    color = GOLD_LIGHT if state.boosting or random.random() < 0.55 else CRIMSON_LIGHT
    state.particles.append(
        Particle(
            x=spark_x,
            y=spark_y,
            vx=bx * random.uniform(12, 34) + random.uniform(-16, 16),
            vy=by * random.uniform(12, 34) + random.uniform(-16, 16),
            life=life,
            max_life=life,
            color=color,
            size=random.uniform(1.8, 3.6 if state.boosting else 2.8),
        )
    )


def _spawn_floating_text(
    state: GameState,
    x: float,
    y: float,
    text: str,
    color: tuple[int, int, int],
) -> None:
    state.floating_texts.append(FloatingText(x=x, y=y, text=text, color=color, life=0.9))


def init_game(high_score: int = 0, started: bool = False) -> GameState:
    """初始化游戏状态：哈利骑着扫帚从球场中央向右起飞。"""
    head = (GRID_COLS // 2, GRID_ROWS // 2)
    snake = [head, (head[0] - 1, head[1]), (head[0] - 2, head[1]), (head[0] - 3, head[1])]
    state = GameState(
        snake=snake,
        direction=(1, 0),
        next_direction=(1, 0),
        food=None,
        high_score=high_score,
        started=started,
    )
    state.food = spawn_food(state.snake)
    return state


def spawn_food(
    snake: list[tuple[int, int]],
    exclude: set[tuple[int, int]] | None = None,
) -> tuple[int, int] | None:
    """在空闲格子随机生成足球（或飞贼）；棋盘已满返回 None。"""
    occupied = set(snake)
    if exclude:
        occupied.update(exclude)
    empty = [
        (col, row)
        for row in range(GRID_ROWS)
        for col in range(GRID_COLS)
        if (col, row) not in occupied
    ]
    return random.choice(empty) if empty else None


def _dodge_football(state: GameState) -> None:
    """让魔法足球每隔几步轻轻逃跑一格，增强“追足球”乐趣。"""
    if state.food is None:
        return
    fx, fy = state.food
    hx, hy = state.snake[0]
    occupied = set(state.snake)
    if state.snitch is not None:
        occupied.add(state.snitch)

    candidates: list[tuple[int, int]] = []
    away_candidates: list[tuple[int, int]] = []
    current_dist = abs(fx - hx) + abs(fy - hy)

    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nx, ny = fx + dx, fy + dy
        if 0 <= nx < GRID_COLS and 0 <= ny < GRID_ROWS and (nx, ny) not in occupied:
            candidates.append((nx, ny))
            if abs(nx - hx) + abs(ny - hy) >= current_dist:
                away_candidates.append((nx, ny))

    if not candidates:
        return

    old_x, old_y = _cell_center(state.food)
    if away_candidates and random.random() < 0.65:
        state.food = random.choice(away_candidates)
    else:
        state.food = random.choice(candidates)

    _spawn_burst(state, old_x, old_y, [BALL_WHITE, GOLD_LIGHT], count=6, speed_range=(18.0, 58.0))


def handle_input(event: pygame.event.Event, state: GameState) -> None:
    """处理方向键 / WASD 转向、P 暂停与起飞指令。"""
    if event.key == pygame.K_p and state.started and not state.game_over:
        state.paused = not state.paused
        return

    if state.game_over:
        return

    new_direction = KEY_DIRECTIONS.get(event.key)
    if not state.started:
        if event.key in (pygame.K_SPACE, pygame.K_RETURN) or new_direction is not None:
            state.started = True
            if new_direction is not None and new_direction != (-state.direction[0], -state.direction[1]):
                state.next_direction = new_direction
        return

    if new_direction is None:
        return
    if new_direction == (-state.direction[0], -state.direction[1]):
        return
    state.next_direction = new_direction


def update_effects(state: GameState, dt_s: float) -> None:
    """更新粒子、飘字等每帧视觉动画。"""
    alive_particles: list[Particle] = []
    for p in state.particles:
        p.life -= dt_s
        if p.life > 0:
            p.x += p.vx * dt_s
            p.y += p.vy * dt_s
            p.vx *= 0.94
            p.vy *= 0.94
            alive_particles.append(p)
    state.particles = alive_particles

    alive_texts: list[FloatingText] = []
    for t in state.floating_texts:
        t.life -= dt_s
        if t.life > 0:
            t.y -= 32.0 * dt_s
            alive_texts.append(t)
    state.floating_texts = alive_texts


def update_logic_tick(state: GameState) -> None:
    """一次逻辑步进：哈利飞行、碰撞判定、抓足球、追金色飞贼。"""
    if not state.started or state.paused or state.game_over:
        return

    state.tick_count += 1
    move_harry(state)

    reason = check_collision(state)
    if reason:
        state.game_over = True
        state.death_reason = reason
        hx, hy = _cell_center(state.snake[0])
        _spawn_burst(state, hx, hy, [CRIMSON_LIGHT, GOLD_LIGHT, BALL_WHITE], count=24, speed_range=(50, 180))
        return

    if state.food is None:
        state.game_over = True
        state.won = True
        state.death_reason = "球场被你制霸啦！"
        return

    # 更新金色飞贼寿命
    if state.snitch is not None:
        state.snitch_ttl -= 1
        if state.snitch_ttl <= 0:
            state.snitch = None

    # 魔法足球定期逃跑一格
    state.football_dodge_counter += 1
    if state.football_dodge_counter >= _get_football_dodge_interval(state):
        state.football_dodge_counter = 0
        _dodge_football(state)


def move_harry(state: GameState) -> None:
    """沿当前方向推进一格；抓到足球时魔法扫帚变长并加分。"""
    state.direction = state.next_direction
    head_col, head_row = state.snake[0]
    dx, dy = state.direction
    new_head = (head_col + dx, head_row + dy)

    caught_football = new_head == state.food
    caught_snitch = state.snitch is not None and new_head == state.snitch

    state.snake.insert(0, new_head)
    hx, hy = _cell_center(new_head)

    if caught_football:
        state.score += 10
        state.football_count += 1
        state.football_dodge_counter = 0
        state.high_score = max(state.high_score, state.score)
        _spawn_burst(state, hx, hy, [GOLD_LIGHT, CRIMSON_LIGHT, BALL_WHITE], count=18)
        _spawn_floating_text(state, hx, hy - 12, "+10", GOLD_LIGHT)

        exclude = {state.snitch} if state.snitch is not None else set()
        state.food = spawn_food(state.snake, exclude=exclude)

        # 有几率在球场刷新金色飞贼彩蛋
        if state.snitch is None and state.food is not None and random.random() < SNITCH_SPAWN_CHANCE:
            state.snitch = spawn_food(state.snake, exclude={state.food})
            state.snitch_ttl = SNITCH_LIFETIME_TICKS
    else:
        state.snake.pop()

    if caught_snitch:
        state.score += 30
        state.high_score = max(state.high_score, state.score)
        state.snitch = None
        state.snitch_ttl = 0
        _spawn_burst(state, hx, hy, [GOLD_LIGHT, GOLD, (255, 255, 220)], count=28, speed_range=(60, 195))
        _spawn_floating_text(state, hx, hy - 20, "+30 金色飞贼!", GOLD_LIGHT)

    _spawn_broom_spark(state)


def check_collision(state: GameState) -> str:
    """判断哈利是否撞出魁地奇边界或绊上自己的长扫帚。"""
    head_col, head_row = state.snake[0]
    if not (0 <= head_col < GRID_COLS and 0 <= head_row < GRID_ROWS):
        return "撞上霍格沃茨魔法结界！"
    if (head_col, head_row) in state.snake[1:]:
        return "被自己的魔法长扫帚绊倒啦！"
    return ""


def _draw_twinkling_stars(screen: pygame.Surface, time_ms: int) -> None:
    global _STARS_CACHE
    if _STARS_CACHE is None:
        _STARS_CACHE = _init_stars()
    for x, y, base_r, phase, speed in _STARS_CACHE:
        twinkle = 0.55 + 0.45 * math.sin(time_ms * speed + phase)
        r = max(1, int(round(base_r * (0.75 + 0.45 * twinkle))))
        c = int(185 + 70 * twinkle)
        pygame.draw.circle(screen, (c, c, min(255, int(c * 0.92 + 25))), (x, y), r)


def _draw_football(screen: pygame.Surface, cell: tuple[int, int], time_ms: int) -> None:
    """绘制带金色魔法光环与经典黑白五边形花纹的旋转足球。"""
    cx, cy = _cell_center(cell)
    pulse = 0.5 + 0.5 * math.sin(time_ms * 0.008)
    radius = CELL_SIZE // 2 - 2  # 13 px

    # 柔和多层金色魔法外晕
    aura_size = radius * 5
    aura = pygame.Surface((aura_size, aura_size), pygame.SRCALPHA)
    center_a = aura_size // 2
    max_r = int(radius + 9 + pulse * 4)
    for r in range(max_r, radius, -2):
        t = (max_r - r) / max(1, max_r - radius)
        alpha = int(4 + 18 * (t ** 2))
        pygame.draw.circle(aura, (255, 220, 110, alpha), (center_a, center_a), r)
    screen.blit(aura, (cx - center_a, cy - center_a))

    # 足球主体绘制在透明小画布上，使用独立遮罩保证圆润不越界
    ball_dim = radius * 2 + 4
    ball_surf = pygame.Surface((ball_dim, ball_dim), pygame.SRCALPHA)
    bc = ball_dim // 2

    # 白色球体底色
    pygame.draw.circle(ball_surf, BALL_WHITE, (bc, bc), radius)

    angle_offset = time_ms * 0.0022
    # 中央黑色五边形（适中大小，留出充裕白色球面）
    inner_r = radius * 0.34
    pentagon = [
        (
            bc + math.cos(angle_offset + i * math.tau / 5) * inner_r,
            bc + math.sin(angle_offset + i * math.tau / 5) * inner_r,
        )
        for i in range(5)
    ]
    # 放射拼缝与外围黑块
    for i in range(5):
        ang = angle_offset + i * math.tau / 5
        p1 = (bc + math.cos(ang) * inner_r, bc + math.sin(ang) * inner_r)
        p2 = (bc + math.cos(ang) * (radius - 0.5), bc + math.sin(ang) * (radius - 0.5))
        pygame.draw.line(ball_surf, (70, 76, 90), p1, p2, 1)

        # 外围边缘五边形黑块（贴边放置）
        patch_ang = ang + math.tau / 10
        edge_x = bc + math.cos(patch_ang) * (radius + 0.5)
        edge_y = bc + math.sin(patch_ang) * (radius + 0.5)
        pygame.draw.circle(ball_surf, BALL_DARK, (int(round(edge_x)), int(round(edge_y))), 3)

    pygame.draw.polygon(ball_surf, BALL_DARK, pentagon)

    # 仅保留圆形球面内的像素（防止外围黑块超出圆边界）
    mask_surf = pygame.Surface((ball_dim, ball_dim), pygame.SRCALPHA)
    pygame.draw.circle(mask_surf, (255, 255, 255, 255), (bc, bc), radius)
    ball_surf.blit(mask_surf, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)

    # 清晰圆形高光与完整外描边，保持足球轮廓绝对圆润
    pygame.draw.circle(ball_surf, (255, 255, 255, 110), (bc - 4, bc - 5), 3)
    pygame.draw.circle(ball_surf, (218, 224, 235), (bc, bc), radius, 1)
    screen.blit(ball_surf, (cx - bc, cy - bc))


def _draw_snitch(screen: pygame.Surface, state: GameState) -> None:
    """绘制煽动翅膀的金色飞贼彩蛋。"""
    if state.snitch is None:
        return
    cx, cy = _cell_center(state.snitch)
    flap = math.sin(state.time_ms * 0.028) * 6.0
    bob = math.sin(state.time_ms * 0.01) * 2.5
    cy_anim = int(cy + bob)

    # 剩余时间少于 12 步时轻微闪烁提示
    if state.snitch_ttl <= 12 and (state.time_ms // 120) % 2 == 0:
        return

    # 平滑多层金色光晕
    halo = pygame.Surface((56, 56), pygame.SRCALPHA)
    for r in range(22, 6, -2):
        t = (22 - r) / 16.0
        alpha = int(4 + 22 * (t ** 2))
        pygame.draw.circle(halo, (255, 224, 110, alpha), (28, 28), r)
    screen.blit(halo, (cx - 28, cy_anim - 28))

    # 银白色翅膀
    left_wing = [(cx - 5, cy_anim), (cx - 18, cy_anim - 7 - flap), (cx - 14, cy_anim + 2 - flap * 0.4)]
    right_wing = [(cx + 5, cy_anim), (cx + 18, cy_anim - 7 - flap), (cx + 14, cy_anim + 2 - flap * 0.4)]
    pygame.draw.polygon(screen, (238, 244, 255), left_wing)
    pygame.draw.polygon(screen, (238, 244, 255), right_wing)

    # 金球主体
    pygame.draw.circle(screen, GOLD, (cx, cy_anim), 7)
    pygame.draw.circle(screen, GOLD_LIGHT, (cx - 2, cy_anim - 2), 3)
    pygame.draw.circle(screen, (140, 96, 20), (cx, cy_anim), 7, 1)


def _draw_broom_and_harry(screen: pygame.Surface, state: GameState) -> None:
    """绘制魔法长扫帚、扫帚刷头、飘扬格兰芬多围巾以及哈利波特。"""
    snake = state.snake
    if not snake:
        return

    centers = [_cell_center(cell) for cell in snake]

    # 1. 扫帚周围的淡金色魔法光迹
    if len(centers) >= 2:
        glow = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
        pygame.draw.lines(glow, (255, 214, 96, 55), False, centers, 16)
        screen.blit(glow, (0, 0))

    # 2. 扫帚尾端扇形刷头（位于 snake[-1]，朝向与蛇尾运动相反）
    if len(snake) >= 2:
        tail_col, tail_row = snake[-1]
        prev_col, prev_row = snake[-2]
        bx = tail_col - prev_col
        by = tail_row - prev_row
        px, py = -by, bx  # 垂直方向向量
        tx, ty = centers[-1]

        base_x = tx + bx * 2
        base_y = ty + by * 2
        tip_x = tx + bx * 22
        tip_y = ty + by * 22

        bristle_poly = [
            (base_x + px * 4, base_y + py * 4),
            (tip_x + px * 11, tip_y + py * 11),
            (tip_x + bx * 3, tip_y + by * 3),
            (tip_x - px * 11, tip_y - py * 11),
            (base_x - px * 4, base_y - py * 4),
        ]
        pygame.draw.polygon(screen, BRISTLE_LIGHT, bristle_poly)
        pygame.draw.polygon(screen, BRISTLE_DARK, bristle_poly, 2)
        # 细毛纹理
        for offset in (-6, -2, 2, 6):
            pygame.draw.line(
                screen,
                BRISTLE_DARK,
                (base_x + px * (offset * 0.45), base_y + py * (offset * 0.45)),
                (tip_x + px * offset, tip_y + py * offset),
                1,
            )
        # 绑带金环
        pygame.draw.line(
            screen,
            GOLD,
            (base_x + px * 5, base_y + py * 5),
            (base_x - px * 5, base_y - py * 5),
            4,
        )

    # 3. 连续的长扫帚木柄（从尾部连接到哈利前方）
    hx, hy = centers[0]
    dx, dy = state.direction
    front_tip = (hx + dx * 16, hy + dy * 16)
    shaft_points = [front_tip] + centers

    if len(shaft_points) >= 2:
        pygame.draw.lines(screen, WOOD_DARK, False, shaft_points, 10)
        pygame.draw.lines(screen, WOOD_LIGHT, False, shaft_points, 6)
        for cx, cy in centers[1:]:
            pygame.draw.circle(screen, WOOD_DARK, (cx, cy), 5)
            pygame.draw.circle(screen, WOOD_LIGHT, (cx, cy), 3)

    # 4. 格兰芬多红金魔法丝带 / 扫帚金属箍环（区分长度与层次）
    for i in range(1, len(snake) - 1):
        cx, cy = centers[i]
        prev_c = centers[i - 1]
        seg_dx = 1 if prev_c[0] > cx else (-1 if prev_c[0] < cx else 0)
        seg_dy = 1 if prev_c[1] > cy else (-1 if prev_c[1] < cy else 0)
        perp_x, perp_y = -seg_dy, seg_dx

        if i % 2 == 1:
            color = CRIMSON_LIGHT if (i // 2) % 2 == 0 else GOLD
            wave = math.sin(state.time_ms * 0.012 + i * 0.9) * 3.0
            pygame.draw.line(
                screen,
                color,
                (cx + perp_x * (6 + wave), cy + perp_y * (6 + wave)),
                (cx - perp_x * (6 - wave), cy - perp_y * (6 - wave)),
                4,
            )
        else:
            pygame.draw.circle(screen, GOLD, (cx, cy), 4)

    # 扫帚最前端金色尖头微光
    pygame.draw.circle(screen, GOLD_LIGHT, front_tip, 3)

    # 5. 哈利波特（骑在扫帚最前端）
    _draw_harry_rider(screen, hx, hy, dx, dy, state.time_ms)


def _draw_harry_rider(
    screen: pygame.Surface,
    hx: int,
    hy: int,
    dx: int,
    dy: int,
    time_ms: int,
) -> None:
    """绘制骑着扫帚飞行的哈利波特：魔法袍、红金围巾、黑发、圆眼镜、闪电疤痕。"""
    # 披风/围巾飘动方向为运动反方向
    flutter = math.sin(time_ms * 0.018) * 3.2
    px, py = -dy, dx

    # 飘扬的红金围巾尾端
    scarf_pts = [
        (hx - dx * 4 + px * 2, hy - dy * 4 + py * 2),
        (hx - dx * 12 + px * (5 + flutter), hy - dy * 12 + py * (5 + flutter)),
        (hx - dx * 19 + px * (3 + flutter * 1.3), hy - dy * 19 + py * (3 + flutter * 1.3)),
    ]
    pygame.draw.lines(screen, CRIMSON_LIGHT, False, scarf_pts, 6)
    pygame.draw.circle(screen, GOLD, (int(scarf_pts[1][0]), int(scarf_pts[1][1])), 2)
    pygame.draw.circle(screen, GOLD, (int(scarf_pts[2][0]), int(scarf_pts[2][1])), 2)

    # 黑色魔法长袍身体（位于头部稍后）
    cloak_cx = int(hx - dx * 5)
    cloak_cy = int(hy - dy * 5)
    pygame.draw.circle(screen, CLOAK_COLOR, (cloak_cx, cloak_cy), 10)
    pygame.draw.circle(screen, CRIMSON, (cloak_cx, cloak_cy), 10, 2)

    # 颈部格兰芬多围巾圈
    pygame.draw.line(
        screen,
        CRIMSON_LIGHT,
        (hx - dx * 1 + px * 6, hy - dy * 1 + py * 6),
        (hx - dx * 1 - px * 6, hy - dy * 1 - py * 6),
        4,
    )
    pygame.draw.line(
        screen,
        GOLD,
        (hx - dx * 1 + px * 3, hy - dy * 1 + py * 3),
        (hx - dx * 1 - px * 1, hy - dy * 1 - py * 1),
        4,
    )

    # 哈利头部（略微朝飞行方向前倾，保持端正可读）
    head_x = int(hx + dx * 3)
    head_y = int(hy + dy * 3)
    pygame.draw.circle(screen, SKIN_COLOR, (head_x, head_y), 9)

    # 凌乱的黑发
    hair_center = (head_x, head_y - 3)
    pygame.draw.circle(screen, HAIR_COLOR, hair_center, 8)
    pygame.draw.polygon(
        screen,
        HAIR_COLOR,
        [
            (head_x - 8, head_y - 3),
            (head_x - 10, head_y - 10),
            (head_x - 3, head_y - 8),
            (head_x + 1, head_y - 13),
            (head_x + 5, head_y - 8),
            (head_x + 10, head_y - 9),
            (head_x + 8, head_y - 3),
        ],
    )
    # 露出脸庞下半部
    pygame.draw.circle(screen, SKIN_COLOR, (head_x, head_y + 2), 6)

    # 圆框眼镜（轻微朝飞行方向偏移）
    g_off_x = dx * 2
    g_off_y = dy * 1
    left_eye = (head_x - 3 + g_off_x, head_y + 1 + g_off_y)
    right_eye = (head_x + 3 + g_off_x, head_y + 1 + g_off_y)
    pygame.draw.circle(screen, (255, 255, 255), left_eye, 3)
    pygame.draw.circle(screen, (255, 255, 255), right_eye, 3)
    pygame.draw.circle(screen, (25, 25, 30), left_eye, 3, 1)
    pygame.draw.circle(screen, (25, 25, 30), right_eye, 3, 1)
    pygame.draw.circle(screen, (25, 25, 30), (left_eye[0] + (1 if dx >= 0 else -1), left_eye[1]), 1)
    pygame.draw.circle(screen, (25, 25, 30), (right_eye[0] + (1 if dx >= 0 else -1), right_eye[1]), 1)
    pygame.draw.line(screen, (25, 25, 30), (left_eye[0] + 2, left_eye[1]), (right_eye[0] - 2, right_eye[1]), 1)

    # 标志性金色闪电疤痕
    scar_x = head_x + g_off_x
    scar_y = head_y - 4 + g_off_y
    pygame.draw.lines(
        screen,
        GOLD_LIGHT,
        False,
        [(scar_x + 1, scar_y - 2), (scar_x - 1, scar_y), (scar_x + 1, scar_y + 1), (scar_x - 1, scar_y + 3)],
        2,
    )


def _draw_particles_and_texts(screen: pygame.Surface, state: GameState) -> None:
    for p in state.particles:
        alpha = max(0, min(255, int(255 * (p.life / p.max_life))))
        size = max(1, int(p.size * (0.4 + 0.6 * p.life / p.max_life)))
        surf = pygame.Surface((size * 2 + 2, size * 2 + 2), pygame.SRCALPHA)
        pygame.draw.circle(surf, (*p.color, alpha), (size + 1, size + 1), size)
        screen.blit(surf, (p.x - size - 1, p.y - size - 1))

    font = _get_font(20)
    for t in state.floating_texts:
        alpha = max(0, min(255, int(255 * (t.life / t.max_life))))
        rendered = font.render(t.text, True, t.color)
        rendered.set_alpha(alpha)
        screen.blit(rendered, rendered.get_rect(center=(int(t.x), int(t.y))))


def _draw_hud(screen: pygame.Surface, state: GameState) -> None:
    """顶部霍格沃茨风格状态栏。"""
    hud = pygame.Surface((WINDOW_WIDTH, HUD_HEIGHT), pygame.SRCALPHA)
    hud.fill(HUD_BG)
    screen.blit(hud, (0, 0))
    pygame.draw.line(screen, GOLD, (0, HUD_HEIGHT - 1), (WINDOW_WIDTH, HUD_HEIGHT - 1), 2)

    font_main = _get_font(22)
    font_small = _get_font(16)

    score_surf = font_main.render(f"得分: {state.score}", True, GOLD_LIGHT)
    ball_surf = font_main.render(f"足球: {state.football_count}", True, TEXT_COLOR)
    broom_surf = font_main.render(f"扫帚长: {len(state.snake)}", True, TEXT_COLOR)
    best_surf = font_main.render(f"最高分: {state.high_score}", True, GOLD)

    screen.blit(score_surf, (16, 13))
    screen.blit(ball_surf, (150, 13))
    screen.blit(broom_surf, (272, 13))
    screen.blit(best_surf, (414, 13))

    hint = "空格冲刺 · P暂停" if not state.boosting else "⚡ 飞天冲刺中!"
    hint_color = GOLD_LIGHT if state.boosting else SUBTEXT_COLOR
    hint_surf = font_small.render(hint, True, hint_color)
    screen.blit(hint_surf, hint_surf.get_rect(midright=(WINDOW_WIDTH - 14, HUD_HEIGHT // 2)))


def _draw_overlay_box(
    screen: pygame.Surface,
    title: str,
    subtitle: str,
    tip: str,
    title_color: tuple[int, int, int] = GOLD_LIGHT,
    stats_line: str = "",
) -> None:
    overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT - HUD_HEIGHT), pygame.SRCALPHA)
    overlay.fill((8, 10, 24, 150))
    screen.blit(overlay, (0, HUD_HEIGHT))

    box_w = 540
    box_h = 236 if stats_line else 212
    box_x = (WINDOW_WIDTH - box_w) // 2
    box_y = HUD_HEIGHT + (GRID_ROWS * CELL_SIZE - box_h) // 2
    box_surf = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
    pygame.draw.rect(box_surf, (18, 22, 46, 238), (0, 0, box_w, box_h), border_radius=16)
    pygame.draw.rect(box_surf, GOLD, (0, 0, box_w, box_h), width=2, border_radius=16)
    pygame.draw.rect(box_surf, CRIMSON_LIGHT, (6, 6, box_w - 12, box_h - 12), width=1, border_radius=12)
    screen.blit(box_surf, (box_x, box_y))

    title_surf = _get_font(36).render(title, True, title_color)
    sub_surf = _get_font(20).render(subtitle, True, TEXT_COLOR)
    tip_surf = _get_font(17).render(tip, True, GOLD_LIGHT)

    cx = WINDOW_WIDTH // 2
    screen.blit(title_surf, title_surf.get_rect(center=(cx, box_y + 56)))
    screen.blit(sub_surf, sub_surf.get_rect(center=(cx, box_y + 110)))
    if stats_line:
        stats_surf = _get_font(20).render(stats_line, True, SUBTEXT_COLOR)
        screen.blit(stats_surf, stats_surf.get_rect(center=(cx, box_y + 146)))
        screen.blit(tip_surf, tip_surf.get_rect(center=(cx, box_y + 190)))
    else:
        screen.blit(tip_surf, tip_surf.get_rect(center=(cx, box_y + 162)))


def draw_game(screen: pygame.Surface, state: GameState) -> None:
    """绘制背景、星星、足球、金色飞贼、哈利与长扫帚、粒子与界面提示。"""
    global _BACKGROUND_CACHE
    if _BACKGROUND_CACHE is None:
        _BACKGROUND_CACHE = _build_background()

    screen.blit(_BACKGROUND_CACHE, (0, 0))
    _draw_twinkling_stars(screen, state.time_ms)

    if state.food is not None:
        _draw_football(screen, state.food, state.time_ms)

    if state.snitch is not None:
        _draw_snitch(screen, state)

    _draw_broom_and_harry(screen, state)
    _draw_particles_and_texts(screen, state)

    if not state.started and not state.game_over:
        _draw_overlay_box(
            screen,
            "哈利波特追足球",
            "骑上魔法长扫帚，追逐会逃跑的魔法足球",
            "按 方向键 / WASD / 空格 起飞  (偶尔还有金色飞贼 +30)",
        )
    elif state.paused:
        _draw_overlay_box(
            screen,
            "飞行暂停",
            "魔杖稍作休息...",
            "按 P 继续追逐魔法足球",
        )
    elif state.game_over:
        title = "恭喜制霸魁地奇！" if state.won else "游戏结束"
        stats_line = f"本局得分: {state.score}   捕获足球: {state.football_count}   扫帚长: {len(state.snake)}"
        _draw_overlay_box(
            screen,
            title,
            state.death_reason,
            "按 R 重新骑上扫帚起飞",
            title_color=GOLD_LIGHT if state.won else CRIMSON_LIGHT,
            stats_line=stats_line,
        )

    _draw_hud(screen, state)


def main() -> None:
    pygame.init()
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    pygame.display.set_caption("哈利波特骑长扫帚追足球")
    clock = pygame.time.Clock()

    state = init_game(started=False)
    running = True

    while running:
        dt_ms = clock.tick(FPS)
        dt_s = dt_ms / 1000.0
        state.time_ms += dt_ms

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_r and state.game_over:
                    state = init_game(high_score=state.high_score, started=True)
                else:
                    handle_input(event, state)

        keys = pygame.key.get_pressed()
        state.boosting = bool(keys[pygame.K_SPACE] and state.started and not state.paused and not state.game_over)

        if state.started and not state.paused and not state.game_over:
            state.move_accumulator_ms += dt_ms
            step_ms = _get_move_interval_ms(state)
            while state.move_accumulator_ms >= step_ms:
                state.move_accumulator_ms -= step_ms
                update_logic_tick(state)
                if state.game_over:
                    break
                step_ms = _get_move_interval_ms(state)

        update_effects(state, dt_s)
        draw_game(screen, state)
        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()
