# -*- coding: utf-8 -*-
"""统一应用版本号与 GitHub Release 元数据。"""
from __future__ import annotations

import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(HERE)
VERSION_FILE = os.path.join(ROOT_DIR, "VERSION")

DEFAULT_VERSION = "1.1.10"
GITHUB_REPO = "duanyunlun/bd2-selfhost"
RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases"
LATEST_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
LATEST_WEB_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"


def read_app_version() -> str:
    try:
        if os.path.isfile(VERSION_FILE):
            with open(VERSION_FILE, "r", encoding="utf-8-sig") as f:
                raw = f.read().strip()
            norm = normalize_version(raw)
            if norm:
                return norm
    except Exception:
        pass
    return DEFAULT_VERSION


def normalize_version(tag: str) -> str:
    s = str(tag or "").strip()
    if s.lower().startswith("v"):
        s = s[1:].strip()
    return s


def parse_version(tag: str) -> tuple[int, ...]:
    s = normalize_version(tag)
    if not s:
        return ()
    core = re.split(r"[-+]", s, maxsplit=1)[0]
    nums: list[int] = []
    for part in core.split("."):
        m = re.match(r"^(\d+)", part.strip())
        if not m:
            break
        nums.append(int(m.group(1)))
    return tuple(nums)


def is_newer(latest: str, current: str) -> bool:
    lv = parse_version(latest)
    cv = parse_version(current)
    if not lv or not cv:
        return False
    n = max(len(lv), len(cv))
    lv_pad = lv + (0,) * (n - len(lv))
    cv_pad = cv + (0,) * (n - len(cv))
    return lv_pad > cv_pad


APP_VERSION = read_app_version()
