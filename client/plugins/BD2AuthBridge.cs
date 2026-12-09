using System;
using System.Collections;
using System.IO;
using System.Reflection;
using System.Text.RegularExpressions;
using BepInEx;
using BepInEx.Logging;
using HarmonyLib;
using TMPro;
using UnityEngine;
using UnityEngine.Networking;
using UnityEngine.UI;

namespace BD2AuthBridge
{
    [BepInPlugin(PluginGuid, "BD2 Auth Bridge", PluginVersion)]
    public class AuthBridgePlugin : BaseUnityPlugin
    {
        public const string PluginGuid = "com.bd2.authbridge";
        public const string PluginVersion = "1.0.0";

        private const string PrefAuthToken = "BD2SelfHost_AuthToken";
        private const string PrefAccessToken = "AccessToken";
        private const string DefaultPortalBase = "http://127.0.0.1:8899";

        // "\u81ea\u5efa\u670d\u8d26\u53f7\u767b\u5f55 / \u6ce8\u518c"
        private const string LabelSignIn = "\u81ea\u5efa\u670d\u8d26\u53f7\u767b\u5f55 / \u6ce8\u518c";
        // "\u7b49\u5f85\u6d4f\u89c8\u5668\u767b\u5f55..."
        private const string LabelWaiting = "\u7b49\u5f85\u6d4f\u89c8\u5668\u767b\u5f55...";

        internal static ManualLogSource Log;
        private static MethodInfo _sendMaintenanceMethod;
        private static bool _resuming;
        private static bool _forceLogin;
        private static Coroutine _pollCoroutine;
        private static Coroutine _validateCoroutine;
        private static MonoBehaviour _activeIntro;
        private static PropertyInfo _loginAccessTokenProp;
        private static PropertyInfo _joinAccessTokenProp;
        private static string _lastLoggedPrefix = "";

        private void Awake()
        {
            Log = Logger;
            Harmony harmony = new Harmony(PluginGuid);

            Type introType = AccessTools.TypeByName("IntroUI");
            if (introType == null)
            {
                Log.LogWarning("BD2AuthBridge: IntroUI type not found");
            }
            else
            {
                _sendMaintenanceMethod = AccessTools.Method(introType, "SendMaintenanceInfo", new Type[] { typeof(bool) });
                if (_sendMaintenanceMethod != null)
                {
                    harmony.Patch(
                        _sendMaintenanceMethod,
                        prefix: new HarmonyMethod(typeof(AuthBridgePlugin), "SendMaintenanceInfoPrefix")
                    );
                    Log.LogInfo("Patched IntroUI.SendMaintenanceInfo(bool)");
                }
                else
                {
                    Log.LogWarning("BD2AuthBridge: IntroUI.SendMaintenanceInfo(bool) not found");
                }

                HarmonyMethod clickPrefix = new HarmonyMethod(typeof(AuthBridgePlugin), "OnClickSignInPrefix");
                string[] clickNames = new string[]
                {
                    "OnClickSignInWithGoogle",
                    "OnClickSignInWithApple",
                    "OnClickSignInWithEMail"
                };
                for (int i = 0; i < clickNames.Length; i++)
                {
                    MethodInfo m = AccessTools.Method(introType, clickNames[i]);
                    if (m != null)
                    {
                        harmony.Patch(m, prefix: clickPrefix);
                        Log.LogInfo("Patched IntroUI." + clickNames[i]);
                    }
                }
            }

            // 1) Primary obfuscation-proof hook: Protobuf LoginUserRequest / JoinUserRequest AccessToken
            PatchProtobufAccessToken(harmony, "Proto.Net.LoginUserRequest", ref _loginAccessTokenProp);
            PatchProtobufAccessToken(harmony, "Proto.Net.JoinUserRequest", ref _joinAccessTokenProp);

            // 2) Secondary hook: obfuscated Session holder property getter
            string tokTypeName = "\u1f69\u1f63\u1f66\u1f6e\u1f61\u1f6c\u1f66\u1f6e\u1f66\u1f6d\u1f62";
            string tokPropName = "\u1f6b\u1f65\u1f62\u1f62\u1f63\u1f6a\u1f62\u1f63\u1f63\u1f61\u1f68";
            string tokGetterFallback = "\u1f6d\u1f65\u1f6d\u1f66\u1f6a\u1f61\u1f6b\u1f63\u1f6d\u1f62\u1f67";
            Type tokType = AccessTools.TypeByName(tokTypeName);
            if (tokType != null)
            {
                MethodInfo getter = AccessTools.PropertyGetter(tokType, tokPropName);
                if (getter == null)
                {
                    getter = AccessTools.Method(tokType, tokGetterFallback);
                }
                if (getter != null)
                {
                    harmony.Patch(
                        getter,
                        postfix: new HarmonyMethod(typeof(AuthBridgePlugin), "AccessTokenGetterPostfix")
                    );
                    Log.LogInfo("Patched AccessToken getter: " + tokType.Name + "." + getter.Name);
                }
                else
                {
                    Log.LogWarning("BD2AuthBridge: AccessToken getter not found");
                }
            }
            else
            {
                Log.LogWarning("BD2AuthBridge: AccessToken holder type not found");
            }

            Type platType = AccessTools.TypeByName("gamfs.Platform.PlatformManager");
            if (platType != null)
            {
                MethodInfo logout = AccessTools.Method(platType, "Logout", new Type[] { typeof(Action) });
                if (logout != null)
                {
                    harmony.Patch(
                        logout,
                        prefix: new HarmonyMethod(typeof(AuthBridgePlugin), "LogoutPrefix")
                    );
                    Log.LogInfo("Patched PlatformManager.Logout(Action)");
                }
            }
        }

