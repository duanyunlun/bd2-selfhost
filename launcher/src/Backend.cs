using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace BD2Launcher
{
    internal static partial class Backend
    {
        private static readonly JavaScriptSerializer JsonSer = new JavaScriptSerializer();

        public static string ResolveRootDir()
        {
            string exeDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            if (File.Exists(Path.Combine(exeDir, "client", "launch.ps1")))
            {
                return exeDir;
            }
            string parent = Path.GetDirectoryName(exeDir);
            if (!string.IsNullOrEmpty(parent) && File.Exists(Path.Combine(parent, "client", "launch.ps1")))
            {
                return parent;
            }
            if (Directory.Exists(@"D:\BD2SelfHost"))
            {
                return @"D:\BD2SelfHost";
            }
            return exeDir;
        }

        public static string GetWinPowerShellExe()
        {
            return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), @"WindowsPowerShell\v1.0\powershell.exe");
        }

        private static bool CanLaunchDirect(string exePath)
        {
            if (string.IsNullOrEmpty(exePath) || !File.Exists(exePath)) return false;
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = exePath;
                psi.Arguments = "-NoProfile -NonInteractive -Command exit 0";
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                using (Process p = Process.Start(psi))
                {
                    if (p == null) return false;
                    if (!p.WaitForExit(3000))
                    {
                        try { p.Kill(); } catch { }
                    }
                    return true;
                }
            }
            catch
            {
                return false;
            }
        }

        private static void AddUniqueCandidate(List<string> list, HashSet<string> seen, string path)
        {
            if (string.IsNullOrEmpty(path)) return;
            if (seen.Add(path)) list.Add(path);
        }

        public static string ResolvePsExe()
        {
            List<string> candidates = new List<string>();
            HashSet<string> seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

            try
            {
                string pw64 = Environment.GetEnvironmentVariable("ProgramW6432");
                if (!string.IsNullOrEmpty(pw64))
                {
                    AddUniqueCandidate(candidates, seen, Path.Combine(pw64, @"PowerShell\7\pwsh.exe"));
                }
            }
            catch { }

            AddUniqueCandidate(candidates, seen, Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), @"PowerShell\7\pwsh.exe"));

            string pathEnv = Environment.GetEnvironmentVariable("PATH") ?? "";
            string[] parts = pathEnv.Split(';');
            for (int i = 0; i < parts.Length; i++)
            {
                string dir = parts[i].Trim();
                if (dir.Length == 0) continue;
                try
                {
                    AddUniqueCandidate(candidates, seen, Path.Combine(dir, "pwsh.exe"));
                }
                catch { }
            }

            for (int i = 0; i < candidates.Count; i++)
            {
                if (CanLaunchDirect(candidates[i])) return candidates[i];
            }
            return GetWinPowerShellExe();
        }

        public static void LoadLocalConfig(string rootDir, out string gameDir, out string cacheDir, out string pythonExe, out bool skipSync)
        {
            string language;
            LoadLocalConfig(rootDir, out gameDir, out cacheDir, out pythonExe, out skipSync, out language);
        }

        public static void LoadLocalConfig(string rootDir, out string gameDir, out string cacheDir, out string pythonExe, out bool skipSync, out string language)
        {
            gameDir = "";
            cacheDir = "";
            pythonExe = "";
            skipSync = false;
            language = "";
            string cfgPath = Path.Combine(rootDir, "launcher", "config.json");
            if (!File.Exists(cfgPath)) return;
            try
            {
                string raw = File.ReadAllText(cfgPath, Encoding.UTF8);
                Dictionary<string, object> d = JsonSer.DeserializeObject(raw) as Dictionary<string, object>;
                if (d == null) return;
                if (d.ContainsKey("game_dir") && d["game_dir"] != null) gameDir = Convert.ToString(d["game_dir"]);
                if (d.ContainsKey("cache_dir") && d["cache_dir"] != null) cacheDir = Convert.ToString(d["cache_dir"]);
                if (d.ContainsKey("python_exe") && d["python_exe"] != null) pythonExe = Convert.ToString(d["python_exe"]);
                if (d.ContainsKey("skip_hotfix_sync") && d["skip_hotfix_sync"] != null) skipSync = Convert.ToBoolean(d["skip_hotfix_sync"]);
                if (d.ContainsKey("language") && d["language"] != null) language = Convert.ToString(d["language"]);
            }
            catch { }
        }

        public static void SaveLocalConfig(string rootDir, string gameDir, string cacheDir, string pythonExe, bool skipSync, string language = null)
        {
            string dir = Path.Combine(rootDir, "launcher");
            if (!Directory.Exists(dir)) Directory.CreateDirectory(dir);
            string cfgPath = Path.Combine(dir, "config.json");
            string langToSave = language;
            if (langToSave == null)
            {
                string oGd, oCd, oPy, oLang;
                bool oSkip;
                LoadLocalConfig(rootDir, out oGd, out oCd, out oPy, out oSkip, out oLang);
                langToSave = string.IsNullOrEmpty(oLang) ? I18n.LangCode : oLang;
            }
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["game_dir"] = gameDir ?? "";
            d["cache_dir"] = cacheDir ?? "";
            d["python_exe"] = pythonExe ?? "";
            d["skip_hotfix_sync"] = skipSync;
            d["language"] = langToSave ?? "";
            string json = JsonSer.Serialize(d);
            File.WriteAllText(cfgPath, json, new UTF8Encoding(false));
        }

        public static void SaveLanguageConfig(string rootDir, string language)
        {
            string gd, cd, py, oldLang;
            bool skip;
            LoadLocalConfig(rootDir, out gd, out cd, out py, out skip, out oldLang);
            SaveLocalConfig(rootDir, gd, cd, py, skip, language);
        }

        public static bool IsPortOpen(string host, int port, int timeoutMs)
        {
            TcpClient client = null;
            try
            {
                client = new TcpClient();
                IAsyncResult ar = client.BeginConnect(host, port, null, null);
                bool ok = ar.AsyncWaitHandle.WaitOne(timeoutMs, false);
                if (!ok) return false;
                client.EndConnect(ar);
                return true;
            }
            catch
            {
                return false;
            }
            finally
            {
                if (client != null) { try { client.Close(); } catch { } }
            }
        }

        public static string FormatAdminSummary(LauncherEnv env)
        {
            if (env == null || !env.HasAdminSummary) return "";
            string sName = string.IsNullOrEmpty(env.SummarySlotName)
                ? I18n.T("默认", "Default")
                : env.SummarySlotName;
            return I18n.F(
                "当前存档：#{0}「{1}」  ·  金币 {2:N0}  ·  免费钻 {3:N0}  ·  角色 {4} / 服装 {5}",
                "Active Save: #{0} \"{1}\"  ·  Gold {2:N0}  ·  Free Dia {3:N0}  ·  Chars {4} / Costumes {5}",
                env.SummarySlotNo ?? "?", sName, env.SummaryGold, env.SummaryDia, env.SummaryChars, env.SummaryCsts);
        }

        public static bool FetchAdminSummary(LauncherEnv env)
        {
            if (env == null || !IsPortOpen("127.0.0.1", 8899, 250)) return false;
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:8899/admin/summary");
                req.Timeout = 1200;
                req.ReadWriteTimeout = 1200;
                using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                using (Stream st = resp.GetResponseStream())
                using (StreamReader sr = new StreamReader(st, Encoding.UTF8))
                {
                    string json = sr.ReadToEnd();
                    Dictionary<string, object> d = JsonSer.DeserializeObject(json) as Dictionary<string, object>;
                    if (d == null) return false;
                    Dictionary<string, object> slot = d.ContainsKey("slot") ? d["slot"] as Dictionary<string, object> : null;
                    Dictionary<string, object> user = d.ContainsKey("user") ? d["user"] as Dictionary<string, object> : null;
                    Dictionary<string, object> cnt  = d.ContainsKey("counts") ? d["counts"] as Dictionary<string, object> : null;
                    env.SummarySlotNo = (slot != null && slot.ContainsKey("slot_no")) ? Convert.ToString(slot["slot_no"]) : "?";
                    env.SummarySlotName = (slot != null && slot.ContainsKey("slot_name")) ? Convert.ToString(slot["slot_name"]) : "";
                    env.SummaryGold = (user != null && user.ContainsKey("Gold")) ? Convert.ToInt64(user["Gold"]) : 0;
                    env.SummaryDia  = (user != null && user.ContainsKey("FreeJewelry")) ? Convert.ToInt64(user["FreeJewelry"]) : 0;
                    env.SummaryChars = (cnt != null && cnt.ContainsKey("characters")) ? Convert.ToInt32(cnt["characters"]) : 0;
                    env.SummaryCsts  = (cnt != null && cnt.ContainsKey("costumes")) ? Convert.ToInt32(cnt["costumes"]) : 0;
                    env.HasAdminSummary = true;
                    env.SummaryLine = FormatAdminSummary(env);
                    return true;
                }
            }
            catch
            {
                return false;
            }
        }

        public static string FetchAdminSummaryLine()
        {
            LauncherEnv tmp = new LauncherEnv();
            return FetchAdminSummary(tmp) ? tmp.SummaryLine : "";
        }

        public sealed class UpdateCheckResult
        {
            public bool HasUpdate;
            public string CurrentVersion = "";
            public string LatestVersion = "";
            public string LatestTag = "";
            public string Title = "";
            public string Url = "https://github.com/duanyunlun/bd2-selfhost/releases";
            public string UpdateZipUrl = "";
            public string Sha256SumsUrl = "";
        }

        public static string ReadLocalVersion(string rootDir)
        {
            try
            {
                string vp = Path.Combine(rootDir, "VERSION");
                if (File.Exists(vp))
                {
                    string v = (File.ReadAllText(vp, Encoding.UTF8) ?? "").Trim().TrimStart('v', 'V');
                    if (v.Length > 0) return v;
                }
            }
            catch { }
            return "1.3.18";
        }

        public static int CompareSemVer(string a, string b)
        {
            int[] pa = ParseSemVer(a);
            int[] pb = ParseSemVer(b);
            int n = Math.Max(pa.Length, pb.Length);
            for (int i = 0; i < n; i++)
            {
                int va = i < pa.Length ? pa[i] : 0;
                int vb = i < pb.Length ? pb[i] : 0;
                if (va != vb) return va < vb ? -1 : 1;
            }
            return 0;
        }

        private static int[] ParseSemVer(string s)
        {
            string raw = (s ?? "").Trim().TrimStart('v', 'V');
            if (raw.Length == 0) return new int[0];
            int dash = raw.IndexOfAny(new char[] { '-', '+' });
            if (dash >= 0) raw = raw.Substring(0, dash);
            string[] parts = raw.Split('.');
            List<int> nums = new List<int>(parts.Length);
            for (int i = 0; i < parts.Length; i++)
            {
                string p = parts[i].Trim();
                int end = 0;
                while (end < p.Length && char.IsDigit(p[end])) end++;
                if (end == 0) break;
                int val;
                if (int.TryParse(p.Substring(0, end), out val)) nums.Add(val);
            }
            return nums.ToArray();
        }

        private static void FillDefaultAssetUrls(UpdateCheckResult res)
        {
            if (res == null) return;
            if (string.IsNullOrEmpty(res.LatestTag) && !string.IsNullOrEmpty(res.LatestVersion))
            {
                res.LatestTag = "v" + res.LatestVersion.TrimStart('v', 'V');
            }
            if (string.IsNullOrEmpty(res.LatestTag)) return;
            string relBase = "https://github.com/duanyunlun/bd2-selfhost/releases";
            if (!string.IsNullOrEmpty(res.Url))
            {
                int idx = res.Url.IndexOf("/releases", StringComparison.OrdinalIgnoreCase);
                if (idx > 0) relBase = res.Url.Substring(0, idx + "/releases".Length);
            }
            string dlBase = relBase.TrimEnd('/') + "/download/" + res.LatestTag;
            if (string.IsNullOrEmpty(res.UpdateZipUrl)) res.UpdateZipUrl = dlBase + "/BD2SelfHost-" + res.LatestTag + "-Update.zip";
            if (string.IsNullOrEmpty(res.Sha256SumsUrl)) res.Sha256SumsUrl = dlBase + "/SHA256SUMS.txt";
        }

        private static bool TryParseUpdateJson(string jsonText, string current, UpdateCheckResult res)
        {
            Dictionary<string, object> d = JsonSer.DeserializeObject(jsonText) as Dictionary<string, object>;
            if (d == null) return false;
            bool enabled = !d.ContainsKey("enabled") || Convert.ToBoolean(d["enabled"]);
            if (!enabled) return true;
            string lat = d.ContainsKey("latest_version") ? Convert.ToString(d["latest_version"]) : "";
            string relUrl = d.ContainsKey("release_url") ? Convert.ToString(d["release_url"]) : "";
            string title = d.ContainsKey("release_title") ? Convert.ToString(d["release_title"]) : "";
            string tag = d.ContainsKey("latest_tag") ? Convert.ToString(d["latest_tag"]) : "";
            string zipUrl = d.ContainsKey("update_zip_url") ? Convert.ToString(d["update_zip_url"]) : "";
            string sumsUrl = d.ContainsKey("sha256sums_url") ? Convert.ToString(d["sha256sums_url"]) : "";
            bool hasCheckedKey = d.ContainsKey("checked");
            bool checkedOk = !hasCheckedKey || Convert.ToBoolean(d["checked"]);
            if (checkedOk && !string.IsNullOrEmpty(lat))
            {
                res.LatestVersion = lat.TrimStart('v', 'V');
                res.LatestTag = string.IsNullOrEmpty(tag) ? ("v" + res.LatestVersion) : tag.Trim();
                res.Title = title ?? "";
                if (!string.IsNullOrEmpty(relUrl)) res.Url = relUrl;
                if (!string.IsNullOrEmpty(zipUrl)) res.UpdateZipUrl = zipUrl;
                if (!string.IsNullOrEmpty(sumsUrl)) res.Sha256SumsUrl = sumsUrl;
                FillDefaultAssetUrls(res);
                res.HasUpdate = d.ContainsKey("has_update")
                    ? Convert.ToBoolean(d["has_update"])
                    : CompareSemVer(res.LatestVersion, current) > 0;
                return true;
            }
            return false;
        }

        public static UpdateCheckResult CheckUpdateInfo(string rootDir)
        {
            string current = ReadLocalVersion(rootDir);
            UpdateCheckResult res = new UpdateCheckResult { CurrentVersion = current };

            // 0) Optional test override endpoint
            string customUrl = Environment.GetEnvironmentVariable("BD2_UPDATE_CHECK_URL");
            if (!string.IsNullOrEmpty(customUrl))
            {
                try
                {
                    HttpWebRequest creq = (HttpWebRequest)WebRequest.Create(customUrl);
                    creq.Timeout = 2500;
                    creq.ReadWriteTimeout = 2500;
                    using (HttpWebResponse cresp = (HttpWebResponse)creq.GetResponse())
                    using (Stream cst = cresp.GetResponseStream())
                    using (StreamReader csr = new StreamReader(cst, Encoding.UTF8))
                    {
                        if (TryParseUpdateJson(csr.ReadToEnd(), current, res)) return res;
                    }
                }
                catch { }
            }

            // 1) Prefer local server cached check when Admin portal (8899) is already listening
            if (IsPortOpen("127.0.0.1", 8899, 250))
            {
                try
                {
                    HttpWebRequest lreq = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:8899/auth/update_check");
                    lreq.Timeout = 1800;
                    lreq.ReadWriteTimeout = 1800;
                    using (HttpWebResponse lresp = (HttpWebResponse)lreq.GetResponse())
                    using (Stream lst = lresp.GetResponseStream())
                    using (StreamReader lsr = new StreamReader(lst, Encoding.UTF8))
                    {
                        if (TryParseUpdateJson(lsr.ReadToEnd(), current, res)) return res;
                    }
                }
                catch { }
            }

            // 2) Fallback: direct GitHub latest API -> web redirect check
            try { ServicePointManager.SecurityProtocol |= (SecurityProtocolType)3072; } catch { }
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create("https://api.github.com/repos/duanyunlun/bd2-selfhost/releases/latest");
                req.Timeout = 3500;
                req.ReadWriteTimeout = 3500;
                req.UserAgent = "BD2SelfHost/" + current;
                req.Accept = "application/vnd.github+json";
                using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                using (Stream st = resp.GetResponseStream())
                using (StreamReader sr = new StreamReader(st, Encoding.UTF8))
                {
                    Dictionary<string, object> d = JsonSer.DeserializeObject(sr.ReadToEnd()) as Dictionary<string, object>;
                    string tag = d != null && d.ContainsKey("tag_name") ? Convert.ToString(d["tag_name"]) : "";
                    if (!string.IsNullOrEmpty(tag))
                    {
                        res.LatestTag = tag.Trim();
                        res.LatestVersion = tag.TrimStart('v', 'V');
                        res.Title = d.ContainsKey("name") ? Convert.ToString(d["name"]) : tag;
                        string hu = d.ContainsKey("html_url") ? Convert.ToString(d["html_url"]) : "";
                        if (!string.IsNullOrEmpty(hu)) res.Url = hu;
                        if (d.ContainsKey("assets") && d["assets"] is ArrayList)
                        {
                            ArrayList assets = (ArrayList)d["assets"];
                            for (int i = 0; i < assets.Count; i++)
                            {
                                Dictionary<string, object> a = assets[i] as Dictionary<string, object>;
                                if (a == null) continue;
                                string aname = a.ContainsKey("name") ? Convert.ToString(a["name"]) : "";
                                string dl = a.ContainsKey("browser_download_url") ? Convert.ToString(a["browser_download_url"]) : "";
                                if (string.IsNullOrEmpty(aname) || string.IsNullOrEmpty(dl)) continue;
                                if (aname.EndsWith("-Update.zip", StringComparison.OrdinalIgnoreCase)) res.UpdateZipUrl = dl;
                                else if (string.Equals(aname, "SHA256SUMS.txt", StringComparison.OrdinalIgnoreCase)) res.Sha256SumsUrl = dl;
                            }
                        }
                        FillDefaultAssetUrls(res);
                        res.HasUpdate = CompareSemVer(res.LatestVersion, current) > 0;
                        return res;
                    }
                }
            }
            catch { }

            try
            {
                HttpWebRequest wreq = (HttpWebRequest)WebRequest.Create("https://github.com/duanyunlun/bd2-selfhost/releases/latest");
                wreq.AllowAutoRedirect = false;
                wreq.Timeout = 3500;
                wreq.ReadWriteTimeout = 3500;
                wreq.UserAgent = "BD2SelfHost/" + current;
                using (HttpWebResponse wresp = (HttpWebResponse)wreq.GetResponse())
                {
                    string loc = wresp.Headers["Location"] ?? "";
                    int idx = loc.IndexOf("/releases/tag/", StringComparison.OrdinalIgnoreCase);
                    if (idx >= 0)
                    {
                        string tag = loc.Substring(idx + "/releases/tag/".Length).Trim();
                        int q = tag.IndexOfAny(new char[] { '?', '#' });
                        if (q >= 0) tag = tag.Substring(0, q);
                        if (tag.Length > 0)
                        {
                            res.LatestTag = tag;
                            res.LatestVersion = tag.TrimStart('v', 'V');
                            res.Title = tag;
                            res.Url = "https://github.com/duanyunlun/bd2-selfhost/releases/tag/" + tag;
                            FillDefaultAssetUrls(res);
                            res.HasUpdate = CompareSemVer(res.LatestVersion, current) > 0;
                        }
                    }
                }
            }
            catch { }
            return res;
        }

        private static string[] BuildMirrorCandidates(string primaryUrl)
        {
            List<string> list = new List<string>();
            if (string.IsNullOrEmpty(primaryUrl)) return list.ToArray();
            list.Add(primaryUrl);
            if (primaryUrl.StartsWith("https://github.com/", StringComparison.OrdinalIgnoreCase))
            {
                list.Add("https://gh-proxy.com/" + primaryUrl);
                list.Add("https://ghfast.top/" + primaryUrl);
            }
            return list.ToArray();
        }


        private static string EscapeWinArgv(string s)
        {
            StringBuilder sb = new StringBuilder("\"");
            int bs = 0;
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                if (c == '\\')
                {
                    bs++;
                }
                else if (c == '"')
                {
                    sb.Append('\\', bs * 2 + 1);
                    sb.Append('"');
                    bs = 0;
                }
                else
                {
                    if (bs > 0)
                    {
                        sb.Append('\\', bs);
                        bs = 0;
                    }
                    sb.Append(c);
                }
            }
            if (bs > 0) sb.Append('\\', bs * 2);
            sb.Append('"');
            return sb.ToString();
        }

        private static string BuildUtf8PsArgs(string scriptPath, string args)
        {
            string escapedScript = (scriptPath ?? "").Replace("'", "''");
            string rawArgs = (args ?? "").Trim();
            string psCmd =
                "[Console]::InputEncoding = [System.Text.Encoding]::UTF8; " +
                "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; " +
                "$OutputEncoding = [System.Text.Encoding]::UTF8; " +
                "$global:LASTEXITCODE = 0; " +
                "try { & '" + escapedScript + "'" + (rawArgs.Length > 0 ? (" " + rawArgs) : "") +
                "; if (-not $?) { if ($LASTEXITCODE) { exit $LASTEXITCODE } else { exit 1 } }; " +
                "if ($LASTEXITCODE) { exit $LASTEXITCODE } else { exit 0 } } " +
                "catch { [Console]::Error.WriteLine($_.ToString()); exit 1 }";
            return "-NoProfile -ExecutionPolicy Bypass -Command " + EscapeWinArgv(psCmd);
        }

        private static ProcessStartInfo BuildPsStartInfo(string psExe, string scriptPath, string args, string workDir)
        {
            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = psExe;
            psi.Arguments = BuildUtf8PsArgs(scriptPath, args);
            if (!string.IsNullOrEmpty(workDir)) psi.WorkingDirectory = workDir;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.UTF8;
            psi.StandardErrorEncoding = Encoding.UTF8;
            psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            psi.EnvironmentVariables["PYTHONUTF8"] = "1";
            return psi;
        }

        private static Process StartPsWithFallback(string psExe, string scriptPath, string args, string workDir)
        {
            string winPs = GetWinPowerShellExe();
            ProcessStartInfo psi = BuildPsStartInfo(psExe, scriptPath, args, workDir);
            Process proc = new Process();
            proc.StartInfo = psi;
            try
            {
                proc.Start();
                return proc;
            }
            catch (System.ComponentModel.Win32Exception)
            {
                proc.Dispose();
                if (string.Equals(psExe, winPs, StringComparison.OrdinalIgnoreCase)) throw;
                Process fallbackProc = new Process();
                fallbackProc.StartInfo = BuildPsStartInfo(winPs, scriptPath, args, workDir);
                fallbackProc.Start();
                return fallbackProc;
            }
            catch
            {
                proc.Dispose();
                throw;
            }
        }

        public static int RunPsCapture(string psExe, string scriptPath, string args, out string stdout, out string stderr)
        {
            StringBuilder outSb = new StringBuilder();
            StringBuilder errSb = new StringBuilder();
            using (Process proc = StartPsWithFallback(psExe, scriptPath, args, null))
            {
                proc.OutputDataReceived += delegate(object s, DataReceivedEventArgs e)
                {
                    if (e.Data != null) outSb.AppendLine(e.Data);
                };
                proc.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e)
                {
                    if (e.Data != null) errSb.AppendLine(e.Data);
                };
                proc.BeginOutputReadLine();
                proc.BeginErrorReadLine();
                if (!proc.WaitForExit(180000))
                {
                    try { proc.Kill(); } catch { }
                    throw new TimeoutException(I18n.T("PowerShell 脚本执行超时（超过 180 秒）: ", "PowerShell script timed out (>180s): ") + scriptPath);
                }
                stdout = outSb.ToString();
                stderr = errSb.ToString();
                return proc.ExitCode;
            }
        }

        public static int RunPsStreaming(string psExe, string scriptPath, string args, string workDir, Action<string> onLine)
        {
            using (Process proc = StartPsWithFallback(psExe, scriptPath, args, workDir))
            {
                proc.OutputDataReceived += delegate(object s, DataReceivedEventArgs e)
                {
                    if (e.Data != null && onLine != null) onLine(e.Data);
                };
                proc.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e)
                {
                    if (e.Data != null && onLine != null) onLine("[ERR] " + e.Data);
                };
                proc.BeginOutputReadLine();
                proc.BeginErrorReadLine();
                if (!proc.WaitForExit(180000))
                {
                    try { proc.Kill(); } catch { }
                    throw new TimeoutException(I18n.T("PowerShell 脚本执行超时（超过 180 秒）: ", "PowerShell script timed out (>180s): ") + scriptPath);
                }
                return proc.ExitCode;
            }
        }

        public static LauncherEnv QueryEnv(string rootDir, string psExe)
        {
            LauncherEnv env = new LauncherEnv();
            env.RootDir = rootDir;
            env.PsExe = psExe;
            string cfgGd, cfgCd, cfgPy;
            bool skipSync;
            LoadLocalConfig(rootDir, out cfgGd, out cfgCd, out cfgPy, out skipSync);
            env.SkipHotfixSync = skipSync;
            env.GameDir = cfgGd;
            env.CacheDir = cfgCd;
            env.PythonExe = cfgPy;

            string setupScript = Path.Combine(rootDir, "launcher", "setup_env.ps1");
            if (File.Exists(setupScript))
            {
                string extraArgs = "-Action check";
                if (!string.IsNullOrEmpty(cfgGd)) extraArgs += string.Format(" -GameDir \"{0}\"", cfgGd);
                if (!string.IsNullOrEmpty(cfgCd)) extraArgs += string.Format(" -CacheDir \"{0}\"", cfgCd);
                if (!string.IsNullOrEmpty(cfgPy)) extraArgs += string.Format(" -PythonExe \"{0}\"", cfgPy);

                string stdout, stderr;
                int code = RunPsCapture(psExe, setupScript, extraArgs, out stdout, out stderr);
                if (code == 0 && !string.IsNullOrEmpty(stdout))
                {
                    int braceIdx = stdout.IndexOf('{');
                    string jsonText = braceIdx >= 0 ? stdout.Substring(braceIdx) : stdout;
                    try
                    {
                        Dictionary<string, object> d = JsonSer.DeserializeObject(jsonText) as Dictionary<string, object>;
                        if (d != null)
                        {
                            env.AllReady = d.ContainsKey("all_ready") && Convert.ToBoolean(d["all_ready"]);
                            env.Mode = d.ContainsKey("mode") ? Convert.ToString(d["mode"]) : "unknown";

                            Dictionary<string, object> gd = d.ContainsKey("game_dir") ? d["game_dir"] as Dictionary<string, object> : null;
                            if (gd != null)
                            {
                                env.GameDir = Convert.ToString(gd["path"]);
                                env.GameDirOk = Convert.ToBoolean(gd["ok"]);
                                env.OrigBackupExists = gd.ContainsKey("orig_backup_exists") && Convert.ToBoolean(gd["orig_backup_exists"]);
                            }
                            Dictionary<string, object> cd = d.ContainsKey("cache_dir") ? d["cache_dir"] as Dictionary<string, object> : null;
                            if (cd != null)
                            {
                                env.CacheDir = Convert.ToString(cd["path"]);
                                env.CacheDirOk = Convert.ToBoolean(cd["ok"]);
                            }
                            Dictionary<string, object> py = d.ContainsKey("python") ? d["python"] as Dictionary<string, object> : null;
                            if (py != null)
                            {
                                env.PythonExe = Convert.ToString(py["path"]);
                                env.PythonOk = Convert.ToBoolean(py["ok"]);
                                env.PythonVersion = py.ContainsKey("version") ? Convert.ToString(py["version"]) : "";
                            }
                            Dictionary<string, object> ct = d.ContainsKey("cert") ? d["cert"] as Dictionary<string, object> : null;
                            if (ct != null) env.CertOk = Convert.ToBoolean(ct["ok"]);

                            Dictionary<string, object> sj = d.ContainsKey("state_junction") ? d["state_junction"] as Dictionary<string, object> : null;
                            if (sj != null)
                            {
                                env.StateJunctionOk = Convert.ToBoolean(sj["ok"]);
                                env.StateTarget = sj.ContainsKey("target") ? Convert.ToString(sj["target"]) : "";
                            }
                            Dictionary<string, object> ig = d.ContainsKey("integrity") ? d["integrity"] as Dictionary<string, object> : null;
                            if (ig != null)
                            {
                                env.IntegrityOk = Convert.ToBoolean(ig["ok"]);
                                env.IntegrityLevel = ig.ContainsKey("level") ? Convert.ToString(ig["level"]) : "";
                            }
                            Dictionary<string, object> hs = d.ContainsKey("hosts") ? d["hosts"] as Dictionary<string, object> : null;
                            if (hs != null) env.HostsOk = Convert.ToBoolean(hs["ok"]);

                            Dictionary<string, object> sr = d.ContainsKey("server") ? d["server"] as Dictionary<string, object> : null;
                            if (sr != null)
                            {
                                env.ServerRunning = Convert.ToBoolean(sr["running"]);
                                env.ServerPid = sr.ContainsKey("pid") ? Convert.ToInt32(sr["pid"]) : 0;
                            }
                            Dictionary<string, object> gm = d.ContainsKey("game") ? d["game"] as Dictionary<string, object> : null;
                            if (gm != null) env.GameRunning = Convert.ToBoolean(gm["running"]);
                        }
                    }
                    catch { }
                }
            }
            if (env.ServerRunning)
            {
                FetchAdminSummary(env);
            }
            env.ModStudioAvailable = File.Exists(Path.Combine(rootDir, "tools", "mod_studio.py"))
                && File.Exists(Path.Combine(rootDir, "tools", "mod_studio_ctrl.ps1"));
            env.ModStudioRunning = env.ModStudioAvailable && IsPortOpen("127.0.0.1", 8199, 150);
            env.ComfyUiRunning = env.ModStudioAvailable && IsPortOpen("127.0.0.1", 8188, 150);
            return env;
        }

        private static string LocalizeModStudioSummary(string rawSummary, string fallbackEn, string fallbackZh)
        {
            if (string.IsNullOrEmpty(rawSummary)) return I18n.T(fallbackZh, fallbackEn);
            if (!I18n.IsEnglish) return rawSummary;
            if (rawSummary.Contains("已在运行")) return "Mod Studio is already running (http://127.0.0.1:8199)";
            if (rawSummary.Contains("已启动")) return "Mod Studio started (http://127.0.0.1:8199)";
            if (rawSummary.Contains("已停止改图工作台") && rawSummary.Contains("ComfyUI")) return "Stopped Mod Studio (8199) and ComfyUI (8188)";
            if (rawSummary.Contains("已停止改图工作台")) return "Stopped Mod Studio (8199)";
            if (rawSummary.Contains("已停止 ComfyUI")) return "Stopped ComfyUI (8188)";
            if (rawSummary.Contains("均未在运行")) return "Neither Mod Studio nor ComfyUI is running";
            return fallbackEn;
        }

        private static string ExtractSummaryLine(string text, string fallback)
        {
            if (string.IsNullOrEmpty(text)) return fallback;
            string[] lines = text.Split(new char[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
            for (int i = lines.Length - 1; i >= 0; i--)
            {
                string line = lines[i].Trim();
                if (line.StartsWith("SUMMARY:", StringComparison.OrdinalIgnoreCase))
                {
                    string body = line.Substring("SUMMARY:".Length).Trim();
                    if (body.Length > 0) return body;
                }
            }
            return fallback;
        }

        private static string ExtractLastNonEmptyLines(string text, int maxLines)
        {
            if (string.IsNullOrEmpty(text)) return "";
            string[] lines = text.Split(new char[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
            if (lines.Length == 0) return "";
            int start = Math.Max(0, lines.Length - maxLines);
            StringBuilder sb = new StringBuilder();
            for (int i = start; i < lines.Length; i++)
            {
                if (sb.Length > 0) sb.AppendLine();
                sb.Append(lines[i].TrimEnd());
            }
            return sb.ToString();
        }

        public static int StartModStudio(string rootDir, string psExe, bool openBrowser, Action<string> onLine, out string summary, out string errDetail)
        {
            summary = "";
            errDetail = "";
            string studioPy = Path.Combine(rootDir, "tools", "mod_studio.py");
            string ctrlScript = Path.Combine(rootDir, "tools", "mod_studio_ctrl.ps1");
            if (!File.Exists(studioPy) || !File.Exists(ctrlScript))
            {
                errDetail = I18n.T("未找到改图工作台脚本（tools\\mod_studio.py / tools\\mod_studio_ctrl.ps1）。", "Mod Studio scripts not found (tools\\mod_studio.py / tools\\mod_studio_ctrl.ps1).");
                return 2;
            }

            bool acquired = false;
            using (Mutex mtx = new Mutex(false, @"Local\BD2ModStudioCtrlLock"))
            {
                try
                {
                    try
                    {
                        acquired = mtx.WaitOne(10000, false);
                    }
                    catch (AbandonedMutexException)
                    {
                        acquired = true;
                    }
                    if (!acquired)
                    {
                        errDetail = I18n.T("另一操作正在切换改图工作台状态，请稍后重试。", "Another operation is toggling Mod Studio. Please try again shortly.");
                        return 3;
                    }

                    StringBuilder logSb = new StringBuilder();
                    int code = RunPsStreaming(psExe, ctrlScript, "-Action start", rootDir, delegate(string l)
                    {
                        logSb.AppendLine(l);
                        if (onLine != null) onLine(l);
                    });

                    bool up = false;
                    if (code == 0)
                    {
                        for (int i = 0; i < 10; i++)
                        {
                            if (IsPortOpen("127.0.0.1", 8199, 300))
                            {
                                up = true;
                                break;
                            }
                            Thread.Sleep(250);
                        }
                    }

                    string allText = logSb.ToString();
                    if (code != 0 || !up)
                    {
                        string tail = ExtractLastNonEmptyLines(allText, 8);
                        errDetail = string.IsNullOrEmpty(tail)
                            ? I18n.F("改图工作台启动失败（退出码 {0}，8199 未监听）。", "Failed to start Mod Studio (exit {0}, port 8199 not listening).", code)
                            : tail;
                        return code != 0 ? code : 4;
                    }

                    summary = LocalizeModStudioSummary(
                        ExtractSummaryLine(allText, ""),
                        "Mod Studio is ready (http://127.0.0.1:8199)",
                        "改图工作台已就绪 (http://127.0.0.1:8199)");
                    if (openBrowser)
                    {
                        try
                        {
                            string studioUrl = "http://127.0.0.1:8199/?lang=" + I18n.LangCode;
                            Process.Start(new ProcessStartInfo(studioUrl) { UseShellExecute = true });
                        }
                        catch (Exception ex)
                        {
                            if (onLine != null) onLine(I18n.T("打开浏览器失败: ", "Failed to open browser: ") + ex.Message);
                        }
                    }
                    return 0;
                }
                catch (Exception ex)
                {
                    errDetail = ex.Message;
                    return 1;
                }
                finally
                {
                    if (acquired)
                    {
                        try { mtx.ReleaseMutex(); } catch { }
                    }
                }
            }
        }

        public static int StopModStudio(string rootDir, string psExe, Action<string> onLine, out string summary, out string errDetail)
        {
            summary = "";
            errDetail = "";
            string ctrlScript = Path.Combine(rootDir, "tools", "mod_studio_ctrl.ps1");
            if (!File.Exists(ctrlScript))
            {
                errDetail = I18n.T("未找到改图工作台控制脚本（tools\\mod_studio_ctrl.ps1）。", "Mod Studio control script not found (tools\\mod_studio_ctrl.ps1).");
                return 2;
            }

            bool acquired = false;
            using (Mutex mtx = new Mutex(false, @"Local\BD2ModStudioCtrlLock"))
            {
                try
                {
                    try
                    {
                        acquired = mtx.WaitOne(10000, false);
                    }
                    catch (AbandonedMutexException)
                    {
                        acquired = true;
                    }
                    if (!acquired)
                    {
                        errDetail = I18n.T("另一操作正在切换改图工作台状态，请稍后重试。", "Another operation is toggling Mod Studio. Please try again shortly.");
                        return 3;
                    }

                    StringBuilder logSb = new StringBuilder();
                    int code = RunPsStreaming(psExe, ctrlScript, "-Action stop", rootDir, delegate(string l)
                    {
                        logSb.AppendLine(l);
                        if (onLine != null) onLine(l);
                    });
                    string allText = logSb.ToString();
                    if (code != 0)
                    {
                        string tail = ExtractLastNonEmptyLines(allText, 8);
                        errDetail = string.IsNullOrEmpty(tail)
                            ? I18n.F("停止改图工作台失败（退出码 {0}）。", "Failed to stop Mod Studio (exit {0}).", code)
                            : tail;
                        return code;
                    }

                    summary = LocalizeModStudioSummary(
                        ExtractSummaryLine(allText, ""),
                        "Mod Studio and ComfyUI stopped",
                        "已停止改图工作台与 ComfyUI");
                    return 0;
                }
                catch (Exception ex)
                {
                    errDetail = ex.Message;
                    return 1;
                }
                finally
                {
                    if (acquired)
                    {
                        try { mtx.ReleaseMutex(); } catch { }
                    }
                }
            }
        }
    }
}
