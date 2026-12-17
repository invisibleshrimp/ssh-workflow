"""Antialiased outline icons rendered at runtime without extra dependencies.

Icons are described on a 16 x 16 grid as strokes, filled shapes and erase masks.
They are rasterized with analytic coverage, encoded as RGBA PNG and loaded by Tk,
so they keep real transparency on every background and scale with Windows DPI.
"""
from __future__ import annotations

import base64
import math
import struct
import tkinter as tk
import zlib
from pathlib import Path

STROKE = 1.35


def _segment_distance(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    t = 0.0 if length == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length))
    x, y = ax + t * dx - px, ay + t * dy - py
    return math.sqrt(x * x + y * y)


def _inside(px, py, points):
    inside = False
    j = len(points) - 1
    for i in range(len(points)):
        xi, yi = points[i]
        xj, yj = points[j]
        if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _edges(points, closed):
    pairs = list(zip(points, points[1:]))
    if closed:
        pairs.append((points[-1], points[0]))
    return pairs


def rounded_rect(x0, y0, x1, y1, r):
    points = []
    for cx, cy, start in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for step in range(0, 91, 15):
            angle = math.radians(start + step)
            points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    return points


def circle_points(cx, cy, r, steps=28):
    return [(cx + r * math.cos(2 * math.pi * i / steps), cy + r * math.sin(2 * math.pi * i / steps)) for i in range(steps)]


class Shape:
    """One primitive: ('stroke', points, closed, width) | ('fill', points) | ('dot', cx, cy, r) | ('ring', cx, cy, r, w)."""

    def __init__(self, kind, *args):
        self.kind = kind
        self.args = args

    def coverage(self, x, y):
        kind, args = self.kind, self.args
        if kind == "stroke":
            points, closed, width = args
            distance = min(_segment_distance(x, y, *a, *b) for a, b in _edges(points, closed))
            return max(0.0, min(1.0, width / 2 + 0.5 - distance))
        if kind == "fill":
            (points,) = args
            distance = min(_segment_distance(x, y, *a, *b) for a, b in _edges(points, True))
            return max(0.0, min(1.0, 0.5 + distance if _inside(x, y, points) else 0.5 - distance))
        if kind == "dot":
            cx, cy, r = args
            return max(0.0, min(1.0, r + 0.5 - math.hypot(x - cx, y - cy)))
        if kind == "ring":
            cx, cy, r, width = args
            return max(0.0, min(1.0, width / 2 + 0.5 - abs(math.hypot(x - cx, y - cy) - r)))
        raise ValueError(kind)


def stroke(*points, closed=False, width=STROKE):
    return Shape("stroke", [points[i:i + 2] for i in range(0, len(points), 2)], closed, width)


def path(points, *, closed=False, width=STROKE):
    return Shape("stroke", list(points), closed, width)


def fill(points):
    return Shape("fill", list(points))


def dot(cx, cy, r):
    return Shape("dot", cx, cy, r)


def ring(cx, cy, r, width=STROKE):
    return Shape("ring", cx, cy, r, width)


def arc(cx, cy, rx, ry, start, end, steps=18):
    """Points along an ellipse arc; angles in degrees, 0 = right, 90 = down."""
    return [
        (cx + rx * math.cos(math.radians(start + (end - start) * i / steps)),
         cy + ry * math.sin(math.radians(start + (end - start) * i / steps)))
        for i in range(steps + 1)
    ]


def star_points(cx, cy, outer, inner, spikes=5):
    points = []
    for i in range(spikes * 2):
        radius = outer if i % 2 == 0 else inner
        angle = math.radians(-90 + 180 * i / spikes)
        points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return points


