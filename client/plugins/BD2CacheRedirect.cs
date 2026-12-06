using System;
using System.IO;
using BepInEx;
using BepInEx.Configuration;
using BepInEx.Logging;
using HarmonyLib;

namespace BD2CacheRedirect
{
    /// 把游戏下载的资源 bundle 重定向到自建服专属缓存目录。
    ///
    /// 为什么需要：
    ///   IntroUI::CheckPCInstallation（反编译 IntroUI.cs:1637）优先使用「盘符级共享缓存」——
    ///       路径 = {dataPath 所在盘根}\Gamfs_BrownDust II  →  D:\Gamfs_BrownDust II
    ///       只要 Directory.Exists 为真就直接 TryChangeCaching(它)，完全无视 PlayerPrefs 里的配置。
    ///   于是自建服跑起来会把 bundle 写进官服缓存，两边的资源混在一起。实测一次运行写入 260 个文件。
    ///
    /// 做法：
    ///   Harmony 前缀改写 AppManager.TryChangeCaching(string) 的参数，
    ///   把所有缓存切换请求都指到自建服自己的目录。**官服缓存目录一个字节都不碰**，
    ///   不改名、不移动、不改权限。
    ///
    /// 兜底：
    ///   本插件只在自建服模式部署（官服模式只留 BD2Trace），所以官服行为与原版完全一致。
    ///   即使本插件失效，Caching.defaultCache 落在 LocalLow\...\BrownDust II\UnityCache，
    ///   而那整棵树是指向 client\state\<模式> 的 junction，仍然不会污染官服。
    [BepInPlugin(Guid, "BD2 Cache Redirect", "1.0.0")]
    public class CacheRedirectPlugin : BaseUnityPlugin
    {
        public const string Guid = "bd2.cacheredirect";

        internal static ManualLogSource Log;
        internal static ConfigEntry<bool> Enabled;
        internal static ConfigEntry<string> CacheDir;

        private void Awake()
        {
            Log = Logger;

            Enabled = Config.Bind("General", "Enabled", true,
                "把资源缓存重定向到 CacheDir。自建服建议保持开启。");
            CacheDir = Config.Bind("General", "CacheDir",
                @"D:\BD2SelfHost\client\state\private\BundleCache",
                "自建服专属的资源缓存目录（与官服缓存完全分开）。");

            try
            {
                EnsureDir(CacheDir.Value);

                var t = AccessTools.TypeByName("AppManager");
                if (t == null)
                {
                    Log.LogError("[CacheRedirect] 找不到 AppManager，重定向未生效");
                    return;
                }
                var m = AccessTools.Method(t, "TryChangeCaching", new[] { typeof(string) });
                if (m == null)
                {
                    Log.LogError("[CacheRedirect] 找不到 AppManager.TryChangeCaching(string)");
                    return;
                }

                var h = new Harmony(Guid);
                h.Patch(m, prefix: new HarmonyMethod(
                    typeof(CacheRedirectPlugin).GetMethod("Prefix",
                        System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static)));

                Log.LogInfo("[CacheRedirect] 已挂钩 TryChangeCaching -> " + CacheDir.Value);
            }
            catch (Exception e)
            {
                Log.LogError("[CacheRedirect] 初始化失败: " + e);
            }
        }

        /// <summary>把游戏请求的缓存路径替换成自建服专属目录。</summary>
        private static void Prefix(ref string __0)
        {
            try
            {
                if (!Enabled.Value) return;
                var dir = CacheDir.Value;
                if (string.IsNullOrEmpty(dir)) return;

                if (!string.Equals(__0, dir, StringComparison.OrdinalIgnoreCase))
                {
                    Log.LogInfo("[CacheRedirect] " + (__0 ?? "(null)") + "  ->  " + dir);
                }
                EnsureDir(dir);
                __0 = dir;      // 关键：改写参数，游戏后续 AddCache/MarkCacheAsUsed 都落到这里
            }
            catch (Exception e)
            {
                Log.LogWarning("[CacheRedirect] 重定向异常（放行原值）: " + e.Message);
            }
        }

        private static void EnsureDir(string dir)
        {
            try
            {
                if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
                    Directory.CreateDirectory(dir);
            }
            catch (Exception e)
            {
                Log.LogWarning("[CacheRedirect] 建目录失败 " + dir + ": " + e.Message);
            }
        }
    }
}