        private static bool SendMaintenanceInfoPrefix(object __instance)
        {
            if (_resuming)
            {
                _resuming = false;
                return true;
            }

            MonoBehaviour intro = __instance as MonoBehaviour;
            if (intro == null)
            {
                return true;
            }

            _activeIntro = intro;
            if (_pollCoroutine != null)
            {
                intro.StopCoroutine(_pollCoroutine);
                _pollCoroutine = null;
            }
            if (_validateCoroutine != null)
            {
                intro.StopCoroutine(_validateCoroutine);
                _validateCoroutine = null;
            }

            string tok = PlayerPrefs.GetString(PrefAuthToken, "");
            if (!string.IsNullOrEmpty(tok) && !_forceLogin)
            {
                _validateCoroutine = intro.StartCoroutine(ValidateSavedTokenRoutine(intro, tok));
                return false;
            }

            ShowUnifiedLoginScreen(intro);
            return false;
        }

        private static IEnumerator ValidateSavedTokenRoutine(MonoBehaviour intro, string tok)
        {
            string url = GetPortalBaseUrl() + "/auth/validate?token=" + Uri.EscapeDataString(tok);
            bool valid = false;
            using (UnityWebRequest req = UnityWebRequest.Get(url))
            {
                req.timeout = 3;
                yield return req.SendWebRequest();
                if (req.responseCode >= 200 && req.responseCode < 300 && req.downloadHandler != null)
                {
                    string body = req.downloadHandler.text;
                    if (!string.IsNullOrEmpty(body) && Regex.IsMatch(body, "\"valid\"\\s*:\\s*true", RegexOptions.IgnoreCase))
                    {
                        valid = true;
                    }
                }
            }

            _validateCoroutine = null;
            if (intro == null)
            {
                yield break;
            }

            if (valid)
            {
                _forceLogin = false;
                Log.LogInfo("BD2AuthBridge: saved token validated on server, resuming IntroUI.SendMaintenanceInfo");
                if (_sendMaintenanceMethod != null)
                {
                    _resuming = true;
                    _sendMaintenanceMethod.Invoke(intro, new object[] { true });
                }
                yield break;
            }

            Log.LogWarning("BD2AuthBridge: saved token invalid or deleted, clearing cache and showing login screen");
            PlayerPrefs.DeleteKey(PrefAuthToken);
            PlayerPrefs.DeleteKey(PrefAccessToken);
            PlayerPrefs.Save();
            _forceLogin = true;
            ShowUnifiedLoginScreen(intro);
        }

        private static bool OnClickSignInPrefix(object __instance)
        {
            MonoBehaviour intro = __instance as MonoBehaviour;
            if (intro == null)
            {
                return false;
            }

            _activeIntro = intro;
            if (_pollCoroutine != null)
            {
                intro.StopCoroutine(_pollCoroutine);
                _pollCoroutine = null;
            }

            string state = Guid.NewGuid().ToString("N");
            string portal = GetPortalBaseUrl();
            string loginUrl = portal + "/auth/login?state=" + state;
            Log.LogInfo("Opening auth portal: " + loginUrl);
            Application.OpenURL(loginUrl);

            _pollCoroutine = intro.StartCoroutine(PollLoginRoutine(intro, portal, state));
            return false;
        }

