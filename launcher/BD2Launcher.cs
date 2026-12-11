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

[assembly: AssemblyTitle("棕色尘埃2 启动器")]
[assembly: AssemblyDescription("棕色尘埃2 官服 / 单机自建服 一键切换与管理启动器")]
[assembly: AssemblyVersion("1.0.0.0")]

namespace BD2Launcher
{
    internal static class Palette
    {
        public static readonly SolidColorBrush BgWindow    = Freeze(Color.FromRgb(11, 17, 32));
        public static readonly SolidColorBrush BgHeader    = Freeze(Color.FromRgb(15, 23, 42));
        public static readonly SolidColorBrush BgCard      = Freeze(Color.FromRgb(22, 32, 51));
        public static readonly SolidColorBrush BgCardInner = Freeze(Color.FromRgb(30, 41, 59));
        public static readonly SolidColorBrush BgLog       = Freeze(Color.FromRgb(9, 13, 24));
        public static readonly SolidColorBrush BorderSub   = Freeze(Color.FromRgb(51, 65, 85));
        public static readonly SolidColorBrush TextMain    = Freeze(Color.FromRgb(241, 245, 249));
        public static readonly SolidColorBrush TextMuted   = Freeze(Color.FromRgb(148, 163, 184));
        public static readonly SolidColorBrush TextDim     = Freeze(Color.FromRgb(100, 116, 139));

        public static readonly SolidColorBrush Emerald     = Freeze(Color.FromRgb(16, 185, 129));
        public static readonly SolidColorBrush EmeraldDark = Freeze(Color.FromRgb(6, 78, 59));
        public static readonly SolidColorBrush Sky         = Freeze(Color.FromRgb(56, 189, 248));
        public static readonly SolidColorBrush SkyDark     = Freeze(Color.FromRgb(12, 74, 110));
        public static readonly SolidColorBrush Violet      = Freeze(Color.FromRgb(167, 139, 250));
        public static readonly SolidColorBrush VioletDark  = Freeze(Color.FromRgb(76, 29, 149));
        public static readonly SolidColorBrush Amber       = Freeze(Color.FromRgb(245, 158, 11));
        public static readonly SolidColorBrush AmberDark   = Freeze(Color.FromRgb(120, 53, 15));
        public static readonly SolidColorBrush Rose        = Freeze(Color.FromRgb(244, 63, 94));
        public static readonly SolidColorBrush RoseDark    = Freeze(Color.FromRgb(136, 19, 55));
        public static readonly SolidColorBrush SlateBtn    = Freeze(Color.FromRgb(30, 41, 59));

        private static SolidColorBrush Freeze(Color c)
        {
            SolidColorBrush b = new SolidColorBrush(c);
            b.Freeze();
            return b;
        }
    }

    internal sealed class LauncherEnv
    {
        public string RootDir;
        public string PsExe;
        public string GameDir;
        public string CacheDir;
        public string PythonExe;
        public string Mode;
        public bool AllReady;
        public bool GameDirOk;
        public bool CacheDirOk;
        public bool OrigBackupExists;
        public bool PythonOk;
        public string PythonVersion;
        public bool CertOk;
        public bool StateJunctionOk;
        public string StateTarget;
        public bool IntegrityOk;
        public string IntegrityLevel;
        public bool HostsOk;
        public bool ServerRunning;
        public int ServerPid;
        public bool GameRunning;
        public bool SkipHotfixSync;
        public string SummaryLine;
    }

