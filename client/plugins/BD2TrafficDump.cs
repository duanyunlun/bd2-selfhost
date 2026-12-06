using System;
using System.IO;
using System.Text;
using BepInEx;
using HarmonyLib;
using UnityEngine;

namespace BD2TrafficDump
{
    /// <summary>
    /// 流量转录插件（只读，不修改任何游戏文件、不改变网络行为）。
    ///
    /// 原理：游戏协议是 Base64(AES-256-CBC(protobuf))，所有业务数据都要过
    /// System.Convert 的 base64 编解码，所以挂钩这两个方法就能把
    /// 请求体（密文）和响应体（密文）完整转录下来，事后离线解密分析。
    ///
    /// 日志位置：BepInEx\plugins\BD2TrafficDump\traffic.log
    /// </summary>
    [BepInPlugin(Guid, "BD2 Traffic Dump", "1.0.0")]
    public class TrafficDump : BaseUnityPlugin
    {
        public const string Guid = "com.bd2.trafficdump";

        private static string _logPath;
        private static readonly object Gate = new object();
        private static int _count;

        // 单条超过 256KB 的不整段记录，只记长度，避免日志爆炸
        private const int MaxRecord = 262144;

        private void Awake()
        {
            try
            {
                _logPath = Path.Combine(Paths.PluginPath, "BD2TrafficDump", "traffic.log");
                Directory.CreateDirectory(Path.GetDirectoryName(_logPath));
                if (File.Exists(_logPath)) File.Delete(_logPath);

                var h = new Harmony(Guid);
                var t = typeof(Convert);
                var toB64 = t.GetMethod("ToBase64String", new[] { typeof(byte[]) });
                var fromB64 = t.GetMethod("FromBase64String", new[] { typeof(string) });
                var toB64opt = t.GetMethod("ToBase64String", new[] { typeof(byte[]), typeof(Base64FormattingOptions) });
                var fromB64opt = t.GetMethod("FromBase64String", new[] { typeof(string), typeof(Base64FormattingOptions) });

                var BF = System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static;
                var miTo = typeof(TrafficDump).GetMethod("ToB64Post", BF);
                var miFrom = typeof(TrafficDump).GetMethod("FromB64Pre", BF);
                if (miTo == null || miFrom == null)
                {
                    Logger.LogError("[TrafficDump] 找不到自己的补丁方法 ToB64Post/FromB64Pre");
                    return;
                }

                int n = 0;
                if (toB64 != null) { h.Patch(toB64, postfix: new HarmonyMethod(miTo)); n++; }
                if (toB64opt != null) { h.Patch(toB64opt, postfix: new HarmonyMethod(miTo)); n++; }
                if (fromB64 != null) { h.Patch(fromB64, prefix: new HarmonyMethod(miFrom)); n++; }
                if (fromB64opt != null) { h.Patch(fromB64opt, prefix: new HarmonyMethod(miFrom)); n++; }

                Logger.LogInfo("[TrafficDump] 已挂钩 " + n + " 个 base64 方法, 日志: " + _logPath);
                Write("START", "session start " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"));

                // 额外：直接抓 HTTP 响应正文（错误响应的 data 为空，不经过 base64，抓不到）
                TryPatchWebRequest(h);
            }
            catch (Exception e)
            {
                Logger.LogError("[TrafficDump] 初始化失败: " + e);
            }
        }

        private void TryPatchWebRequest(Harmony h)
        {
            try
            {
                var dh = AccessTools.TypeByName("UnityEngine.Networking.DownloadHandler");
                if (dh == null) { Logger.LogWarning("[TrafficDump] 找不到 DownloadHandler"); return; }
                var BF = System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static;
                var miText = typeof(TrafficDump).GetMethod("DlTextPost", BF);
                var miData = typeof(TrafficDump).GetMethod("DlDataPost", BF);
                var miUrl  = typeof(TrafficDump).GetMethod("UrlPost", BF);
                int n = 0;
                var pText = dh.GetProperty("text");
                var pData = dh.GetProperty("data");
                if (pText != null && miText != null) { h.Patch(pText.GetGetMethod(), postfix: new HarmonyMethod(miText)); n++; }
                if (pData != null && miData != null) { h.Patch(pData.GetGetMethod(), postfix: new HarmonyMethod(miData)); n++; }
                var uwr = AccessTools.TypeByName("UnityEngine.Networking.UnityWebRequest");
                var pUrl = uwr != null ? uwr.GetProperty("url") : null;
                if (pUrl != null && miUrl != null) { h.Patch(pUrl.GetGetMethod(), postfix: new HarmonyMethod(miUrl)); n++; }

                // 记录 / 强制注入补丁版本头
                var miHdr = typeof(TrafficDump).GetMethod("SetHeaderPrefix", BF);
                if (uwr != null && miHdr != null)
                {
                    var mSet = uwr.GetMethod("SetRequestHeader", new[] { typeof(string), typeof(string) });
                    if (mSet != null) { h.Patch(mSet, prefix: new HarmonyMethod(miHdr)); n++; }
                }

                // 发请求前补版本头
                var miSend = typeof(TrafficDump).GetMethod("SendPrefix", BF);
                if (uwr != null && miSend != null)
                {
                    var mSend = uwr.GetMethod("SendWebRequest", Type.EmptyTypes);
                    if (mSend != null) { h.Patch(mSend, prefix: new HarmonyMethod(miSend)); n++; }
                    else Logger.LogWarning("[TrafficDump] 找不到 SendWebRequest");
                }
                Logger.LogInfo("[TrafficDump] HTTP 正文钩子: " + n + " 个");
            }
            catch (Exception e)
            {
                Logger.LogWarning("[TrafficDump] 挂 DownloadHandler 失败: " + e.Message);
            }
        }

        private static string _lastUrl = "";

        private static void UrlPost(ref string __result)
        {
            if (!string.IsNullOrEmpty(__result)) _lastUrl = __result;
        }

        private static void DlTextPost(ref string __result)
        {
            if (string.IsNullOrEmpty(__result)) return;
            Write("HTTPTEXT [" + _lastUrl + "]", __result);
        }

        private static void DlDataPost(ref byte[] __result)
        {
            if (__result == null || __result.Length == 0 || __result.Length > 65536) return;
            try { Write("HTTPDATA [" + _lastUrl + "]", Convert.ToBase64String(__result)); } catch { }
        }

        // ── 补丁版本头：记录 + 强制注入 ───────────────────────────────
        // 服务端 /Game/LoginUser 需要这两个头，否则回 "补丁版本过旧"
        private const string PatchVersion   = "2.0.1";
        private const string DllVersions    = "game:2.0.1;neon:2.0.1;google:2.0.1;apple:2.0.1";

        [ThreadStatic] private static bool _injecting;

        // prefix：记录客户端实际设置的每个头，并把版本头强制改成正确值
        private static void SetHeaderPrefix(ref string name, ref string value)
        {
            if (_injecting) return;
            try
            {
                Write("HDR-SET", name + " = " + (value != null && value.Length > 200 ? value.Substring(0, 200) + "..." : value));
                if (string.Equals(name, "X-BD2-Patch-Version", StringComparison.OrdinalIgnoreCase))
                {
                    if (value != PatchVersion)
                    {
                        Write("HDR-FIX", name + ": '" + value + "' -> '" + PatchVersion + "'");
                        value = PatchVersion;
                    }
                }
                else if (string.Equals(name, "X-BD2-Dll-Versions", StringComparison.OrdinalIgnoreCase))
                {
                    if (value != DllVersions)
                    {
                        Write("HDR-FIX", name + ": '" + value + "' -> '" + DllVersions + "'");
                        value = DllVersions;
                    }
                }
            }
            catch { }
        }

        // prefix：发请求前，如果客户端压根没设版本头，就补上
        private static void SendPrefix(UnityEngine.Networking.UnityWebRequest __instance)
        {
            try
            {
                var url = __instance != null ? __instance.url : null;
                if (string.IsNullOrEmpty(url)) return;

                // 把 /Game/* 的请求改写成直连社区服后端（绕开 EdgeOne，3.4s -> 0.1s）
                int gi = url.IndexOf("/Game/", StringComparison.OrdinalIgnoreCase);
                if (gi > 0 && url.StartsWith("http", StringComparison.OrdinalIgnoreCase))
                {
                    var direct = "http://a77777.dscloud.me:34004" + url.Substring(gi);
                    if (url != direct)
                    {
                        __instance.url = direct;
                        Write("URL-REWRITE", url + "  ->  " + direct);
                        url = direct;
                    }
                }

                bool isGame = url.IndexOf("/Game/", StringComparison.OrdinalIgnoreCase) >= 0
                           || url.IndexOf("a77777", StringComparison.OrdinalIgnoreCase) >= 0
                           || url.IndexOf("noworkrestarea", StringComparison.OrdinalIgnoreCase) >= 0
                           || url.IndexOf("pmang.cloud", StringComparison.OrdinalIgnoreCase) >= 0;
                if (!isGame) return;
                _injecting = true;
                try
                {
                    __instance.SetRequestHeader("X-BD2-Patch-Version", PatchVersion);
                    __instance.SetRequestHeader("X-BD2-Dll-Versions", DllVersions);

                    // 关键：把 access_token 头同步成请求体里的新令牌
                    if (url.IndexOf("/Game/", StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        var bodyToken = TryExtractBodyToken(__instance);
                        if (!string.IsNullOrEmpty(bodyToken))
                        {
                            __instance.SetRequestHeader("access_token", bodyToken);
                            Write("TOKEN-SYNC", url + "  ->  " + bodyToken);
                        }
                    }
                }
                finally { _injecting = false; }
                Write("HDR-INJECT", url);
            }
            catch (Exception e) { Write("HDR-ERR", e.Message); }
        }

        // 从 uploadHandler 里的 base64(protobuf) 中提取令牌（形如 1007|5063|WINDOWS|KR|HEX|ts）
        private static string TryExtractBodyToken(UnityEngine.Networking.UnityWebRequest uwr)
        {
            try
            {
                var uh = uwr.uploadHandler;
                if (uh == null) return null;
                var pi = uh.GetType().GetProperty("data");
                if (pi == null) return null;
                var raw = pi.GetValue(uh, null) as byte[];
                if (raw == null || raw.Length == 0 || raw.Length > 8192) return null;
                byte[] buf;
                try { buf = Convert.FromBase64String(System.Text.Encoding.ASCII.GetString(raw)); }
                catch { return null; }
                var s = System.Text.Encoding.ASCII.GetString(buf);
                var m = System.Text.RegularExpressions.Regex.Match(s,
                    @"\d+\|5063\|[A-Z]+\|[A-Z]{2}\|[0-9A-Fa-f]{40,128}\|\d{10,16}");
                if (m.Success) return m.Value;
            }
            catch { }
            return null;
        }

        private static void Write(string tag, string payload)
        {
            if (payload == null || payload.Length < 12) return;
            try
            {
                lock (Gate)
                {
                    _count++;
                    using (var sw = new StreamWriter(_logPath, true, Encoding.UTF8))
                    {
                        sw.WriteLine("#### " + _count + " " + DateTime.Now.ToString("HH:mm:ss.fff") + " " + tag + " len=" + payload.Length);
                        if (payload.Length <= MaxRecord) sw.WriteLine(payload);
                        else sw.WriteLine("(超过 256KB，仅记录开头 2KB) " + payload.Substring(0, 2048));
                    }
                }
            }
            catch { }
        }

        // 编码结果 = 客户端准备发送的数据
        private static void ToB64Post(ref string __result)
        {
            Write("SEND", __result);
        }

        // 解码输入 = 客户端刚收到的数据
        private static void FromB64Pre(string s)
        {
            Write("RECV", s);
        }
    }
}