        private static void PatchProtobufAccessToken(Harmony harmony, string typeName, ref PropertyInfo cachedProp)
        {
            Type t = AccessTools.TypeByName(typeName);
            if (t == null)
            {
                Log.LogWarning("BD2AuthBridge: type not found: " + typeName);
                return;
            }
            cachedProp = AccessTools.Property(t, "AccessToken");
            MethodInfo setter = AccessTools.PropertySetter(t, "AccessToken");
            if (setter != null)
            {
                harmony.Patch(setter, prefix: new HarmonyMethod(typeof(AuthBridgePlugin), "ProtoSetAccessTokenPrefix"));
            }
            MethodInfo getter = AccessTools.PropertyGetter(t, "AccessToken");
            if (getter != null)
            {
                harmony.Patch(getter, postfix: new HarmonyMethod(typeof(AuthBridgePlugin), "AccessTokenGetterPostfix"));
            }
            MethodInfo calc = AccessTools.Method(t, "CalculateSize");
            if (calc != null)
            {
                harmony.Patch(calc, prefix: new HarmonyMethod(typeof(AuthBridgePlugin), "ProtoEnsureTokenPrefix"));
            }
            MethodInfo writeTo = AccessTools.Method(t, "WriteTo");
            if (writeTo != null)
            {
                harmony.Patch(writeTo, prefix: new HarmonyMethod(typeof(AuthBridgePlugin), "ProtoEnsureTokenPrefix"));
            }
            Log.LogInfo("Patched Protobuf AccessToken hooks on " + typeName);
        }

        private static string GetSavedAuthToken()
        {
            return PlayerPrefs.GetString(PrefAuthToken, "");
        }

        private static void LogInjectedPrefix(string tok)
        {
            if (string.IsNullOrEmpty(tok))
            {
                return;
            }
            string prefix = tok.Length > 12 ? tok.Substring(0, 12) : tok;
            if (_lastLoggedPrefix != prefix)
            {
                _lastLoggedPrefix = prefix;
                Log.LogInfo("BD2AuthBridge: using AuthToken prefix=" + prefix + "...");
            }
        }

        private static void ProtoSetAccessTokenPrefix(ref string __0)
        {
            string tok = GetSavedAuthToken();
            if (!string.IsNullOrEmpty(tok))
            {
                __0 = tok;
                LogInjectedPrefix(tok);
            }
        }

        private static void ProtoEnsureTokenPrefix(object __instance)
        {
            if (__instance == null)
            {
                return;
            }
            string tok = GetSavedAuthToken();
            if (string.IsNullOrEmpty(tok))
            {
                return;
            }
            PropertyInfo prop = _loginAccessTokenProp;
            if (prop == null || prop.DeclaringType != __instance.GetType())
            {
                prop = _joinAccessTokenProp;
            }
            if (prop == null || prop.DeclaringType != __instance.GetType())
            {
                prop = AccessTools.Property(__instance.GetType(), "AccessToken");
            }
            if (prop != null)
            {
                prop.SetValue(__instance, tok, null);
                LogInjectedPrefix(tok);
            }
        }

        private static void AccessTokenGetterPostfix(ref string __result)
        {
            string tok = GetSavedAuthToken();
            if (!string.IsNullOrEmpty(tok))
            {
                __result = tok;
                LogInjectedPrefix(tok);
            }
        }

        private static bool LogoutPrefix(Action __0)
        {
            Log.LogInfo("BD2AuthBridge: clearing local session token on Logout");
            PlayerPrefs.DeleteKey(PrefAuthToken);
            PlayerPrefs.DeleteKey(PrefAccessToken);
            PlayerPrefs.Save();
            _forceLogin = true;
            if (__0 != null)
            {
                __0();
            }
            return false;
        }

        private static void ShowUnifiedLoginScreen(MonoBehaviour intro)
        {
            SetFieldActive(intro, "_downloadRoot", false);
            SetFieldActive(intro, "_objCheck", false);
            SetFieldActive(intro, "_objEnter", false);
            SetFieldActive(intro, "_goDownloadGauge", false);

            SetFieldActive(intro, "_signInWithAccountRoot", true);

            SetFieldActive(intro, "_btnGuest", false);
            SetFieldActive(intro, "_btnApple", false);
            SetFieldActive(intro, "_btnEmail", false);

            GameObject googleGo = GetFieldGameObject(intro, "_btnGoogle");
            if (googleGo != null)
            {
                googleGo.SetActive(true);
                SetButtonLabel(googleGo, LabelSignIn);
                intro.StartCoroutine(RelabelButtonDelayed(googleGo, LabelSignIn));
            }
        }

        private static IEnumerator RelabelButtonDelayed(GameObject btnGo, string label)
        {
            yield return null;
            if (btnGo != null)
            {
                SetButtonLabel(btnGo, label);
            }
            yield return new WaitForSeconds(0.15f);
            if (btnGo != null)
            {
                SetButtonLabel(btnGo, label);
            }
        }

