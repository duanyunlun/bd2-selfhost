# -*- coding: utf-8 -*-
"""非阻塞 GitHub Release 版本检测与内存缓存（支持离线静默降级）。"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

import version
from config import config

_LOCK = threading.Lock()
_CACHE: dict | None = None
_CACHE_TS: float = 0.0
_CACHE_OK: bool = False
_WARM_STARTED: bool = False


def _repo_urls(repo: str) -> tuple[str, str, str]:
    r = (repo or version.GITHUB_REPO).strip().strip("/")
    if "/" not in r:
        r = version.GITHUB_REPO
    return (
        f"https://github.com/{r}/releases",
        f"https://api.github.com/repos/{r}/releases/latest",
        f"https://github.com/{r}/releases/latest",
    )


def _clean_summary(body: str, limit: int = 140) -> str:
    skip_prefixes = (
        "本项目",
        "合规与免费防倒卖声明",
        "仅限个人",
        "更新内容",
        "下载说明",
        "SHA-256",
        "---",
        "|",
        "```",
    )
    for line in str(body or "").splitlines():
        txt = re.sub(r"^[#>*`\-\s]+", "", line).strip()
        if not txt or any(txt.startswith(sp) for sp in skip_prefixes):
            continue
        if re.match(r"^v?\d+\.\d+\.\d+\s*更新内容$", txt):
            continue
        txt = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", txt)
        txt = txt.replace("**", "").replace("`", "").strip()
        if len(txt) > limit:
            txt = txt[: limit - 1].rstrip() + "…"
        return txt
    return ""


def _default_asset_urls(releases_url: str, tag: str) -> tuple[str, str]:
    t = str(tag or "").strip()
    if not t:
        return "", ""
    base = f"{releases_url.rstrip('/')}/download/{t}"
    return (
        f"{base}/BD2SelfHost-{t}-Update.zip",
        f"{base}/SHA256SUMS.txt",
    )


def _fetch_via_api(api_url: str, releases_url: str, timeout: float, current: str) -> dict:
    req = urllib.request.Request(
        api_url,
        headers={
            "User-Agent": f"BD2SelfHost/{current}",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    tag = str(data.get("tag_name") or "").strip()
    if not tag:
        raise ValueError("GitHub API missing tag_name")
    def_zip, def_sums = _default_asset_urls(releases_url, tag)
    upd_zip_url = ""
    sums_url = ""
    for asset in (data.get("assets") or []):
        if not isinstance(asset, dict):
            continue
        aname = str(asset.get("name") or "").strip()
        dl = str(asset.get("browser_download_url") or "").strip()
        if not aname or not dl:
            continue
        low = aname.lower()
        if low.endswith("-update.zip"):
            upd_zip_url = dl
        elif low == "sha256sums.txt":
            sums_url = dl
    return {
        "latest_version": version.normalize_version(tag),
        "latest_tag": tag,
        "release_title": str(data.get("name") or tag).strip(),
        "release_url": str(data.get("html_url") or "").strip(),
        "update_zip_url": upd_zip_url or def_zip,
        "sha256sums_url": sums_url or def_sums,
        "summary": _clean_summary(str(data.get("body") or "")),
    }


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _fetch_via_web_redirect(web_latest_url: str, releases_url: str, timeout: float, current: str) -> dict:
    opener = urllib.request.build_opener(_NoRedirect())
    req = urllib.request.Request(
        web_latest_url,
        headers={"User-Agent": f"BD2SelfHost/{current}"},
    )
    loc = ""
    try:
        with opener.open(req, timeout=timeout) as resp:
            loc = str(resp.geturl() or "")
    except urllib.error.HTTPError as e:
        if 300 <= int(e.code) < 400:
            loc = str(e.headers.get("Location") or "")
        else:
            raise
    m = re.search(r"/releases/tag/([^/?#]+)", loc)
    if not m:
        raise ValueError(f"Unexpected latest redirect location: {loc!r}")
    tag = m.group(1).strip()
    def_zip, def_sums = _default_asset_urls(releases_url, tag)
    return {
        "latest_version": version.normalize_version(tag),
        "latest_tag": tag,
        "release_title": tag,
        "release_url": f"{releases_url}/tag/{tag}",
        "update_zip_url": def_zip,
        "sha256sums_url": def_sums,
        "summary": "",
    }


def _build_payload(
    *,
    enabled: bool,
    checked: bool,
    current: str,
    latest: str = "",
    latest_tag: str = "",
    title: str = "",
    url: str = "",
    update_zip_url: str = "",
    sha256sums_url: str = "",
    summary: str = "",
    error: str = "",
) -> dict:
    has_update = bool(enabled and checked and latest and version.is_newer(latest, current))
    if latest_tag and (not update_zip_url or not sha256sums_url) and "/releases" in url:
        rel_base = url.split("/releases", 1)[0] + "/releases"
        def_zip, def_sums = _default_asset_urls(rel_base, latest_tag)
        if not update_zip_url:
            update_zip_url = def_zip
        if not sha256sums_url:
            sha256sums_url = def_sums
    return {
        "ok": True,
        "enabled": enabled,
        "checked": checked,
        "has_update": has_update,
        "current_version": current,
        "latest_version": latest,
        "latest_tag": latest_tag,
        "release_title": title,
        "release_url": url,
        "update_zip_url": update_zip_url,
        "sha256sums_url": sha256sums_url,
        "summary": summary,
        "error": error,
    }


def check_github_update(force: bool = False) -> dict:
    global _CACHE, _CACHE_TS, _CACHE_OK

    current = version.read_app_version()
    repo = str(config.get("update_check.repo", version.GITHUB_REPO) or version.GITHUB_REPO)
    releases_url, api_url, web_latest_url = _repo_urls(repo)
    enabled = bool(config.get("update_check.enabled", True))
    if not enabled:
        return _build_payload(
            enabled=False,
            checked=False,
            current=current,
            url=releases_url,
        )

    mock_latest = str(
        os.environ.get("BD2_MOCK_LATEST_VERSION")
        or config.get("update_check.mock_latest", "")
        or ""
    ).strip()
    if mock_latest:
        norm = version.normalize_version(mock_latest)
        tag = mock_latest if mock_latest.lower().startswith("v") else f"v{norm}"
        return _build_payload(
            enabled=True,
            checked=True,
            current=current,
            latest=norm,
            latest_tag=tag,
            title=f"{tag} 测试更新版本",
            url=f"{releases_url}/tag/{tag}",
            summary="自动化测试模拟的新版本发布说明",
        )

    ttl = float(config.get("update_check.cache_ttl_seconds", 1800) or 1800)
    timeout = float(config.get("update_check.timeout_seconds", 3.0) or 3.0)
    timeout = max(0.5, min(timeout, 10.0))
    now = time.monotonic()

    with _LOCK:
        if not force and _CACHE is not None:
            age = now - _CACHE_TS
            limit = ttl if _CACHE_OK else 120.0
            if age < limit:
                return dict(_CACHE)

    err_msg = ""
    info: dict | None = None
    try:
        info = _fetch_via_api(api_url, releases_url, timeout, current)
    except Exception as e1:
        err_msg = str(e1)
        try:
            info = _fetch_via_web_redirect(web_latest_url, releases_url, timeout, current)
            err_msg = ""
        except Exception as e2:
            err_msg = f"{err_msg}; fallback: {e2}" if err_msg else str(e2)

    if info is not None:
        payload = _build_payload(
            enabled=True,
            checked=True,
            current=current,
            latest=info.get("latest_version", ""),
            latest_tag=info.get("latest_tag", ""),
            title=info.get("release_title", ""),
            url=info.get("release_url", "") or releases_url,
            update_zip_url=info.get("update_zip_url", ""),
            sha256sums_url=info.get("sha256sums_url", ""),
            summary=info.get("summary", ""),
        )
        ok_flag = True
    else:
        payload = _build_payload(
            enabled=True,
            checked=False,
            current=current,
            url=releases_url,
            error=err_msg,
        )
        ok_flag = False

    with _LOCK:
        _CACHE = dict(payload)
        _CACHE_TS = time.monotonic()
        _CACHE_OK = ok_flag
    return dict(payload)


def warm_async() -> None:
    global _WARM_STARTED
    with _LOCK:
        if _WARM_STARTED:
            return
        _WARM_STARTED = True

    def _run():
        try:
            check_github_update(force=False)
        except Exception:
            pass

    t = threading.Thread(target=_run, name="bd2-update-check", daemon=True)
    t.start()
