using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using BepInEx;
using HarmonyLib;
using UnityEngine;
using UnityEngine.Networking;

namespace BD2Trace
{
    /// 只读流量抓取插件（绝不修改任何请求/响应，不改变游戏行为）。
    ///
    /// 每次启动创建一个会话目录：
    ///   <ROOT>\traffic\<yyyyMMdd-HHmmss>-<mode>\
    ///       session.json   模式、客户端版本、DLL 哈希、插件版本、启动时间
    ///       traffic.jsonl  每条事件一行 JSON
    ///
    /// 事件类型：
    ///   req      请求（url / method / body(base64) / access_token）
    ///   resp     响应（status / error / body）；在 UnityWebRequest.Dispose 前取，
    ///            不依赖游戏代码去读 DownloadHandler.text，因此一定成对出现
    ///   note     启动/异常等说明
    ///
    /// 挂钩点只有两个（都在 UnityWebRequest 上）：
    ///   SendWebRequest() 前  -> req
    ///   Dispose() 前      -> resp
    /// 不再全局 patch Convert.ToBase64String/FromBase64String：
    /// 那样会命中进程内所有 base64（贴图、存档、SDK），既慢又干扰判断；
    /// 加密后的请求/响应体本身已经完整包含在 req/resp 的 body 里。
    [BepInPlugin(Guid, "BD2 Trace", "2.0.1")]
    public class TracePlugin : BaseUnityPlugin
    {
        public const string Guid = "com.bd2.trace";
        public const string Version = "2.0.1";

        private static readonly object Gate = new object();
        private static StreamWriter _w;
        private static string _sessionDir;
        private static int _seq;

        private const int MaxBody = 262144;      // 256 KB
        private const int MaxOfficialSessions = 10;
        private const int MaxPrivateSessions = 20;

        private void Awake()
        {
            try
            {
                var root = Environment.GetEnvironmentVariable("BD2_TRACE_DIR");
                if (string.IsNullOrEmpty(root)) root = Path.Combine(Paths.PluginPath, "BD2Trace", "traffic");
                Directory.CreateDirectory(root);

                var mode = ReadMode();
                var stamp = DateTime.Now.ToString("yyyyMMdd-HHmmss");
                _sessionDir = Path.Combine(root, mode + "-" + stamp);
                Directory.CreateDirectory(_sessionDir);

                _w = new StreamWriter(Path.Combine(_sessionDir, "traffic.jsonl"), false, new UTF8Encoding(false));
                _w.AutoFlush = true;

                WriteSession(root, mode);

                var h = new Harmony(Guid);
                int n = 0;
                n += HookWeb(h);
                Note("harmony hooks = " + n + ", session = " + _sessionDir);
                Logger.LogInfo("[Trace] 会话已开启: " + _sessionDir + " (hooks=" + n + ")");
                PruneOldSessions(root);
            }
            catch (Exception e)
            {
                Logger.LogError("[Trace] 初始化失败: " + e);
            }
        }

        private void OnDestroy()
        {
            try
            {
                Note("session end");
                lock (Gate) { if (_w != null) { _w.Flush(); _w.Dispose(); _w = null; } }
            }
            catch { }
        }

        // ── 会话元信息 ─────────────────────────────────────────────
        private static string ReadMode()
        {
            try
            {
                var p = Environment.GetEnvironmentVariable("BD2_MODE_FILE");
                if (string.IsNullOrEmpty(p)) p = @"D:\BD2SelfHost\client\profiles\mode.txt";
                if (File.Exists(p))
                {
                    var s = File.ReadAllText(p).Trim();
                    if (!string.IsNullOrEmpty(s)) return s;
                }
            }
            catch { }
            return "unknown";
        }