    internal static class Backend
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
            gameDir = "";
            cacheDir = "";
            pythonExe = "";
            skipSync = false;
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
            }
            catch { }
        }

        public static void SaveLocalConfig(string rootDir, string gameDir, string cacheDir, string pythonExe, bool skipSync)
        {
            string dir = Path.Combine(rootDir, "launcher");
            if (!Directory.Exists(dir)) Directory.CreateDirectory(dir);
            string cfgPath = Path.Combine(dir, "config.json");
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["game_dir"] = gameDir ?? "";
            d["cache_dir"] = cacheDir ?? "";
            d["python_exe"] = pythonExe ?? "";
            d["skip_hotfix_sync"] = skipSync;
            string json = JsonSer.Serialize(d);
            File.WriteAllText(cfgPath, json, new UTF8Encoding(false));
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

        public static string FetchAdminSummaryLine()
        {
            if (!IsPortOpen("127.0.0.1", 8899, 250)) return "";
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
                    if (d == null) return "";
                    Dictionary<string, object> slot = d.ContainsKey("slot") ? d["slot"] as Dictionary<string, object> : null;
                    Dictionary<string, object> user = d.ContainsKey("user") ? d["user"] as Dictionary<string, object> : null;
                    Dictionary<string, object> cnt  = d.ContainsKey("counts") ? d["counts"] as Dictionary<string, object> : null;
                    string sNo = (slot != null && slot.ContainsKey("slot_no")) ? Convert.ToString(slot["slot_no"]) : "?";
                    string sName = (slot != null && slot.ContainsKey("slot_name")) ? Convert.ToString(slot["slot_name"]) : "默认";
                    long gold = (user != null && user.ContainsKey("Gold")) ? Convert.ToInt64(user["Gold"]) : 0;
                    long dia  = (user != null && user.ContainsKey("FreeJewelry")) ? Convert.ToInt64(user["FreeJewelry"]) : 0;
                    int chars = (cnt != null && cnt.ContainsKey("characters")) ? Convert.ToInt32(cnt["characters"]) : 0;
                    int csts  = (cnt != null && cnt.ContainsKey("costumes")) ? Convert.ToInt32(cnt["costumes"]) : 0;
                    return string.Format("当前存档：#{0}「{1}」  ·  金币 {2:N0}  ·  免费钻 {3:N0}  ·  角色 {4} / 服装 {5}", sNo, sName, gold, dia, chars, csts);
                }
            }
            catch
            {
                return "";
            }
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
            return "1.1.12";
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

        public static string ComputeFileSha256(string path)
        {
            using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (SHA256 sha = SHA256.Create())
            {
                byte[] hash = sha.ComputeHash(fs);
                StringBuilder sb = new StringBuilder(64);
                for (int i = 0; i < hash.Length; i++) sb.Append(hash[i].ToString("x2"));
                return sb.ToString();
            }
        }

        public static string ParseExpectedSha256(string sumsText, string targetFileName)
        {
            if (string.IsNullOrEmpty(sumsText) || string.IsNullOrEmpty(targetFileName)) return "";
            string[] lines = sumsText.Split(new char[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
            for (int i = 0; i < lines.Length; i++)
            {
                string line = lines[i].Trim();
                if (line.Length < 66) continue;
                int sp = line.IndexOfAny(new char[] { ' ', '\t' });
                if (sp != 64) continue;
                string hex = line.Substring(0, 64).Trim().ToLowerInvariant();
                string fname = line.Substring(sp + 1).Trim().TrimStart('*');
                string leaf = Path.GetFileName(fname);
                if (string.Equals(leaf, targetFileName, StringComparison.OrdinalIgnoreCase))
                {
                    return hex;
                }
            }
            return "";
        }

        public static string DownloadTextWithFallback(string primaryUrl, Action<string> onLog)
        {
            try { ServicePointManager.SecurityProtocol |= (SecurityProtocolType)3072; } catch { }
            string[] candidates = BuildMirrorCandidates(primaryUrl);
            for (int i = 0; i < candidates.Length; i++)
            {
                string u = candidates[i];
                try
                {
                    HttpWebRequest req = (HttpWebRequest)WebRequest.Create(u);
                    req.Timeout = 8000;
                    req.ReadWriteTimeout = 8000;
                    req.UserAgent = "BD2SelfHost-Updater";
                    using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                    using (Stream st = resp.GetResponseStream())
                    using (StreamReader sr = new StreamReader(st, Encoding.UTF8))
                    {
                        return sr.ReadToEnd();
                    }
                }
                catch (Exception ex)
                {
                    if (onLog != null) onLog("[热更新] 校验清单通道失败 (" + u + "): " + ex.Message);
                }
            }
            return "";
        }

        public static void DownloadFileWithFallback(string primaryUrl, string destPath, Action<int, long, long> onProgress, Action<string> onLog)
        {
            try { ServicePointManager.SecurityProtocol |= (SecurityProtocolType)3072; } catch { }
            string[] candidates = BuildMirrorCandidates(primaryUrl);
            if (candidates.Length == 0) throw new ArgumentException("下载地址为空");
            string lastErr = "下载失败";
            string partPath = destPath + ".part";

            for (int i = 0; i < candidates.Length; i++)
            {
                string u = candidates[i];
                try
                {
                    if (onLog != null) onLog("[热更新] 正在从通道 " + (i + 1) + "/" + candidates.Length + " 下载: " + u);
                    if (File.Exists(partPath)) File.Delete(partPath);

                    HttpWebRequest req = (HttpWebRequest)WebRequest.Create(u);
                    req.Timeout = 15000;
                    req.ReadWriteTimeout = 15000;
                    req.UserAgent = "BD2SelfHost-Updater";
                    using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                    using (Stream rs = resp.GetResponseStream())
                    using (FileStream fs = new FileStream(partPath, FileMode.Create, FileAccess.Write, FileShare.None))
                    {
                        long total = resp.ContentLength;
                        long received = 0;
                        byte[] buf = new byte[32768];
                        int n;
                        int lastPct = -1;
                        while ((n = rs.Read(buf, 0, buf.Length)) > 0)
                        {
                            fs.Write(buf, 0, n);
                            received += n;
                            int pct = total > 0 ? (int)Math.Min(100, (received * 100L) / total) : -1;
                            if (onProgress != null && (pct != lastPct || total <= 0))
                            {
                                lastPct = pct;
                                onProgress(pct, received, total);
                            }
                        }
                    }

                    if (File.Exists(destPath)) File.Delete(destPath);
                    File.Move(partPath, destPath);
                    return;
                }
                catch (Exception ex)
                {
                    lastErr = ex.Message;
                    try { if (File.Exists(partPath)) File.Delete(partPath); } catch { }
                    if (onLog != null) onLog("[热更新] 通道失败 (" + u + "): " + ex.Message);
                }
            }
            throw new IOException("所有下载通道均失败：" + lastErr);
        }

        public static void ExtractZipSafe(string zipPath, string destDir)
        {
            Directory.CreateDirectory(destDir);
            string baseFull = Path.GetFullPath(destDir).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar) + Path.DirectorySeparatorChar;
            using (ZipArchive zip = ZipFile.OpenRead(zipPath))
            {
                for (int i = 0; i < zip.Entries.Count; i++)
                {
                    ZipArchiveEntry entry = zip.Entries[i];
                    string rel = entry.FullName.Replace('\\', '/').TrimStart('/');
                    if (string.IsNullOrEmpty(rel)) continue;
                    string dest = Path.GetFullPath(Path.Combine(destDir, rel.Replace('/', Path.DirectorySeparatorChar)));
                    if (!dest.StartsWith(baseFull, StringComparison.OrdinalIgnoreCase))
                    {
                        throw new InvalidDataException("非法归档路径: " + rel);
                    }
                    if (rel.EndsWith("/"))
                    {
                        Directory.CreateDirectory(dest);
                    }
                    else
                    {
                        string dir = Path.GetDirectoryName(dest);
                        if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                        entry.ExtractToFile(dest, true);
                    }
                }
            }
        }

        public static Process PrepareAndLaunchHotUpdate(
            string rootDir,
            string psExe,
            string zipPath,
            string expectedSha256,
            bool noRelaunch,
            Action<string> onLog)
        {
            if (string.IsNullOrEmpty(zipPath) || !File.Exists(zipPath))
            {
                throw new FileNotFoundException("找不到热更新压缩包: " + zipPath);
            }
            string actualSha = ComputeFileSha256(zipPath);
            if (!string.IsNullOrEmpty(expectedSha256) &&
                !string.Equals(actualSha, expectedSha256.Trim(), StringComparison.OrdinalIgnoreCase))
            {
                throw new InvalidDataException(
                    "热更新包 SHA-256 校验失败！\n期望: " + expectedSha256 + "\n实际: " + actualSha);
            }
            if (onLog != null) onLog("[热更新] SHA-256 校验通过: " + actualSha);

            string tmpRoot = Path.Combine(Path.GetTempPath(), "BD2SelfHost-Update-" + Guid.NewGuid().ToString("N").Substring(0, 8));
            string stageDir = Path.Combine(tmpRoot, "staged");
            Directory.CreateDirectory(stageDir);

            ExtractZipSafe(zipPath, stageDir);

            string effectiveStage = stageDir;
            string nested = Path.Combine(stageDir, "BD2SelfHost");
            if (!File.Exists(Path.Combine(effectiveStage, "VERSION")) &&
                File.Exists(Path.Combine(nested, "VERSION")))
            {
                effectiveStage = nested;
            }
            if (!File.Exists(Path.Combine(effectiveStage, "VERSION")) ||
                !File.Exists(Path.Combine(effectiveStage, "BD2Launcher.exe")))
            {
                throw new InvalidDataException("热更新包内容不完整（缺少 VERSION 或 BD2Launcher.exe）。");
            }

            string applySrc = Path.Combine(effectiveStage, "launcher", "apply_update.ps1");
            if (!File.Exists(applySrc))
            {
                applySrc = Path.Combine(rootDir, "launcher", "apply_update.ps1");
            }
            if (!File.Exists(applySrc))
            {
                throw new FileNotFoundException("缺少热更新应用脚本 launcher\\apply_update.ps1");
            }
            string runApply = Path.Combine(tmpRoot, "run_apply.ps1");
            File.Copy(applySrc, runApply, true);

            string targetFull = Path.GetFullPath(rootDir).TrimEnd('\\', '/');
            string targetLauncher = Path.Combine(targetFull, "BD2Launcher.exe");
            int curPid = Process.GetCurrentProcess().Id;

            StringBuilder args = new StringBuilder();
            args.Append("-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ");
            args.Append(EscapeWinArgv(runApply));
            args.Append(" -ParentPid ").Append(curPid);
            args.Append(" -StageDir ").Append(EscapeWinArgv(effectiveStage));
            args.Append(" -TargetDir ").Append(EscapeWinArgv(targetFull));
            args.Append(" -LauncherExe ").Append(EscapeWinArgv(targetLauncher));
            args.Append(" -CleanupDir ").Append(EscapeWinArgv(tmpRoot));
            if (noRelaunch) args.Append(" -NoRelaunch");

            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = string.IsNullOrEmpty(psExe) ? GetWinPowerShellExe() : psExe;
            psi.Arguments = args.ToString();
            psi.WorkingDirectory = tmpRoot;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.WindowStyle = ProcessWindowStyle.Hidden;

            if (onLog != null) onLog("[热更新] 已拉起独立更新器，准备重启完成覆盖...");
            return Process.Start(psi);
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
                proc.WaitForExit();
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
                proc.WaitForExit();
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
                env.SummaryLine = FetchAdminSummaryLine();
            }
            return env;
        }
    }

    internal sealed class SettingsWindow : Window
    {
        private readonly string _rootDir;
        private readonly string _psExe;
        private readonly Action<string> _appendLog;
        private readonly Action _onRefreshParent;

        private TextBox _txtGameDir;
        private TextBox _txtCacheDir;
        private TextBox _txtPython;
        private CheckBox _chkSync;
        private StackPanel _checksPanel;
        private Button _btnInit;
        private Button _btnSave;
        private TextBlock _lblStatus;

        public SettingsWindow(Window owner, string rootDir, string psExe, LauncherEnv curEnv, Action<string> appendLog, Action onRefreshParent)
        {
            _rootDir = rootDir;
            _psExe = psExe;
            _appendLog = appendLog;
            _onRefreshParent = onRefreshParent;

            Title = "路径设置与环境自检";
            Owner = owner;
            Width = 670;
            Height = 640;
            ResizeMode = ResizeMode.NoResize;
            WindowStartupLocation = WindowStartupLocation.CenterOwner;
            Background = Palette.BgWindow;
            FontFamily = new FontFamily("Microsoft YaHei UI");
            Foreground = Palette.TextMain;

            BuildUi(curEnv);
            RenderChecks(curEnv);
        }

        private void BuildUi(LauncherEnv env)
        {
            Grid root = new Grid();
            root.Margin = new Thickness(20);
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            // Header
            StackPanel head = new StackPanel();
            head.Margin = new Thickness(0, 0, 0, 12);
            TextBlock h1 = new TextBlock { Text = "BD2 路径配置与环境自检", FontSize = 18, FontWeight = FontWeights.Bold, Foreground = Palette.TextMain };
            TextBlock h2 = new TextBlock { Text = "安装路径与缓存路径默认支持全盘自动检索（留空即自动识别）；如目录特殊也可在此手动指定。", FontSize = 12, Foreground = Palette.TextMuted, Margin = new Thickness(0, 4, 0, 0) };
            head.Children.Add(h1);
            head.Children.Add(h2);
            Grid.SetRow(head, 0);
            root.Children.Add(head);

            // Paths Card
            Border pathCard = new Border();
            pathCard.Background = Palette.BgCard;
            pathCard.BorderBrush = Palette.BorderSub;
            pathCard.BorderThickness = new Thickness(1);
            pathCard.CornerRadius = new CornerRadius(10);
            pathCard.Padding = new Thickness(14);
            pathCard.Margin = new Thickness(0, 0, 0, 12);

            StackPanel pathStack = new StackPanel();
            pathStack.Children.Add(MakeFieldLabel("BD2 游戏安装路径（含 BrownDust II.exe，留空自动全盘检索）"));
            Grid gRow = new Grid();
            gRow.Margin = new Thickness(0, 4, 0, 10);
            gRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            gRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            _txtGameDir = MakeTextBox(env != null ? env.GameDir : "");
            AutomationProperties.SetAutomationId(_txtGameDir, "TxtGameDir");
            Button btnBrowseGame = MakeSmallBtn("浏览...", Palette.SlateBtn);
            btnBrowseGame.Margin = new Thickness(8, 0, 0, 0);
            btnBrowseGame.Click += delegate
            {
                using (System.Windows.Forms.FolderBrowserDialog dlg = new System.Windows.Forms.FolderBrowserDialog())
                {
                    dlg.Description = "选择包含 BrownDust II.exe 的游戏安装目录";
                    if (Directory.Exists(_txtGameDir.Text)) dlg.SelectedPath = _txtGameDir.Text;
                    if (dlg.ShowDialog() == System.Windows.Forms.DialogResult.OK)
                    {
                        _txtGameDir.Text = dlg.SelectedPath;
                    }
                }
            };
            Grid.SetColumn(_txtGameDir, 0);
            Grid.SetColumn(btnBrowseGame, 1);
            gRow.Children.Add(_txtGameDir);
            gRow.Children.Add(btnBrowseGame);
            pathStack.Children.Add(gRow);

            pathStack.Children.Add(MakeFieldLabel("BD2 官服缓存路径（如 D:\\Gamfs_BrownDust II，留空自动全盘检索）"));
            Grid cRow = new Grid();
            cRow.Margin = new Thickness(0, 4, 0, 10);
            cRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            cRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            _txtCacheDir = MakeTextBox(env != null ? env.CacheDir : "");
            AutomationProperties.SetAutomationId(_txtCacheDir, "TxtCacheDir");
            Button btnBrowseCache = MakeSmallBtn("浏览...", Palette.SlateBtn);
            btnBrowseCache.Margin = new Thickness(8, 0, 0, 0);
            btnBrowseCache.Click += delegate
            {
                using (System.Windows.Forms.FolderBrowserDialog dlg = new System.Windows.Forms.FolderBrowserDialog())
                {
                    dlg.Description = "选择 BD2 官服资源缓存目录（通常名为 Gamfs_BrownDust II）";
                    if (Directory.Exists(_txtCacheDir.Text)) dlg.SelectedPath = _txtCacheDir.Text;
                    if (dlg.ShowDialog() == System.Windows.Forms.DialogResult.OK)
                    {
                        _txtCacheDir.Text = dlg.SelectedPath;
                    }
                }
            };
            Grid.SetColumn(_txtCacheDir, 0);
            Grid.SetColumn(btnBrowseCache, 1);
            cRow.Children.Add(_txtCacheDir);
            cRow.Children.Add(btnBrowseCache);
            pathStack.Children.Add(cRow);

            pathStack.Children.Add(MakeFieldLabel("Python 3.10+ 运行时（内置便携环境已自动识别，留空即可）"));
            Grid pRow = new Grid();
            pRow.Margin = new Thickness(0, 4, 0, 10);
            pRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            pRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            _txtPython = MakeTextBox(env != null ? env.PythonExe : "");
            Button btnBrowsePy = MakeSmallBtn("浏览...", Palette.SlateBtn);
            btnBrowsePy.Margin = new Thickness(8, 0, 0, 0);
            btnBrowsePy.Click += delegate
            {
                Microsoft.Win32.OpenFileDialog dlg = new Microsoft.Win32.OpenFileDialog();
                dlg.Filter = "python.exe|python.exe|所有文件|*.*";
                if (dlg.ShowDialog(this) == true)
                {
                    _txtPython.Text = dlg.FileName;
                }
            };
            Grid.SetColumn(_txtPython, 0);
            Grid.SetColumn(btnBrowsePy, 1);
            pRow.Children.Add(_txtPython);
            pRow.Children.Add(btnBrowsePy);
            pathStack.Children.Add(pRow);

            _chkSync = new CheckBox();
            _chkSync.Content = "启动自建服前自动同步官服热更内容（推荐开启）";
            _chkSync.IsChecked = env == null || !env.SkipHotfixSync;
            _chkSync.Foreground = Palette.TextMain;
            _chkSync.FontSize = 12;
            pathStack.Children.Add(_chkSync);

            pathCard.Child = pathStack;
            Grid.SetRow(pathCard, 1);
            root.Children.Add(pathCard);

            // Checklist Card
            Border chkCard = new Border();
            chkCard.Background = Palette.BgCard;
            chkCard.BorderBrush = Palette.BorderSub;
            chkCard.BorderThickness = new Thickness(1);
            chkCard.CornerRadius = new CornerRadius(10);
            chkCard.Padding = new Thickness(14);
            chkCard.Margin = new Thickness(0, 0, 0, 14);
            ScrollViewer sv = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
            _checksPanel = new StackPanel();
            sv.Content = _checksPanel;
            chkCard.Child = sv;
            Grid.SetRow(chkCard, 2);
            root.Children.Add(chkCard);

            // Bottom Actions
            Grid foot = new Grid();
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            foot.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            _lblStatus = new TextBlock { Text = "", Foreground = Palette.TextMuted, VerticalAlignment = VerticalAlignment.Center, FontSize = 12, TextWrapping = TextWrapping.Wrap };
            StackPanel btns = new StackPanel { Orientation = Orientation.Horizontal };

            Button btnAutoDetect = MakeSmallBtn("自动检索路径", Palette.SlateBtn);
            btnAutoDetect.Margin = new Thickness(0, 0, 8, 0);
            btnAutoDetect.Click += delegate { AutoDetectPathsAsync(); };

            Button btnRecheck = MakeSmallBtn("重新检测", Palette.SlateBtn);
            btnRecheck.Margin = new Thickness(0, 0, 8, 0);
            btnRecheck.Click += delegate { SaveAndRecheck(); };

            _btnInit = MakeSmallBtn("一键初始化 / 修复环境", Palette.EmeraldDark);
            _btnInit.BorderBrush = Palette.Emerald;
            _btnInit.Margin = new Thickness(0, 0, 8, 0);
            _btnInit.Click += delegate { RunInitAsync(); };

            _btnSave = MakeSmallBtn("保存并关闭", Palette.SkyDark);
            _btnSave.BorderBrush = Palette.Sky;
            _btnSave.Click += delegate
            {
                SaveConfigOnly();
                Close();
            };

            btns.Children.Add(btnAutoDetect);
            btns.Children.Add(btnRecheck);
            btns.Children.Add(_btnInit);
            btns.Children.Add(_btnSave);
            Grid.SetColumn(_lblStatus, 0);
            Grid.SetColumn(btns, 1);
            foot.Children.Add(_lblStatus);
            foot.Children.Add(btns);
            Grid.SetRow(foot, 3);
            root.Children.Add(foot);

            Content = root;
        }

        private void SaveConfigOnly()
        {
            bool skipSync = _chkSync.IsChecked != true;
            Backend.SaveLocalConfig(_rootDir, _txtGameDir.Text.Trim(), _txtCacheDir.Text.Trim(), _txtPython.Text.Trim(), skipSync);
            if (_onRefreshParent != null) _onRefreshParent();
        }

        private void ReportSettingsFailure(string prefix, Exception ex)
        {
            if (_appendLog != null) _appendLog("[ERR] " + prefix + ": " + ex);
            Dispatcher.BeginInvoke(new Action(delegate
            {
                _btnInit.IsEnabled = true;
                _btnSave.IsEnabled = true;
                _lblStatus.Text = prefix + "：" + ex.Message;
                MessageBox.Show(this, prefix + "失败：\n\n" + ex.Message, "错误", MessageBoxButton.OK, MessageBoxImage.Error);
            }));
        }

        private void AutoDetectPathsAsync()
        {
            _txtGameDir.Text = "";
            _txtCacheDir.Text = "";
            bool skipSync = _chkSync.IsChecked != true;
            Backend.SaveLocalConfig(_rootDir, "", "", _txtPython.Text.Trim(), skipSync);
            _lblStatus.Text = "正在全盘检索游戏与缓存目录...";
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        if (!string.IsNullOrEmpty(fresh.GameDir)) _txtGameDir.Text = fresh.GameDir;
                        if (!string.IsNullOrEmpty(fresh.CacheDir)) _txtCacheDir.Text = fresh.CacheDir;
                        RenderChecks(fresh);
                        _lblStatus.Text = (fresh.GameDirOk && fresh.CacheDirOk)
                            ? "已自动检索到游戏与缓存路径。"
                            : (fresh.GameDirOk ? "已检索到游戏路径，缓存目录尚未生成（启动官服更新后生成）。" : "未自动检索到目录，请手动点击「浏览...」指定。");
                        if (_onRefreshParent != null) _onRefreshParent();
                    }));
                }
                catch (Exception ex)
                {
                    ReportSettingsFailure("自动检索路径", ex);
                }
            });
        }

        private void SaveAndRecheck()
        {
            SaveConfigOnly();
            _lblStatus.Text = "正在检测环境...";
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        RenderChecks(fresh);
                        _lblStatus.Text = fresh.AllReady ? "所有检查项已就绪。" : "存在待修复项，可点击「一键初始化 / 修复环境」。";
                        if (_onRefreshParent != null) _onRefreshParent();
                    }));
                }
                catch (Exception ex)
                {
                    ReportSettingsFailure("环境检测", ex);
                }
            });
        }

        private void RunInitAsync()
        {
            SaveConfigOnly();
            _btnInit.IsEnabled = false;
            _btnSave.IsEnabled = false;
            _lblStatus.Text = "正在初始化环境（如弹出 UAC 提示请点允许）...";

            string gd = _txtGameDir.Text.Trim();
            string cd = _txtCacheDir.Text.Trim();
            string py = _txtPython.Text.Trim();
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string setupScript = Path.Combine(_rootDir, "launcher", "setup_env.ps1");
                    string args = string.Format("-Action init -GameDir \"{0}\"", gd);
                    if (!string.IsNullOrEmpty(cd)) args += string.Format(" -CacheDir \"{0}\"", cd);
                    if (!string.IsNullOrEmpty(py)) args += string.Format(" -PythonExe \"{0}\"", py);

                    int code = Backend.RunPsStreaming(_psExe, setupScript, args, _rootDir, delegate(string line)
                    {
                        if (_appendLog != null) _appendLog(line);
                    });
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);

                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _btnInit.IsEnabled = true;
                        _btnSave.IsEnabled = true;
                        if (!string.IsNullOrEmpty(fresh.GameDir)) _txtGameDir.Text = fresh.GameDir;
                        if (!string.IsNullOrEmpty(fresh.CacheDir)) _txtCacheDir.Text = fresh.CacheDir;
                        RenderChecks(fresh);
                        if (code == 0 && fresh.AllReady)
                        {
                            _lblStatus.Text = "环境初始化完成，全部检查通过！";
                        }
                        else if (code == 0)
                        {
                            _lblStatus.Text = "初始化已执行，请确认游戏目录与 Python 项状态。";
                        }
                        else
                        {
                            _lblStatus.Text = "初始化失败（退出码 " + code + "），请查看主窗口运行日志。";
                        }
                        if (_onRefreshParent != null) _onRefreshParent();
                    }));
                }
                catch (Exception ex)
                {
                    ReportSettingsFailure("环境初始化", ex);
                }
            });
        }

        private void RenderChecks(LauncherEnv env)
        {
            _checksPanel.Children.Clear();
            if (env == null) return;
            AddCheckRow("1. 游戏客户端目录", env.GameDirOk, env.GameDirOk ? env.GameDir : "未找到 BrownDust II.exe");
            AddCheckRow("2. 官服资源缓存目录", env.CacheDirOk, env.CacheDirOk ? env.CacheDir : ("尚未检测到（" + (string.IsNullOrEmpty(env.CacheDir) ? "自动识别失败时可手动浏览指定" : env.CacheDir) + "）"));
            AddCheckRow("3. Python 运行时", env.PythonOk, env.PythonOk ? ("Python " + env.PythonVersion + " (" + Path.GetFileName(env.PythonExe) + ")") : "未找到 Python 3.10+");
            AddCheckRow("4. 本地 HTTPS 证书", env.CertOk, env.CertOk ? "已加入受信任的根证书" : "尚未导入（点击一键初始化自动安装）");
            AddCheckRow("5. 双模式存档隔离", env.StateJunctionOk, env.StateJunctionOk ? ("已映射 -> " + env.StateTarget) : "尚未隔离 LocalLow 数据目录");
            AddCheckRow("6. 游戏目录完整性权限", env.IntegrityOk, "当前级别：" + (string.IsNullOrEmpty(env.IntegrityLevel) ? "未知" : env.IntegrityLevel) + (env.IntegrityOk ? "（正常）" : "（需设为 Medium）"));
            AddCheckRow("7. hosts 文件纯净度", env.HostsOk, env.HostsOk ? "干净（不劫持官服域名）" : "检测到 bd2.pmang.cloud 本地重定向残留");
        }

        private void AddCheckRow(string label, bool ok, string detail)
        {
            Border row = new Border();
            row.Background = Palette.BgCardInner;
            row.CornerRadius = new CornerRadius(6);
            row.Padding = new Thickness(10, 7, 10, 7);
            row.Margin = new Thickness(0, 0, 0, 6);

            Grid g = new Grid();
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(28) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(165) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            TextBlock icon = new TextBlock
            {
                Text = ok ? "✓" : "!",
                Foreground = ok ? Palette.Emerald : Palette.Amber,
                FontWeight = FontWeights.Bold,
                FontSize = 14,
                VerticalAlignment = VerticalAlignment.Center
            };
            TextBlock lbl = new TextBlock { Text = label, FontWeight = FontWeights.SemiBold, FontSize = 12, Foreground = Palette.TextMain, VerticalAlignment = VerticalAlignment.Center };
            TextBlock det = new TextBlock { Text = detail, FontSize = 11.5, Foreground = ok ? Palette.TextMuted : Palette.Amber, VerticalAlignment = VerticalAlignment.Center, TextTrimming = TextTrimming.CharacterEllipsis };
            det.ToolTip = detail;

            Grid.SetColumn(icon, 0);
            Grid.SetColumn(lbl, 1);
            Grid.SetColumn(det, 2);
            g.Children.Add(icon);
            g.Children.Add(lbl);
            g.Children.Add(det);
            row.Child = g;
            _checksPanel.Children.Add(row);
        }

        private static TextBlock MakeFieldLabel(string text)
        {
            return new TextBlock { Text = text, FontSize = 12, Foreground = Palette.TextMuted };
        }

        private static TextBox MakeTextBox(string val)
        {
            TextBox tb = new TextBox();
            tb.Text = val ?? "";
            tb.Background = Palette.BgLog;
            tb.Foreground = Palette.TextMain;
            tb.BorderBrush = Palette.BorderSub;
            tb.BorderThickness = new Thickness(1);
            tb.Padding = new Thickness(8, 6, 8, 6);
            tb.FontSize = 12;
            return tb;
        }

        private static Button MakeSmallBtn(string text, SolidColorBrush bg)
        {
            Button b = new Button();
            b.Content = text;
            b.Background = bg;
            b.Foreground = Palette.TextMain;
            b.BorderBrush = Palette.BorderSub;
            b.BorderThickness = new Thickness(1);
            b.Padding = new Thickness(12, 6, 12, 6);
            b.FontSize = 12;
            b.Cursor = Cursors.Hand;
            return b;
        }
    }

    internal sealed class MainWindow : Window
    {
        private readonly string _rootDir;
        private readonly string _psExe;
        private readonly string _localVersion;
        private LauncherEnv _env;
        private bool _busy;
        private bool _logOpen;
        private bool _refreshInFlight;
        private bool _updateChecked;
        private Backend.UpdateCheckResult _latestUpdate;
        private string _updateDownloadUrl = "https://github.com/duanyunlun/bd2-selfhost/releases";

        private TextBlock _pillMode;
        private Border _pillModeWrap;
        private TextBlock _pillServer;
        private Border _pillServerWrap;
        private TextBlock _pillGame;
        private Border _pillGameWrap;
        private TextBlock _lblSummary;
        private Border _summaryWrap;
        private Border _updateBar;
        private TextBlock _lblUpdateText;
        private Button _btnHotUpdate;
        private Button _btnUpdPage;

        private Button _btnPrivate;
        private Button _btnOfficial;
        private Button _btnAdmin;
        private Button _btnSrvRestart;
        private Button _btnSrvStop;
        private Button _btnSettings;
        private Button _btnShortcut;
        private Button _btnCheckUpdate;
        private Button _btnToggleLog;

        private TextBlock _lblEnvBadge;
        private ProgressBar _progBar;
        private TextBlock _lblStatus;
        private Border _logDrawer;
        private TextBox _txtLog;
        private DispatcherTimer _pollTimer;

        public MainWindow()
        {
            _rootDir = Backend.ResolveRootDir();
            _psExe = Backend.ResolvePsExe();
            _localVersion = Backend.ReadLocalVersion(_rootDir);

            Title = "棕色尘埃2 · 单机自建服启动器";
            Width = 860;
            MinWidth = 800;
            Height = 470;
            SizeToContent = SizeToContent.Height;
            ResizeMode = ResizeMode.CanMinimize;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            Background = Palette.BgWindow;
            FontFamily = new FontFamily("Microsoft YaHei UI");
            Foreground = Palette.TextMain;

            string icoPath = Path.Combine(_rootDir, "client", "assets", "private.ico");
            if (File.Exists(icoPath))
            {
                try { Icon = BitmapFrame.Create(new Uri(icoPath, UriKind.Absolute)); } catch { }
            }

            BuildUi();

            Loaded += delegate
            {
                AppendLog("启动器已就绪 (v" + _localVersion + ") · 根目录: " + _rootDir + " · PS: " + _psExe);
                RefreshStatusAsync();
                CheckUpdateAsync(false);
                _pollTimer = new DispatcherTimer();
                _pollTimer.Interval = TimeSpan.FromSeconds(3.0);
                _pollTimer.Tick += delegate
                {
                    if (!_busy) RefreshStatusAsync();
                };
                _pollTimer.Start();
            };
        }

        private void BuildUi()
        {
            StackPanel outer = new StackPanel();
            outer.Margin = new Thickness(24, 20, 24, 18);

            // 1. Header Bar
            Grid header = new Grid();
            header.Margin = new Thickness(0, 0, 0, 14);
            header.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            header.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            StackPanel brand = new StackPanel();
            TextBlock title = new TextBlock
            {
                Text = "棕色尘埃2 · 启动器",
                FontSize = 22,
                FontWeight = FontWeights.Bold,
                Foreground = Palette.TextMain
            };
            TextBlock sub = new TextBlock
            {
                Text = "官服 / 单机自建服一键无损切换 · 存档完全隔离 · v" + _localVersion,
                FontSize = 12,
                Foreground = Palette.TextMuted,
                Margin = new Thickness(0, 3, 0, 0)
            };
            brand.Children.Add(title);
            brand.Children.Add(sub);
            Grid.SetColumn(brand, 0);
            header.Children.Add(brand);

            StackPanel pills = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            _pillModeWrap   = MakePill("模式：检测中...", Palette.BgCardInner, Palette.TextMuted, out _pillMode);
            _pillServerWrap = MakePill("服务端：检测中...", Palette.BgCardInner, Palette.TextMuted, out _pillServer);
            _pillGameWrap   = MakePill("游戏：检测中...", Palette.BgCardInner, Palette.TextMuted, out _pillGame);
            _pillModeWrap.Margin = new Thickness(0, 0, 8, 0);
            _pillServerWrap.Margin = new Thickness(0, 0, 8, 0);
            pills.Children.Add(_pillModeWrap);
            pills.Children.Add(_pillServerWrap);
            pills.Children.Add(_pillGameWrap);
            Grid.SetColumn(pills, 1);
            header.Children.Add(pills);
            outer.Children.Add(header);

            // 2. Active Save Banner
            _summaryWrap = new Border();
            _summaryWrap.Background = Palette.BgCard;
            _summaryWrap.BorderBrush = Palette.BorderSub;
            _summaryWrap.BorderThickness = new Thickness(1);
            _summaryWrap.CornerRadius = new CornerRadius(10);
            _summaryWrap.Padding = new Thickness(14, 10, 14, 10);
            _summaryWrap.Margin = new Thickness(0, 0, 0, 16);
            _lblSummary = new TextBlock
            {
                Text = "正在读取本地环境与服务端状态...",
                FontSize = 12.5,
                Foreground = Palette.TextMuted,
                TextWrapping = TextWrapping.Wrap
            };
            _summaryWrap.Child = _lblSummary;
            outer.Children.Add(_summaryWrap);

            // 3. Primary 3 Feature Cards
            UniformGrid cards = new UniformGrid();
            cards.Columns = 3;
            cards.Margin = new Thickness(0, 0, 0, 16);

            _btnPrivate = MakeActionCard(
                "BtnLaunchPrivate",
                "自建服单机",
                "打开自建服客户端",
                "自动同步热更并启动本地服务端 443，全角色/全卡带/离线畅玩。",
                "点击启动自建服",
                Palette.Emerald,
                Palette.EmeraldDark,
                new Thickness(0, 0, 7, 0));
            _btnPrivate.Click += delegate { OnLaunchPrivate(); };

            _btnOfficial = MakeActionCard(
                "BtnLaunchOfficial",
                "官方服务器",
                "打开官服客户端",
                "自动还原官方原版 DLL 并切回官服存档，安全登录与更新。",
                "点击启动官服",
                Palette.Sky,
                Palette.SkyDark,
                new Thickness(5, 0, 5, 0));
            _btnOfficial.Click += delegate { OnLaunchOfficial(); };

            _btnAdmin = MakeActionCard(
                "BtnOpenAdmin",
                "Web 管理后台",
                "服务端管理后台",
                "未启动服务端时自动拉起并在浏览器打开（存档 / 邮件 / 抽卡 / 活动）。",
                "打开管理控制台",
                Palette.Violet,
                Palette.VioletDark,
                new Thickness(7, 0, 0, 0));
            _btnAdmin.Click += delegate { OnOpenAdmin(); };

            cards.Children.Add(_btnPrivate);
            cards.Children.Add(_btnOfficial);
            cards.Children.Add(_btnAdmin);
            outer.Children.Add(cards);

            // 4. Secondary Utility Bar
            Border utilBar = new Border();
            utilBar.Background = Palette.BgCard;
            utilBar.BorderBrush = Palette.BorderSub;
            utilBar.BorderThickness = new Thickness(1);
            utilBar.CornerRadius = new CornerRadius(10);
            utilBar.Padding = new Thickness(10, 8, 10, 8);
            utilBar.Margin = new Thickness(0, 0, 0, 12);

            Grid utilGrid = new Grid();
            utilGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            utilGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            StackPanel leftBtns = new StackPanel { Orientation = Orientation.Horizontal };
            _btnSrvRestart = MakeToolBtn("BtnRestartServer", "启动 / 重启服务端", new Thickness(0, 0, 8, 0));
            _btnSrvRestart.Click += delegate { OnRestartServer(); };

            _btnSrvStop = MakeToolBtn("BtnStopServer", "停止服务端", new Thickness(0, 0, 8, 0));
            _btnSrvStop.Click += delegate { OnStopServer(); };

            _btnSettings = MakeToolBtn("BtnSettings", "路径与环境设置", new Thickness(0, 0, 8, 0));
            _btnSettings.Click += delegate { OnOpenSettings(); };

            _btnShortcut = MakeToolBtn("BtnShortcut", "创建桌面快捷方式", new Thickness(0, 0, 8, 0));
            _btnShortcut.Click += delegate { OnCreateShortcut(); };

            _btnCheckUpdate = MakeToolBtn("BtnCheckUpdate", "检查更新", new Thickness(0, 0, 8, 0));
            _btnCheckUpdate.Click += delegate { OnManualCheckUpdate(); };

            leftBtns.Children.Add(_btnSrvRestart);
            leftBtns.Children.Add(_btnSrvStop);
            leftBtns.Children.Add(_btnSettings);
            leftBtns.Children.Add(_btnShortcut);
            leftBtns.Children.Add(_btnCheckUpdate);

            StackPanel rightSide = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            _lblEnvBadge = new TextBlock { Text = "", FontSize = 11.5, Foreground = Palette.Emerald, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 10, 0) };
            _btnToggleLog = MakeToolBtn("BtnToggleLog", "运行日志 ▾", new Thickness(0));
            _btnToggleLog.Click += delegate { ToggleLogDrawer(!_logOpen); };
            rightSide.Children.Add(_lblEnvBadge);
            rightSide.Children.Add(_btnToggleLog);

            Grid.SetColumn(leftBtns, 0);
            Grid.SetColumn(rightSide, 1);
            utilGrid.Children.Add(leftBtns);
            utilGrid.Children.Add(rightSide);
            utilBar.Child = utilGrid;
            outer.Children.Add(utilBar);

            // 5. Status & Progress Footer
            Grid statusRow = new Grid();
            statusRow.Margin = new Thickness(2, 0, 2, 4);
            statusRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            statusRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(150) });

            _lblStatus = new TextBlock { Text = "就绪", FontSize = 12, Foreground = Palette.TextMuted, VerticalAlignment = VerticalAlignment.Center };
            _progBar = new ProgressBar { Height = 6, Minimum = 0, Maximum = 100, Value = 0, Background = Palette.BgCardInner, Foreground = Palette.Emerald, Visibility = Visibility.Collapsed, VerticalAlignment = VerticalAlignment.Center };
            Grid.SetColumn(_lblStatus, 0);
            Grid.SetColumn(_progBar, 1);
            statusRow.Children.Add(_lblStatus);
            statusRow.Children.Add(_progBar);
            outer.Children.Add(statusRow);

            // 5a. Update Notification Banner (hidden until a newer GitHub Release is detected)
            _updateBar = new Border();
            _updateBar.Background = new SolidColorBrush(Color.FromRgb(14, 38, 36));
            _updateBar.BorderBrush = Palette.Emerald;
            _updateBar.BorderThickness = new Thickness(1);
            _updateBar.CornerRadius = new CornerRadius(8);
            _updateBar.Padding = new Thickness(10, 6, 10, 6);
            _updateBar.Margin = new Thickness(0, 8, 0, 0);
            _updateBar.Visibility = Visibility.Collapsed;

            Grid updGrid = new Grid();
            updGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            updGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            updGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            updGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            _lblUpdateText = new TextBlock
            {
                Text = "",
                FontSize = 12,
                FontWeight = FontWeights.SemiBold,
                Foreground = new SolidColorBrush(Color.FromRgb(167, 243, 208)),
                VerticalAlignment = VerticalAlignment.Center,
                TextTrimming = TextTrimming.CharacterEllipsis
            };

            _btnHotUpdate = new Button
            {
                Content = "一键热更新",
                Background = Palette.EmeraldDark,
                Foreground = Palette.TextMain,
                BorderBrush = Palette.Emerald,
                BorderThickness = new Thickness(1),
                Padding = new Thickness(11, 3, 11, 3),
                FontSize = 11.5,
                FontWeight = FontWeights.SemiBold,
                Cursor = Cursors.Hand,
                Margin = new Thickness(10, 0, 6, 0)
            };
            _btnHotUpdate.Click += delegate { OnHotUpdate(); };

            _btnUpdPage = MakeToolBtn("BtnOpenReleasePage", "发布页", new Thickness(0, 0, 6, 0));
            _btnUpdPage.Padding = new Thickness(9, 3, 9, 3);
            _btnUpdPage.FontSize = 11.5;
            _btnUpdPage.Click += delegate
            {
                try { Process.Start(_updateDownloadUrl); }
                catch { }
            };

            Button btnUpdDismiss = MakeToolBtn("BtnDismissUpdate", "忽略", new Thickness(0));
            btnUpdDismiss.Padding = new Thickness(8, 3, 8, 3);
            btnUpdDismiss.FontSize = 11.5;
            btnUpdDismiss.Click += delegate { _updateBar.Visibility = Visibility.Collapsed; };

            Grid.SetColumn(_lblUpdateText, 0);
            Grid.SetColumn(_btnHotUpdate, 1);
            Grid.SetColumn(_btnUpdPage, 2);
            Grid.SetColumn(btnUpdDismiss, 3);
            updGrid.Children.Add(_lblUpdateText);
            updGrid.Children.Add(_btnHotUpdate);
            updGrid.Children.Add(_btnUpdPage);
            updGrid.Children.Add(btnUpdDismiss);
            _updateBar.Child = updGrid;
            outer.Children.Add(_updateBar);

            // 5b. Non-commercial Anti-Resale Notice Bar
            Border noticeBar = new Border();
            noticeBar.Background = new SolidColorBrush(Color.FromRgb(23, 21, 16));
            noticeBar.BorderBrush = new SolidColorBrush(Color.FromRgb(120, 83, 24));
            noticeBar.BorderThickness = new Thickness(1);
            noticeBar.CornerRadius = new CornerRadius(8);
            noticeBar.Padding = new Thickness(10, 6, 10, 6);
            noticeBar.Margin = new Thickness(0, 8, 0, 0);

            Grid noticeGrid = new Grid();
            noticeGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            noticeGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            TextBlock lblNotice = new TextBlock
            {
                Text = "本项目完全免费开源（PolyForm Noncommercial）· 严禁倒卖 · 如付费购得请立即退款 · github.com/duanyunlun/bd2-selfhost",
                FontSize = 11.5,
                Foreground = new SolidColorBrush(Color.FromRgb(251, 191, 36)),
                VerticalAlignment = VerticalAlignment.Center,
                TextTrimming = TextTrimming.CharacterEllipsis
            };
            lblNotice.ToolTip = lblNotice.Text;

            Button btnRepo = new Button
            {
                Content = "官方免费页",
                Background = Palette.AmberDark,
                Foreground = Palette.TextMain,
                BorderBrush = Palette.Amber,
                BorderThickness = new Thickness(1),
                Padding = new Thickness(10, 3, 10, 3),
                FontSize = 11,
                Cursor = Cursors.Hand,
                Margin = new Thickness(10, 0, 0, 0)
            };
            btnRepo.Click += delegate
            {
                try { Process.Start("https://github.com/duanyunlun/bd2-selfhost/releases"); }
                catch { }
            };

            Grid.SetColumn(lblNotice, 0);
            Grid.SetColumn(btnRepo, 1);
            noticeGrid.Children.Add(lblNotice);
            noticeGrid.Children.Add(btnRepo);
            noticeBar.Child = noticeGrid;
            outer.Children.Add(noticeBar);

            // 6. Collapsible Log Drawer
            _logDrawer = new Border();
            _logDrawer.Background = Palette.BgLog;
            _logDrawer.BorderBrush = Palette.BorderSub;
            _logDrawer.BorderThickness = new Thickness(1);
            _logDrawer.CornerRadius = new CornerRadius(8);
            _logDrawer.Padding = new Thickness(8);
            _logDrawer.Margin = new Thickness(0, 8, 0, 0);
            _logDrawer.Visibility = Visibility.Collapsed;

            _txtLog = new TextBox
            {
                Height = 165,
                IsReadOnly = true,
                AcceptsReturn = true,
                TextWrapping = TextWrapping.Wrap,
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                Background = Brushes.Transparent,
                Foreground = Palette.TextMuted,
                BorderThickness = new Thickness(0),
                FontFamily = new FontFamily("Consolas, Microsoft YaHei UI"),
                FontSize = 11.5
            };
            _logDrawer.Child = _txtLog;
            outer.Children.Add(_logDrawer);

            Content = outer;
        }

        private Border MakePill(string initText, SolidColorBrush bg, SolidColorBrush fg, out TextBlock lbl)
        {
            Border b = new Border();
            b.Background = bg;
            b.BorderBrush = Palette.BorderSub;
            b.BorderThickness = new Thickness(1);
            b.CornerRadius = new CornerRadius(12);
            b.Padding = new Thickness(10, 4, 10, 4);
            lbl = new TextBlock { Text = initText, FontSize = 11.5, FontWeight = FontWeights.SemiBold, Foreground = fg };
            b.Child = lbl;
            return b;
        }

        private Button MakeActionCard(string autoId, string tag, string titleText, string descText, string ctaText, SolidColorBrush accent, SolidColorBrush btnBg, Thickness margin)
        {
            Button btn = new Button();
            AutomationProperties.SetAutomationId(btn, autoId);
            btn.Margin = margin;
            btn.Padding = new Thickness(0);
            btn.Background = Palette.BgCard;
            btn.BorderBrush = Palette.BorderSub;
            btn.BorderThickness = new Thickness(1);
            btn.HorizontalContentAlignment = HorizontalAlignment.Stretch;
            btn.VerticalContentAlignment = VerticalAlignment.Stretch;
            btn.Cursor = Cursors.Hand;

            // Flat clean template preserving rounded corners & hover glow
            ControlTemplate tpl = new ControlTemplate(typeof(Button));
            FrameworkElementFactory border = new FrameworkElementFactory(typeof(Border), "CardBorder");
            border.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Button.BackgroundProperty));
            border.SetValue(Border.BorderBrushProperty, new TemplateBindingExtension(Button.BorderBrushProperty));
            border.SetValue(Border.BorderThicknessProperty, new Thickness(1));
            border.SetValue(Border.CornerRadiusProperty, new CornerRadius(12));
            border.SetValue(Border.SnapsToDevicePixelsProperty, true);

            FrameworkElementFactory cp = new FrameworkElementFactory(typeof(ContentPresenter));
            cp.SetValue(ContentPresenter.HorizontalAlignmentProperty, HorizontalAlignment.Stretch);
            cp.SetValue(ContentPresenter.VerticalAlignmentProperty, VerticalAlignment.Stretch);
            border.AppendChild(cp);
            tpl.VisualTree = border;

            Trigger hover = new Trigger { Property = Button.IsMouseOverProperty, Value = true };
            hover.Setters.Add(new Setter(Border.BorderBrushProperty, accent, "CardBorder"));
            hover.Setters.Add(new Setter(Border.BackgroundProperty, Palette.BgCardInner, "CardBorder"));
            tpl.Triggers.Add(hover);

            Trigger disabled = new Trigger { Property = Button.IsEnabledProperty, Value = false };
            disabled.Setters.Add(new Setter(UIElement.OpacityProperty, 0.55));
            tpl.Triggers.Add(disabled);

            btn.Template = tpl;

            Grid inner = new Grid();
            inner.Margin = new Thickness(16, 14, 16, 14);
            inner.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            inner.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            inner.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            inner.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            // Top pill + accent stripe
            StackPanel topRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 10) };
            Border stripe = new Border { Width = 4, Height = 16, CornerRadius = new CornerRadius(2), Background = accent, Margin = new Thickness(0, 0, 8, 0) };
            TextBlock tagLbl = new TextBlock { Text = tag, FontSize = 11.5, FontWeight = FontWeights.Bold, Foreground = accent, VerticalAlignment = VerticalAlignment.Center };
            topRow.Children.Add(stripe);
            topRow.Children.Add(tagLbl);
            Grid.SetRow(topRow, 0);
            inner.Children.Add(topRow);

            TextBlock h = new TextBlock
            {
                Text = titleText,
                FontSize = 16.5,
                FontWeight = FontWeights.Bold,
                Foreground = Palette.TextMain,
                TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(0, 0, 0, 8)
            };
            Grid.SetRow(h, 1);
            inner.Children.Add(h);

            TextBlock d = new TextBlock
            {
                Text = descText,
                FontSize = 12,
                Foreground = Palette.TextMuted,
                TextWrapping = TextWrapping.Wrap,
                LineHeight = 18,
                Margin = new Thickness(0, 0, 0, 14)
            };
            Grid.SetRow(d, 2);
            inner.Children.Add(d);

            Border ctaPill = new Border();
            ctaPill.Background = btnBg;
            ctaPill.BorderBrush = accent;
            ctaPill.BorderThickness = new Thickness(1);
            ctaPill.CornerRadius = new CornerRadius(7);
            ctaPill.Padding = new Thickness(10, 7, 10, 7);
            TextBlock ctaTxt = new TextBlock
            {
                Text = ctaText,
                FontSize = 12.5,
                FontWeight = FontWeights.SemiBold,
                Foreground = Palette.TextMain,
                HorizontalAlignment = HorizontalAlignment.Center
            };
            ctaPill.Child = ctaTxt;
            Grid.SetRow(ctaPill, 3);
            inner.Children.Add(ctaPill);

            btn.Content = inner;
            return btn;
        }

        private Button MakeToolBtn(string autoId, string text, Thickness margin)
        {
            Button btn = new Button();
            AutomationProperties.SetAutomationId(btn, autoId);
            btn.Content = text;
            btn.Margin = margin;
            btn.Background = Palette.SlateBtn;
            btn.Foreground = Palette.TextMain;
            btn.BorderBrush = Palette.BorderSub;
            btn.BorderThickness = new Thickness(1);
            btn.Padding = new Thickness(11, 6, 11, 6);
            btn.FontSize = 12;
            btn.Cursor = Cursors.Hand;

            ControlTemplate tpl = new ControlTemplate(typeof(Button));
            FrameworkElementFactory border = new FrameworkElementFactory(typeof(Border), "ToolBorder");
            border.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Button.BackgroundProperty));
            border.SetValue(Border.BorderBrushProperty, new TemplateBindingExtension(Button.BorderBrushProperty));
            border.SetValue(Border.BorderThicknessProperty, new Thickness(1));
            border.SetValue(Border.CornerRadiusProperty, new CornerRadius(6));
            FrameworkElementFactory cp = new FrameworkElementFactory(typeof(ContentPresenter));
            cp.SetValue(ContentPresenter.MarginProperty, new TemplateBindingExtension(Button.PaddingProperty));
            cp.SetValue(ContentPresenter.HorizontalAlignmentProperty, HorizontalAlignment.Center);
            cp.SetValue(ContentPresenter.VerticalAlignmentProperty, VerticalAlignment.Center);
            border.AppendChild(cp);
            tpl.VisualTree = border;

            Trigger hover = new Trigger { Property = Button.IsMouseOverProperty, Value = true };
            hover.Setters.Add(new Setter(Border.BorderBrushProperty, Palette.Sky, "ToolBorder"));
            tpl.Triggers.Add(hover);

            Trigger disabled = new Trigger { Property = Button.IsEnabledProperty, Value = false };
            disabled.Setters.Add(new Setter(UIElement.OpacityProperty, 0.5));
            tpl.Triggers.Add(disabled);

            btn.Template = tpl;
            return btn;
        }

        private void ToggleLogDrawer(bool open)
        {
            _logOpen = open;
            _logDrawer.Visibility = open ? Visibility.Visible : Visibility.Collapsed;
            _btnToggleLog.Content = open ? "运行日志 ▴" : "运行日志 ▾";
        }

        private void AppendLog(string line)
        {
            if (string.IsNullOrEmpty(line)) return;
            Dispatcher.BeginInvoke(new Action(delegate
            {
                string stamp = DateTime.Now.ToString("HH:mm:ss");
                _txtLog.AppendText(string.Format("[{0}] {1}\r\n", stamp, line));
                _txtLog.ScrollToEnd();
            }));
        }

        private void SetBusy(bool busy, string statusText)
        {
            Dispatcher.BeginInvoke(new Action(delegate
            {
                _busy = busy;
                _btnPrivate.IsEnabled = !busy;
                _btnOfficial.IsEnabled = !busy;
                _btnAdmin.IsEnabled = !busy;
                _btnSrvRestart.IsEnabled = !busy;
                _btnSrvStop.IsEnabled = !busy;
                _btnSettings.IsEnabled = !busy;
                _btnShortcut.IsEnabled = !busy;
                if (_btnCheckUpdate != null) _btnCheckUpdate.IsEnabled = !busy;
                if (_btnHotUpdate != null) _btnHotUpdate.IsEnabled = !busy;
                if (statusText != null) _lblStatus.Text = statusText;
                _progBar.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
                _progBar.IsIndeterminate = busy;
            }));
        }

        private void CheckUpdateAsync(bool userInitiated)
        {
            if (!userInitiated && _updateChecked) return;
            _updateChecked = true;
            if (userInitiated) _lblStatus.Text = "正在检查 GitHub 最新版本...";
            ThreadPool.QueueUserWorkItem(delegate
            {
                Backend.UpdateCheckResult res = null;
                try { res = Backend.CheckUpdateInfo(_rootDir); }
                catch { }
                Dispatcher.BeginInvoke(new Action(delegate
                {
                    if (res != null && res.HasUpdate && !string.IsNullOrEmpty(res.LatestVersion))
                    {
                        _latestUpdate = res;
                        _updateDownloadUrl = string.IsNullOrEmpty(res.Url)
                            ? "https://github.com/duanyunlun/bd2-selfhost/releases"
                            : res.Url;
                        string titlePart = string.IsNullOrEmpty(res.Title) ? "" : (" · " + res.Title);
                        _lblUpdateText.Text = string.Format(
                            "发现自建服新版本 v{0}（当前 v{1}）{2}",
                            res.LatestVersion,
                            res.CurrentVersion,
                            titlePart);
                        _updateBar.Visibility = Visibility.Visible;
                        if (userInitiated) _lblStatus.Text = "发现新版本 v" + res.LatestVersion + "，可点击上方「一键热更新」";
                        AppendLog("[版本检测] 发现新版本 v" + res.LatestVersion + " -> " + _updateDownloadUrl);
                    }
                    else if (res != null && !string.IsNullOrEmpty(res.LatestVersion))
                    {
                        _latestUpdate = res;
                        if (userInitiated)
                        {
                            _lblStatus.Text = "当前已是最新版本 v" + res.CurrentVersion;
                            MessageBox.Show(
                                this,
                                "当前已是最新版本 v" + res.CurrentVersion + "（远端最新：v" + res.LatestVersion + "）。",
                                "检查更新",
                                MessageBoxButton.OK,
                                MessageBoxImage.Information);
                        }
                        AppendLog("[版本检测] 当前已是最新版本 v" + res.CurrentVersion + " (GitHub: v" + res.LatestVersion + ")");
                    }
                    else if (userInitiated)
                    {
                        _lblStatus.Text = "未能连接到 GitHub 版本检查接口";
                        MessageBox.Show(
                            this,
                            "未能连接到 GitHub 检查更新，请确认网络或代理后重试。",
                            "检查更新失败",
                            MessageBoxButton.OK,
                            MessageBoxImage.Warning);
                    }
                }));
            });
        }

        private void OnManualCheckUpdate()
        {
            if (_busy) return;
            CheckUpdateAsync(true);
        }

        private void OnHotUpdate()
        {
            if (_busy) return;
            Backend.UpdateCheckResult upd = _latestUpdate;
            if (upd == null || string.IsNullOrEmpty(upd.UpdateZipUrl))
            {
                MessageBox.Show(this, "尚未获取到热更新补丁地址，请先点击「检查更新」或前往发布页下载。", "无法热更新", MessageBoxButton.OK, MessageBoxImage.Information);
                return;
            }

            try
            {
                Process[] gameProcs = Process.GetProcessesByName("BrownDust II");
                if (gameProcs != null && gameProcs.Length > 0)
                {
                    MessageBox.Show(
                        this,
                        "检测到游戏客户端 BrownDust II.exe 正在运行，可能会占用 BepInEx 插件 DLL。\n\n请先关闭游戏客户端后再点击「一键热更新」。",
                        "请先关闭游戏",
                        MessageBoxButton.OK,
                        MessageBoxImage.Warning);
                    return;
                }
            }
            catch { }

            MessageBoxResult confirm = MessageBox.Show(
                this,
                string.Format(
                    "即将在线热更新自建服至 v{0}（增量补丁约 1~2 MB）：\n\n" +
                    "• 严格保留你的所有存档数据库、账号、配置与热更缓存\n" +
                    "• 更新前将自动停止本地服务端，完成后自动重启启动器\n\n" +
                    "是否立即开始热更新？",
                    upd.LatestVersion),
                "一键热更新确认",
                MessageBoxButton.YesNo,
                MessageBoxImage.Question);
            if (confirm != MessageBoxResult.Yes) return;

            SetBusy(true, "正在准备热更新至 v" + upd.LatestVersion + "...");
            AppendLog("=== 开始一键热更新: v" + upd.CurrentVersion + " -> v" + upd.LatestVersion + " ===");

            ThreadPool.QueueUserWorkItem(delegate
            {
                string tmpZip = Path.Combine(
                    Path.GetTempPath(),
                    "BD2SelfHost-v" + (upd.LatestVersion ?? "latest") + "-Update.zip");
                try
                {
                    if (Backend.IsPortOpen("127.0.0.1", 443, 200) || Backend.IsPortOpen("127.0.0.1", 8899, 200))
                    {
                        AppendLog("[热更新] 正在停止本地服务端...");
                        string srvCtrl = Path.Combine(_rootDir, "server", "server_ctrl.ps1");
                        if (File.Exists(srvCtrl))
                        {
                            Backend.RunPsStreaming(_psExe, srvCtrl, "-Action stop", _rootDir, delegate(string l) { AppendLog(l); });
                        }
                    }

                    string expectedSha = "";
                    if (!string.IsNullOrEmpty(upd.Sha256SumsUrl))
                    {
                        AppendLog("[热更新] 正在获取 SHA256SUMS.txt 校验清单...");
                        string sumsText = Backend.DownloadTextWithFallback(upd.Sha256SumsUrl, AppendLog);
                        string zipFileName = Path.GetFileName(new Uri(upd.UpdateZipUrl).AbsolutePath);
                        expectedSha = Backend.ParseExpectedSha256(sumsText, zipFileName);
                        if (!string.IsNullOrEmpty(expectedSha))
                        {
                            AppendLog("[热更新] 已匹配远端校验值 (" + zipFileName + "): " + expectedSha);
                        }
                    }

                    Backend.DownloadFileWithFallback(
                        upd.UpdateZipUrl,
                        tmpZip,
                        delegate(int pct, long got, long total)
                        {
                            Dispatcher.BeginInvoke(new Action(delegate
                            {
                                _progBar.Visibility = Visibility.Visible;
                                if (pct >= 0)
                                {
                                    _progBar.IsIndeterminate = false;
                                    _progBar.Value = pct;
                                    _lblStatus.Text = string.Format("正在下载热更新包 v{0}... {1}% ({2:N0} KB)", upd.LatestVersion, pct, got / 1024);
                                }
                                else
                                {
                                    _progBar.IsIndeterminate = true;
                                    _lblStatus.Text = string.Format("正在下载热更新包 v{0}... ({1:N0} KB)", upd.LatestVersion, got / 1024);
                                }
                            }));
                        },
                        AppendLog);

                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _progBar.IsIndeterminate = true;
                        _lblStatus.Text = "正在校验并应用热更新...";
                    }));

                    Backend.PrepareAndLaunchHotUpdate(_rootDir, _psExe, tmpZip, expectedSha, false, AppendLog);

                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        if (_pollTimer != null) _pollTimer.Stop();
                        Application.Current.Shutdown(0);
                    }));
                }
                catch (Exception ex)
                {
                    try { if (File.Exists(tmpZip)) File.Delete(tmpZip); } catch { }
                    AppendLog("[热更新失败] " + ex.Message);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        SetBusy(false, "热更新失败");
                        ToggleLogDrawer(true);
                        MessageBoxResult openPage = MessageBox.Show(
                            this,
                            "在线热更新失败：\n" + ex.Message + "\n\n是否打开 GitHub Release 页面手动下载安装包（同样会保留你的存档）？",
                            "热更新失败",
                            MessageBoxButton.YesNo,
                            MessageBoxImage.Error);
                        if (openPage == MessageBoxResult.Yes)
                        {
                            try { Process.Start(_updateDownloadUrl); }
                            catch { }
                        }
                    }));
                }
            });
        }

        private void RefreshStatusAsync()
        {
            if (_refreshInFlight) return;
            _refreshInFlight = true;
            ThreadPool.QueueUserWorkItem(delegate
            {
                LauncherEnv env = null;
                string errMsg = null;
                try { env = Backend.QueryEnv(_rootDir, _psExe); }
                catch (Exception ex) { errMsg = ex.Message; }
                Dispatcher.BeginInvoke(new Action(delegate
                {
                    _refreshInFlight = false;
                    if (env != null)
                    {
                        _env = env;
                        ApplyEnvToUi(env);
                    }
                    else if (!string.IsNullOrEmpty(errMsg))
                    {
                        AppendLog("[状态检测异常] " + errMsg);
                        if (_env == null)
                        {
                            _pillMode.Text = "模式：检测异常";
                            _pillServer.Text = "服务端：检测异常";
                            _pillGame.Text = "游戏：检测异常";
                        }
                        _lblSummary.Text = "环境检测失败：" + errMsg;
                        _lblSummary.Foreground = Palette.Amber;
                    }
                }));
            });
        }

        private void ApplyEnvToUi(LauncherEnv env)
        {
            if (env.Mode == "private")
            {
                _pillMode.Text = "模式：自建服";
                _pillMode.Foreground = Palette.Emerald;
                _pillModeWrap.Background = Palette.EmeraldDark;
                _pillModeWrap.BorderBrush = Palette.Emerald;
            }
            else if (env.Mode == "official")
            {
                _pillMode.Text = "模式：官服";
                _pillMode.Foreground = Palette.Sky;
                _pillModeWrap.Background = Palette.SkyDark;
                _pillModeWrap.BorderBrush = Palette.Sky;
            }
            else
            {
                _pillMode.Text = "模式：待确认";
                _pillMode.Foreground = Palette.Amber;
                _pillModeWrap.Background = Palette.AmberDark;
                _pillModeWrap.BorderBrush = Palette.Amber;
            }

            if (env.ServerRunning)
            {
                _pillServer.Text = "服务端：运行中";
                _pillServer.Foreground = Palette.Emerald;
                _pillServerWrap.Background = Palette.EmeraldDark;
                _pillServerWrap.BorderBrush = Palette.Emerald;
            }
            else
            {
                _pillServer.Text = "服务端：未启动";
                _pillServer.Foreground = Palette.TextMuted;
                _pillServerWrap.Background = Palette.BgCardInner;
                _pillServerWrap.BorderBrush = Palette.BorderSub;
            }

            if (env.GameRunning)
            {
                _pillGame.Text = "游戏：运行中";
                _pillGame.Foreground = Palette.Sky;
                _pillGameWrap.Background = Palette.SkyDark;
                _pillGameWrap.BorderBrush = Palette.Sky;
            }
            else
            {
                _pillGame.Text = "游戏：未运行";
                _pillGame.Foreground = Palette.TextMuted;
                _pillGameWrap.Background = Palette.BgCardInner;
                _pillGameWrap.BorderBrush = Palette.BorderSub;
            }

            if (!env.GameDirOk)
            {
                _lblSummary.Text = "尚未检测到游戏目录 (BrownDust II.exe)，请点击「环境自检与设置」指定路径。";
                _lblSummary.Foreground = Palette.Amber;
            }
            else if (env.ServerRunning && !string.IsNullOrEmpty(env.SummaryLine))
            {
                _lblSummary.Text = env.SummaryLine;
                _lblSummary.Foreground = Palette.TextMain;
            }
            else if (env.ServerRunning)
            {
                _lblSummary.Text = "本地服务端正在运行（443 + 8899），点击「服务端管理后台」即可打开控制台。";
                _lblSummary.Foreground = Palette.TextMain;
            }
            else
            {
                _lblSummary.Text = "本地服务端未启动 — 点击「打开自建服客户端」或「服务端管理后台」时将自动启动。";
                _lblSummary.Foreground = Palette.TextMuted;
            }

            if (env.AllReady)
            {
                _lblEnvBadge.Text = "✓ 环境已就绪";
                _lblEnvBadge.Foreground = Palette.Emerald;
            }
            else
            {
                _lblEnvBadge.Text = "! 建议先初始化环境";
                _lblEnvBadge.Foreground = Palette.Amber;
            }
        }

        private string PromptPickGameDirOnUi()
        {
            while (true)
            {
                using (System.Windows.Forms.FolderBrowserDialog dlg = new System.Windows.Forms.FolderBrowserDialog())
                {
                    dlg.Description = "请选择棕色尘埃2游戏安装目录（含 BrownDust II.exe）";
                    if (_env != null && !string.IsNullOrEmpty(_env.GameDir) && Directory.Exists(_env.GameDir))
                    {
                        dlg.SelectedPath = _env.GameDir;
                    }
                    if (dlg.ShowDialog() != System.Windows.Forms.DialogResult.OK)
                    {
                        return null;
                    }
                    string picked = (dlg.SelectedPath ?? "").Trim();
                    if (!string.IsNullOrEmpty(picked) && File.Exists(Path.Combine(picked, "BrownDust II.exe")))
                    {
                        string oldGd, oldCd, oldPy;
                        bool oldSkip;
                        Backend.LoadLocalConfig(_rootDir, out oldGd, out oldCd, out oldPy, out oldSkip);
                        Backend.SaveLocalConfig(_rootDir, picked, oldCd, oldPy, oldSkip);
                        if (_env != null)
                        {
                            _env.GameDir = picked;
                            _env.GameDirOk = true;
                        }
                        AppendLog("已选择游戏目录: " + picked);
                        return picked;
                    }
                    MessageBoxResult retry = MessageBox.Show(
                        this,
                        "所选目录中未找到 BrownDust II.exe：\n" + picked + "\n\n请重新选择包含 BrownDust II.exe 的游戏安装目录。",
                        "目录无效",
                        MessageBoxButton.OKCancel,
                        MessageBoxImage.Warning);
                    if (retry != MessageBoxResult.OK) return null;
                }
            }
        }

        // Returns: 0 = proceed directly, 1 = user wants auto-init, 2 = game dir changed (re-query env), -1 = cancel
        private int PromptEnvironmentBeforePrivateLaunch()
        {
            bool pickedDir = false;
            if (!_env.GameDirOk)
            {
                string picked = PromptPickGameDirOnUi();
                if (string.IsNullOrEmpty(picked)) return -1;
                pickedDir = true;
            }
            if (pickedDir) return 2;
            if (!_env.AllReady)
            {
                if (!_env.PythonOk)
                {
                    MessageBox.Show(
                        this,
                        "未检测到可用的内置 Python 3.10+ 运行时（含 pycryptodome）。\n请使用完整打包版，或在「环境自检与设置」中指定 Python 路径。",
                        "缺少 Python 运行时",
                        MessageBoxButton.OK,
                        MessageBoxImage.Warning);
                    OnOpenSettings();
                    return -1;
                }
                MessageBoxResult r = MessageBox.Show(
                    this,
                    "首次在当前电脑运行需要自动完成环境配置（安装本地证书与隔离存档，系统弹出管理员授权请点「是」），完成后将自动启动游戏。\n\n是否立即开始？",
                    "首次运行环境准备",
                    MessageBoxButton.YesNo,
                    MessageBoxImage.Question);
                if (r == MessageBoxResult.Yes) return 1;
                return -1;
            }
            return 0;
        }

        private void ReportBgFailure(string actionName, Exception ex)
        {
            AppendLog("[ERR] " + actionName + ": " + ex);
            Dispatcher.BeginInvoke(new Action(delegate
            {
                SetBusy(false, actionName + "失败：" + ex.Message);
                ToggleLogDrawer(true);
                MessageBox.Show(this, actionName + "失败：\n\n" + ex.Message, actionName + "失败", MessageBoxButton.OK, MessageBoxImage.Error);
            }));
        }

        private void OnLaunchPrivate()
        {
            if (_busy) return;
            SetBusy(true, "正在检测运行环境...");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    if (_env == null)
                    {
                        LauncherEnv pre = Backend.QueryEnv(_rootDir, _psExe);
                        Dispatcher.Invoke(new Action(delegate { _env = pre; ApplyEnvToUi(pre); }));
                    }

                    int promptChoice = 0;
                    Dispatcher.Invoke(new Action(delegate { promptChoice = PromptEnvironmentBeforePrivateLaunch(); }));
                    if (promptChoice == 2)
                    {
                        LauncherEnv afterPick = Backend.QueryEnv(_rootDir, _psExe);
                        Dispatcher.Invoke(new Action(delegate
                        {
                            _env = afterPick;
                            ApplyEnvToUi(afterPick);
                            promptChoice = PromptEnvironmentBeforePrivateLaunch();
                        }));
                    }
                    if (promptChoice < 0)
                    {
                        SetBusy(false, "就绪");
                        return;
                    }

                    if (promptChoice == 1)
                    {
                        SetBusy(true, "正在执行环境初始化...");
                        AppendLog("=== 首次使用：执行一键环境初始化 ===");
                        string setupScript = Path.Combine(_rootDir, "launcher", "setup_env.ps1");
                        string initArgs = string.Format("-Action init -GameDir \"{0}\"", _env.GameDir);
                        if (!string.IsNullOrEmpty(_env.CacheDir)) initArgs += string.Format(" -CacheDir \"{0}\"", _env.CacheDir);
                        if (!string.IsNullOrEmpty(_env.PythonExe)) initArgs += string.Format(" -PythonExe \"{0}\"", _env.PythonExe);
                        int initCode = Backend.RunPsStreaming(_psExe, setupScript, initArgs, _rootDir, delegate(string l) { AppendLog(l); });
                        LauncherEnv postInit = Backend.QueryEnv(_rootDir, _psExe);
                        Dispatcher.Invoke(new Action(delegate { _env = postInit; ApplyEnvToUi(postInit); }));
                        if (initCode != 0)
                        {
                            Dispatcher.BeginInvoke(new Action(delegate
                            {
                                SetBusy(false, "初始化未完全通过，请查看日志");
                                ToggleLogDrawer(true);
                                MessageBox.Show(this, "环境初始化返回错误（退出码 " + initCode + "），请查看下方运行日志。", "初始化失败", MessageBoxButton.OK, MessageBoxImage.Error);
                            }));
                            return;
                        }
                    }

                    SetBusy(true, "正在切换至自建服并启动客户端...");
                    AppendLog("=== 开始启动自建服客户端 ===");
                    string script = Path.Combine(_rootDir, "client", "launch.ps1");
                    string gd = (_env != null && !string.IsNullOrEmpty(_env.GameDir)) ? _env.GameDir : "";
                    string args = string.IsNullOrEmpty(gd) ? "-Mode private -NoPause" : string.Format("-Mode private -NoPause -GameDir \"{0}\"", gd);
                    int code = Backend.RunPsStreaming(_psExe, script, args, _rootDir, delegate(string l)
                    {
                        AppendLog(l);
                        string trimmed = l.Trim();
                        if (trimmed.Length > 0 && trimmed.Length < 80)
                        {
                            Dispatcher.BeginInvoke(new Action(delegate { _lblStatus.Text = trimmed; }));
                        }
                    });
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _env = fresh;
                        ApplyEnvToUi(fresh);
                        SetBusy(false, code == 0 ? "自建服客户端已启动！" : "启动自建服失败（退出码 " + code + "）");
                        if (code != 0)
                        {
                            ToggleLogDrawer(true);
                            MessageBox.Show(this, "启动自建服客户端失败（退出码 " + code + "），请查看下方运行日志。", "启动失败", MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure("启动自建服客户端", ex);
                }
            });
        }

        private void OnLaunchOfficial()
        {
            if (_busy) return;
            if (_env != null && !_env.GameDirOk)
            {
                string picked = PromptPickGameDirOnUi();
                if (string.IsNullOrEmpty(picked)) return;
            }
            SetBusy(true, "正在还原官方原版并启动官服客户端...");
            AppendLog("=== 开始启动官服客户端 ===");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string script = Path.Combine(_rootDir, "client", "launch.ps1");
                    string gd = (_env != null && !string.IsNullOrEmpty(_env.GameDir)) ? _env.GameDir : "";
                    string args = string.IsNullOrEmpty(gd) ? "-Mode official -NoPause" : string.Format("-Mode official -NoPause -GameDir \"{0}\"", gd);
                    int code = Backend.RunPsStreaming(_psExe, script, args, _rootDir, delegate(string l)
                    {
                        AppendLog(l);
                        string trimmed = l.Trim();
                        if (trimmed.Length > 0 && trimmed.Length < 80)
                        {
                            Dispatcher.BeginInvoke(new Action(delegate { _lblStatus.Text = trimmed; }));
                        }
                    });
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _env = fresh;
                        ApplyEnvToUi(fresh);
                        SetBusy(false, code == 0 ? "官服客户端已启动！" : "启动官服失败（退出码 " + code + "）");
                        if (code != 0)
                        {
                            ToggleLogDrawer(true);
                            MessageBox.Show(this, "启动官服客户端失败（退出码 " + code + "），请查看下方运行日志。", "启动失败", MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure("启动官服客户端", ex);
                }
            });
        }

        private void OnOpenAdmin()
        {
            if (_busy) return;
            SetBusy(true, "正在检查本地服务端与管理后台...");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    int code = 0;
                    if (!Backend.IsPortOpen("127.0.0.1", 8899, 250) || !Backend.IsPortOpen("127.0.0.1", 443, 250))
                    {
                        AppendLog("=== 自动启动本地服务端（443 + 8899）===");
                        string srvCtrl = Path.Combine(_rootDir, "server", "server_ctrl.ps1");
                        code = Backend.RunPsStreaming(_psExe, srvCtrl, "-Action start", _rootDir, delegate(string l) { AppendLog(l); });
                    }

                    bool up = false;
                    if (code == 0)
                    {
                        for (int i = 0; i < 20; i++)
                        {
                            if (Backend.IsPortOpen("127.0.0.1", 8899, 300)) { up = true; break; }
                            Thread.Sleep(250);
                        }
                    }
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _env = fresh;
                        ApplyEnvToUi(fresh);
                        if (up)
                        {
                            try
                            {
                                Process.Start(new ProcessStartInfo("http://127.0.0.1:8899/admin") { UseShellExecute = true });
                                AppendLog("已在浏览器打开管理后台: http://127.0.0.1:8899/admin");
                                SetBusy(false, "已打开服务端管理后台");
                            }
                            catch (Exception ex)
                            {
                                AppendLog("打开浏览器失败: " + ex.Message);
                                SetBusy(false, "打开浏览器失败");
                            }
                        }
                        else
                        {
                            SetBusy(false, "服务端启动失败，请查看日志");
                            ToggleLogDrawer(true);
                            MessageBox.Show(this, "本地服务端未能监听 8899 端口，请检查运行日志或 server\\logs\\stderr443.log。", "服务端启动失败", MessageBoxButton.OK, MessageBoxImage.Error);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure("打开管理后台", ex);
                }
            });
        }

        private void OnRestartServer()
        {
            if (_busy) return;
            SetBusy(true, "正在启动/重启服务端...");
            AppendLog("=== 启动 / 重启服务端 ===");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string srvCtrl = Path.Combine(_rootDir, "server", "server_ctrl.ps1");
                    int code = Backend.RunPsStreaming(_psExe, srvCtrl, "-Action restart", _rootDir, delegate(string l) { AppendLog(l); });
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _env = fresh;
                        ApplyEnvToUi(fresh);
                        SetBusy(false, code == 0 ? "服务端已就绪 (443 + 8899)" : "服务端重启失败（退出码 " + code + "）");
                        if (code != 0) ToggleLogDrawer(true);
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure("启动/重启服务端", ex);
                }
            });
        }

        private void OnStopServer()
        {
            if (_busy) return;
            SetBusy(true, "正在停止服务端...");
            AppendLog("=== 停止服务端 ===");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string srvCtrl = Path.Combine(_rootDir, "server", "server_ctrl.ps1");
                    int code = Backend.RunPsStreaming(_psExe, srvCtrl, "-Action stop", _rootDir, delegate(string l) { AppendLog(l); });
                    LauncherEnv fresh = Backend.QueryEnv(_rootDir, _psExe);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _env = fresh;
                        ApplyEnvToUi(fresh);
                        SetBusy(false, code == 0 ? "服务端已停止" : "停止服务端失败");
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure("停止服务端", ex);
                }
            });
        }

        private void OnCreateShortcut()
        {
            if (_busy) return;
            SetBusy(true, "正在创建桌面快捷方式...");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string scScript = Path.Combine(_rootDir, "launcher", "create_launcher_shortcut.ps1");
                    string stdout, stderr;
                    int code = Backend.RunPsCapture(_psExe, scScript, "", out stdout, out stderr);
                    AppendLog(stdout);
                    if (!string.IsNullOrEmpty(stderr)) AppendLog("[ERR] " + stderr);
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        SetBusy(false, code == 0 ? "已创建桌面快捷方式「棕色尘埃2 启动器」" : "创建快捷方式失败");
                        if (code == 0)
                        {
                            MessageBox.Show(this, "已在桌面创建快捷方式「棕色尘埃2 启动器」。\n以后只需双击这一个图标即可切换与启动！", "创建成功", MessageBoxButton.OK, MessageBoxImage.Information);
                        }
                        else
                        {
                            ToggleLogDrawer(true);
                        }
                    }));
                }
                catch (Exception ex)
                {
                    ReportBgFailure("创建桌面快捷方式", ex);
                }
            });
        }

        private void OnOpenSettings()
        {
            SettingsWindow dlg = new SettingsWindow(this, _rootDir, _psExe, _env, AppendLog, delegate { RefreshStatusAsync(); });
            dlg.ShowDialog();
        }
    }

    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            string hotZip = null;
            string expectedSha = "";
            string targetDir = null;
            bool noRelaunch = false;
            if (args != null)
            {
                for (int i = 0; i < args.Length; i++)
                {
                    string a = args[i];
                    if (a == "--hot-update-zip" && i + 1 < args.Length) hotZip = args[++i];
                    else if (a == "--sha256" && i + 1 < args.Length) expectedSha = args[++i];
                    else if (a == "--target-dir" && i + 1 < args.Length) targetDir = args[++i];
                    else if (a == "--no-relaunch") noRelaunch = true;
                }
            }
            if (!string.IsNullOrEmpty(hotZip))
            {
                try
                {
                    string root = string.IsNullOrEmpty(targetDir) ? Backend.ResolveRootDir() : Path.GetFullPath(targetDir);
                    string psExe = Backend.ResolvePsExe();
                    Process p = Backend.PrepareAndLaunchHotUpdate(root, psExe, hotZip, expectedSha, noRelaunch, delegate(string m) { Console.WriteLine(m); });
                    if (p != null) Console.WriteLine("HOT_UPDATE_PID=" + p.Id);
                    return 0;
                }
                catch (Exception ex)
                {
                    Console.Error.WriteLine("HOT_UPDATE_ERROR: " + ex.Message);
                    return 2;
                }
            }

            AppDomain.CurrentDomain.UnhandledException += delegate(object s, UnhandledExceptionEventArgs e)
            {
                try
                {
                    string root = Backend.ResolveRootDir();
                    File.WriteAllText(Path.Combine(root, "launcher", "crash.log"), Convert.ToString(e.ExceptionObject), Encoding.UTF8);
                }
                catch { }
            };
            Application app = new Application();
            app.DispatcherUnhandledException += delegate(object s, System.Windows.Threading.DispatcherUnhandledExceptionEventArgs e)
            {
                try
                {
                    string root = Backend.ResolveRootDir();
                    File.WriteAllText(Path.Combine(root, "launcher", "crash.log"), e.Exception.ToString(), Encoding.UTF8);
                }
                catch { }
                MessageBox.Show("启动器遇到异常：\n" + e.Exception.Message + "\n\n详情已写入 launcher\\crash.log", "BD2Launcher 错误", MessageBoxButton.OK, MessageBoxImage.Error);
                e.Handled = true;
                app.Shutdown(1);
            };
            try
            {
                app.ShutdownMode = ShutdownMode.OnMainWindowClose;
                MainWindow win = new MainWindow();
                app.Run(win);
                return 0;
            }
            catch (Exception ex)
            {
                try
                {
                    string root = Backend.ResolveRootDir();
                    File.WriteAllText(Path.Combine(root, "launcher", "crash.log"), ex.ToString(), Encoding.UTF8);
                }
                catch { }
                MessageBox.Show("启动器初始化失败：\n" + ex.ToString(), "BD2Launcher 错误", MessageBoxButton.OK, MessageBoxImage.Error);
                return 1;
            }
        }
    }
}
