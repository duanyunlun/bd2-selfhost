using System;
using System.Reflection;
using BepInEx;
using HarmonyLib;
using UnityEngine;

namespace BD2CefFix
{
    /// <summary>
    /// 目标：在 Vuplex 的 CEF 浏览器进程启动之前，把 Chromium 命令行参数塞进去。
    /// 背景：本机 CEF 137 在 CefInitialize 阶段断言失败
    ///   出错模块 libcef.dll，异常码 0x80000003，偏移 0x18b8618
    /// 尝试用 --no-sandbox / --disable-gpu 规避沙箱与 GPU 初始化检查。
    /// 本插件不修改任何游戏文件，删除 BepInEx\plugins\BD2CefFix 即完全还原。
    /// </summary>
    [BepInPlugin(Guid, "BD2 CEF Fix", "1.0.0")]
    public class Plugin : BaseUnityPlugin
    {
        public const string Guid = "com.bd2.ceffix";

        internal static readonly string ChromiumArgs =
            "--no-sandbox --ignore-certificate-errors";

        private Harmony _harmony;

        private void Awake()
        {
            Instance = this;
            Logger.LogInfo("[BD2CefFix] Awake 开始");
            ApplyArgs("Awake");

            _harmony = new Harmony(Guid);
            TryPatchCctor();

            Logger.LogInfo("[BD2CefFix] 初始化完成, args=" + ChromiumArgs);
        }

        internal static void ApplyArgs(string from)
        {
            try
            {
                Vuplex.WebView.StandaloneWebView.SetCommandLineArguments(ChromiumArgs);
                Debug.Log("[BD2CefFix] 已设置 Chromium 参数 (from " + from + "): " + ChromiumArgs);
                if (Plugin.Instance != null && Plugin.Instance.Logger != null)
                    Plugin.Instance.Logger.LogInfo("[BD2CefFix] 参数已设置 (from " + from + ")");
            }
            catch (Exception e)
            {
                Debug.LogError("[BD2CefFix] 设置参数失败 (from " + from + "): " + e);
            }
        }

        private static volatile bool _patched;

        internal static Plugin Instance;

        private void TryPatchCctor()
        {
            try
            {
                var t = AccessTools.TypeByName("Vuplex.WebView.StandaloneWebView");
                if (t == null)
                {
                    Logger.LogWarning("[BD2CefFix] 找不到 Vuplex.WebView.StandaloneWebView");
                    return;
                }
                var cctor = t.TypeInitializer;
                if (cctor == null)
                {
                    Logger.LogWarning("[BD2CefFix] StandaloneWebView 无静态构造函数，无法前置挂钩");
                    return;
                }
                var prefix = new HarmonyMethod(typeof(Plugin).GetMethod("CctorPrefix",
                    BindingFlags.Static | BindingFlags.NonPublic));
                _harmony.Patch(cctor, prefix: prefix);
                _patched = true;
                Logger.LogInfo("[BD2CefFix] 已挂钩 StandaloneWebView 静态构造函数");
            }
            catch (Exception e)
            {
                Logger.LogWarning("[BD2CefFix] 挂钩静态构造函数失败: " + e.Message);
            }
        }

        // 静态构造函数的 prefix：在 Vuplex 自初始化之前再设一次，确保时序
        private static void CctorPrefix()
        {
            ApplyArgs("StandaloneWebView..cctor");
        }

        private void Update()
        {
            // 兜底：首次 Update 时如果还没成功设置，再试一次
            if (!_applied)
            {
                _applied = true;
                ApplyArgs("Update");
            }
        }

        private static bool _applied;
    }
}