        private static void WriteSession(string root, string mode)
        {
            string dllHash = "";
            try
            {
                var asm = System.Reflection.Assembly.Load("Assembly-CSharp");
                if (asm != null && !string.IsNullOrEmpty(asm.Location) && File.Exists(asm.Location))
                    dllHash = Sha256(asm.Location);
            }
            catch { }

            var sb = new StringBuilder();
            sb.Append("{");
            sb.Append("\"start\":\"").Append(DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss")).Append("\",");
            sb.Append("\"mode\":\"").Append(Esc(mode)).Append("\",");
            sb.Append("\"client_version\":\"").Append(Esc(Application.version)).Append("\",");


            sb.Append("\"assembly_csharp_sha256\":\"").Append(dllHash).Append("\"");

            sb.Append("}");
            File.WriteAllText(Path.Combine(_sessionDir, "session.json"), sb.ToString(), new UTF8Encoding(false));
        }

        private static string Sha256(string path)
        {
            try
            {
                using (var sha = System.Security.Cryptography.SHA256.Create())
                using (var fs = File.OpenRead(path))
                    return BitConverter.ToString(sha.ComputeHash(fs)).Replace("-", "").ToLowerInvariant();
            }
            catch { return ""; }
        }

        private static void PruneBucket(List<DirectoryInfo> dirs, int limit)
        {
            if (dirs.Count <= limit) return;
            dirs.Sort((a, b) =>
            {
                int cmp = a.LastWriteTimeUtc.CompareTo(b.LastWriteTimeUtc);
                if (cmp != 0) return cmp;
                cmp = a.CreationTimeUtc.CompareTo(b.CreationTimeUtc);
                if (cmp != 0) return cmp;
                return string.CompareOrdinal(a.Name, b.Name);
            });
            int removeCount = dirs.Count - limit;
            for (int i = 0; i < removeCount; i++)
            {
                try { dirs[i].Delete(true); } catch { }
            }
        }

        private static void PruneOldSessions(string root)
        {
            try
            {
                string currentFull = "";
                if (!string.IsNullOrEmpty(_sessionDir))
                {
                    try { currentFull = Path.GetFullPath(_sessionDir).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar); }
                    catch { currentFull = _sessionDir; }
                }

                var officialDirs = new List<DirectoryInfo>();
                var otherDirs = new List<DirectoryInfo>();
                foreach (var d in new DirectoryInfo(root).GetDirectories())
                {
                    string dFull = d.FullName.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
                    if (!string.IsNullOrEmpty(currentFull) &&
                        string.Equals(dFull, currentFull, StringComparison.OrdinalIgnoreCase))
                    {
                        continue;
                    }
                    if (d.Name.StartsWith("official-", StringComparison.OrdinalIgnoreCase))
                        officialDirs.Add(d);
                    else
                        otherDirs.Add(d);
                }

                // 当前会话已排除，因此历史目录最多保留 limit - 1 个（总计不超过 limit）
                PruneBucket(officialDirs, Math.Max(0, MaxOfficialSessions - 1));
                PruneBucket(otherDirs, Math.Max(0, MaxPrivateSessions - 1));
            }
            catch { }
        }

        // ── 钩子 ───────────────────────────────────────────────────
        private int HookWeb(Harmony h)
        {
            int n = 0;
            var BF = System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static;
            var miSend = typeof(TracePlugin).GetMethod("SendPrefix", BF);
            var miDisp = typeof(TracePlugin).GetMethod("DisposePrefix", BF);
            var uwr = typeof(UnityWebRequest);

            var mSend = uwr.GetMethod("SendWebRequest", Type.EmptyTypes);
            if (mSend != null && miSend != null) { h.Patch(mSend, prefix: new HarmonyMethod(miSend)); n++; }
            else Logger.LogWarning("[Trace] 未挂上 SendWebRequest");

            var mDisp = uwr.GetMethod("Dispose", Type.EmptyTypes);
            if (mDisp != null && miDisp != null) { h.Patch(mDisp, prefix: new HarmonyMethod(miDisp)); n++; }
            else Logger.LogWarning("[Trace] 未挂上 UnityWebRequest.Dispose");

            return n;
        }

        /// <summary>只关心接口域名，避免把 CDN 资源与引擎内部请求也记进来。</summary>
        private static bool Interesting(string url)
        {
            if (string.IsNullOrEmpty(url)) return false;
            return url.IndexOf("bd2.pmang.cloud", StringComparison.OrdinalIgnoreCase) >= 0
                || url.IndexOf("neonapi", StringComparison.OrdinalIgnoreCase) >= 0
                || url.IndexOf("localhost", StringComparison.OrdinalIgnoreCase) >= 0
                || url.IndexOf("neowizplay", StringComparison.OrdinalIgnoreCase) >= 0;
        }