        private static IEnumerator PollLoginRoutine(MonoBehaviour intro, string portal, string state)
        {
            GameObject googleGo = GetFieldGameObject(intro, "_btnGoogle");
            if (googleGo != null)
            {
                SetButtonLabel(googleGo, LabelWaiting);
            }

            string pollUrl = portal + "/auth/poll?state=" + state;
            int maxChecks = 375; // ~300 seconds
            for (int i = 0; i < maxChecks; i++)
            {
                if (intro == null)
                {
                    _pollCoroutine = null;
                    yield break;
                }

                using (UnityWebRequest req = UnityWebRequest.Get(pollUrl))
                {
                    req.timeout = 5;
                    yield return req.SendWebRequest();

                    if (req.responseCode >= 200 && req.responseCode < 300 && req.downloadHandler != null)
                    {
                        string body = req.downloadHandler.text;
                        if (!string.IsNullOrEmpty(body))
                        {
                            string status = ExtractJsonString(body, "status");
                            if (status == "ok")
                            {
                                string gameToken = ExtractJsonString(body, "game_token");
                                if (!string.IsNullOrEmpty(gameToken))
                                {
                                    PlayerPrefs.SetString(PrefAuthToken, gameToken);
                                    PlayerPrefs.SetString(PrefAccessToken, gameToken);
                                    PlayerPrefs.Save();
                                    _forceLogin = false;

                                    if (googleGo != null)
                                    {
                                        SetButtonLabel(googleGo, LabelSignIn);
                                    }
                                    SetFieldActive(intro, "_signInWithAccountRoot", false);
                                    _pollCoroutine = null;

                                    Log.LogInfo("BD2AuthBridge: token acquired, resuming IntroUI.SendMaintenanceInfo");
                                    if (_sendMaintenanceMethod != null && intro != null)
                                    {
                                        _resuming = true;
                                        _sendMaintenanceMethod.Invoke(intro, new object[] { true });
                                    }
                                    yield break;
                                }
                            }
                            else if (status == "expired" || status == "consumed" || status == "error")
                            {
                                Log.LogWarning("BD2AuthBridge: login state ended with " + status);
                                if (googleGo != null)
                                {
                                    SetButtonLabel(googleGo, LabelSignIn);
                                }
                                _pollCoroutine = null;
                                yield break;
                            }
                        }
                    }
                }

                yield return new WaitForSeconds(0.8f);
            }

            if (googleGo != null)
            {
                SetButtonLabel(googleGo, LabelSignIn);
            }
            _pollCoroutine = null;
        }

        private static string GetPortalBaseUrl()
        {
            try
            {
                string cfgPath = Path.Combine(Paths.ConfigPath, "BD2AuthBridge.txt");
                if (File.Exists(cfgPath))
                {
                    string[] lines = File.ReadAllLines(cfgPath);
                    for (int i = 0; i < lines.Length; i++)
                    {
                        string line = (lines[i] ?? "").Trim();
                        if (line.Length > 0 && !line.StartsWith("#"))
                        {
                            return line.TrimEnd('/');
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                Log.LogWarning("BD2AuthBridge: failed to read BD2AuthBridge.txt: " + ex.Message);
            }
            return DefaultPortalBase;
        }

        private static GameObject GetFieldGameObject(object instance, string fieldName)
        {
            if (instance == null)
            {
                return null;
            }
            FieldInfo fi = AccessTools.Field(instance.GetType(), fieldName);
            if (fi == null)
            {
                return null;
            }
            object val = fi.GetValue(instance);
            if (val == null)
            {
                return null;
            }
            GameObject go = val as GameObject;
            if (go != null)
            {
                return go;
            }
            Component comp = val as Component;
            if (comp != null)
            {
                return comp.gameObject;
            }
            return null;
        }

        private static void SetFieldActive(object instance, string fieldName, bool active)
        {
            GameObject go = GetFieldGameObject(instance, fieldName);
            if (go != null)
            {
                go.SetActive(active);
            }
        }

        private static void SetButtonLabel(GameObject root, string label)
        {
            if (root == null)
            {
                return;
            }
            TMP_Text[] tmpTexts = root.GetComponentsInChildren<TMP_Text>(true);
            for (int i = 0; i < tmpTexts.Length; i++)
            {
                if (tmpTexts[i] != null)
                {
                    tmpTexts[i].text = label;
                }
            }
            Text[] uiTexts = root.GetComponentsInChildren<Text>(true);
            for (int i = 0; i < uiTexts.Length; i++)
            {
                if (uiTexts[i] != null)
                {
                    uiTexts[i].text = label;
                }
            }
        }

        private static string ExtractJsonString(string json, string key)
        {
            if (string.IsNullOrEmpty(json) || string.IsNullOrEmpty(key))
            {
                return null;
            }
            string pattern = "\"" + Regex.Escape(key) + "\"\\s*:\\s*\"((?:\\\\.|[^\"\\\\])*)\"";
            Match m = Regex.Match(json, pattern);
            if (!m.Success)
            {
                return null;
            }
            return Regex.Unescape(m.Groups[1].Value);
        }
    }
}
