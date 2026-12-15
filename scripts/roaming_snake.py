#!/usr/bin/env python3
"""Draw a snake that roams around a GitHub contribution graph.

Unlike snk, the snake never eats anything: commit squares are obstacles,
and it wanders through the empty squares (plus a one-square lane around
the outside of the graph, so it always has room to move).

Usage: python3 scripts/roaming_snake.py <github-user> <output-dir>
Writes github-snake.svg (light) and github-snake-dark.svg (dark).
Standard library only, so the GitHub Action needs no installs.
"""

import datetime
import html
import os
import random
import re
import sys
import urllib.request
from collections import deque

CELL, GAP = 12, 3            # square size and spacing, in px
STEP = CELL + GAP
SNAKE_LEN = 5                # segments, head first
STEP_SECONDS = 0.16          # time to move one square

THEMES = {
    "light": {"levels": ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"], "snake": "#8250df"},
    "dark": {"levels": ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"], "snake": "#a371f7"},
}


def fetch_grid(user):
    """Return grid[row][col] = level 0-4 (row = weekday, col = week)."""
    req = urllib.request.Request(
        f"https://github.com/users/{user}/contributions",
        headers={"User-Agent": "roaming-snake (profile README)"},
    )
    page = urllib.request.urlopen(req, timeout=30).read().decode()
    cells = {}
    for td in re.findall(r"<td[^>]*ContributionCalendar-day[^>]*>", page):
        pos = re.search(r'id="contribution-day-component-(\d+)-(\d+)"', td)
        level = re.search(r'data-level="(\d)"', td)
        if pos and level:
            cells[(int(pos.group(1)), int(pos.group(2)))] = int(level.group(1))
    if not cells:
        raise SystemExit("Could not read the contribution graph (GitHub's page format may have changed).")
    rows = max(r for r, _ in cells) + 1
    cols = max(c for _, c in cells) + 1
    # squares GitHub doesn't draw (days after today) are stored as None
    return [[cells.get((r, c)) for c in range(cols)] for r in range(rows)]


def plan_path(grid, rng):
    """A closed walk through free squares. Coordinates include a 1-square outer lane."""
    rows, cols = len(grid), len(grid[0])
    H, W = rows + 2, cols + 2

    def free(r, c):
        if not (0 <= r < H and 0 <= c < W):
            return False
        if r in (0, H - 1) or c in (0, W - 1):
            return True                      # the lane around the outside
        level = grid[r - 1][c - 1]
        return level is None or level == 0   # undrawn days count as empty

    def neighbours(p):
        r, c = p
        for dr, dc in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            if free(r + dr, c + dc):
                yield (r + dr, c + dc)

    def inside(p):
        return 1 <= p[0] <= rows and 1 <= p[1] <= cols

    def route(src, dst, avoid):
        """Shortest path src->dst (excluding src) that steers clear of the snake's body if it can."""
        for blocked in (avoid, set()):
            prev = {src: None}
            queue = deque([src])
            while queue:
                p = queue.popleft()
                if p == dst:
                    steps = []
                    while p != src:
                        steps.append(p)
                        p = prev[p]
                    return steps[::-1]
                nbrs = list(neighbours(p))
                rng.shuffle(nbrs)                      # random tie-breaks = different wiggles
                for n in nbrs:
                    if n not in prev and n not in blocked:
                        prev[n] = p
                        queue.append(n)
        return []

    def wander(path, steps):
        for _ in range(steps):
            here = path[-1]
            body = set(path[-SNAKE_LEN:])
            options = [n for n in neighbours(here) if n not in body]
            if not options:
                return
            options.sort(key=lambda n: (not inside(n), rng.random()))   # prefer the graph over the lane
            path.append(options[0] if rng.random() < 0.7 else rng.choice(options))

    # checkpoints spread across the graph: out along the top half, back along the bottom half
    bands = 9
    free_inside = [(r, c) for r in range(1, rows + 1) for c in range(1, cols + 1) if free(r, c)]

    def pick(lo, hi, top):
        band = [p for p in free_inside if lo <= p[1] < hi and ((p[0] <= rows // 2 + 1) == top)]
        band = band or [p for p in free_inside if lo <= p[1] < hi]
        return rng.choice(band) if band else None

    edges = [1 + round(i * cols / bands) for i in range(bands + 1)]
    checkpoints = [pick(edges[i], edges[i + 1], True) for i in range(bands)]
    checkpoints += [pick(edges[i], edges[i + 1], False) for i in reversed(range(bands))]

    start = (0, 0)
    path = [start]
    for cp in [c for c in checkpoints if c] + [start]:
        if cp == path[-1]:
            continue
        path += route(path[-1], cp, set(path[-SNAKE_LEN:]))
        if cp != start:
            wander(path, rng.randint(2, 6))
    return path  # path[0] == path[-1] == start


def render(grid, path, theme):
    rows, cols = len(grid), len(grid[0])
    width, height = (cols + 2) * STEP, (rows + 2) * STEP
    colours = THEMES[theme]
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">',
        "<title>A snake roaming around my GitHub contributions</title>",
    ]
    for r in range(rows):
        for c in range(cols):
            level = grid[r][c]
            if level is None:
                continue
            x, y = (c + 1) * STEP + GAP / 2, (r + 1) * STEP + GAP / 2
            out.append(f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="2" fill="{colours["levels"][level]}"/>')

    moves = len(path) - 1
    duration = moves * STEP_SECONDS
    points = " L ".join(f"{c * STEP + STEP / 2} {r * STEP + STEP / 2}" for r, c in path)
    motion = f"M {points}"
    # tail first so the head is drawn on top
    for i in reversed(range(SNAKE_LEN)):
        size = CELL - i * 1.4
        offset = -i * STEP_SECONDS          # each segment trails the one in front by one square
        out.append(
            f'<rect x="{-size / 2}" y="{-size / 2}" width="{size}" height="{size}" rx="{size / 3:.1f}" '
            f'fill="{colours["snake"]}" opacity="{1 - i * 0.12:.2f}">'
            f'<animateMotion dur="{duration:.2f}s" begin="{offset:.2f}s" repeatCount="indefinite" '
            f'path="{html.escape(motion)}"/></rect>'
        )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    user, outdir = sys.argv[1], sys.argv[2]
    grid = fetch_grid(user)
    rng = random.Random(datetime.date.today().isoformat())   # a new route each day
    path = plan_path(grid, rng)
    os.makedirs(outdir, exist_ok=True)
    for theme, name in (("light", "github-snake.svg"), ("dark", "github-snake-dark.svg")):
        with open(os.path.join(outdir, name), "w") as f:
            f.write(render(grid, path, theme))
    print(f"{len(grid[0])} weeks, {len(path) - 1} moves, wrote {outdir}")


if __name__ == "__main__":
    main()