        private static void SendPrefix(UnityWebRequest __instance)
        {
            try
            {
                if (__instance == null) return;
                var url = __instance.url;
                if (!Interesting(url)) return;

                var method = __instance.method ?? "";
                var body = TryReadBody(__instance);
                var headers = TryReadHeaders(__instance);
                Note("req", url, method, -1, -1, body, headers, null);
            }
            catch { }
        }

        /// <summary>
        /// 响应在 request 被 using 释放的那一刻记录。
        /// 这一步不依赖游戏是否读了 DownloadHandler.text，所以 resp 一定能和 req 配对。
        /// </summary>
        private static void DisposePrefix(UnityWebRequest __instance)
        {
            try
            {
                if (__instance == null) return;
                var url = __instance.url;
                if (!Interesting(url)) return;

                int status = -1;
                try { status = (int)__instance.responseCode; } catch { }

                string err = null;
                try { err = __instance.error; } catch { }

                string body = null;
                int bytes = -1;
                try
                {
                    var dh = __instance.downloadHandler;
                    if (dh != null)
                    {
                        try { var raw = dh.data; if (raw != null) bytes = raw.Length; } catch { }
                        // 二进制/CDN 大资源（官方 dl.bd2.pmang.cloud 或本地 /ServerData/、/GameData/）只记长度，避免 65MB catalog_alpha.json 卡死主线程
                        bool isCdn = url.IndexOf("dl.bd2.pmang.cloud", StringComparison.OrdinalIgnoreCase) >= 0
                            || url.IndexOf("/ServerData/", StringComparison.OrdinalIgnoreCase) >= 0
                            || url.IndexOf("/GameData/", StringComparison.OrdinalIgnoreCase) >= 0
                            || url.EndsWith(".bundle", StringComparison.OrdinalIgnoreCase)
                            || url.EndsWith(".bin", StringComparison.OrdinalIgnoreCase)
                            || url.EndsWith(".mp4", StringComparison.OrdinalIgnoreCase)
                            || url.EndsWith(".ogg", StringComparison.OrdinalIgnoreCase)
                            || url.EndsWith(".wav", StringComparison.OrdinalIgnoreCase);
                        if (!isCdn && __instance.isDone && dh is DownloadHandlerBuffer)
                        {
                            if (bytes >= 0 && bytes <= MaxBody) body = dh.text;
                            else if (bytes > MaxBody) body = "(too large: " + bytes + " bytes)";
                        }
                    }
                }
                catch { }

                Note("resp", url, null, status, bytes, body, null, err);
            }
            catch { }
        }

        private static string TryReadBody(UnityWebRequest uwr)
        {
            try
            {
                var uh = uwr.uploadHandler;
                if (uh == null) return null;
                var pi = uh.GetType().GetProperty("data");
                if (pi == null) return null;
                var raw = pi.GetValue(uh, null) as byte[];
                if (raw == null || raw.Length == 0) return null;
                if (raw.Length > MaxBody) return "(too large: " + raw.Length + " bytes)";
                try { return Convert.ToBase64String(raw); } catch { return null; }
            }
            catch { return null; }
        }

        private static string TryReadHeaders(UnityWebRequest uwr)
        {
            try
            {
                var parts = new List<string>();

                // 抓包排查用：这个请求实际会走哪个代理（null = 系统默认）
                try
                {
                    var pi = typeof(UnityWebRequest).GetProperty("proxy",
                        System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.NonPublic |
                        System.Reflection.BindingFlags.Instance);
                    string desc;
                    if (pi == null) desc = "no-property";
                    else
                    {
                        var px = pi.GetValue(uwr, null);
                        if (px == null) desc = "null(system)";
                        else
                        {
                            try
                            {
                                var gp = px.GetType().GetMethod("GetProxy", new[] { typeof(Uri) });
                                object target = gp != null ? gp.Invoke(px, new object[] { new Uri(uwr.url) }) : null;
                                desc = target == null ? "bypassed" : target.ToString();
                            }
                            catch { desc = px.GetType().Name; }
                        }
                    }
                    parts.Add("\"proxy\":\"" + Esc(desc) + "\"");
                }
                catch { }

                var d = uwr.GetRequestHeader("access_token");
                if (!string.IsNullOrEmpty(d)) parts.Add("\"access_token\":\"" + Esc(Mask(d)) + "\"");

                if (parts.Count == 0) return null;
                return "{" + string.Join(",", parts.ToArray()) + "}";
            }
            catch { return null; }
        }

