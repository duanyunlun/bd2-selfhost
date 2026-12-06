# -*- coding: utf-8 -*-
"""把本机已解密的 gamedata 缓存重新打包成客户端要的 `common-dbdata.bin/.info`。

客户端启动时会拉：
    {GameDataInfo}/{GameDataVersion}/release/common-dbdata.info   ← 一行纯文本，内容是 .bin 字节数
    {GameDataInfo}/{GameDataVersion}/release/common-dbdata.bin    ← 标准 ZIP（Deflate，无额外加密）
解压到 persistentDataPath/Data/t/<SHA1(dbname_v1)>。

我们本机 `%USERPROFILE%\\AppData\\LocalLow\\Gamfs\\BrownDust II\\Data\\t` 里已经有这 89 个加密 DB，
直接原样 zip 即可（客户端用同一套密钥解密）。这样服务端自我完备，不依赖官服 CDN。

用法：python tools/build_gamedata.py [--version 20261204161831]
"""
from __future__ import annotations

import argparse
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SRC = os.path.join(os.path.expanduser("~"), "AppData", "LocalLow", "Gamfs",
                           "BrownDust II", "Data", "t")
OUT_ROOT = os.path.join(HERE, "gamedata")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="20261204161831")
    ap.add_argument("--src", default=DEFAULT_SRC)
    args = ap.parse_args()

    if not os.path.isdir(args.src):
        print(f"找不到 gamedata 缓存：{args.src}")
        sys.exit(2)

    out_dir = os.path.join(OUT_ROOT, args.version, "release")
    os.makedirs(out_dir, exist_ok=True)
    bin_path = os.path.join(out_dir, "common-dbdata.bin")
    info_path = os.path.join(out_dir, "common-dbdata.info")

    files = [f for f in sorted(os.listdir(args.src))
             if os.path.isfile(os.path.join(args.src, f)) and not f.startswith(".")]
    print(f"打包 {len(files)} 个文件 -> {bin_path}")
    with zipfile.ZipFile(bin_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name in files:
            z.write(os.path.join(args.src, name), arcname=name)

    size = os.path.getsize(bin_path)
    with open(info_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"{size}\n")
    print(f"完成：bin={size} B  info={info_path}")


if __name__ == "__main__":
    main()
