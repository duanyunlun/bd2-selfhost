# -*- coding: utf-8 -*-
"""动态覆盖率记录：每个端点的响应到底来自"动态生成"还是"官方模板"。

* 服务端每次响应都调用 `coverage.hit(endpoint, kind)`；
* 记录落盘到 `state/coverage.json`，`tools/report_coverage.py` 据此生成
  `docs/DYNAMIC_COVERAGE.md`；
* `kind`：
    - dynamic : 有 handler 且按状态生成
    - template: 回官方 protobuf 字节
    - empty   : 只能回 schema 默认空结构
    - error   : 生成失败（异常兜底）
"""
from __future__ import annotations

import json
import os
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.environ.get("BD2_COVERAGE_PATH") or os.path.join(HERE, "state", "coverage.json")


class Coverage:
    def __init__(self, path: str | None = None):
        self._explicit_path = path is not None
        self.path = path or os.environ.get("BD2_COVERAGE_PATH") or PATH
        self.lock = threading.Lock()
        self.data: dict[str, dict] = {}
        self._last_save = 0.0
        self._loaded = False

    def _current_path(self) -> str:
        if self._explicit_path:
            return self.path
        return os.environ.get("BD2_COVERAGE_PATH") or self.path

    def reset(self, path: str | None = None) -> None:
        with self.lock:
            if path is not None:
                self._explicit_path = True
                self.path = path
            else:
                self._explicit_path = False
                self.path = os.environ.get("BD2_COVERAGE_PATH") or os.path.join(HERE, "state", "coverage.json")
            self.data = {}
            self._last_save = 0.0
            self._loaded = False

    def _ensure_loaded(self) -> None:
        if not self._loaded:
            self.load()

    # ---------------------------------------------------------------- io
    def load(self) -> None:
        p = self._current_path()
        try:
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
            if isinstance(doc, dict):
                self.data = doc.get("endpoints", {})
        except FileNotFoundError:
            pass
        except Exception as e:
            print(f"[coverage] 读取失败: {e}")
        self._loaded = True

    def save(self, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._last_save < 0.5:
            return
        self._last_save = now
        p = self._current_path()
        try:
            os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
            tmp = f"{p}.tmp.{os.getpid()}.{threading.get_ident()}"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"updated": int(now), "endpoints": self.data}, f,
                          ensure_ascii=False, indent=1)
            os.replace(tmp, p)
        except Exception as e:
            print(f"[coverage] 写入失败: {e}")

    # ---------------------------------------------------------------- 记录
    def hit(self, endpoint: str, kind: str) -> None:
        with self.lock:
            self._ensure_loaded()
            rec = self.data.setdefault(endpoint, {"dynamic": 0, "template": 0,
                                                  "empty": 0, "error": 0, "gap": 0,
                                                  "last": 0})
            rec[kind] = int(rec.get(kind, 0)) + 1
            rec["last"] = int(time.time())
        self.save(force=(kind in ("gap", "error")))

    def source_of(self, endpoint: str) -> str:
        with self.lock:
            self._ensure_loaded()
            rec = self.data.get(endpoint) or {}
        counts = {k: int(rec.get(k, 0)) for k in ("dynamic", "template", "empty", "error")}
        if not any(counts.values()):
            return "-"
        return max(counts, key=counts.get)

    def snapshot(self) -> dict:
        with self.lock:
            self._ensure_loaded()
            return json.loads(json.dumps(self.data))


coverage = Coverage()