        // ── 记录 ───────────────────────────────────────────────────
        private static void Note(string msg)
        {
            Note("note", null, null, -1, -1, msg, null, null);
        }

        private static void Note(string kind, string url, string method, int status, int respBytes, string body, string headers, string error)
        {
            try
            {
                lock (Gate)
                {
                    if (_w == null) return;
                    var sb = new StringBuilder(512);
                    sb.Append("{\"seq\":").Append(++_seq);
                    sb.Append(",\"ts\":\"").Append(DateTime.Now.ToString("HH:mm:ss.fff")).Append("\"");
                    sb.Append(",\"kind\":\"").Append(kind).Append("\"");
                    if (!string.IsNullOrEmpty(url)) sb.Append(",\"url\":\"").Append(Esc(url)).Append("\"");
                    if (!string.IsNullOrEmpty(method)) sb.Append(",\"method\":\"").Append(Esc(method)).Append("\"");
                    if (status >= 0) sb.Append(",\"status\":").Append(status);
                    if (respBytes >= 0) sb.Append(",\"resp_bytes\":").Append(respBytes);
                    if (!string.IsNullOrEmpty(error)) sb.Append(",\"error\":\"").Append(Esc(Mask(error))).Append("\"");
                    if (headers != null) sb.Append(",\"headers\":").Append(headers);
                    if (body != null)
                    {
                        var truncated = false;
                        var b = body;
                        if (b.Length > MaxBody) { b = b.Substring(0, MaxBody); truncated = true; }
                        b = Mask(b);
                        sb.Append(",\"body_len\":").Append(b.Length);
                        if (truncated) sb.Append(",\"truncated\":true");
                        sb.Append(",\"body\":\"").Append(Esc(b)).Append("\"");
                    }
                    sb.Append("}");
                    _w.WriteLine(sb.ToString());
                }
            }
            catch { }
        }

        // 令牌/邮箱脱敏
        private static string Mask(string s)
        {
            if (string.IsNullOrEmpty(s)) return s;
            try
            {
                s = System.Text.RegularExpressions.Regex.Replace(s,
                    @"\d{6,}\|5063\|[A-Z]+\|[A-Z]{2}\|[0-9A-Fa-f]{20,}\|\d{10,16}",
                    m => MaskToken(m.Value));
                s = System.Text.RegularExpressions.Regex.Replace(s,
                    @"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
                    m => MaskEmail(m.Value));
            }
            catch { }
            return s;
        }

        private static string MaskToken(string t)
        {
            var p = t.Split('|');
            if (p.Length < 6) return "***";
            return p[0] + "|" + p[1] + "|" + p[2] + "|" + p[3] + "|" + MaskMiddle(p[4]) + "|" + p[5];
        }

        private static string MaskMiddle(string s)
        {
            if (string.IsNullOrEmpty(s) || s.Length < 16) return "***";
            return s.Substring(0, 6) + "…" + s.Substring(s.Length - 4);
        }

        private static string MaskEmail(string e)
        {
            var at = e.IndexOf('@');
            if (at <= 1) return "***@" + e.Substring(Math.Max(at + 1, 0));
            return e.Substring(0, 1) + "***" + e.Substring(at);
        }

        private static string Esc(string s)
        {
            if (s == null) return "";
            var sb = new StringBuilder(s.Length + 16);
            foreach (var c in s)
            {
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < 0x20) sb.Append("\\u").Append(((int)c).ToString("x4"));
                        else sb.Append(c);
                        break;
                }
            }
            return sb.ToString();
        }
    }
}