# Each icon: list of layers; a layer is (color_key, shapes) or ("erase", shapes).
SHAPES = {
    "search": [("fg", [ring(7, 7, 4.6), stroke(10.4, 10.4, 14, 14)])],
    "add": [("fg", [stroke(8, 3, 8, 13), stroke(3, 8, 13, 8)])],
    "more": [("fg", [dot(3.5, 8, 1.2), dot(8, 8, 1.2), dot(12.5, 8, 1.2)])],
    "close": [("fg", [stroke(4.5, 4.5, 11.5, 11.5), stroke(11.5, 4.5, 4.5, 11.5)])],
    "box": [("fg", [path(rounded_rect(2.5, 2.5, 13.5, 13.5, 2.2), closed=True, width=1.3)])],
    "box_checked": [
        ("fg", [fill(rounded_rect(2, 2, 14, 14, 2.4))]),
        ("fg2", [stroke(4.8, 8.2, 7, 10.4, 11.2, 5.8, width=1.7)]),
    ],
    "box_implied": [
        ("fg", [path(rounded_rect(2.5, 2.5, 13.5, 13.5, 2.2), closed=True, width=1.3)]),
        ("fg2", [stroke(4.8, 8.2, 7, 10.4, 11.2, 5.8, width=1.5)]),
    ],
    "status_dot": [("fg", [dot(8, 8, 3.4)])],
    "status_ring": [("fg", [ring(8, 8, 3, 1.4)])],
    "ctrl": [("fg", [stroke(4, 10.5, 8, 6, 12, 10.5, width=1.5)])],
    "chevron_right": [("fg", [stroke(6.5, 4, 10.5, 8, 6.5, 12)])],
    "chevron_down": [("fg", [stroke(4, 6.5, 8, 10.5, 12, 6.5)])],
    "folder": [("fg", [stroke(1.8, 12.6, 1.8, 3.6, 6.2, 3.6, 7.8, 5.4, 14.2, 5.4, 14.2, 12.6, closed=True)])],
    "folder_open": [("fg", [
        stroke(1.8, 12.6, 1.8, 3.6, 6.2, 3.6, 7.8, 5.4, 12.6, 5.4, 12.6, 7.2),
        stroke(1.8, 12.6, 4, 7.4, 15, 7.4, 12.6, 12.6, closed=True),
    ])],
    "folder_add": [("fg", [
        stroke(8, 12.6, 1.8, 12.6, 1.8, 3.6, 6.2, 3.6, 7.8, 5.4, 14.2, 5.4, 14.2, 8),
        stroke(12, 9.5, 12, 14.5), stroke(9.5, 12, 14.5, 12),
    ])],
    "import": [("fg", [
        stroke(6, 1.8, 13.2, 1.8, 13.2, 14.2, 6, 14.2), stroke(6, 1.8, 6, 4.5), stroke(6, 14.2, 6, 11.5),
        stroke(1.5, 8, 9.5, 8), stroke(7, 5.5, 9.5, 8, 7, 10.5),
    ])],
    "server": [("fg", [
        path(rounded_rect(2, 2.2, 14, 7.2, 1.4), closed=True), path(rounded_rect(2, 8.8, 14, 13.8, 1.4), closed=True),
        dot(4.6, 4.7, 0.9), dot(4.6, 11.3, 0.9),
    ])],
    "book": [("fg", [
        path(rounded_rect(3, 1.8, 13.2, 14.2, 1.6), closed=True), stroke(5.8, 2.2, 5.8, 13.8),
        stroke(8.2, 5.2, 10.9, 5.2), stroke(8.2, 7.8, 10.9, 7.8),
    ])],
    "play": [("fg", [fill([(4.5, 2.8), (13, 8), (4.5, 13.2)])])],
    "play_outline": [("fg", [stroke(4.8, 3, 12.6, 8, 4.8, 13, closed=True)])],
    "stop": [("fg", [fill(rounded_rect(3.5, 3.5, 12.5, 12.5, 1.6))])],
    "suite": [("fg", [
        stroke(1.8, 4.2, 3.3, 5.7, 5.8, 2.8), stroke(8, 4.4, 14.2, 4.4),
        stroke(1.8, 10.2, 3.3, 11.7, 5.8, 8.8), stroke(8, 10.4, 14.2, 10.4),
    ])],
    "copy": [("fg", [
        path(rounded_rect(5.2, 5.2, 14, 14, 1.4), closed=True),
        stroke(10.8, 5.2, 10.8, 3.4, 10.4, 2, 9.4, 2, 3.4, 2, 2, 3.2, 2, 9.4, 2.6, 10.8, 5.2, 10.8),
    ])],
    "terminal": [("fg", [
        path(rounded_rect(1.6, 2.4, 14.4, 13.6, 1.6), closed=True),
        stroke(4.4, 6, 6.6, 8, 4.4, 10), stroke(8, 10.2, 11.4, 10.2),
    ])],
    "check": [("fg", [stroke(3.2, 8.4, 6.4, 11.4, 12.8, 4.6, width=1.6)])],
    "cross": [("fg", [stroke(4.4, 4.4, 11.6, 11.6, width=1.6), stroke(11.6, 4.4, 4.4, 11.6, width=1.6)])],
    "warning": [("fg", [
        stroke(8, 2.2, 14.4, 13.4, 1.6, 13.4, closed=True), stroke(8, 6.4, 8, 9.4), dot(8, 11.4, 0.85),
    ])],
    "help": [("fg", [ring(8, 8, 6), stroke(6.1, 6.1, 6.6, 5.2, 7.5, 4.8, 8.6, 4.8,
                                              9.6, 5.3, 9.9, 6.4, 9.5, 7.2, 8, 8.4, 8, 9), dot(8, 11.1, .8)])],
    "info": [("fg", [ring(8, 8, 6), stroke(8, 7.4, 8, 11.2), dot(8, 5.1, 0.85)])],
    "edit": [("fg", [stroke(2.6, 13.4, 3.2, 10.6, 11, 2.8, 13.2, 5, 5.4, 12.8, closed=True), stroke(9.4, 4.4, 11.6, 6.6)])],
    "key": [("fg", [ring(4.8, 8, 2.9), stroke(7.7, 8, 14.2, 8), stroke(11.6, 8, 11.6, 10.6), stroke(14, 8, 14, 9.8)])],
    "rule": [("fg", [stroke(2, 4.5, 14, 4.5), stroke(2, 8, 10, 8), stroke(2, 11.5, 7, 11.5)])],
    # --- Interface icons drawn the same way as the rest (used by menus) ---
    "trash": [("fg", [
        stroke(2.4, 4.2, 13.6, 4.2), stroke(6, 4.2, 6.4, 2.2, 9.6, 2.2, 10, 4.2),
        stroke(3.8, 4.2, 4.7, 14, 11.3, 14, 12.2, 4.2), stroke(6.8, 6.8, 6.8, 11.6), stroke(9.2, 6.8, 9.2, 11.6),
    ])],
    "clipboard": [("fg", [
        path(rounded_rect(3, 3, 13, 14.5, 1.4), closed=True), path(rounded_rect(5.7, 1.5, 10.3, 4.4, 0.8), closed=True),
        stroke(5.8, 8, 10.2, 8), stroke(5.8, 10.8, 10.2, 10.8),
    ])],
    "arrow_up": [("fg", [stroke(8, 13.5, 8, 2.8), stroke(3.8, 7, 8, 2.8, 12.2, 7)])],
    "arrow_down": [("fg", [stroke(8, 2.5, 8, 13.2), stroke(3.8, 9, 8, 13.2, 12.2, 9)])],
    "stop_outline": [("fg", [path(rounded_rect(3.2, 3.2, 12.8, 12.8, 1.8), closed=True)])],

    # --- Icons the user can choose for servers, folders, workbooks and quick actions ---
    "database": [("fg", [
        path(arc(8, 4, 5.6, 2, 0, 360, 28), closed=True), stroke(2.4, 4, 2.4, 12), stroke(13.6, 4, 13.6, 12),
        path(arc(8, 12, 5.6, 2, 0, 180)), path(arc(8, 8, 5.6, 2, 0, 180)),
    ])],
    "globe": [("fg", [ring(8, 8, 6.2), path(arc(8, 8, 2.6, 6.2, 0, 360, 28), closed=True), stroke(1.8, 8, 14.2, 8)])],
    "cloud": [("fg", [path(
        arc(11.8, 9.9, 2.7, 2.7, 90, -60) + arc(7.8, 7.8, 3.7, 3.7, -20, -165) + arc(4.2, 10.1, 2.5, 2.5, -110, -270),
        closed=True,
    )])],
    "shield": [("fg", [path([
        (8, 1.8), (13.4, 3.8), (13.2, 8.4), (11.6, 11.5), (8, 14.3), (4.4, 11.5), (2.8, 8.4), (2.6, 3.8),
    ], closed=True), stroke(5.6, 8.2, 7.4, 10, 10.6, 6.4)])],
    "lock": [("fg", [
        path(rounded_rect(3, 7, 13, 14.2, 1.6), closed=True),
        path([(5.2, 7)] + arc(8, 5.2, 2.8, 2.8, 180, 360) + [(10.8, 7)]), dot(8, 10.4, 1),
    ])],
    "cpu": [("fg", [
        path(rounded_rect(4, 4, 12, 12, 1.4), closed=True), path(rounded_rect(6.4, 6.4, 9.6, 9.6, 0.6), closed=True),
        stroke(6, 1.8, 6, 4), stroke(10, 1.8, 10, 4), stroke(6, 12, 6, 14.2), stroke(10, 12, 10, 14.2),
        stroke(1.8, 6, 4, 6), stroke(1.8, 10, 4, 10), stroke(12, 6, 14.2, 6), stroke(12, 10, 14.2, 10),
    ])],
    "network": [("fg", [
        ring(8, 3.6, 1.9), ring(3.4, 12.4, 1.9), ring(12.6, 12.4, 1.9),
        stroke(8, 5.5, 8, 8.4), stroke(8, 8.4, 4.6, 10.9), stroke(8, 8.4, 11.4, 10.9),
    ])],
    "package": [("fg", [
        path([(8, 1.8), (14, 4.8), (14, 11.2), (8, 14.2), (2, 11.2), (2, 4.8)], closed=True),
        stroke(2, 4.8, 8, 7.8, 14, 4.8), stroke(8, 7.8, 8, 14.2), stroke(5, 3.3, 11, 6.3),
    ])],
    "layers": [("fg", [
        path([(8, 2.2), (14, 5.3), (8, 8.4), (2, 5.3)], closed=True),
        stroke(2, 8.3, 8, 11.4, 14, 8.3), stroke(2, 11.1, 8, 14.2, 14, 11.1),
    ])],
    "monitor": [("fg", [
        path(rounded_rect(1.8, 2.4, 14.2, 11, 1.4), closed=True), stroke(8, 11, 8, 13.6), stroke(5, 13.8, 11, 13.8),
    ])],
    "star": [("fg", [path(star_points(8, 8.6, 6.4, 2.7), closed=True)])],
    "flag": [("fg", [
        stroke(3.4, 14.4, 3.4, 1.8), path([(3.4, 2.6), (12.6, 2.6), (10.6, 5.5), (12.6, 8.4), (3.4, 8.4)], closed=True),
    ])],
    "bolt": [("fg", [path([
        (9.2, 1.6), (3.4, 9.2), (7.7, 9.2), (6.8, 14.4), (12.6, 6.8), (8.3, 6.8),
    ], closed=True)])],
    "wrench": [("fg", [
        stroke(2.6, 13.4, 8.6, 7.4, width=2.4), path(arc(10.9, 5.1, 3.4, 3.4, 5, 265)),
    ])],
    "chart": [("fg", [
        stroke(2, 14, 14, 14), stroke(4.6, 13, 4.6, 9, width=2.2), stroke(8, 13, 8, 4.6, width=2.2),
        stroke(11.4, 13, 11.4, 7, width=2.2),
    ])],
    "bell": [("fg", [
        path([(3.8, 11.4)] + arc(8, 7.2, 4.2, 4.6, 180, 360) + [(12.2, 11.4), (13.6, 12.4), (2.4, 12.4)], closed=True),
        dot(8, 14, 1),
    ])],
    "user": [("fg", [ring(8, 5.2, 2.8), path(arc(8, 14.6, 5.2, 5, 180, 360))])],
    "home": [("fg", [
        stroke(1.8, 7.8, 8, 2.2, 14.2, 7.8), stroke(3.6, 6.4, 3.6, 13.8, 12.4, 13.8, 12.4, 6.4),
        stroke(6.8, 13.8, 6.8, 10, 9.2, 10, 9.2, 13.8),
    ])],
    "building": [("fg", [
        path(rounded_rect(3, 1.8, 13, 14.2, 1.2), closed=True), dot(6, 5, 0.8), dot(10, 5, 0.8), dot(6, 8, 0.8),
        dot(10, 8, 0.8), stroke(6.8, 14.2, 6.8, 11.4, 9.2, 11.4, 9.2, 14.2),
    ])],
    "mail": [("fg", [path(rounded_rect(1.8, 3.4, 14.2, 12.6, 1.5), closed=True), stroke(2.4, 4.4, 8, 8.8, 13.6, 4.4)])],
    "heart": [("fg", [path(
        [(8, 13.9)] + arc(5.4, 6.3, 2.9, 2.9, 135, 315) + arc(10.6, 6.3, 2.9, 2.9, 225, 405),
        closed=True,
    )])],
    "router": [("fg", [
        path(rounded_rect(1.8, 8.6, 14.2, 13.6, 1.4), closed=True), dot(4.6, 11.1, 0.8), dot(7, 11.1, 0.8),
        stroke(11, 8.6, 12.6, 3), stroke(5, 8.6, 3.4, 3),
    ])],
    "wifi": [("fg", [
        path(arc(8, 12.6, 6.6, 6.6, 220, 320)), path(arc(8, 12.6, 4.2, 4.2, 220, 320)), dot(8, 12.4, 1.1),
    ])],
    "harddrive": [("fg", [
        path(rounded_rect(1.8, 4.2, 14.2, 11.8, 1.6), closed=True), stroke(1.8, 8.6, 14.2, 8.6),
        dot(11.4, 10.2, 0.8), dot(9.2, 10.2, 0.8),
    ])],
    "archive": [("fg", [
        path(rounded_rect(1.8, 2.4, 14.2, 5.8, 1), closed=True), stroke(2.8, 5.8, 2.8, 13.8, 13.2, 13.8, 13.2, 5.8),
        stroke(6.2, 8.6, 9.8, 8.6),
    ])],
    "calendar": [("fg", [
        path(rounded_rect(2, 3.2, 14, 14.2, 1.6), closed=True), stroke(2, 6.8, 14, 6.8), stroke(5.4, 1.8, 5.4, 4.4),
        stroke(10.6, 1.8, 10.6, 4.4), dot(5.4, 9.6, 0.75), dot(8, 9.6, 0.75), dot(10.6, 9.6, 0.75), dot(5.4, 12, 0.75),
    ])],
    "clock": [("fg", [ring(8, 8, 6.2), stroke(8, 4.6, 8, 8, 10.6, 9.6)])],
    "tag": [("fg", [
        path([(2, 2), (8.2, 2), (14.2, 8), (8, 14.2), (2, 8.2)], closed=True), dot(5.2, 5.2, 1),
    ])],
    "bookmark": [("fg", [path([(4, 1.8), (12, 1.8), (12, 14.2), (8, 11.2), (4, 14.2)], closed=True)])],
    "cog": [("fg", [
        ring(8, 8, 2.2), path(star_points(8, 8, 6.4, 4.9, 8), closed=True),
    ])],
    "code": [("fg", [stroke(5.4, 4, 1.6, 8, 5.4, 12), stroke(10.6, 4, 14.4, 8, 10.6, 12), stroke(9.2, 3, 6.8, 13)])],
    "bug": [("fg", [
        path(arc(8, 9.4, 3.6, 4.6, 0, 360, 28), closed=True), stroke(8, 5.6, 8, 13.6), ring(8, 4, 1.6),
        stroke(4.4, 8, 1.8, 6.8), stroke(11.6, 8, 14.2, 6.8), stroke(4.4, 11, 1.8, 12.2), stroke(11.6, 11, 14.2, 12.2),
    ])],
    "rocket": [("fg", [
        path([(8, 1.6), (10.8, 5), (10.8, 10.6), (5.2, 10.6), (5.2, 5)], closed=True), ring(8, 6.6, 1.1, 1.1),
        stroke(5.2, 8.4, 3, 11, 5.2, 11.6), stroke(10.8, 8.4, 13, 11, 10.8, 11.6), stroke(7, 12.6, 8, 14.6, 9, 12.6),
    ])],
    "link": [("fg", [
        path(rounded_rect(1.6, 5.4, 8.8, 10.6, 2.6), closed=True), path(rounded_rect(7.2, 5.4, 14.4, 10.6, 2.6), closed=True),
    ])],
    "pin": [("fg", [
        path([(8, 14.6)] + arc(8, 6.4, 4.6, 4.6, 145, 395), closed=True), ring(8, 6.4, 1.6),
    ])],
    "factory": [("fg", [
        stroke(1.8, 14, 1.8, 6.4, 5.6, 8.8, 5.6, 6.4, 9.4, 8.8, 9.4, 6.4, 14.2, 9.2, 14.2, 14, closed=True),
        stroke(11.6, 7.8, 11.6, 2, 13.4, 2, 13.4, 8.8),
    ])],
    "truck": [("fg", [
        stroke(1.6, 11.6, 1.6, 4, 10, 4, 10, 11.6), stroke(10, 6.6, 12.8, 6.6, 14.4, 9, 14.4, 11.6),
        ring(4.6, 12.2, 1.4), ring(11.8, 12.2, 1.4), stroke(6, 11.6, 10.4, 11.6),
    ])],
    "lightbulb": [("fg", [
        path([(6, 11)] + arc(8, 6.2, 4.4, 4.4, 150, 390) + [(10, 11)], closed=True), stroke(6.2, 13, 9.8, 13),
        stroke(6.8, 14.8, 9.2, 14.8),
    ])],
    "eye": [("fg", [
        path(arc(8, 12.6, 7, 7.6, 205, 335) + arc(8, 3.4, 7, 7.6, 25, 155), closed=True), ring(8, 8, 2.2),
    ])],
    "fire": [("fg", [path(
        [(8, 1.6), (11.6, 6.6), (12.4, 9.6)] + arc(8, 10.4, 4.4, 4, 0, 180)[1:] + [(4.2, 7.6), (6.2, 9.2)],
        closed=True,
    )])],
    "printer": [("fg", [
        stroke(4.4, 5.8, 4.4, 1.8, 11.6, 1.8, 11.6, 5.8), path(rounded_rect(1.8, 5.8, 14.2, 11.6, 1.4), closed=True),
        path(rounded_rect(4.4, 9.4, 11.6, 14.4, 0.6), closed=True),
    ])],
    "phone": [("fg", [path(rounded_rect(4, 1.6, 12, 14.4, 1.8), closed=True), stroke(7, 12, 9, 12)])],
    "plug": [("fg", [
        stroke(5.6, 1.8, 5.6, 5), stroke(10.4, 1.8, 10.4, 5),
        path([(3.4, 5), (12.6, 5), (12.6, 7.6)] + arc(8, 7.6, 4.6, 4, 0, 180) + [(3.4, 7.6)], closed=True),
        stroke(8, 11.6, 8, 14.4),
    ])],
    "external": [("fg", [
        stroke(9.5, 2.5, 13.5, 2.5, 13.5, 6.5), stroke(13.5, 2.5, 7.5, 8.5),
        stroke(11.5, 9.5, 11.5, 13.5, 2.5, 13.5, 2.5, 4.5, 6.5, 4.5),
    ])],
}

