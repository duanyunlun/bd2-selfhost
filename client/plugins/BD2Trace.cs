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
    ///   req      请求（url/method/headers/bodyBase64）
    ///   resp     响应正文（DownloadHandler.text）
    ///   send     客户端编码出的 base64（加密后的请求体）
    ///   recv     客户端收到的 base64（加密后的响应体）
    ///   note     启动/异常等说明
    [BepInPlugin(Guid, "BD2 Trace", "2.0.0")]
    public class TracePlugin : BaseUnityPlugin
    {
        public const string Guid = "com.bd2.trace";
        public const string Version = "2.0.0";

        private static readonly object Gate = new object();
        private static StreamWriter _w;
        private static string _sessionDir;
        private static int _seq;

        private const int MaxBody = 262144;      // 256 KB
        private const int MaxSessions = 20;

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
                n += HookBase64(h);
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


            sb.Append("\"assembly_csharp_sha256\":\"").Append(dllHash).Append("\",");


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

        private static void PruneOldSessions(string root)
        {
            try
            {
                var dirs = new List<DirectoryInfo>(new DirectoryInfo(root).GetDirectories());
                if (dirs.Count <= MaxSessions) return;
                dirs.Sort((a, b) => string.CompareOrdinal(a.Name, b.Name));
                for (int i = 0; i < dirs.Count - MaxSessions; i++)
                {
                    try { dirs[i].Delete(true); } catch { }
                }
            }
            catch { }
        }

        // ── 钩子 ───────────────────────────────────────────────────
        private static int HookBase64(Harmony h)
        {
            int n = 0;
            var BF = System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static;
            var miTo = typeof(TracePlugin).GetMethod("ToB64Post", BF);
            var miFrom = typeof(TracePlugin).GetMethod("FromB64Pre", BF);
            var t = typeof(Convert);

            var m1 = t.GetMethod("ToBase64String", new[] { typeof(byte[]) });
            var m2 = t.GetMethod("ToBase64String", new[] { typeof(byte[]), typeof(Base64FormattingOptions) });
            var m3 = t.GetMethod("FromBase64String", new[] { typeof(string) });
            var m4 = t.GetMethod("FromBase64String", new[] { typeof(string), typeof(Base64FormattingOptions) });

            if (m1 != null && miTo != null) { h.Patch(m1, postfix: new HarmonyMethod(miTo)); n++; }
            if (m2 != null && miTo != null) { h.Patch(m2, postfix: new HarmonyMethod(miTo)); n++; }
            if (m3 != null && miFrom != null) { h.Patch(m3, prefix: new HarmonyMethod(miFrom)); n++; }
            if (m4 != null && miFrom != null) { h.Patch(m4, prefix: new HarmonyMethod(miFrom)); n++; }
            return n;
        }

        private static int HookWeb(Harmony h)
        {
            int n = 0;
            var BF = System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static;
            var miText = typeof(TracePlugin).GetMethod("DlTextPost", BF);
            var miUrl = typeof(TracePlugin).GetMethod("UrlPost", BF);
            var miSend = typeof(TracePlugin).GetMethod("SendPrefix", BF);

            var dh = AccessTools.TypeByName("UnityEngine.Networking.DownloadHandler");
            var uwr = typeof(UnityWebRequest);

            var pText = dh != null ? dh.GetProperty("text") : null;
            if (pText != null && miText != null) { h.Patch(pText.GetGetMethod(), postfix: new HarmonyMethod(miText)); n++; }

            var pUrl = uwr.GetProperty("url");
            if (pUrl != null && miUrl != null) { h.Patch(pUrl.GetGetMethod(), postfix: new HarmonyMethod(miUrl)); n++; }

            var mSend = uwr.GetMethod("SendWebRequest", Type.EmptyTypes);
            if (mSend != null && miSend != null) { h.Patch(mSend, prefix: new HarmonyMethod(miSend)); n++; }
            return n;
        }

        [ThreadStatic] private static string _lastUrl;

        private static void UrlPost(ref string __result)
        {
            if (!string.IsNullOrEmpty(__result)) _lastUrl = __result;
        }

        private static void DlTextPost(ref string __result)
        {
            if (string.IsNullOrEmpty(__result)) return;
            Note("resp", _lastUrl, null, -1, -1, __result, null);
        }

        private static void SendPrefix(UnityWebRequest __instance)
        {
            try
            {
                if (__instance == null) return;
                var url = __instance.url;
                if (string.IsNullOrEmpty(url)) return;
                if (url.IndexOf("bd2.pmang.cloud", StringComparison.OrdinalIgnoreCase) < 0
                    && url.IndexOf("neonapi", StringComparison.OrdinalIgnoreCase) < 0
                    && url.IndexOf("localhost", StringComparison.OrdinalIgnoreCase) < 0
                    && url.IndexOf("neowizplay", StringComparison.OrdinalIgnoreCase) < 0)
                    return;

                var method = __instance.method ?? "";
                var body = TryReadBody(__instance);
                var headers = TryReadHeaders(__instance);
                Note("req", url, method, -1, -1, body, headers);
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
                var d = uwr.GetRequestHeader("access_token");
                if (string.IsNullOrEmpty(d)) return null;
                return "{\"access_token\":\"" + Esc(Mask(d)) + "\"}";
            }
            catch { return null; }
        }

        // ── 记录 ───────────────────────────────────────────────────
        private static void ToB64Post(ref string __result)
        {
            if (string.IsNullOrEmpty(__result)) return;
            Note("send", _lastUrl, null, -1, -1, __result, null);
        }

        private static void FromB64Pre(string s)
        {
            if (string.IsNullOrEmpty(s)) return;
            Note("recv", _lastUrl, null, -1, -1, s, null);
        }

        private static void Note(string msg)
        {
            Note("note", null, null, -1, -1, msg, null);
        }

        private static void Note(string kind, string url, string method, int status, int respBytes, string body, string headers)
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
                    if (headers != null) sb.Append(",\"headers\":").Append(headers);
                    if (body != null)
                    {
                        var b = Mask(body);
                        var truncated = false;
                        if (b.Length > MaxBody) { b = b.Substring(0, MaxBody); truncated = true; }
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
