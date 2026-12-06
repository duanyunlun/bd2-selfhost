using System;
using System.Reflection;
using BepInEx;
using HarmonyLib;
using UnityEngine.Networking;

namespace BD2HostRewrite
{
    /// 把发往官服域名的请求在发送前改写到 localhost。
    /// 这样即使 Hiddify 系统代理开着，自建服也能连上（localhost 天然绕过代理与 DNS）。
    /// 移除本插件即恢复原行为；官服状态请用 restore_original.ps1（原版 DLL + 无插件）。
    [BepInPlugin("bd2.hostrewrite", "BD2 Host Rewrite", "1.0.0")]
    public class HostRewritePlugin : BaseUnityPlugin
    {
        internal static readonly string[] Hosts =
        {
            "mt.bd2.pmang.cloud",
            "api.bd2.pmang.cloud",
            "dl.bd2.pmang.cloud",
        };

        private void Awake()
        {
            try
            {
                var harmony = new Harmony("bd2.hostrewrite");
                harmony.PatchAll(typeof(HostRewritePlugin).Assembly);
                Logger.LogInfo("[HostRewrite] 已挂钩 UnityWebRequest.SendWebRequest");
            }
            catch (Exception e)
            {
                Logger.LogError("[HostRewrite] 挂载失败: " + e);
            }
        }
    }

    [HarmonyPatch(typeof(UnityWebRequest), "SendWebRequest")]
    internal static class Patch_SendWebRequest
    {
        private static int _logged;

        [HarmonyPrefix]
        private static void Prefix(UnityWebRequest __instance)
        {
            try
            {
                if (__instance == null) return;
                var url = __instance.url;
                if (string.IsNullOrEmpty(url)) return;

                var rewritten = url;
                foreach (var h in HostRewritePlugin.Hosts)
                {
                    if (rewritten.IndexOf(h, StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        rewritten = rewritten.Replace(h, "localhost");
                    }
                }
                if (rewritten == url) return;

                __instance.url = rewritten;
                if (_logged < 20)
                {
                    _logged++;
                    BepInEx.Logging.Logger.CreateLogSource("BD2 Host Rewrite")
                        .LogInfo("[HostRewrite] " + url + "  ->  " + rewritten);
                }
            }
            catch (Exception)
            {
                // 重写失败就不能影响主流程
            }
        }
    }
}