# Badges drawn on top of a base icon after erasing a gap so they read on any background.
BADGES = {
    "dot": lambda: ([dot(12.2, 12.2, 4.4)], [dot(12.2, 12.2, 3.0)]),
    "ring": lambda: ([dot(12.2, 12.2, 4.4)], [ring(12.2, 12.2, 2.4, 1.4)]),
}


def _rasterize(layers, size, scale, pad=(0, 0), base=None):
    left, right = pad
    pixels = [[(0, 0, 0, 0.0)] * (size + left + right) for _ in range(size)]
    if base is not None:
        # A picture (badge or the user's own image) under any vector layers such as a status dot.
        for y, row in enumerate(base):
            pixels[y][left:left + size] = row
    for color, shapes in layers:
        for y in range(size):
            gy = (y + 0.5) / scale
            row = pixels[y]
            for x in range(left, left + size):
                gx = (x - left + 0.5) / scale
                cover = 0.0
                for shape in shapes:
                    cover = max(cover, shape.coverage(gx, gy))
                    if cover >= 1:
                        break
                if cover <= 0:
                    continue
                r, g, b, a = row[x]
                if color == "erase":
                    row[x] = (r, g, b, a * (1 - cover))
                    continue
                cr, cg, cb = color
                out = cover + a * (1 - cover)
                if out <= 0:
                    continue
                row[x] = (
                    (cr * cover + r * a * (1 - cover)) / out,
                    (cg * cover + g * a * (1 - cover)) / out,
                    (cb * cover + b * a * (1 - cover)) / out,
                    out,
                )
    return pixels


