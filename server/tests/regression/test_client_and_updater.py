"""阶段 4：客户端脚本、备份完整性、模式切换、热更新与安全打包的纯隔离模拟测试。

严格禁止接触真实游戏目录（D:\\Neowiz）、真实证书库、真实注册表或运行中的服务端进程。
所有 PowerShell 行为均在 tempfile 沙箱内通过模拟文件与模拟脚本完成。
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SERVER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ROOT_DIR = os.path.abspath(os.path.join(SERVER_DIR, ".."))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)


def _find_powershell() -> list[str]:
    candidates = []
    for exe in ("powershell.exe", "pwsh.exe", "pwsh"):
        p = shutil.which(exe)
        if p and p not in candidates:
            candidates.append(p)
    return candidates


def _write_utf8_bom(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\xef\xbb\xbf" + text.encode("utf-8"))


class TestClientAndUpdater(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="bd2-launcher-test-")
        self.tmp = self._tmp.name
        self.ps_exes = _find_powershell()
        self.assertTrue(self.ps_exes, "未找到 powershell.exe / pwsh")
        self.win_ps = next((p for p in self.ps_exes if p.lower().endswith("powershell.exe")), self.ps_exes[0])

    def tearDown(self):
        self._tmp.cleanup()

    def _run_ps(self, exe: str, script_path: str, args: list[str] | None = None, env: dict | None = None) -> subprocess.CompletedProcess:
        cmd = [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script_path] + (args or [])
        merged_env = os.environ.copy()
        if env:
            merged_env.update(env)
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=merged_env, timeout=30)

    def _build_mock_workspace(self, name: str = "ws") -> tuple[str, str, str]:
        ws = os.path.join(self.tmp, name)
        game = os.path.join(self.tmp, f"{name}_game")
        profile_home = os.path.join(self.tmp, f"{name}_userprofile")
        for rel in ("client", "server", "launcher", "backups\\original-managed", "backups\\patched-managed"):
            os.makedirs(os.path.join(ws, rel), exist_ok=True)
        os.makedirs(os.path.join(game, "BrownDust II_Data", "Managed"), exist_ok=True)
        os.makedirs(os.path.join(game, "BepInEx", "plugins", "BD2Trace"), exist_ok=True)
        os.makedirs(os.path.join(game, "BepInEx", "plugins", "BD2HostRewrite"), exist_ok=True)
        os.makedirs(os.path.join(profile_home, "AppData", "LocalLow", "Gamfs"), exist_ok=True)

        # 复制需要被测试的真实 client 脚本
        for fname in (
            "env_config.ps1", "profile_lib.ps1", "switch_official.ps1",
            "switch_private.ps1", "restore_original.ps1", "deploy_plugins.ps1",
            "fix_integrity.ps1", "manifest.json",
        ):
            shutil.copy2(os.path.join(ROOT_DIR, "client", fname), os.path.join(ws, "client", fname))

        # 创建模拟游戏文件与随机字节
        with open(os.path.join(game, "BrownDust II.exe"), "wb") as f:
            f.write(b"MZ-MOCK-EXE")
        orig_dll = os.path.join(game, "BrownDust II_Data", "Managed", "Assembly-CSharp.dll")
        with open(orig_dll, "wb") as f:
            f.write(b"MOCK-OFFICIAL-DLL-CONTENT-001")
        with open(os.path.join(game, "BepInEx", "plugins", "BD2Trace", "BD2Trace.dll"), "wb") as f:
            f.write(b"TRACE")
        with open(os.path.join(game, "BepInEx", "plugins", "BD2HostRewrite", "BD2HostRewrite.dll"), "wb") as f:
            f.write(b"HOSTREWRITE")
        with open(os.path.join(ws, "client", "plugins_dummy"), "wb") as f:
            f.write(b"dummy")
        os.makedirs(os.path.join(ws, "client", "plugins"), exist_ok=True)
        for pn in ("BD2CefFix", "BD2HostRewrite", "BD2Trace", "BD2CacheRedirect", "BD2UiBridge", "BD2AuthBridge", "BD2ModLoader"):
            with open(os.path.join(ws, "client", "plugins", f"{pn}.dll"), "wb") as f:
                f.write(pn.encode("ascii"))

        # 生成官方原版备份与其 manifest 校验基准
        import hashlib
        orig_bytes = b"MOCK-OFFICIAL-DLL-CONTENT-001"
        orig_sha = hashlib.sha256(orig_bytes).hexdigest().upper()
        bak_dll = os.path.join(ws, "backups", "original-managed", "Assembly-CSharp.dll")
        with open(bak_dll, "wb") as f:
            f.write(orig_bytes)
        manifest_path = os.path.join(ws, "client", "manifest.json")
        with open(manifest_path, "r", encoding="utf-8") as f:
            m = json.load(f)
        m["game_dir"] = game
        m["files"] = [{"path": "BrownDust II_Data\\Managed\\Assembly-CSharp.dll", "sha256": orig_sha}]
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=2)
        bak_manifest = {
            "manifest_version": 1,
            "game_version": m.get("version", "mock"),
            "files": {
                "Assembly-CSharp.dll": {
                    "sha256": orig_sha,
                    "size": len(orig_bytes),
                    "source": "mock",
                }
            },
        }
        with open(os.path.join(ws, "backups", "original-managed", "backup_manifest.json"), "w", encoding="utf-8") as f:
            json.dump(bak_manifest, f, ensure_ascii=False, indent=2)

        # 建立模拟 LocalLow 隔离数据目录 + 已有 junction，避免污染真实 %USERPROFILE%
        for mode in ("official", "private"):
            os.makedirs(os.path.join(ws, "client", "state", mode), exist_ok=True)
        ll_game = os.path.join(profile_home, "AppData", "LocalLow", "Gamfs", "BrownDust II")
        subprocess.run(
            ["cmd.exe", "/c", "mklink", "/J", ll_game, os.path.join(ws, "client", "state", "official")],
            check=True, capture_output=True, text=True,
        )
        return ws, game, profile_home

    def _lock_exclusive(self, path: str):
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.restype = wintypes.HANDLE
        handle = k32.CreateFileW(path, 0xC0000000, 0, None, 3, 0x80, None)
        if handle in (None, wintypes.HANDLE(-1).value, -1):
            raise OSError(f"CreateFileW lock failed: {ctypes.get_last_error()}")
        return k32, handle

    def test_switch_scripts_abort_on_subprocess_nonzero_exit_without_writing_mode_txt(self):
        """P0-15: 关键子脚本返回非零退出码时（即使无 stderr），switch_official/private 必须中止且不得写入 mode.txt。"""
        ws, game, prof = self._build_mock_workspace("abort")
        # 桩脚本：fix_integrity 成功，但 restore_original / apply_private 故意失败返回 1（不打 stderr）
        _write_utf8_bom(os.path.join(ws, "client", "fix_integrity.ps1"), "param([string]$Mode,[string]$GameDir,[switch]$Check,[switch]$Revert)\nexit 0\n")
        _write_utf8_bom(os.path.join(ws, "client", "restore_original.ps1"), "param([switch]$KeepTrace,[string]$GameDir)\nWrite-Output 'forced restore failure'\nexit 1\n")
        _write_utf8_bom(os.path.join(ws, "client", "apply_private.ps1"), "param([string]$GameDir)\nWrite-Output 'forced patch failure'\nexit 1\n")

        os.makedirs(os.path.join(ws, "client", "profiles"), exist_ok=True)
        mode_file = os.path.join(ws, "client", "profiles", "mode.txt")
        with open(mode_file, "w", encoding="utf-8") as f:
            f.write("private")

        env = {"USERPROFILE": prof, "BD2_SKIP_REG_PROFILE": "1"}
        r_off = self._run_ps(self.win_ps, os.path.join(ws, "client", "switch_official.ps1"), ["-GameDir", game], env=env)
        self.assertNotEqual(r_off.returncode, 0, f"switch_official 应中止失败，stdout={r_off.stdout}")
        self.assertIn("2) 还原官方原版客户端", r_off.stdout)
        with open(mode_file, "r", encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), "private", "restore 失败时绝不能覆写 mode.txt 为 official")

        with open(mode_file, "w", encoding="utf-8") as f:
            f.write("official")
        r_prv = self._run_ps(self.win_ps, os.path.join(ws, "client", "switch_private.ps1"), ["-GameDir", game, "-NoServer", "-SkipSync"], env=env)
        self.assertNotEqual(r_prv.returncode, 0, f"switch_private 应中止失败，stdout={r_prv.stdout}")
        self.assertIn("2) 应用自建服客户端补丁", r_prv.stdout)
        with open(mode_file, "r", encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), "official", "apply_private 失败时绝不能覆写 mode.txt 为 private")

    def test_get_integrity_label_supports_zh_cn_and_sddl(self):
        """P1-24: Get-IntegrityLabel 必须同时支持英文、中文 Windows 输出及 SDDL 格式。"""
        probe_ps = os.path.join(self.tmp, "probe_il.ps1")
        _write_utf8_bom(
            probe_ps,
            "\n".join([
                "param([string]$FixScript)",
                "$txt = Get-Content -LiteralPath $FixScript -Raw -Encoding UTF8",
                "if ($txt -notmatch '(?s)function\\s+Get-BD2IntegrityLabel.*?\\n\\}' -and $txt -notmatch '(?s)function\\s+Get-IntegrityLabel.*?\\n\\}') { throw 'missing helper' }",
                "if ($txt -notmatch '中等|低|高|ME|LW|HI') { throw 'missing zh-CN/SDDL localization handling' }",
                "exit 0",
            ]) + "\n",
        )
        r = self._run_ps(self.win_ps, probe_ps, ["-FixScript", os.path.join(ROOT_DIR, "client", "fix_integrity.ps1")])
        self.assertEqual(r.returncode, 0, f"fix_integrity.ps1 缺少中文/SDDL 完整性解析: {r.stdout} {r.stderr}")

        # 进一步点引入 env_config.ps1 实测 Resolve-BD2IntegrityFromText 函数
        probe_exec = os.path.join(self.tmp, "probe_il_exec.ps1")
        _write_utf8_bom(
            probe_exec,
            "\n".join([
                f". '{os.path.join(ROOT_DIR, 'client', 'env_config.ps1')}'",
                "$a = Resolve-BD2IntegrityFromText 'Mandatory Label\\Medium Mandatory Level:(OI)(CI)(NW)'",
                "$b = Resolve-BD2IntegrityFromText 'Mandatory Label\\中等强制级别:(OI)(CI)(NW)'",
                "$c = Resolve-BD2IntegrityFromText 'Mandatory Label\\低强制级别:(OI)(CI)(NW)'",
                "$d = Resolve-BD2IntegrityFromText 'O:BAG:D:S:(ML;;NW;;;ME)'",
                "if ($a -ne 'Medium' -or $b -ne 'Medium' -or $c -ne 'Low' -or $d -ne 'Medium') {",
                "  throw \"unexpected: a=$a b=$b c=$c d=$d\"",
                "}",
            ]) + "\n",
        )
        r2 = self._run_ps(self.win_ps, probe_exec)
        self.assertEqual(r2.returncode, 0, f"Resolve-BD2IntegrityFromText 验证失败: {r2.stdout} {r2.stderr}")

    def test_restore_original_verifies_backup_manifest_and_keep_trace_prune(self):
        """P0-16: 备份篡改/哈希不匹配必须拒绝还原；-KeepTrace 停用插件失败必须阻断成功结论。"""
        ws, game, _prof = self._build_mock_workspace("restore")
        # 篡改原版备份文件内容而不改 backup_manifest.json，模拟备份文件自身损坏
        bak_dll = os.path.join(ws, "backups", "original-managed", "Assembly-CSharp.dll")
        with open(bak_dll, "wb") as f:
            f.write(b"CORRUPTED-BACKUP-FILE")
        game_dll = os.path.join(game, "BrownDust II_Data", "Managed", "Assembly-CSharp.dll")
        with open(game_dll, "wb") as f:
            f.write(b"PATCHED-GAME-DLL")

        r_bad = self._run_ps(self.win_ps, os.path.join(ws, "client", "restore_original.ps1"), ["-GameDir", game])
        self.assertNotEqual(r_bad.returncode, 0, "损坏的备份文件不得允许覆盖还原！")
        with open(game_dll, "rb") as f:
            self.assertEqual(f.read(), b"PATCHED-GAME-DLL", "备份校验失败后不得覆写游戏 DLL")

        # 恢复正常备份，但用 Win32 独占句柄锁住 BD2HostRewrite.dll 模拟 -KeepTrace 停用插件失败
        with open(bak_dll, "wb") as f:
            f.write(b"MOCK-OFFICIAL-DLL-CONTENT-001")
        locked_plugin = os.path.join(game, "BepInEx", "plugins", "BD2HostRewrite", "BD2HostRewrite.dll")
        k32, h = self._lock_exclusive(locked_plugin)
        try:
            r_prune = self._run_ps(self.win_ps, os.path.join(ws, "client", "restore_original.ps1"), ["-KeepTrace", "-GameDir", game])
        finally:
            k32.CloseHandle(h)
        self.assertNotEqual(r_prune.returncode, 0, f"-KeepTrace 停用插件失败时必须返回非零退出码！stdout={r_prune.stdout}")

    def test_restore_original_preserves_newer_official_dll(self):
        """切官服时遇到 >10MB 且修改时间晚于旧备份 1 小时以上的未知哈希 DLL（模拟官服大版本更新），绝不得降级覆盖。"""
        import time as _time
        ws, game, _prof = self._build_mock_workspace("restore_newer")
        bak_dll = os.path.join(ws, "backups", "original-managed", "Assembly-CSharp.dll")
        game_dll = os.path.join(game, "BrownDust II_Data", "Managed", "Assembly-CSharp.dll")
        # 让旧备份时间戳倒退 24 小时
        old_ts = _time.time() - 86400
        os.utime(bak_dll, (old_ts, old_ts))
        # 在游戏目录写入一个 >10MB 的模拟新版官服 DLL（当前时间戳，且哈希不在 patched_hashes 中）
        newer_payload = b"NEW-OFFICIAL-CLIENT-DLL" + (b"\x00" * (11 * 1024 * 1024))
        with open(game_dll, "wb") as f:
            f.write(newer_payload)
        # 移走注入产物，确保只验证 DLL 防降级分支
        shutil.rmtree(os.path.join(game, "BepInEx"), ignore_errors=True)
        for art in ("winhttp.dll", "doorstop_config.ini", ".doorstop_version", "changelog.txt"):
            p = os.path.join(game, art)
            if os.path.exists(p):
                os.remove(p)

        r = self._run_ps(self.win_ps, os.path.join(ws, "client", "restore_original.ps1"), ["-GameDir", game])
        self.assertEqual(r.returncode, 0, f"新版官服 DLL 不应被误判失败: stdout={r.stdout} stderr={r.stderr}")
        self.assertIn("保留新版不降级", r.stdout)
        with open(game_dll, "rb") as f:
            head = f.read(23)
        self.assertEqual(head, b"NEW-OFFICIAL-CLIENT-DLL", "新版官服 DLL 被误降级覆盖！")

    def test_mode_switch_creates_missing_profiles_and_writes_switch_state(self):
        """P1-27: 缺少 client\\profiles\\ 目录时切模式不得崩溃，且写入可恢复切换状态机记录。"""
        ws, game, prof = self._build_mock_workspace("profiles")
        shutil.rmtree(os.path.join(ws, "client", "profiles"), ignore_errors=True)
        _write_utf8_bom(os.path.join(ws, "client", "fix_integrity.ps1"), "param([string]$Mode,[string]$GameDir,[switch]$Check,[switch]$Revert)\nexit 0\n")

        env = {"USERPROFILE": prof, "BD2_SKIP_REG_PROFILE": "1"}
        r = self._run_ps(self.win_ps, os.path.join(ws, "client", "switch_official.ps1"), ["-GameDir", game], env=env)
        self.assertEqual(r.returncode, 0, f"缺少 profiles 目录时切官服失败: {r.stdout} {r.stderr}")
        mode_file = os.path.join(ws, "client", "profiles", "mode.txt")
        state_file = os.path.join(ws, "client", "profiles", "switch_state.json")
        self.assertTrue(os.path.isfile(mode_file))
        self.assertTrue(os.path.isfile(state_file), "缺少 switch_state.json 状态机记录")
        with open(state_file, "r", encoding="utf-8-sig") as f:
            st = json.load(f)
        self.assertFalse(st.get("in_progress"))
        self.assertEqual(st.get("target_mode"), "official")

    def test_apply_update_staged_rollback_and_preserve_config_cert(self):
        """P0-17 / P3: apply_update 必须后置写 VERSION、保留 server.json/cert、且部分失败时自动回滚旧版本。"""
        stage = os.path.join(self.tmp, "stage")
        target = os.path.join(self.tmp, "target")
        os.makedirs(os.path.join(stage, "server", "config"), exist_ok=True)
        os.makedirs(os.path.join(stage, "server", "cert"), exist_ok=True)
        os.makedirs(os.path.join(target, "server", "config"), exist_ok=True)
        os.makedirs(os.path.join(target, "server", "cert"), exist_ok=True)

        # 构造目标旧版本与用户自定义文件
        with open(os.path.join(target, "VERSION"), "w", encoding="utf-8") as f:
            f.write("1.1.25")
        with open(os.path.join(target, "server", "app.py"), "w", encoding="utf-8") as f:
            f.write("# OLD APP\n")
        with open(os.path.join(target, "server", "config", "server.json"), "w", encoding="utf-8") as f:
            f.write('{"custom_user_port": 9443}')
        with open(os.path.join(target, "server", "config", "live_ops.json"), "w", encoding="utf-8") as f:
            f.write('{"custom_banner": true}')
        with open(os.path.join(target, "server", "cert", "server.pem"), "w", encoding="utf-8") as f:
            f.write("USER-LOCAL-CERT")
        with open(os.path.join(target, "BD2Launcher.exe"), "wb") as f:
            f.write(b"OLD-LAUNCHER-BIN")

        # 构造新版本载荷（含会冲突的文件排序：VERSION 故意按字母序较靠前，测试是否真的最后写入 + 回滚）
        with open(os.path.join(stage, "VERSION"), "w", encoding="utf-8") as f:
            f.write("9.9.9")
        with open(os.path.join(stage, "server", "app.py"), "w", encoding="utf-8") as f:
            f.write("# NEW APP\n")
        with open(os.path.join(stage, "server", "config", "server.json"), "w", encoding="utf-8") as f:
            f.write('{"custom_user_port": 443}')
        with open(os.path.join(stage, "server", "config", "live_ops.json"), "w", encoding="utf-8") as f:
            f.write('{"custom_banner": false}')
        with open(os.path.join(stage, "server", "cert", "server.pem"), "w", encoding="utf-8") as f:
            f.write("STAGE-CERT")
        with open(os.path.join(stage, "BD2Launcher.exe"), "wb") as f:
            f.write(b"NEW-LAUNCHER-BIN")

        apply_script = os.path.join(ROOT_DIR, "launcher", "apply_update.ps1")

        # 子场景 A：锁定 target/BD2Launcher.exe 触发中途写入失败 -> 必须回滚 server/app.py 且不改 VERSION
        k32, h = self._lock_exclusive(os.path.join(target, "BD2Launcher.exe"))
        try:
            r_fail = self._run_ps(self.win_ps, apply_script, [
                "-StageDir", stage, "-TargetDir", target, "-NoRelaunch",
            ])
        finally:
            k32.CloseHandle(h)
        self.assertNotEqual(r_fail.returncode, 0, "BD2Launcher.exe 被占用时 apply_update 必须返回失败")
        with open(os.path.join(target, "VERSION"), "r", encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), "1.1.25", "失败后 VERSION 不得被改成新版本")
        with open(os.path.join(target, "server", "app.py"), "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "# OLD APP\n", "部分文件失败后必须回滚已写入的 server/app.py")

        # 子场景 B：无锁正常更新 -> 新文件到位且 server.json / live_ops.json / server.pem 被保留
        r_ok = self._run_ps(self.win_ps, apply_script, [
            "-StageDir", stage, "-TargetDir", target, "-NoRelaunch",
        ])
        self.assertEqual(r_ok.returncode, 0, f"正常热更新失败: {r_ok.stdout} {r_ok.stderr}")
        with open(os.path.join(target, "VERSION"), "r", encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), "9.9.9")
        with open(os.path.join(target, "server", "app.py"), "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "# NEW APP\n")
        with open(os.path.join(target, "server", "config", "server.json"), "r", encoding="utf-8") as f:
            self.assertIn("9443", f.read(), "用户的 server.json 不得被热更新覆盖")
        with open(os.path.join(target, "server", "cert", "server.pem"), "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "USER-LOCAL-CERT", "本机证书不得被热更新覆盖")

    def test_server_ctrl_scopes_processes_to_current_workspace(self):
        """P1-26: server_ctrl.ps1 不得把其他工作区路径下的 python app.py 识别为本机服务端。"""
        probe_ps = os.path.join(self.tmp, "probe_srv_ctrl.ps1")
        ctrl_path = os.path.join(ROOT_DIR, "server", "server_ctrl.ps1")
        _write_utf8_bom(
            probe_ps,
            "\n".join([
                "$txt = Get-Content -LiteralPath '" + ctrl_path + "' -Raw -Encoding UTF8",
                "if ($txt -notmatch 'Test-BD2WorkspaceServerProc' -and $txt -notmatch 'ServerDir' -and $txt -notmatch 'RootDir') {",
                "  throw 'missing workspace scoping in Get-ServerProcs'",
                "}",
                "if ($txt -notmatch 'Test-IsWorkspaceServerProc') { throw 'missing Test-IsWorkspaceServerProc helper' }",
                "exit 0",
            ]) + "\n",
        )
        r = self._run_ps(self.win_ps, probe_ps)
        self.assertEqual(r.returncode, 0, f"server_ctrl.ps1 未按当前工作区路径隔离进程: {r.stdout} {r.stderr}")

    def test_security_and_launcher_static_gates(self):
        """P0-18 / P1-25 / P0-17 / BOM: 证书 CA:FALSE、发包禁带私钥、C# 校验与编码门禁。"""
        with open(os.path.join(ROOT_DIR, "client", "patches", "make_cert.ps1"), "r", encoding="utf-8") as f:
            make_cert_src = f.read()
        self.assertIn("basicConstraints=CA:FALSE", make_cert_src, "make_cert.ps1 必须使用 CA:FALSE")
        self.assertNotIn("basicConstraints=CA:TRUE", make_cert_src, "禁止签发 CA:TRUE 根证书")

        with open(os.path.join(ROOT_DIR, "launcher", "build_release.ps1"), "r", encoding="utf-8") as f:
            build_rel_src = f.read()
        self.assertNotIn("'server.key'", build_rel_src, "build_release.ps1 严禁将 server.key 打入公开发行包")
        self.assertIn("BepInEx\\plugins", build_rel_src, "build_release.ps1 应确保 bepinex-base 包含 BepInEx\\plugins 目录")
        self.assertIn("'ensure_proxy_bypass.ps1'", build_rel_src, "build_release.ps1 必须打包 server\\tools\\ensure_proxy_bypass.ps1")
        upd_section = build_rel_src.split("# 生成轻量热更新补丁 ZIP", 1)[1]
        self.assertNotIn("client\\bepinex-base\\*", upd_section, "热更新补丁不得排除 client\\bepinex-base")
        self.assertIn(".safetensors", build_rel_src, "build_release.ps1 必须拦截模型权重文件入包")
        self.assertIn(".patch", build_rel_src, "build_release.ps1 必须拦截 Fooocus .patch 权重入包")
        self.assertIn("mods\\README.md", build_rel_src, "build_release.ps1 必须校验 mods 目录仅含 README.md")

        with open(os.path.join(ROOT_DIR, ".gitignore"), "r", encoding="utf-8") as f:
            gitignore_src = f.read()
        for pat in ("*.safetensors", "*.ckpt", "*.patch", "*.gguf", "mods/*", "scratch/", "tools/__pycache__/", "tools/work/"):
            self.assertIn(pat, gitignore_src, f".gitignore 必须排除模型/权重/工作区产物: {pat}")

        src_dir = os.path.join(ROOT_DIR, "launcher", "src")
        cs_parts = []
        for fn in sorted(os.listdir(src_dir)):
            if fn.endswith(".cs"):
                with open(os.path.join(src_dir, fn), "r", encoding="utf-8") as f:
                    cs_parts.append(f.read())
        launcher_cs = "\n".join(cs_parts)
        self.assertIn("_refreshInFlight", launcher_cs, "BD2Launcher 应通过原子标志防止轮询并发重入")
        self.assertIn("WaitForExit(180000)", launcher_cs, "BD2Launcher 子脚本应带超时保护")
        self.assertIn("requireSha256", launcher_cs, "BD2Launcher 热更新应明确要求非空 SHA-256 校验")
        self.assertIn("BtnToggleLang", launcher_cs, "BD2Launcher 应提供中英语言切换按钮 BtnToggleLang")
        self.assertIn("I18n.Toggle", launcher_cs, "BD2Launcher 应接入 I18n 语言切换逻辑")
        self.assertIn("\"language\"", launcher_cs, "BD2Launcher 应持久化 language 字段到 launcher/config.json")
        self.assertIn("BtnCheckOfficial", launcher_cs, "BD2Launcher 应提供主动查官服更新按钮 BtnCheckOfficial")
        self.assertIn("CheckOfficialUpdateInfo", launcher_cs, "BD2Launcher 应实现 CheckOfficialUpdateInfo")

        with open(os.path.join(ROOT_DIR, "client", "env_config.ps1"), "r", encoding="utf-8-sig") as f:
            env_cfg_src = f.read()
        self.assertIn("language = ''", env_cfg_src, "env_config.ps1 应保留 language 字段避免覆盖")

        with open(os.path.join(ROOT_DIR, "client", "apply_private.ps1"), "r", encoding="utf-8-sig") as f:
            apply_prv_src = f.read()
        self.assertIn("autoCreatedOrig", apply_prv_src, "apply_private.ps1 应跟踪自动创建的备份以便失败时清理")
        self.assertIn("[Version Mismatch]", apply_prv_src, "apply_private.ps1 应输出双语版本不匹配提示")

        import re as _re
        with open(os.path.join(ROOT_DIR, "client", "patches", "patch_iap.ps1"), "r", encoding="utf-8-sig") as f:
            patch_iap_src = f.read()
        self.assertIsNone(
            _re.search(r"[\u1f00-\u1fff]", patch_iap_src),
            "patch_iap.ps1 不得硬编码希腊混淆类名/方法名，必须使用结构化查找",
        )
        self.assertIn("PlatformRuler - GetProductAsync", patch_iap_src)
        self.assertIn("PlatformRuler - RetryUnfinishedPurchaseAsync", patch_iap_src)

        with open(os.path.join(ROOT_DIR, "launcher", "BD2SelfHostPackStub.cs"), "r", encoding="utf-8") as f:
            stub_cs = f.read()
        self.assertIn("server/config/server.json", stub_cs, "自解压壳覆盖更新时应保留用户 server.json")
        self.assertIn("server/cert/", stub_cs, "自解压壳覆盖更新时应保留用户证书")

        # 检查所有受控 .ps1 均保留 UTF-8 BOM
        for folder in ("client", "server", "launcher", "tools"):
            base = os.path.join(ROOT_DIR, folder)
            for root_p, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs if d not in ("_snapshots", "logs", "state", "__pycache__", "runtime", "dist", "scratch", "bin", "work")]
                for fn in files:
                    if fn.lower().endswith(".ps1"):
                        fp = os.path.join(root_p, fn)
                        with open(fp, "rb") as f:
                            bom = f.read(3)
                        self.assertEqual(bom, b"\xef\xbb\xbf", f"PS 脚本缺少 UTF-8 BOM（PS 5.1 中文环境将异常）: {fp}")

    def test_launch_official_succeeds_before_bepinex_installed(self):
        """Issue #5: 初始化后从未启动自建服（游戏目录尚未安装 BepInEx）时，切官服/部署插件不得报错。"""
        ws, game, prof = self._build_mock_workspace("no_bepinex")
        shutil.rmtree(os.path.join(game, "BepInEx"), ignore_errors=True)
        _write_utf8_bom(os.path.join(ws, "client", "fix_integrity.ps1"), "param([string]$Mode,[string]$GameDir,[switch]$Check,[switch]$Revert)\nexit 0\n")

        env = {"USERPROFILE": prof, "BD2_SKIP_REG_PROFILE": "1"}
        r_dep_off = self._run_ps(
            self.win_ps,
            os.path.join(ws, "client", "deploy_plugins.ps1"),
            ["-Mode", "official", "-GameDir", game],
            env=env,
        )
        self.assertEqual(r_dep_off.returncode, 0, f"无 BepInEx 时 deploy_plugins -Mode official 应跳过并成功: {r_dep_off.stdout} {r_dep_off.stderr}")

        r_sw_off = self._run_ps(
            self.win_ps,
            os.path.join(ws, "client", "switch_official.ps1"),
            ["-GameDir", game],
            env=env,
        )
        self.assertEqual(r_sw_off.returncode, 0, f"无 BepInEx 时 switch_official 应成功: {r_sw_off.stdout} {r_sw_off.stderr}")
        with open(os.path.join(ws, "client", "profiles", "mode.txt"), "r", encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), "official")

        # private 模式缺少 BepInEx 仍应按预期报错阻断
        r_dep_prv = self._run_ps(
            self.win_ps,
            os.path.join(ws, "client", "deploy_plugins.ps1"),
            ["-Mode", "private", "-GameDir", game],
            env=env,
        )
        self.assertNotEqual(r_dep_prv.returncode, 0)

        # launch.ps1 在无 BepInEx 时也应走官方纯净客户端分支且具备合法 PS 5.1 语法
        launch_path = os.path.join(ROOT_DIR, "client", "launch.ps1")
        with open(launch_path, "r", encoding="utf-8-sig") as f:
            launch_src = f.read()
        self.assertIn("Test-Path $bepDir", launch_src)
        r_parse = self._run_ps(
            self.win_ps,
            os.path.join(self.tmp, "parse_launch.ps1") if False else self._write_temp_parse_script(launch_path),
        )
        self.assertEqual(r_parse.returncode, 0, f"launch.ps1 PS 5.1 语法解析失败: {r_parse.stdout} {r_parse.stderr}")

    def _write_temp_parse_script(self, target_ps: str) -> str:
        p = os.path.join(self.tmp, "parse_check.ps1")
        _write_utf8_bom(
            p,
            f"$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('{target_ps}', [ref]$null, [ref]$e); if($e -and $e.Count -gt 0){{ Write-Error ($e[0].Message); exit 1 }}; exit 0\n",
        )
        return p

    def test_launcher_i18n_and_config_roundtrip(self):
        """启动器 I18n（环境变量/配置文件/切换）与 config.json language 往返不丢失。"""
        launcher_exe = os.path.join(ROOT_DIR, "BD2Launcher.exe")
        self.assertTrue(os.path.isfile(launcher_exe), f"缺少 BD2Launcher.exe: {launcher_exe}")

        ws = os.path.join(self.tmp, "i18n_ws")
        os.makedirs(os.path.join(ws, "launcher"), exist_ok=True)
        os.makedirs(os.path.join(ws, "client"), exist_ok=True)
        shutil.copy2(os.path.join(ROOT_DIR, "client", "env_config.ps1"), os.path.join(ws, "client", "env_config.ps1"))

        probe_ps = os.path.join(self.tmp, "probe_i18n.ps1")
        _write_utf8_bom(
            probe_ps,
            "\n".join([
                "$ErrorActionPreference = 'Stop'",
                f"$asm = [System.Reflection.Assembly]::LoadFrom('{launcher_exe}')",
                "$flags = [System.Reflection.BindingFlags]'Public,NonPublic,Static'",
                "$i18n = $asm.GetType('BD2Launcher.I18n', $true)",
                "$backend = $asm.GetType('BD2Launcher.Backend', $true)",
                f"$ws = '{ws}'",
                "$env:BD2_LAUNCHER_LANG = 'en'",
                "$i18n.GetMethod('Init', $flags).Invoke($null, @($ws)) | Out-Null",
                "if ($i18n.GetProperty('LangCode', $flags).GetValue($null) -ne 'en') { throw 'expected env en' }",
                "$enVal = $i18n.GetMethod('T', $flags).Invoke($null, @('中文', 'English'))",
                "if ($enVal -ne 'English') { throw 'expected English text' }",
                "$env:BD2_LAUNCHER_LANG = $null",
                "$toggled = $i18n.GetMethod('Toggle', $flags).Invoke($null, @())",
                "if ($toggled -ne 'zh') { throw 'expected toggle zh' }",
                "$backend.GetMethod('SaveLanguageConfig', $flags).Invoke($null, @($ws, 'en')) | Out-Null",
                "$i18n.GetMethod('SetLanguage', $flags).Invoke($null, @('zh')) | Out-Null",
                "$i18n.GetMethod('Init', $flags).Invoke($null, @($ws)) | Out-Null",
                "if ($i18n.GetProperty('LangCode', $flags).GetValue($null) -ne 'en') { throw 'expected config en after Init' }",
                ". (Join-Path $ws 'client\\env_config.ps1')",
                "Save-BD2LauncherConfig -Patch @{ game_dir = 'C:\\FakeBD2' } | Out-Null",
                "$cfg = Get-BD2LauncherConfig",
                "if ($cfg.language -ne 'en') { throw ('env_config dropped language: ' + $cfg.language) }",
                "if ($cfg.game_dir -ne 'C:\\FakeBD2') { throw 'game_dir mismatch' }",
                "$args6 = [object[]]@($ws, '', '', '', $false, '')",
                "$load6 = $backend.GetMethods($flags) | Where-Object { $_.Name -eq 'LoadLocalConfig' -and $_.GetParameters().Count -eq 6 } | Select-Object -First 1",
                "$load6.Invoke($null, $args6) | Out-Null",
                "if ($args6[1] -ne 'C:\\FakeBD2' -or $args6[5] -ne 'en') { throw ('roundtrip mismatch: ' + $args6[1] + ' / ' + $args6[5]) }",
                "Write-Host 'I18N_ROUNDTRIP_OK'",
                "exit 0",
            ]) + "\n",
        )
        r = self._run_ps(self.win_ps, probe_ps)
        self.assertEqual(r.returncode, 0, f"启动器 I18n 反射往返测试失败: {r.stdout} {r.stderr}")
        self.assertIn("I18N_ROUNDTRIP_OK", r.stdout)

    def test_launcher_official_update_check_mock(self):
        """主动官服更新检测：本地 mock MaintenanceInfo + ServerInfo，验证 C# protobuf 解码与版本/DLL 判定。"""
        import base64
        import http.server
        import json as _json
        import threading
        import sys as _sys

        srv_dir = os.path.join(ROOT_DIR, "server")
        if srv_dir not in _sys.path:
            _sys.path.insert(0, srv_dir)
        import protocol as _proto

        launcher_exe = os.path.join(ROOT_DIR, "BD2Launcher.exe")
        self.assertTrue(os.path.isfile(launcher_exe), f"缺少 BD2Launcher.exe: {launcher_exe}")

        ws = os.path.join(self.tmp, "off_chk_ws")
        game = os.path.join(self.tmp, "off_chk_game")
        os.makedirs(os.path.join(ws, "server", "config"), exist_ok=True)
        os.makedirs(os.path.join(ws, "client"), exist_ok=True)
        os.makedirs(os.path.join(game, "BrownDust II_Data", "Managed"), exist_ok=True)
        with open(os.path.join(ws, "server", "config", "server.json"), "w", encoding="utf-8") as f:
            _json.dump({
                "market": {"client_version": "2.40.16"},
                "cdn": {"version": "20261202213817", "gamedata_version": "20261209135352"},
            }, f)
        with open(os.path.join(ws, "client", "manifest.json"), "w", encoding="utf-8") as f:
            _json.dump({
                "files": [{"path": "BrownDust II_Data\\Managed\\Assembly-CSharp.dll", "sha256": "1F4C8DDE" + "0" * 56}],
                "current_patched": "ADFF5F54",
            }, f)
        with open(os.path.join(game, "BrownDust II_Data", "Managed", "Assembly-CSharp.dll"), "wb") as f:
            f.write(b"fake-new-2.41.13-dll")

        maint_pb = _proto.encode("MaintenanceInfoResponse", {
            "MarketInfo": {
                "MarketType": 6,
                "Version": "2.41.13",
                "BundleVersion": "20261218115003",
                "MaintenanceType": 0,
                "DownloadUrl": "https://www.browndust2.com/",
            },
            "ConnectType": 2,
        })
        sinfo_pb = _proto.encode("ServerInfoResponse", {
            "InfoList": [{
                "GameDataVersion": "20261218122354",
            }],
        })

        seen_paths = []

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_PUT(self):
                length = int(self.headers.get("Content-Length") or "0")
                _ = self.rfile.read(length)
                seen_paths.append(self.path)
                if self.path == "/MaintenanceInfo":
                    b64 = base64.b64encode(maint_pb).decode("ascii")
                elif self.path == "/ServerInfo":
                    b64 = base64.b64encode(sinfo_pb).decode("ascii")
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                body = _json.dumps({"errorType": 0, "errorMessage": "", "data": b64}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, fmt, *args):
                pass

        httpd = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            probe_ps = os.path.join(self.tmp, "probe_official_chk.ps1")
            _write_utf8_bom(
                probe_ps,
                "\n".join([
                    "$ErrorActionPreference = 'Stop'",
                    f"$env:BD2_OFFICIAL_CHECK_URL = 'http://127.0.0.1:{port}'",
                    f"$asm = [System.Reflection.Assembly]::LoadFrom('{launcher_exe}')",
                    "$flags = [System.Reflection.BindingFlags]'Public,NonPublic,Static'",
                    "$backend = $asm.GetType('BD2Launcher.Backend', $true)",
                    f"$res = $backend.GetMethod('CheckOfficialUpdateInfo', $flags).Invoke($null, @('{ws}', '{game}'))",
                    "if (-not $res.Checked) { throw ('Checked=false err=' + $res.Error) }",
                    "if ($res.RemoteClientVersion -ne '2.41.13') { throw ('client ver: ' + $res.RemoteClientVersion) }",
                    "if ($res.RemoteBundleVersion -ne '20261218115003') { throw ('bundle ver: ' + $res.RemoteBundleVersion) }",
                    "if ($res.RemoteGameDataVersion -ne '20261218122354') { throw ('gd ver: ' + $res.RemoteGameDataVersion) }",
                    "if (-not $res.HasClientUpdate) { throw 'expected HasClientUpdate=true' }",
                    "if (-not $res.HasBundleUpdate) { throw 'expected HasBundleUpdate=true' }",
                    "if (-not $res.HasGameDataUpdate) { throw 'expected HasGameDataUpdate=true' }",
                    "if (-not $res.HasHotfixUpdate) { throw 'expected HasHotfixUpdate=true' }",
                    "if (-not $res.LocalDllDiffersFromManifest) { throw 'expected LocalDllDiffersFromManifest=true' }",
                    "Write-Host 'OFFICIAL_CHECK_MOCK_OK'",
                    "exit 0",
                ]) + "\n",
            )
            r = self._run_ps(self.win_ps, probe_ps)
            self.assertEqual(r.returncode, 0, f"官服更新检测 mock 失败: {r.stdout} {r.stderr}")
            self.assertIn("OFFICIAL_CHECK_MOCK_OK", r.stdout)
            self.assertIn("/MaintenanceInfo", seen_paths)
            self.assertIn("/ServerInfo", seen_paths)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_apply_private_cleans_invalid_backup_on_ps51_patch_stderr(self):
        """Issue #9: PS 5.1 下补丁脚本输出 stderr 并失败时，必须回滚并清理无效原版备份与 backup_manifest.json。"""
        ws, game, _prof = self._build_mock_workspace("apply_ps51_stderr")
        shutil.copy2(os.path.join(ROOT_DIR, "client", "apply_private.ps1"), os.path.join(ws, "client", "apply_private.ps1"))
        bak_dir = os.path.join(ws, "backups", "original-managed")
        shutil.rmtree(bak_dir, ignore_errors=True)
        game_dll = os.path.join(game, "BrownDust II_Data", "Managed", "Assembly-CSharp.dll")
        with open(game_dll, "wb") as f:
            f.write(b"THIRD-PARTY-REPACK-DLL-009")

        patch_dir = os.path.join(ws, "client", "patches")
        _write_utf8_bom(
            os.path.join(patch_dir, "patch_only_neon.ps1"),
            "param([string]$GameDir,[string]$Original,[string]$Dnlib)\n"
            "[Console]::Error.WriteLine('找不到平台登录门方法（IntroUI 结构可能变了）')\n"
            "exit 1\n",
        )
        for p in ("patch_iap.ps1", "patch_login_bypass.ps1"):
            _write_utf8_bom(os.path.join(patch_dir, p), "param([string]$Dll,[string]$Dnlib)\nexit 0\n")

        r = self._run_ps(self.win_ps, os.path.join(ws, "client", "apply_private.ps1"), ["-GameDir", game])
        self.assertNotEqual(r.returncode, 0, f"补丁失败必须返回非零: stdout={r.stdout} stderr={r.stderr}")
        combined = (r.stdout or "") + "\n" + (r.stderr or "")
        self.assertIn("[Version Mismatch]", combined, f"应输出双语版本不匹配诊断: {combined}")
        with open(game_dll, "rb") as f:
            self.assertEqual(f.read(), b"THIRD-PARTY-REPACK-DLL-009")
        self.assertFalse(os.path.exists(os.path.join(bak_dir, "Assembly-CSharp.dll")), "无效原版备份 DLL 应被清理")
        self.assertFalse(os.path.exists(os.path.join(bak_dir, "backup_manifest.json")), "无效 backup_manifest.json 应被清理")

    def test_restore_original_auto_repairs_poisoned_backup_for_verified_official_dll(self):
        """Issue #9: 游戏目录已是 manifest 认证的官服原版 DLL 时，不得用被污染旧备份覆写，且应自动修复备份。"""
        import hashlib
        ws, game, _prof = self._build_mock_workspace("restore_autorepair")
        game_dll = os.path.join(game, "BrownDust II_Data", "Managed", "Assembly-CSharp.dll")
        official_bytes = b"MOCK-OFFICIAL-DLL-CONTENT-001"
        official_sha = hashlib.sha256(official_bytes).hexdigest().upper()
        with open(game_dll, "rb") as f:
            self.assertEqual(f.read(), official_bytes)

        bak_dir = os.path.join(ws, "backups", "original-managed")
        bak_dll = os.path.join(bak_dir, "Assembly-CSharp.dll")
        poisoned = b"POISONED-THIRD-PARTY-DLL"
        poisoned_sha = hashlib.sha256(poisoned).hexdigest().upper()
        with open(bak_dll, "wb") as f:
            f.write(poisoned)
        with open(os.path.join(bak_dir, "backup_manifest.json"), "w", encoding="utf-8") as f:
            json.dump({
                "manifest_version": 1,
                "game_version": "mock",
                "files": {
                    "Assembly-CSharp.dll": {
                        "sha256": poisoned_sha,
                        "size": len(poisoned),
                        "source": "poisoned",
                    }
                },
            }, f, ensure_ascii=False, indent=2)

        r = self._run_ps(self.win_ps, os.path.join(ws, "client", "restore_original.ps1"), ["-GameDir", game])
        self.assertEqual(r.returncode, 0, f"纯净官服 DLL 不应被污染备份覆写失败: stdout={r.stdout} stderr={r.stderr}")
        with open(game_dll, "rb") as f:
            self.assertEqual(f.read(), official_bytes)
        with open(bak_dll, "rb") as f:
            self.assertEqual(f.read(), official_bytes, "backups\\original-managed\\Assembly-CSharp.dll 应已自动修复")
        with open(os.path.join(bak_dir, "backup_manifest.json"), "r", encoding="utf-8-sig") as f:
            bm = json.load(f)
        self.assertEqual(bm["files"]["Assembly-CSharp.dll"]["sha256"], official_sha)

    def test_apply_update_bumps_only_market_client_version(self):
        """Issue #10: apply_update 保留用户 server.json 自定义字段，同时自动同步更高的 market.client_version。"""
        stage = os.path.join(self.tmp, "stage_ver")
        target = os.path.join(self.tmp, "target_ver")
        os.makedirs(os.path.join(stage, "server", "config"), exist_ok=True)
        os.makedirs(os.path.join(target, "server", "config"), exist_ok=True)

        with open(os.path.join(target, "VERSION"), "w", encoding="utf-8") as f:
            f.write("1.3.4")
        with open(os.path.join(target, "server", "config", "server.json"), "w", encoding="utf-8") as f:
            json.dump({"custom_user_port": 9443, "market": {"type": 6, "client_version": "2.40.16"}}, f)

        with open(os.path.join(stage, "VERSION"), "w", encoding="utf-8") as f:
            f.write("1.3.8")
        with open(os.path.join(stage, "server", "config", "server.json"), "w", encoding="utf-8") as f:
            json.dump({"custom_user_port": 443, "market": {"type": 6, "client_version": "2.41.13"}}, f)

        r = self._run_ps(
            self.win_ps,
            os.path.join(ROOT_DIR, "launcher", "apply_update.ps1"),
            ["-StageDir", stage, "-TargetDir", target, "-NoRelaunch"],
        )
        self.assertEqual(r.returncode, 0, f"apply_update 失败: {r.stdout} {r.stderr}")
        with open(os.path.join(target, "server", "config", "server.json"), "r", encoding="utf-8-sig") as f:
            updated = json.load(f)
        self.assertEqual(updated["custom_user_port"], 9443, "不得覆盖用户自定义字段")
        self.assertEqual(updated["market"]["client_version"], "2.41.13", "应自动升级旧 market.client_version")

    def test_apply_update_bumps_newer_cdn_timestamps_and_preserves_paths(self):
        """Issue #2: apply_update 同步更新的 14 位 cdn 版本戳，同时保留 cdn.root_dir 与自定义配置。"""
        stage = os.path.join(self.tmp, "stage_cdn")
        target = os.path.join(self.tmp, "target_cdn")
        os.makedirs(os.path.join(stage, "server", "config"), exist_ok=True)
        os.makedirs(os.path.join(target, "server", "config"), exist_ok=True)

        with open(os.path.join(target, "VERSION"), "w", encoding="utf-8") as f:
            f.write("1.3.4")
        with open(os.path.join(target, "server", "config", "server.json"), "w", encoding="utf-8") as f:
            json.dump({
                "custom_user_port": 9443,
                "market": {"type": 6, "client_version": "2.40.16"},
                "cdn": {
                    "version": "20261202213817",
                    "version_sd": "20261202213817",
                    "mirror_version": "20261202213817",
                    "gamedata_version": "20261209135352",
                    "root_dir": "E:\\MyCustomCDN",
                    "gamedata_root_dir": "gamedata",
                    "resolution": "HD",
                },
            }, f)

        with open(os.path.join(stage, "VERSION"), "w", encoding="utf-8") as f:
            f.write("1.3.9")
        with open(os.path.join(stage, "server", "config", "server.json"), "w", encoding="utf-8") as f:
            json.dump({
                "custom_user_port": 443,
                "market": {"type": 6, "client_version": "2.41.13"},
                "cdn": {
                    "version": "20261218115003",
                    "version_sd": "20261218115003",
                    "mirror_version": "20261218115003",
                    "gamedata_version": "20261218133354",
                    "root_dir": "cdn",
                    "gamedata_root_dir": "gamedata",
                    "resolution": "SD",
                },
            }, f)

        r = self._run_ps(
            self.win_ps,
            os.path.join(ROOT_DIR, "launcher", "apply_update.ps1"),
            ["-StageDir", stage, "-TargetDir", target, "-NoRelaunch"],
        )
        self.assertEqual(r.returncode, 0, f"apply_update 失败: {r.stdout} {r.stderr}")
        with open(os.path.join(target, "server", "config", "server.json"), "r", encoding="utf-8-sig") as f:
            updated = json.load(f)
        self.assertEqual(updated["custom_user_port"], 9443)
        self.assertEqual(updated["market"]["client_version"], "2.41.13")
        self.assertEqual(updated["cdn"]["version"], "20261218115003")
        self.assertEqual(updated["cdn"]["version_sd"], "20261218115003")
        self.assertEqual(updated["cdn"]["mirror_version"], "20261218115003")
        self.assertEqual(updated["cdn"]["gamedata_version"], "20261218133354")
        self.assertEqual(updated["cdn"]["root_dir"], "E:\\MyCustomCDN", "不得覆盖用户自定义 cdn.root_dir")
        self.assertEqual(updated["cdn"]["resolution"], "HD", "不得覆盖用户清晰度设置")

    def test_official_update_check_prefers_manifest_client_version(self):
        """Issue #10: 旧 server.json 停在 2.40.16 但 manifest.json 为 2.41.13 时，不得误报需要等待适配。"""
        import base64
        import http.server
        import json as _json
        import sys as _sys
        import threading

        srv_dir = os.path.join(ROOT_DIR, "server")
        if srv_dir not in _sys.path:
            _sys.path.insert(0, srv_dir)
        import protocol as _proto

        launcher_exe = os.path.join(ROOT_DIR, "BD2Launcher.exe")
        ws = os.path.join(self.tmp, "off_mf_ws")
        game = os.path.join(self.tmp, "off_mf_game")
        os.makedirs(os.path.join(ws, "server", "config"), exist_ok=True)
        os.makedirs(os.path.join(ws, "client"), exist_ok=True)
        os.makedirs(os.path.join(game, "BrownDust II_Data", "Managed"), exist_ok=True)
        with open(os.path.join(ws, "server", "config", "server.json"), "w", encoding="utf-8") as f:
            _json.dump({"market": {"client_version": "2.40.16"}, "cdn": {"version": "20261218115003", "gamedata_version": "20261218122354"}}, f)
        with open(os.path.join(ws, "client", "manifest.json"), "w", encoding="utf-8") as f:
            _json.dump({"client_version": "2.41.13", "files": [{"path": "BrownDust II_Data\\Managed\\Assembly-CSharp.dll", "sha256": "A7041E00" + "0" * 56}], "current_patched": "970CF012"}, f)
        with open(os.path.join(game, "BrownDust II_Data", "Managed", "Assembly-CSharp.dll"), "wb") as f:
            f.write(b"dummy")

        maint_pb = _proto.encode("MaintenanceInfoResponse", {
            "MarketInfo": {"MarketType": 6, "Version": "2.41.13", "BundleVersion": "20261218115003", "MaintenanceType": 0, "DownloadUrl": "https://www.browndust2.com/"},
            "ConnectType": 0,
        })
        sinfo_pb = _proto.encode("ServerInfoResponse", {"InfoList": [{"GameDataVersion": "20261218122354"}]})

        class _H(http.server.BaseHTTPRequestHandler):
            def do_PUT(self):
                _ = self.rfile.read(int(self.headers.get("Content-Length") or "0"))
                pb = maint_pb if self.path == "/MaintenanceInfo" else sinfo_pb
                body = _json.dumps({"errorType": 0, "data": base64.b64encode(pb).decode("ascii")}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, fmt, *args):
                pass

        httpd = http.server.HTTPServer(("127.0.0.1", 0), _H)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            probe_ps = os.path.join(self.tmp, "probe_off_mf.ps1")
            _write_utf8_bom(
                probe_ps,
                "\n".join([
                    "$ErrorActionPreference = 'Stop'",
                    f"$env:BD2_OFFICIAL_CHECK_URL = 'http://127.0.0.1:{port}'",
                    f"$asm = [System.Reflection.Assembly]::LoadFrom('{launcher_exe}')",
                    "$flags = [System.Reflection.BindingFlags]'Public,NonPublic,Static'",
                    "$backend = $asm.GetType('BD2Launcher.Backend', $true)",
                    f"$res = $backend.GetMethod('CheckOfficialUpdateInfo', $flags).Invoke($null, @('{ws}', '{game}'))",
                    "if ($res.LocalClientVersion -ne '2.41.13') { throw ('LocalClientVersion=' + $res.LocalClientVersion) }",
                    "if ($res.HasClientUpdate) { throw 'expected HasClientUpdate=false' }",
                    "Write-Host 'MANIFEST_VER_OK'",
                ]) + "\n",
            )
            r = self._run_ps(self.win_ps, probe_ps)
            self.assertEqual(r.returncode, 0, f"manifest 版本识别失败: {r.stdout} {r.stderr}")
            self.assertIn("MANIFEST_VER_OK", r.stdout)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_profile_lib_ps51_reg_import_no_native_error(self):
        """回归 Issue #2：Windows PowerShell 5.1 + Stop 模式下 reg.exe import 的 stderr 成功提示不得触发 NativeCommandError。"""
        import uuid

        reg_subkey = f"Software\\BD2SelfHost_Test_{uuid.uuid4().hex[:12]}"
        reg_path = f"HKCU\\{reg_subkey}"
        prof_lib = os.path.join(self.tmp, "profile_lib_test.ps1")
        shutil.copy2(os.path.join(ROOT_DIR, "client", "env_config.ps1"), os.path.join(self.tmp, "env_config.ps1"))
        with open(os.path.join(ROOT_DIR, "client", "profile_lib.ps1"), "r", encoding="utf-8-sig") as f:
            src = f.read()
        _write_utf8_bom(prof_lib, src)

        state_root = os.path.join(self.tmp, "profile_state")
        probe_ps = os.path.join(self.tmp, "probe_profile_reg.ps1")
        _write_utf8_bom(
            probe_ps,
            "\n".join([
                "$ErrorActionPreference = 'Stop'",
                "$env:BD2_SKIP_REG_PROFILE = '0'",
                f". '{prof_lib}'",
                f"$RegPath = '{reg_path}'",
                f"$Profiles = '{state_root}'",
                "try {",
                "  # 1. 注册表键尚不存在时 Save-Profile 应安静跳过而非报错",
                "  Save-Profile 'official'",
                "  # 2. 创建临时隔离测试键并导出/删除/恢复（覆盖 reg.exe import 写 stderr 的 PS 5.1 陷阱）",
                "  New-Item -Path ('Registry::' + $RegPath) -Force | Out-Null",
                "  New-ItemProperty -Path ('Registry::' + $RegPath) -Name 'TestVal' -Value 'hello_v1310' -PropertyType String -Force | Out-Null",
                "  Save-Profile 'official'",
                "  Set-ItemProperty -Path ('Registry::' + $RegPath) -Name 'TestVal' -Value 'overwritten'",
                "  Restore-Profile 'official'",
                "  $got = (Get-ItemProperty -Path ('Registry::' + $RegPath) -Name 'TestVal').TestVal",
                "  if ($got -ne 'hello_v1310') { throw ('Restored value mismatch: ' + $got) }",
                "  # 3. 键已删除时 Restore-Profile 也应正常导入不崩",
                "  Remove-Item -Path ('Registry::' + $RegPath) -Recurse -Force -ErrorAction SilentlyContinue",
                "  Restore-Profile 'official'",
                "  $got2 = (Get-ItemProperty -Path ('Registry::' + $RegPath) -Name 'TestVal').TestVal",
                "  if ($got2 -ne 'hello_v1310') { throw ('Restored value2 mismatch: ' + $got2) }",
                "  Write-Host 'PROFILE_REG_PS51_OK'",
                "} finally {",
                "  Remove-Item -Path ('Registry::' + $RegPath) -Recurse -Force -ErrorAction SilentlyContinue",
                "}",
            ]) + "\n",
        )
        r = self._run_ps(self.win_ps, probe_ps)
        self.assertEqual(r.returncode, 0, f"PS 5.1 Save/Restore-Profile 失败: stdout={r.stdout}\nstderr={r.stderr}")
        self.assertIn("PROFILE_REG_PS51_OK", r.stdout)

    def test_apply_private_upgrades_outdated_doorstop_and_bepinex_core(self):
        """Issue #13: apply_private.ps1 应以 client\\bepinex-base 为优先基准按 SHA-256 覆盖旧 Doorstop 与 BepInEx\\core，并保留用户配置。"""
        import hashlib
        ws, game, _prof = self._build_mock_workspace("upgrade_doorstop")
        shutil.copy2(os.path.join(ROOT_DIR, "client", "apply_private.ps1"), os.path.join(ws, "client", "apply_private.ps1"))

        # 将模拟游戏 DLL 置为 expectPatch（直接走快路径，避免调补丁链）
        patched_bytes = b"MOCK-PATCHED-DLL-V1311"
        patched_h8 = hashlib.sha256(patched_bytes).hexdigest()[:8].upper()
        with open(os.path.join(game, "BrownDust II_Data", "Managed", "Assembly-CSharp.dll"), "wb") as f:
            f.write(patched_bytes)
        mf_path = os.path.join(ws, "client", "manifest.json")
        with open(mf_path, "r", encoding="utf-8") as f:
            mf = json.load(f)
        mf["current_patched"] = patched_h8
        with open(mf_path, "w", encoding="utf-8") as f:
            json.dump(mf, f, ensure_ascii=False, indent=2)

        root_files = {
            "winhttp.dll": b"DOORSTOP-4.4.0-NEW",
            "doorstop_config.ini": b"[General]\ntarget_assembly=BepInEx\\core\\BepInEx.Preloader.dll\n",
            ".doorstop_version": b"4.4.0",
            "changelog.txt": b"new changelog 4.4.0",
        }
        old_files = {
            "winhttp.dll": b"DOORSTOP-3.4.0-OLD",
            "doorstop_config.ini": b"[UnityDoorstop]\ntargetAssembly=BepInEx\\core\\BepInEx.Preloader.dll\n",
            ".doorstop_version": b"3.4.0",
            "changelog.txt": b"old changelog 3.4.0",
        }
        base_dir = os.path.join(ws, "client", "bepinex-base")
        bak_dir = os.path.join(ws, "backups", "bepinex")
        os.makedirs(os.path.join(base_dir, "BepInEx", "core"), exist_ok=True)
        os.makedirs(os.path.join(bak_dir, "BepInEx", "core"), exist_ok=True)
        os.makedirs(os.path.join(game, "BepInEx", "core"), exist_ok=True)
        os.makedirs(os.path.join(game, "BepInEx", "config"), exist_ok=True)

        for name, data in root_files.items():
            with open(os.path.join(base_dir, name), "wb") as f:
                f.write(data)
        with open(os.path.join(base_dir, "BepInEx", "core", "BepInEx.Preloader.dll"), "wb") as f:
            f.write(b"PRELOADER-5.4.23.3-NEW")

        # 故意在 backups/bepinex 放旧版，验证 client/bepinex-base 优先级更高且不被污染
        for name, data in old_files.items():
            with open(os.path.join(bak_dir, name), "wb") as f:
                f.write(data)
            with open(os.path.join(game, name), "wb") as f:
                f.write(data)
        with open(os.path.join(bak_dir, "BepInEx", "core", "BepInEx.Preloader.dll"), "wb") as f:
            f.write(b"PRELOADER-OLD-BAK")
        with open(os.path.join(game, "BepInEx", "core", "BepInEx.Preloader.dll"), "wb") as f:
            f.write(b"PRELOADER-OLD-GAME")
        user_cfg = os.path.join(game, "BepInEx", "config", "user_custom.cfg")
        with open(user_cfg, "wb") as f:
            f.write(b"keep=true")

        r = self._run_ps(self.win_ps, os.path.join(ws, "client", "apply_private.ps1"), ["-GameDir", game])
        self.assertEqual(r.returncode, 0, f"apply_private.ps1 失败: stdout={r.stdout}\nstderr={r.stderr}")

        for name, expected in root_files.items():
            with open(os.path.join(game, name), "rb") as f:
                self.assertEqual(f.read(), expected, f"{name} 应已更新为 bepinex-base 新版")
        with open(os.path.join(game, "BepInEx", "core", "BepInEx.Preloader.dll"), "rb") as f:
            self.assertEqual(f.read(), b"PRELOADER-5.4.23.3-NEW", "BepInEx\\core\\BepInEx.Preloader.dll 应已更新")
        with open(user_cfg, "rb") as f:
            self.assertEqual(f.read(), b"keep=true", "用户 BepInEx\\config 文件不得被覆盖或删除")

        # 旧版应已备份到 backups/bepinex-old-*，且 backups/bepinex 未被覆写
        old_bak_dirs = [d for d in os.listdir(os.path.join(ws, "backups")) if d.startswith("bepinex-old-")]
        self.assertEqual(len(old_bak_dirs), 1, f"应生成带时间戳的 bepinex-old-* 备份目录: {old_bak_dirs}")
        old_bak_path = os.path.join(ws, "backups", old_bak_dirs[0])
        with open(os.path.join(old_bak_path, "winhttp.dll"), "rb") as f:
            self.assertEqual(f.read(), b"DOORSTOP-3.4.0-OLD")
        with open(os.path.join(old_bak_path, "BepInEx", "core", "BepInEx.Preloader.dll"), "rb") as f:
            self.assertEqual(f.read(), b"PRELOADER-OLD-GAME")
        with open(os.path.join(bak_dir, "winhttp.dll"), "rb") as f:
            self.assertEqual(f.read(), b"DOORSTOP-3.4.0-OLD", "backups\\bepinex 原基准不应被反向覆写")

    def test_launch_ps1_doorstop_mismatch_check(self):
        """Issue #13: launch.ps1 应通过 PS 5.1 语法校验，并在 Doorstop winhttp.dll 哈希不符时阻止私服启动。"""
        launch_path = os.path.join(ROOT_DIR, "client", "launch.ps1")
        with open(launch_path, "r", encoding="utf-8-sig") as f:
            src = f.read()
        self.assertIn("Doorstop/BepInEx mismatch", src)
        self.assertIn("LogOutput.log", src)
        self.assertIn("BepInEx\\core\\BepInEx.Preloader.dll", src)

        probe_ps = os.path.join(self.tmp, "probe_launch_syntax.ps1")
        _write_utf8_bom(
            probe_ps,
            "\n".join([
                "$ErrorActionPreference = 'Stop'",
                "$errs = $null",
                f"[System.Management.Automation.Language.Parser]::ParseFile('{launch_path}', [ref]$null, [ref]$errs) | Out-Null",
                "if ($errs -and $errs.Count -gt 0) { throw ('Parse errors: ' + $errs[0].Message) }",
                "Write-Host 'LAUNCH_PS51_SYNTAX_OK'",
            ]) + "\n",
        )
        r = self._run_ps(self.win_ps, probe_ps)
        self.assertEqual(r.returncode, 0, f"launch.ps1 PS 5.1 语法校验失败: {r.stdout} {r.stderr}")
        self.assertIn("LAUNCH_PS51_SYNTAX_OK", r.stdout)

    def test_deploy_plugins_ensures_hide_manager_game_object_true(self):
        """Issue #15: deploy_plugins.ps1 -Mode private 必须确保 BepInEx.cfg 的 HideManagerGameObject = true。"""
        ws, game, _prof = self._build_mock_workspace("bep_hide")
        deploy = os.path.join(ws, "client", "deploy_plugins.ps1")
        bep_cfg = os.path.join(game, "BepInEx", "config", "BepInEx.cfg")

        # 场景 A: BepInEx.cfg 不存在时自动创建
        r1 = self._run_ps(self.win_ps, deploy, ["-Mode", "private", "-GameDir", game])
        self.assertEqual(r1.returncode, 0, f"deploy_plugins.ps1 失败: {r1.stdout}\n{r1.stderr}")
        self.assertTrue(os.path.isfile(bep_cfg), "应自动生成 BepInEx.cfg")
        with open(bep_cfg, "r", encoding="utf-8") as f:
            txt1 = f.read()
        self.assertIn("[Chainloader]", txt1)
        self.assertIn("HideManagerGameObject = true", txt1)

        # 场景 B: 已存在且为 false 时覆写为 true，同时保留其他配置段
        with open(bep_cfg, "w", encoding="utf-8") as f:
            f.write("[Chainloader]\nHideManagerGameObject = false\n\n[Logging]\nEnabled = true\n")
        r2 = self._run_ps(self.win_ps, deploy, ["-Mode", "private", "-GameDir", game])
        self.assertEqual(r2.returncode, 0, f"deploy_plugins.ps1 二次运行失败: {r2.stdout}\n{r2.stderr}")
        with open(bep_cfg, "r", encoding="utf-8") as f:
            txt2 = f.read()
        self.assertIn("HideManagerGameObject = true", txt2)
        self.assertNotIn("HideManagerGameObject = false", txt2)
        self.assertIn("[Logging]", txt2)
        self.assertIn("Enabled = true", txt2)

    def test_mod_studio_ctrl_discovers_localappdata_python_past_windowsapps_stub(self):
        """Issue #15: mod_studio_ctrl.ps1 必须跳过 WindowsApps 别名，并在标准安装目录/stderr 告警下找到含 Pillow 的 Python。"""
        ctrl_path = os.path.join(ROOT_DIR, "tools", "mod_studio_ctrl.ps1")
        fake_root = os.path.join(self.tmp, "ms_root")
        fake_local = os.path.join(self.tmp, "ms_local")
        fake_winapps = os.path.join(self.tmp, "ms_winapps", "Microsoft", "WindowsApps")
        fake_py314_dir = os.path.join(fake_local, "Programs", "Python", "Python314")
        os.makedirs(fake_root, exist_ok=True)
        os.makedirs(fake_winapps, exist_ok=True)
        os.makedirs(fake_py314_dir, exist_ok=True)

        fake_stub = os.path.join(fake_winapps, "python.exe")
        fake_py314 = os.path.join(fake_py314_dir, "python.exe")
        with open(fake_stub, "wb") as f:
            f.write(b"STUB")
        with open(fake_py314, "wb") as f:
            f.write(b"MOCKPY314")

        probe_ps = os.path.join(self.tmp, "probe_mod_studio_py.ps1")
        _write_utf8_bom(
            probe_ps,
            "\n".join([
                "$ErrorActionPreference = 'Stop'",
                "$ast = [System.Management.Automation.Language.Parser]::ParseFile($args[0], [ref]$null, [ref]$null)",
                "foreach ($fnName in @('Test-PythonHasPil', 'Add-PythonCandidateList', 'Get-PythonPath')) {",
                "  $fn = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq $fnName }, $true) | Select-Object -First 1",
                "  if (-not $fn) { throw ('Missing function: ' + $fnName) }",
                "  Invoke-Expression $fn.Extent.Text",
                "}",
                "$RootDir = $args[1]",
                "$realPy = $args[2]",
                "$stubPy = $args[3]",
                "$expectedPy314 = (Get-Item -LiteralPath $args[4]).FullName",
                "if (Test-PythonHasPil -PyExe $stubPy) { throw 'WindowsApps stub should return false' }",
                "$env:PYTHONWARNINGS = 'always'",
                "if (-not (Test-PythonHasPil -PyExe $realPy)) { throw 'Real Python with Pillow should return true even under Stop' }",
                "function Test-PythonHasPil { param([string]$PyExe) return ((Test-Path -LiteralPath $PyExe) -and ((Get-Item -LiteralPath $PyExe).FullName -ieq $expectedPy314)) }",
                "$env:BD2_MOD_STUDIO_PYTHON = ''",
                "$env:BD2_PYTHON_EXE = ''",
                "$env:LOCALAPPDATA = $args[5]",
                "$env:PATH = (Split-Path -Parent $stubPy)",
                "$picked = Get-PythonPath",
                "if ($picked -ine $expectedPy314) { throw ('Expected ' + $expectedPy314 + ', got ' + $picked) }",
                "Write-Host ('DISCOVERED_OK=' + $picked)",
            ]) + "\n",
        )
        r = self._run_ps(
            self.win_ps,
            probe_ps,
            [ctrl_path, fake_root, sys.executable, fake_stub, fake_py314, fake_local],
        )
        self.assertEqual(r.returncode, 0, f"mod_studio_ctrl.ps1 Python 发现测试失败: stdout={r.stdout}\nstderr={r.stderr}")
        self.assertIn("DISCOVERED_OK=", r.stdout)

    def test_profile_lib_sanitizes_private_playerprefs_leak_on_official_switch(self):
        """Issue #18: Clear-PrivatePlayerPrefsLeak 必须清理自建服令牌与私有 BundleCache 路径，缺失快照时同时清理版本/自动登录键。"""
        import uuid
        lib_path = os.path.join(ROOT_DIR, "client", "profile_lib.ps1")
        test_key_sub = f"Software\\BD2SelfHost_Test_{uuid.uuid4().hex}"
        probe_ps = os.path.join(self.tmp, "probe_prefs_clean.ps1")
        _write_utf8_bom(
            probe_ps,
            "\n".join([
                "$ErrorActionPreference = 'Stop'",
                "$ast = [System.Management.Automation.Language.Parser]::ParseFile($args[0], [ref]$null, [ref]$null)",
                "$fn = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Clear-PrivatePlayerPrefsLeak' }, $true) | Select-Object -First 1",
                "if (-not $fn) { throw 'Missing Clear-PrivatePlayerPrefsLeak' }",
                "Invoke-Expression $fn.Extent.Text",
                "$regPs = 'HKCU:\\' + $args[1]",
                "function To-NullUtf8([string]$s) { $b = [System.Text.Encoding]::UTF8.GetBytes($s); $o = New-Object byte[] ($b.Length + 1); [System.Buffer]::BlockCopy($b, 0, $o, 0, $b.Length); return $o }",
                "New-Item -Path $regPs -Force | Out-Null",
                "try {",
                "  Set-ItemProperty -LiteralPath $regPs -Name 'BD2SelfHost_AuthToken_h985682465' -Value (To-NullUtf8 'bd2u_secret') -Type Binary",
                "  Set-ItemProperty -LiteralPath $regPs -Name 'AccessToken_h661897274' -Value (To-NullUtf8 'bd2u_tok') -Type Binary",
                "  Set-ItemProperty -LiteralPath $regPs -Name 'StandaloneCachingPathList_h1335817254' -Value (To-NullUtf8 '[\"D:\\\\BD2SelfHost\\\\client\\\\state\\\\private\\\\BundleCache\",\"D:\\\\Gamfs_BrownDust II\"]') -Type Binary",
                "  Set-ItemProperty -LiteralPath $regPs -Name 'game_data_version_h4282896641' -Value (To-NullUtf8 '20261218133354') -Type Binary",
                "  Set-ItemProperty -LiteralPath $regPs -Name 'bundle_catalog_version_h3949374808' -Value (To-NullUtf8 'HD/20261202213817') -Type Binary",
                "  Set-ItemProperty -LiteralPath $regPs -Name 'bundle_version_h2128257140' -Value (To-NullUtf8 'HD/20261202213817|HD/20261202213817') -Type Binary",
                "  Set-ItemProperty -LiteralPath $regPs -Name 'BuildPlayerVersion_h4033911322' -Value (To-NullUtf8 '2.40.16') -Type Binary",
                "  Set-ItemProperty -LiteralPath $regPs -Name 'IsAutoLogin_h601540819' -Value 1 -Type DWord",
                "  Set-ItemProperty -LiteralPath $regPs -Name 'StandaloneAutoLogin_h1463356620' -Value 1 -Type DWord",
                "  Set-ItemProperty -LiteralPath $regPs -Name 'neon_access_token_h1862384816' -Value (To-NullUtf8 'official_neon_tok') -Type Binary",
                "  Set-ItemProperty -LiteralPath $regPs -Name 'LanguageGame_h2027447897' -Value 5 -Type DWord",
                "  # Case A: gentle mode (existing official snapshot)",
                "  $c1 = @(Clear-PrivatePlayerPrefsLeak -RegistryPsPath $regPs)",
                "  $k1 = Get-Item -LiteralPath $regPs",
                "  $n1 = @($k1.GetValueNames())",
                "  if ($n1 -contains 'BD2SelfHost_AuthToken_h985682465') { throw 'BD2SelfHost_AuthToken not removed' }",
                "  if ($n1 -contains 'AccessToken_h661897274') { throw 'bd2u_ AccessToken not removed' }",
                "  if ($n1 -notcontains 'neon_access_token_h1862384816') { throw 'neon_access_token should be kept in gentle mode' }",
                "  if ($n1 -notcontains 'IsAutoLogin_h601540819') { throw 'IsAutoLogin should be kept in gentle mode' }",
                "  if ($n1 -notcontains 'LanguageGame_h2027447897') { throw 'LanguageGame should be kept' }",
                "  $cacheRaw = [byte[]]$k1.GetValue('StandaloneCachingPathList_h1335817254')",
                "  if ($cacheRaw[$cacheRaw.Length - 1] -ne 0) { throw 'StandaloneCachingPathList missing trailing null byte' }",
                "  $cacheStr = [System.Text.Encoding]::UTF8.GetString($cacheRaw).TrimEnd([char]0)",
                "  $cacheArr = @(ConvertFrom-Json -InputObject $cacheStr)",
                "  if ($cacheArr.Count -ne 1 -or $cacheArr[0] -ne 'D:\\Gamfs_BrownDust II') { throw ('Unexpected sanitized cache list: ' + $cacheStr) }",
                "  # Case B: missing official snapshot (-StripSessionAndVersionKeys)",
                "  $c2 = @(Clear-PrivatePlayerPrefsLeak -RegistryPsPath $regPs -StripSessionAndVersionKeys)",
                "  $k2 = Get-Item -LiteralPath $regPs",
                "  $n2 = @($k2.GetValueNames())",
                "  foreach ($shouldDrop in @('game_data_version_h4282896641','bundle_catalog_version_h3949374808','bundle_version_h2128257140','BuildPlayerVersion_h4033911322','IsAutoLogin_h601540819','StandaloneAutoLogin_h1463356620')) {",
                "    if ($n2 -contains $shouldDrop) { throw ('Missing-snapshot mode failed to remove ' + $shouldDrop) }",
                "  }",
                "  if ($n2 -notcontains 'LanguageGame_h2027447897') { throw 'LanguageGame must survive missing-snapshot cleanup' }",
                "  # Case C: StandaloneCachingPathList containing ONLY private BundleCache -> removed entirely",
                "  Set-ItemProperty -LiteralPath $regPs -Name 'StandaloneCachingPathList_h1335817254' -Value (To-NullUtf8 '[\"D:\\\\BD2SelfHost\\\\client\\\\state\\\\private\\\\BundleCache\"]') -Type Binary",
                "  $c3 = @(Clear-PrivatePlayerPrefsLeak -RegistryPsPath $regPs)",
                "  $n3 = @((Get-Item -LiteralPath $regPs).GetValueNames())",
                "  if ($n3 -contains 'StandaloneCachingPathList_h1335817254') { throw 'Private-only StandaloneCachingPathList should be removed' }",
                "  Write-Host ('SANITIZE_OK c1=' + $c1.Count + ' c2=' + $c2.Count + ' c3=' + $c3.Count)",
                "} finally {",
                "  Remove-Item -LiteralPath $regPs -Recurse -Force -ErrorAction SilentlyContinue",
                "}",
            ]) + "\n",
        )
        r = self._run_ps(self.win_ps, probe_ps, [lib_path, test_key_sub])
        self.assertEqual(r.returncode, 0, f"PlayerPrefs 泄漏清理测试失败: stdout={r.stdout}\nstderr={r.stderr}")
        self.assertIn("SANITIZE_OK", r.stdout)

    def test_switch_official_archives_stale_addressables_catalog_and_supports_clean_mode(self):
        """Issue #18: switch_official.ps1 应归档旧版 catalog_alpha.json，并支持 -Clean 纯净移除 BepInEx。"""
        import time as _time
        ws, game, prof = self._build_mock_workspace("stale_cat")
        _write_utf8_bom(os.path.join(ws, "client", "fix_integrity.ps1"), "param([string]$Mode,[string]$GameDir,[switch]$Check,[switch]$Revert)\nexit 0\n")

        sa_aa = os.path.join(game, "BrownDust II_Data", "StreamingAssets", "aa")
        off_aa = os.path.join(ws, "client", "state", "official", "com.unity.addressables")
        os.makedirs(sa_aa, exist_ok=True)
        os.makedirs(off_aa, exist_ok=True)

        with open(os.path.join(sa_aa, "catalog.json"), "wb") as f:
            f.write(b"X" * 200)
        stale_cat = os.path.join(off_aa, "catalog_alpha.json")
        with open(stale_cat, "wb") as f:
            f.write(b"S" * 50)
        with open(os.path.join(off_aa, "catalog_alpha.hash"), "wb") as f:
            f.write(b"oldhash")
        with open(os.path.join(off_aa, "file.json"), "wb") as f:
            f.write(b"{}")
        old_ts = _time.time() - (72 * 3600)
        os.utime(stale_cat, (old_ts, old_ts))

        # 放入 winhttp.dll 以验证 -Clean 会完全移走
        winhttp_path = os.path.join(game, "winhttp.dll")
        with open(winhttp_path, "wb") as f:
            f.write(b"DOORSTOP")

        env = {"USERPROFILE": prof, "BD2_SKIP_REG_PROFILE": "1"}
        r1 = self._run_ps(self.win_ps, os.path.join(ws, "client", "switch_official.ps1"), ["-GameDir", game], env=env)
        self.assertEqual(r1.returncode, 0, f"switch_official 失败: stdout={r1.stdout}\nstderr={r1.stderr}")
        self.assertFalse(os.path.exists(stale_cat), "旧版 catalog_alpha.json 应已被归档移走")
        backup_dirs = [d for d in os.listdir(off_aa) if d.startswith("_stale_backup_")]
        self.assertEqual(len(backup_dirs), 1, f"应生成 _stale_backup_* 目录: {backup_dirs}")
        self.assertTrue(os.path.isfile(os.path.join(off_aa, backup_dirs[0], "catalog_alpha.json")))
        self.assertTrue(os.path.isfile(winhttp_path), "默认 switch_official（非 -Clean）应保留 winhttp.dll")

        # 放入新版 catalog_alpha.json 并运行 -Clean
        fresh_cat = os.path.join(off_aa, "catalog_alpha.json")
        with open(fresh_cat, "wb") as f:
            f.write(b"F" * 200)
        r2 = self._run_ps(self.win_ps, os.path.join(ws, "client", "switch_official.ps1"), ["-GameDir", game, "-Clean"], env=env)
        self.assertEqual(r2.returncode, 0, f"switch_official -Clean 失败: stdout={r2.stdout}\nstderr={r2.stderr}")
        self.assertTrue(os.path.isfile(fresh_cat), "新版 catalog_alpha.json 不应被归档")
        self.assertFalse(os.path.exists(winhttp_path), "-Clean 模式应移走 winhttp.dll")
        self.assertFalse(os.path.exists(os.path.join(game, "BepInEx")), "-Clean 模式应移走 BepInEx 目录")

    def test_fix_integrity_checks_game_exe_not_only_parent_dir(self):
        """Issue #18: fix_integrity.ps1 与 setup_env.ps1 必须直接校验 BrownDust II.exe 完整性且通过 PS 5.1 语法检查。"""
        fix_path = os.path.join(ROOT_DIR, "client", "fix_integrity.ps1")
        setup_path = os.path.join(ROOT_DIR, "launcher", "setup_env.ps1")
        with open(fix_path, "r", encoding="utf-8-sig") as f:
            fix_src = f.read()
        with open(setup_path, "r", encoding="utf-8-sig") as f:
            setup_src = f.read()
        self.assertIn("BrownDust II.exe", fix_src, "fix_integrity.ps1 必须显式校验 BrownDust II.exe")
        self.assertIn("icacls $exePath /setintegritylevel $want", fix_src)
        self.assertIn("BrownDust II.exe", setup_src, "setup_env.ps1 必须显式校验 BrownDust II.exe")
        self.assertIn("$exeLevel", setup_src)

        probe_ps = os.path.join(self.tmp, "probe_integ_syntax.ps1")
        _write_utf8_bom(
            probe_ps,
            "\n".join([
                "$ErrorActionPreference = 'Stop'",
                "foreach ($p in $args) {",
                "  $errs = $null",
                "  [System.Management.Automation.Language.Parser]::ParseFile($p, [ref]$null, [ref]$errs) | Out-Null",
                "  if ($errs -and $errs.Count -gt 0) { throw ($p + ' parse error: ' + $errs[0].Message) }",
                "}",
                "Write-Host 'INTEG_SYNTAX_OK'",
            ]) + "\n",
        )
        r = self._run_ps(self.win_ps, probe_ps, [fix_path, setup_path])
        self.assertEqual(r.returncode, 0, f"fix_integrity/setup_env PS 5.1 语法检查失败: {r.stdout} {r.stderr}")
        self.assertIn("INTEG_SYNTAX_OK", r.stdout)

    def test_sync_gamedata_regenerates_missing_idcard_table_even_when_hashes_match(self):
        """Issue #18: 热更新补丁缺少 analysis/export/common/IdCardpictorialBookTable.jsonl 时，即使哈希未变也必须触发重解包。"""
        import hashlib
        from unittest import mock
        from tools import sync_official_hotfix as soh

        sbx = os.path.join(self.tmp, "soh_sbx")
        off_state = os.path.join(sbx, "official")
        dt_dir = os.path.join(off_state, "Data", "t")
        gd_out = os.path.join(sbx, "gamedata")
        exp_dir = os.path.join(sbx, "analysis_export")
        ver = "20261218122354"
        os.makedirs(dt_dir, exist_ok=True)
        os.makedirs(os.path.join(gd_out, ver, "release"), exist_ok=True)
        os.makedirs(os.path.join(exp_dir, "common"), exist_ok=True)

        common_sha1 = hashlib.sha1(b"common_v1").hexdigest().upper()
        common_path = os.path.join(dt_dir, common_sha1)
        with open(common_path, "wb") as f:
            f.write(b"MOCK-ENCRYPTED-COMMON-DB")
        common_hash = hashlib.sha256(b"MOCK-ENCRYPTED-COMMON-DB").hexdigest()
        with open(os.path.join(gd_out, ver, "release", "common-dbdata.bin"), "wb") as f:
            f.write(b"BIN")
        with open(os.path.join(gd_out, ver, "release", "common-dbdata.info"), "wb") as f:
            f.write(b"INFO")

        proto_path = os.path.join(sbx, "proto.json")
        with open(proto_path, "w", encoding="utf-8") as f:
            json.dump([{"name": "CommonDb", "dbName": "common"}], f)

        server_cfg = {
            "market": {"client_version": "2.41.13"},
            "cdn": {"gamedata_version": ver},
        }
        prev_state = {"db_hashes": {common_sha1: common_hash}}
        with (
            mock.patch.object(soh, "OFFICIAL_STATE", off_state),
            mock.patch.object(soh, "GAMEDATA_OUT_DIR", gd_out),
            mock.patch.object(soh, "ANALYSIS_EXPORT_DIR", exp_dir),
            mock.patch.object(soh, "PROTO_MANIFEST", proto_path),
        ):
            changed, info = soh._sync_gamedata(server_cfg, {"gamedata_version": ver}, prev_state, check_only=True, force=False)
        self.assertTrue(changed, "缺少 IdCardpictorialBookTable.jsonl 时必须触发同步")
        self.assertGreaterEqual(int(info.get("changed_dbs") or 0), 1)


if __name__ == "__main__":
    unittest.main()
