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


if __name__ == "__main__":
    unittest.main()