def _png(pixels):
    size_y, size_x = len(pixels), len(pixels[0])
    raw = bytearray()
    for row in pixels:
        raw.append(0)
        for r, g, b, a in row:
            raw.extend((round(r), round(g), round(b), round(a * 255)))

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", size_x, size_y, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")


def _rgb(value):
    return tuple(bytes.fromhex(value[1:]))


def ui_scale(root):
    return max(1.0, root.winfo_fpixels("1i") / 96)


# Folder for icons the user picked from files (set by the app at start).
USER_ICON_DIR = Path(".")


def set_user_icon_dir(folder):
    global USER_ICON_DIR
    USER_ICON_DIR = Path(folder)


def user_icon_dir():
    return USER_ICON_DIR


def is_picture(name):
    return name.startswith("file:")


class IconSet:
    """Cache of rendered icons keyed by (name, color, badge, badge_color, size)."""

    def __init__(self, root, base=16):
        self.root = root
        self.scale = ui_scale(root)
        self.size = max(base, round(base * self.scale))
        self.cache = {}
        self.sources = {}

    def get(self, name, color, *, badge=None, badge_color=None, size=None, pad=(0, 0), second=None):
        """Render an icon; ``pad`` adds transparent pixels left/right (for text spacing in lists)."""
        size = size or self.size
        key = (name, color, badge, badge_color, size, pad, second)
        image = self.cache.get(key)
        if image is None:
            base = self.picture(name, size) if is_picture(name) else None
            if is_picture(name) and base is None:
                name, color = "warning", "#7d8590"  # The image file is missing or unreadable.
            layers = [] if base is not None else [
                (_rgb(color if key == "fg" else second or color), shapes) for key, shapes in SHAPES[name]]
            if badge:
                erase, marks = BADGES[badge]()
                layers.append(("erase", erase))
                layers.append((_rgb(badge_color or color), marks))
            data = base64.b64encode(_png(_rasterize(layers, size, size / 16, pad, base)))
            image = self.cache[key] = tk.PhotoImage(master=self.root, data=data, format="png")
        return image

    def picture(self, name, size):
        """Pixels for the user's own image ("file:abc.png"), or None when it is missing or unreadable."""
        import raster

        if name not in self.sources:
            try:
                # Trimmed, so pictures saved with empty edges are as large as the others.
                self.sources[name] = raster.trim(*raster.decode(USER_ICON_DIR / name[5:]))
            except (KeyError, OSError, ValueError, TypeError):
                self.sources[name] = None
        source = self.sources[name]
        # The same small inset as the drawn icons, so pictures and icons look equally large.
        return raster.fit(*source, size, margin=max(0, round(size / 16))) if source else None

    def forget(self, name):
        """Drop cached images of a picture that was deleted."""
        self.sources.pop(name, None)
        for key in [key for key in self.cache if key[0] == name]:
            del self.cache[key]

    def blank(self, width=None, height=None):
        key = ("blank", width, height)
        if key not in self.cache:
            self.cache[key] = tk.PhotoImage(master=self.root, width=width or self.size, height=height or self.size)
        return self.cache[key]


def icon_set(root):
    icons = getattr(root, "_ssh_icon_set", None)
    if icons is None:
        icons = root._ssh_icon_set = IconSet(root)
    return icons
