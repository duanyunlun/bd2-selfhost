# -*- coding: utf-8 -*-
"""server2 配置：config/server.json + 内置默认值（点号路径读取）。"""
from __future__ import annotations

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.environ.get("BD2_SERVER_CONFIG") or os.path.join(HERE, "config", "server.json")

DEFAULTS = {
    "server": {
        "host": "0.0.0.0",
        "port": 8443,
        "tls": False,
        "cert": "cert/server.pem",
        "key": "cert/server.key",
        "region": 1,
        "chat_address": "127.0.0.1:9900",
    },
    "public": {
        # 客户端看到的游戏服地址（ServerInfo.GameServerInfo），必须以 / 结尾
        "base_url": "https://127.0.0.1:8443/",
        "cdn_url": "",            # 空 = 用 base_url + cdn/ServerData
        "gamedata_url": "",       # 空 = 用 base_url + gamedata
    },
    "cdn": {
        "version": "20261202213817",
        "version_sd": "20261202213817",
        "sound_version": "20261202213817",
        "sound_version_sd": "20261202213817",
        "resolution": "HD",
        "gamedata_version": "20261204161831",
        "root_dir": "cdn",
        "gamedata_root_dir": "gamedata",
    },
    "market": {
        "type": 6,                 # Windows 客户端实测上报 6
        "client_version": "2.40.16",
        "language": 5,
        "country": "CN",
    },
    "auth": {
        # 单机：LoginUser 永远成功，固定本地账号（不校验令牌/密码/设备）
        "auto_join": True,
        "owner_index": 32000001,
        "user_id": "Guest_32000001",
        "nickname": "",
        "user_key": "0123456789abcdef0123456789abcdef",
        "session": "",             # 空 = 随机
        "needs_age_verification": False,
        "multi_account": False,
        "default_admin_password": "admin123",
    },
    "state": {
        # template = 状态没动就回官方字节（保底）
        # hybrid   = 已实现端点动态生成，未实现回模板（默认，过渡态）
        # fresh    = 全部走动态生成，生成失败才回模板并记缺口
        "mode": "hybrid",
        "fresh": {
            # 初始角色固定用官方 JoinUser 的 5 人（starter.py），这里只放货币/等级
            "gold": 0,
            "jewelry": 0,
            "level": 1,
        },
    },
    "gacha": {
        "enabled": False,          # False = 空卡池 + GachaBuy 静默失败（单机不需要抽卡）
    },
    "shop": {
        "enabled": False,          # False = 空商品列表（隐藏商店入口）
    },
    "admin": {
        "enabled": True,
        "host": "127.0.0.1",
        "port": 8899,              # 本地网页控制台 http://127.0.0.1:8899/admin
    },
    "tcp_gateway": {
        "enabled": True,
        "host": "0.0.0.0",
        "port": 9900,
    },
    "notice": {
        "mode": "template",        # empty | template（template = 用官方公告样本）
    },
    "battle": {
        "random_seed": 123456789,
    },
    "logging": {
        "dir": "logs",
        "record_bodies": True,
    },
    "update_check": {
        "enabled": True,
        "repo": "duanyunlun/bd2-selfhost",
        "cache_ttl_seconds": 1800,
        "timeout_seconds": 3.0,
    },
}


def _deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class Config:
    def __init__(self, path: str | None = None):
        self._explicit_path = path is not None
        self.path = path or os.environ.get("BD2_SERVER_CONFIG") or CONFIG_PATH
        self.data = _deep_merge(DEFAULTS, self._read())

    def _read(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}
        except Exception as e:  # 配置写坏了也别让服务起不来
            print(f"[config] 读取失败({e})，使用默认值")
            return {}

    def reload(self, path: str | None = None) -> None:
        if path is not None:
            self._explicit_path = True
            self.path = path
        elif not self._explicit_path:
            self.path = os.environ.get("BD2_SERVER_CONFIG") or CONFIG_PATH
        self.data = _deep_merge(DEFAULTS, self._read())

    def get(self, dotted: str, default=None):
        node = self.data
        for k in dotted.split("."):
            if not isinstance(node, dict) or k not in node:
                return default
            node = node[k]
        return node

    def abs_path(self, dotted: str) -> str:
        if dotted == "logging.dir":
            env_logs = os.environ.get("BD2_LOGS_DIR")
            if env_logs:
                return os.path.abspath(env_logs)
        p = str(self.get(dotted) or "")
        return p if os.path.isabs(p) else os.path.join(HERE, p)


config = Config()


def state_mode() -> str:
    """读取 state.mode（hybrid | fresh | template），避免 domain 层反向依赖 dispatch。"""
    m = str(config.get("state.mode", "hybrid") or "hybrid").lower()
    return m if m in ("template", "hybrid", "fresh") else "hybrid"
