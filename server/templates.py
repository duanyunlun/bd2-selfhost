# -*- coding: utf-8 -*-
"""返回模板库。

两层来源：
  * data/profile/<Endpoint>.json  —— 旧版录制解码后的响应对象（可改字段后重新编码）
  * data/templates/<Endpoint>.bin —— 真实响应的 **原始 protobuf 字节**（零损耗，直接复用）

S1 阶段优先后者（字节级保真），S2 起对需要改字段的接口用前者。
"""
from __future__ import annotations

import copy
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE_DIR = os.path.join(HERE, "data", "profile")
RAW_DIR = os.path.join(HERE, "data", "templates")


class TemplateStore:
    def __init__(self, profile_dir: str = PROFILE_DIR, raw_dir: str = RAW_DIR):
        self.profile_dir = profile_dir
        self.raw_dir = raw_dir
        self.objects: dict[str, dict] = {}
        self.raw: dict[str, bytes] = {}
        self.load()

    def load(self) -> None:
        self.objects.clear()
        self.raw.clear()
        if os.path.isdir(self.profile_dir):
            for fn in os.listdir(self.profile_dir):
                if not fn.endswith(".json"):
                    continue
                name = fn[:-5]
                try:
                    with open(os.path.join(self.profile_dir, fn), encoding="utf-8") as f:
                        obj = json.load(f)
                    if isinstance(obj, dict) and obj:
                        self.objects[name] = obj
                except Exception:
                    continue
        if os.path.isdir(self.raw_dir):
            for fn in os.listdir(self.raw_dir):
                if not fn.endswith(".bin"):
                    continue
                name = fn[:-4]
                try:
                    with open(os.path.join(self.raw_dir, fn), "rb") as f:
                        self.raw[name] = f.read()
                except Exception:
                    continue

    def reload(self) -> None:
        self.load()

    # ---------------------------------------------------------------- 访问
    def obj(self, name: str, deep: bool = True):
        o = self.objects.get(name)
        return copy.deepcopy(o) if (o is not None and deep) else o

    def raw_bytes(self, name: str):
        return self.raw.get(name)

    def has(self, name: str) -> bool:
        return name in self.objects or name in self.raw

    def names(self):
        return sorted(set(self.objects) | set(self.raw))


templates = TemplateStore()
