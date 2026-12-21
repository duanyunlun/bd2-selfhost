# -*- coding: utf-8 -*-
"""三端（启动器 / 控制台 & 登录页 / 改图工作台）中英文切换静态与契约验证。"""
from __future__ import annotations

import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SERVER_DIR = REPO_ROOT / "server"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

CJK_RE = re.compile(r"[\u4e00-\u9fff]")


class _StaticCjkCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self.texts: list[str] = []
        self.attrs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._skip += 1
        for k, v in attrs:
            if k in ("placeholder", "title", "aria-label") and v and CJK_RE.search(v):
                self.attrs.append(v.strip())

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        s = data.strip()
        if s and CJK_RE.search(s):
            self.texts.append(s)


def _extract_inline_js(html_path: Path) -> str:
    src = html_path.read_text(encoding="utf-8")
    m = re.search(r"<script[^>]*>([\s\S]*)</script>", src)
    if not m:
        raise AssertionError(f"No inline <script> found in {html_path}")
    return m.group(1)


class TestUiI18n(unittest.TestCase):
    def test_js_syntax_valid(self) -> None:
        node = shutil.which("node")
        self.assertIsNotNone(node, "node is required to syntax-check JS files")
        targets = [
            ("admin_i18n.js", (SERVER_DIR / "admin_assets" / "admin_i18n.js").read_text(encoding="utf-8")),
            ("admin.js", (SERVER_DIR / "admin_assets" / "admin.js").read_text(encoding="utf-8")),
            ("auth_ui.html", _extract_inline_js(SERVER_DIR / "auth_ui.html")),
            ("mod_studio_ui.html", _extract_inline_js(REPO_ROOT / "tools" / "mod_studio_ui.html")),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for name, code in targets:
                p = Path(tmp) / (name.replace(".", "_") + ".js")
                p.write_text(code, encoding="utf-8")
                res = subprocess.run([node, "--check", str(p)], capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, f"JS syntax error in {name}: {res.stderr}")

    def test_admin_static_i18n_dictionary_covers_all_html_strings(self) -> None:
        node = shutil.which("node")
        self.assertIsNotNone(node)
        c = _StaticCjkCollector()
        c.feed((SERVER_DIR / "admin_ui.html").read_text(encoding="utf-8"))
        js_path = SERVER_DIR / "admin_assets" / "admin_i18n.js"
        payload = json.dumps({"texts": list(dict.fromkeys(c.texts)), "attrs": list(dict.fromkeys(c.attrs))}, ensure_ascii=False)
        probe = f"""
const fs = require('fs');
const vm = require('vm');
const ctx = {{
  window: null,
  localStorage: {{ getItem: () => 'en', setItem: () => {{}} }},
  navigator: {{ language: 'en-US' }},
  location: {{ search: '?lang=en' }},
  URLSearchParams,
}};
ctx.window = ctx;
vm.runInNewContext(fs.readFileSync({json.dumps(str(js_path))}, 'utf8'), ctx);
const data = {payload};
const i18n = ctx.BD2_I18N;
const missText = data.texts.filter(t => !i18n.ADMIN_TEXT_EN[t]);
const missAttr = data.attrs.filter(a => !i18n.ADMIN_ATTR_EN[a]);
// Verify toggle roundtrip
i18n.setUiLang('en');
if (!i18n.isEn() || i18n.T('中', 'EN') !== 'EN') throw new Error('expected en');
i18n.toggleUiLang();
if (i18n.isEn() || i18n.T('中', 'EN') !== '中') throw new Error('expected zh');
console.log(JSON.stringify({{ missText, missAttr }}));
"""
        res = subprocess.run([node, "-e", probe], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        self.assertEqual(out["missText"], [], f"Untranslated admin_ui.html texts: {out['missText']}")
        self.assertEqual(out["missAttr"], [], f"Untranslated admin_ui.html attrs: {out['missAttr']}")

    def test_mod_studio_static_i18n_dictionary_covers_all_html_strings(self) -> None:
        node = shutil.which("node")
        self.assertIsNotNone(node)
        html_path = REPO_ROOT / "tools" / "mod_studio_ui.html"
        c = _StaticCjkCollector()
        c.feed(html_path.read_text(encoding="utf-8"))
        js = _extract_inline_js(html_path)
        m_text = re.search(r"const STUDIO_TEXT_EN = (\{[\s\S]*?\n\});", js)
        m_attr = re.search(r"const STUDIO_ATTR_EN = (\{[\s\S]*?\n\});", js)
        self.assertIsNotNone(m_text, "STUDIO_TEXT_EN not found")
        self.assertIsNotNone(m_attr, "STUDIO_ATTR_EN not found")
        payload = json.dumps({"texts": list(dict.fromkeys(c.texts)), "attrs": list(dict.fromkeys(c.attrs))}, ensure_ascii=False)
        probe = f"""
const STUDIO_TEXT_EN = {m_text.group(1)};
const STUDIO_ATTR_EN = {m_attr.group(1)};
const data = {payload};
const missText = data.texts.filter(t => !STUDIO_TEXT_EN[t]);
const missAttr = data.attrs.filter(a => !STUDIO_ATTR_EN[a]);
console.log(JSON.stringify({{ missText, missAttr }}));
"""
        res = subprocess.run([node, "-e", probe], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        self.assertEqual(out["missText"], [], f"Untranslated mod_studio_ui.html texts: {out['missText']}")
        self.assertEqual(out["missAttr"], [], f"Untranslated mod_studio_ui.html attrs: {out['missAttr']}")

    def test_admin_assets_and_toggle_markers_served(self) -> None:
        auth_html = (SERVER_DIR / "auth_ui.html").read_text(encoding="utf-8")
        admin_html = (SERVER_DIR / "admin_ui.html").read_text(encoding="utf-8")
        studio_html = (REPO_ROOT / "tools" / "mod_studio_ui.html").read_text(encoding="utf-8")

        for label, src, marker in (
            ("auth_ui.html", auth_html, "btnToggleLang"),
            ("auth_ui.html", auth_html, "bd2_ui_lang"),
            ("admin_ui.html", admin_html, "btnToggleLang"),
            ("admin_ui.html", admin_html, "/admin/assets/admin_i18n.js"),
            ("mod_studio_ui.html", studio_html, "langToggleBtn"),
            ("mod_studio_ui.html", studio_html, "bd2_ui_lang"),
        ):
            self.assertIn(marker, src, f"{label} missing {marker}")

        # Launcher URL propagation checks
        main_cs = (REPO_ROOT / "launcher" / "src" / "MainWindow.cs").read_text(encoding="utf-8")
        backend_cs = (REPO_ROOT / "launcher" / "src" / "Backend.cs").read_text(encoding="utf-8")
        self.assertIn("http://127.0.0.1:8899/admin?lang=", main_cs)
        self.assertIn("http://127.0.0.1:8199/?lang=", backend_cs)
        self.assertIn("LocalizeModStudioSummary", backend_cs)

        # Verify admin.Handler serves /admin/assets/admin_i18n.js
        import admin

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), admin.Handler)
        srv.daemon_threads = True
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            url = f"http://127.0.0.1:{srv.server_port}/admin/assets/admin_i18n.js"
            with urllib.request.urlopen(url, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("javascript", resp.headers.get("Content-Type", ""))
                body = resp.read().decode("utf-8")
                self.assertIn("BD2_I18N", body)
                self.assertIn("bd2_ui_lang", body)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_no_fake_admin_routes_in_admin_i18n(self) -> None:
        i18n_src = (SERVER_DIR / "admin_assets" / "admin_i18n.js").read_text(encoding="utf-8")
        found = re.findall(r"/admin/[a-zA-Z0-9_/?=&-]+", i18n_src)
        self.assertEqual(found, [], f"admin_i18n.js must not contain /admin/ route literals: {found}")

    def test_render_target_user_selector_preserves_target_when_users_empty(self) -> None:
        node = shutil.which("node")
        self.assertIsNotNone(node, "node is required to test renderTargetUserSelector")
        admin_js_path = SERVER_DIR / "admin_assets" / "admin.js"
        admin_js = admin_js_path.read_text(encoding="utf-8")
        m = re.search(
            r"(function renderTargetUserSelector\(\)\{[\s\S]*?\n\})",
            admin_js,
        )
        self.assertIsNotNone(m, "renderTargetUserSelector not found in admin.js")
        fn_src = m.group(1)
        probe = f"""
const vm = require('vm');
const setCalls = [];
const sel = {{ innerHTML: '', value: '', style: {{}} }};
const ctx = {{
  document: {{ getElementById: (id) => (id === 'targetUserSel' ? sel : null) }},
  CURRENT_USER: {{ id: 1, role: 'admin', username: 'admin' }},
  TARGET_USER_ID: '2',
  USERS_LIST: [],
  sessionStorage: {{ setItem: (k, v) => setCalls.push([k, v]) }},
  T: (zh) => zh,
  escHtml: (s) => String(s),
}};
vm.runInNewContext({json.dumps(fn_src)} + '; renderTargetUserSelector();', ctx);
console.log(JSON.stringify({{ target: ctx.TARGET_USER_ID, setCalls, innerHTML: sel.innerHTML }}));
"""
        res = subprocess.run([node, "-e", probe], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        self.assertEqual(out["target"], "2", "TARGET_USER_ID must not fall back to admin when USERS_LIST is empty")
        self.assertEqual(out["setCalls"], [], "sessionStorage must not be overwritten when USERS_LIST is empty")


if __name__ == "__main__":
    unittest.main()
