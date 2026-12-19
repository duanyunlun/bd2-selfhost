using System;
using System.Collections;
using System.IO;
using System.Reflection;
using System.Text;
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
        public const string PluginVersion = "2.0.0";

        private const string PrefAuthToken = "BD2SelfHost_AuthToken";
        private const string PrefAccessToken = "AccessToken";
        private const string PrefSavedUser = "BD2SelfHost_SavedUser";
        private const string PrefSavedPass = "BD2SelfHost_SavedPass";
        private const string PrefRemember = "BD2SelfHost_Remember";
        private const string DefaultPortalBase = "http://127.0.0.1:8899";

        // UI Chinese strings (UTF-16 \uXXXX escaped for locale-safe csc compilation)
        private const string StrTitle = "\u68d5\u8272\u5c18\u57c32 \u00b7 \u81ea\u5efa\u670d\u8d26\u53f7\u767b\u5f55";
        private const string StrPortalPrefix = "\u670d\u52a1\u5730\u5740: ";
        private const string StrUserLabel = "\u8d26\u53f7";
        private const string StrUserPlaceholder = "\u8bf7\u8f93\u5165\u7528\u6237\u540d (3~32\u4f4d\u5b57\u6bcd/\u6570\u5b57/_.-)";
        private const string StrPassLabel = "\u5bc6\u7801";
        private const string StrPassPlaceholder = "\u8bf7\u8f93\u5165\u5bc6\u7801 (\u81f3\u5c114\u4f4d)";
        private const string StrRememberLabel = "\u8bb0\u4f4f\u5bc6\u7801\uff08\u4e0b\u6b21\u542f\u52a8\u81ea\u52a8\u767b\u5f55\uff09";
        private const string StrBtnLogin = "\u767b\u5f55";
        private const string StrBtnRegister = "\u6ce8\u518c\u65b0\u8d26\u53f7";
        private const string StrBtnBack = "\u8fd4\u56de\u6807\u9898";
        private const string StrCurAcctPrefix = "\u5f53\u524d\u8d26\u53f7: ";
        private const string StrBtnSwitch = "\u5207\u6362\u8d26\u53f7";
        private const string StrBusyLogin = "\u6b63\u5728\u767b\u5f55...";
        private const string StrBusyRegister = "\u6b63\u5728\u6ce8\u518c\u5e76\u521b\u5efa\u5b58\u6863...";
        private const string StrNeedUser = "\u8bf7\u8f93\u5165 3~32 \u4f4d\u7528\u6237\u540d";
        private const string StrNeedPass = "\u5bc6\u7801\u81f3\u5c11\u9700\u8981 4 \u4f4d";
        private const string StrStaleToken = "\u4e0a\u6b21\u767b\u5f55\u4ee4\u724c\u5df2\u5931\u6548\uff0c\u8bf7\u91cd\u65b0\u767b\u5f55\u6216\u6ce8\u518c";
        private const string StrNetErr = "\u8fde\u63a5\u8ba4\u8bc1\u670d\u52a1\u5931\u8d25\uff0c\u8bf7\u786e\u8ba4\u672c\u5730\u670d\u52a1\u7aef\u5df2\u542f\u52a8";
        private const string StrAntiResale = "\u514d\u8d39\u5f00\u6e90\u4e25\u7981\u5012\u5356 \u00b7 \u5982\u4ed8\u8d39\u8d2d\u5f97\u8bf7\u7acb\u5373\u9000\u6b3e \u00b7 github.com/duanyunlun/bd2-selfhost";
        private const string StrUpdateTitle = "\u53d1\u73b0\u81ea\u5efa\u670d\u65b0\u7248\u672c";
        private const string StrUpdateOkBtn = "\u524d\u5f80\u66f4\u65b0";
        private const string StrUpdateCancelBtn = "\u6682\u4e0d\u66f4\u65b0";
        private const string StrUpdateCur = "\u5f53\u524d\u7248\u672c: ";
        private const string StrUpdateNew = "\u6700\u65b0\u7248\u672c: ";
        private const string StrUpdateHint = "\u70b9\u51fb\u300c\u524d\u5f80\u66f4\u65b0\u300d\u5c06\u5728\u6d4f\u89c8\u5668\u6253\u5f00 GitHub \u4e0b\u8f7d\u9875\uff0c\u53d6\u6d88\u53ef\u7ee7\u7eed\u6e38\u73a9\u3002";

        internal static ManualLogSource Log;
        private static MethodInfo _sendMaintenanceMethod;
        private static bool _resuming;
        private static bool _maintenanceResumed;
        private static bool _forceLogin;
        private static bool _loginPanelOpen;
        private static bool _authBusy;

        private static bool _updateCheckStarted;
        private static bool _updateCheckDone;
        private static bool _updateHasNew;
        private static bool _updatePromptShown;
        private static bool _updatePopupOpen;
        private static string _updateCurrentVer = "";
        private static string _updateLatestVer = "";
        private static string _updateReleaseTitle = "";
        private static string _updateSummary = "";
        private static string _updateUrl = "https://github.com/duanyunlun/bd2-selfhost/releases";

        private static MethodInfo _nativePopupMethod;
        private static Type _nativePopupType;
        private static Type _nativePopupStyleEnum;
        private static bool _nativePopupSearched;

        private static string _activeToken = "";
        private static string _activeUsername = "";
        private static string _lastLoggedPrefix = "";

        private static Coroutine _validateCoroutine;
        private static Coroutine _submitCoroutine;
        private static Coroutine _updateCheckCoroutine;
        private static Coroutine _updatePromptCoroutine;
        private static MonoBehaviour _activeIntro;

        private static PropertyInfo _loginAccessTokenProp;
        private static PropertyInfo _joinAccessTokenProp;

        // Runtime native uGUI objects
        private static GameObject _overlayCanvasGo;
        private static GameObject _modalBackdropGo;
        private static GameObject _updateBackdropGo;
        private static TMP_Text _txtFallbackUpdateBody;
        private static GameObject _switchBarGo;
        private static GameObject _btnBackGo;
        private static TMP_InputField _inpUser;
        private static TMP_InputField _inpPass;
        private static Toggle _tglRemember;
        private static TMP_Text _txtStatus;
        private static TMP_Text _txtSwitchUser;
        private static Button _btnLogin;
        private static Button _btnRegister;
        private static Sprite _whiteSprite;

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

                MethodInfo onClickUi = AccessTools.Method(introType, "OnClickUI");
                if (onClickUi != null)
                {
                    harmony.Patch(onClickUi, prefix: new HarmonyMethod(typeof(AuthBridgePlugin), "OnClickUiPrefix"));
                    Log.LogInfo("Patched IntroUI.OnClickUI");
                }

                HarmonyMethod clickPrefix = new HarmonyMethod(typeof(AuthBridgePlugin), "OnClickSignInPrefix");
                string[] clickNames = new string[]
                {
                    "OnClickSignInWithGoogle",
                    "OnClickSignInWithApple",
                    "OnClickSignInWithEMail",
                    "OnClickSignInWithGuest"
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

            // 2) Secondary hook: obfuscated Session holder property getter (2.41.13 first, 2.40.16 fallback)
            string[][] tokCandidates = new string[][]
            {
                // 2.41.13
                new string[]
                {
                    "\u1f6a\u1f6e\u1f63\u1f6b\u1f6e\u1f6e\u1f63\u1f69\u1f65\u1f6f\u1f60",
                    "\u1f6d\u1f6a\u1f6b\u1f6b\u1f6a\u1f67\u1f6c\u1f60\u1f68\u1f6b\u1f63",
                    "\u1f65\u1f68\u1f69\u1f6b\u1f6b\u1f60\u1f60\u1f60\u1f6c\u1f6f\u1f6b"
                },
                // 2.40.16
                new string[]
                {
                    "\u1f69\u1f63\u1f66\u1f6e\u1f61\u1f6c\u1f66\u1f6e\u1f66\u1f6d\u1f62",
                    "\u1f6b\u1f65\u1f62\u1f62\u1f63\u1f6a\u1f62\u1f63\u1f63\u1f61\u1f68",
                    "\u1f6d\u1f65\u1f6d\u1f66\u1f6a\u1f61\u1f6b\u1f63\u1f6d\u1f62\u1f67"
                }
            };
            bool patchedTokGetter = false;
            for (int i = 0; i < tokCandidates.Length; i++)
            {
                string[] cand = tokCandidates[i];
                Type tokType = AccessTools.TypeByName(cand[0]);
                if (tokType == null) continue;
                MethodInfo getter = AccessTools.PropertyGetter(tokType, cand[1]);
                if (getter == null)
                {
                    getter = AccessTools.Method(tokType, cand[2]);
                }
                if (getter != null)
                {
                    harmony.Patch(
                        getter,
                        postfix: new HarmonyMethod(typeof(AuthBridgePlugin), "AccessTokenGetterPostfix")
                    );
                    Log.LogInfo("Patched AccessToken getter: " + tokType.Name + "." + getter.Name);
                    patchedTokGetter = true;
                    break;
                }
            }
            if (!patchedTokGetter)
            {
                Log.LogWarning("BD2AuthBridge: AccessToken getter not found");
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
                _maintenanceResumed = true;
                return true;
            }

            MonoBehaviour intro = __instance as MonoBehaviour;
            if (intro == null)
            {
                return true;
            }

            _activeIntro = intro;
            StartUpdateCheckIfNeeded(intro);
            if (_validateCoroutine != null)
            {
                intro.StopCoroutine(_validateCoroutine);
                _validateCoroutine = null;
            }

            EnsureOverlayUi(intro);

            int remember = PlayerPrefs.GetInt(PrefRemember, 1);
            string savedTok = remember == 1 ? PlayerPrefs.GetString(PrefAuthToken, "") : "";
            if (!_forceLogin && !string.IsNullOrEmpty(savedTok))
            {
                HideNativeAuthRoots(intro);
                _validateCoroutine = intro.StartCoroutine(ValidateSavedTokenRoutine(intro, savedTok));
                return false;
            }

            ShowLoginModal(intro, "");
            return false;
        }

        private static bool OnClickUiPrefix(object __instance)
        {
            if (_loginPanelOpen || _updatePopupOpen)
            {
                return false;
            }
            MonoBehaviour intro = __instance as MonoBehaviour;
            if (intro != null)
            {
                GameObject objEnter = GetFieldGameObject(intro, "_objEnter");
                if (objEnter != null && objEnter.activeInHierarchy && _switchBarGo != null)
                {
                    _switchBarGo.SetActive(false);
                }
            }
            return true;
        }

        private static bool OnClickSignInPrefix(object __instance)
        {
            MonoBehaviour intro = __instance as MonoBehaviour;
            if (intro != null)
            {
                ShowLoginModal(intro, "");
            }
            return false;
        }

        private static IEnumerator ValidateSavedTokenRoutine(MonoBehaviour intro, string tok)
        {
            string url = GetPortalBaseUrl() + "/auth/validate?token=" + Uri.EscapeDataString(tok);
            bool valid = false;
            string uname = PlayerPrefs.GetString(PrefSavedUser, "");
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
                        string respUser = ExtractJsonString(body, "username");
                        if (!string.IsNullOrEmpty(respUser))
                        {
                            uname = respUser;
                        }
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
                _activeToken = tok;
                _activeUsername = uname;
                _forceLogin = false;
                EnsureOverlayUi(intro);
                UpdateSwitchBar();
                if (_switchBarGo != null)
                {
                    _switchBarGo.SetActive(true);
                }
                CloseLoginModal();
                Log.LogInfo("BD2AuthBridge: saved token validated for user=" + uname + ", resuming IntroUI.SendMaintenanceInfo");
                if (_sendMaintenanceMethod != null)
                {
                    _resuming = true;
                    _sendMaintenanceMethod.Invoke(intro, new object[] { true });
                }
                StartUpdatePromptIfNeeded(intro);
                yield break;
            }

            Log.LogWarning("BD2AuthBridge: saved token invalid or deleted, clearing cache and showing login modal");
            _activeToken = "";
            _activeUsername = "";
            PlayerPrefs.DeleteKey(PrefAuthToken);
            PlayerPrefs.DeleteKey(PrefAccessToken);
            PlayerPrefs.Save();
            _forceLogin = true;
            ShowLoginModal(intro, StrStaleToken);
        }

        private static void HideNativeAuthRoots(MonoBehaviour intro)
        {
            SetFieldActive(intro, "_downloadRoot", false);
            SetFieldActive(intro, "_objCheck", false);
            SetFieldActive(intro, "_objEnter", false);
            SetFieldActive(intro, "_goDownloadGauge", false);
            SetFieldActive(intro, "_signInWithAccountRoot", false);
        }

        private static void ShowLoginModal(MonoBehaviour intro, string statusMsg)
        {
            if (intro == null)
            {
                return;
            }
            _activeIntro = intro;
            if (!_maintenanceResumed)
            {
                HideNativeAuthRoots(intro);
            }
            EnsureOverlayUi(intro);

            bool remember = PlayerPrefs.GetInt(PrefRemember, 1) == 1;
            string savedUser = !string.IsNullOrEmpty(_activeUsername)
                ? _activeUsername
                : PlayerPrefs.GetString(PrefSavedUser, "");
            string savedPass = remember ? PlayerPrefs.GetString(PrefSavedPass, "") : "";

            if (_inpUser != null && string.IsNullOrEmpty(_inpUser.text))
            {
                _inpUser.text = savedUser;
            }
            if (_inpPass != null && string.IsNullOrEmpty(_inpPass.text))
            {
                _inpPass.text = savedPass;
            }
            if (_tglRemember != null)
            {
                _tglRemember.isOn = remember;
            }
            if (_btnBackGo != null)
            {
                bool canBack = _maintenanceResumed && !string.IsNullOrEmpty(GetEffectiveToken());
                _btnBackGo.SetActive(canBack);
            }
            SetStatusText(statusMsg, !string.IsNullOrEmpty(statusMsg));
            SetButtonsInteractable(true);

            if (_modalBackdropGo != null)
            {
                _modalBackdropGo.SetActive(true);
            }
            _loginPanelOpen = true;
        }

        private static void CloseLoginModal()
        {
            _loginPanelOpen = false;
            if (_modalBackdropGo != null)
            {
                _modalBackdropGo.SetActive(false);
            }
        }

        private static void UpdateSwitchBar()
        {
            if (_txtSwitchUser == null)
            {
                return;
            }
            string name = !string.IsNullOrEmpty(_activeUsername)
                ? _activeUsername
                : PlayerPrefs.GetString(PrefSavedUser, "");
            if (string.IsNullOrEmpty(name))
            {
                name = "-";
            }
            _txtSwitchUser.text = StrCurAcctPrefix + name;
        }

        private static void StartAuthSubmit(bool isRegister)
        {
            if (_authBusy || _activeIntro == null)
            {
                return;
            }
            string username = _inpUser != null ? (_inpUser.text ?? "").Trim() : "";
            string password = _inpPass != null ? (_inpPass.text ?? "") : "";
            if (username.Length < 3 || username.Length > 32)
            {
                SetStatusText(StrNeedUser, true);
                return;
            }
            if (password.Length < 4)
            {
                SetStatusText(StrNeedPass, true);
                return;
            }

            if (_submitCoroutine != null)
            {
                _activeIntro.StopCoroutine(_submitCoroutine);
                _submitCoroutine = null;
            }
            _submitCoroutine = _activeIntro.StartCoroutine(SubmitAuthRoutine(_activeIntro, username, password, isRegister));
        }

        private static IEnumerator SubmitAuthRoutine(MonoBehaviour intro, string username, string password, bool isRegister)
        {
            _authBusy = true;
            SetButtonsInteractable(false);
            SetStatusText(isRegister ? StrBusyRegister : StrBusyLogin, false);

            string endpoint = isRegister ? "/auth/api/register" : "/auth/api/login";
            string url = GetPortalBaseUrl() + endpoint;
            string payload;
            if (isRegister)
            {
                payload = "{\"username\":\"" + EscapeJson(username) +
                          "\",\"password\":\"" + EscapeJson(password) +
                          "\",\"display_name\":\"" + EscapeJson(username) + "\"}";
            }
            else
            {
                payload = "{\"username\":\"" + EscapeJson(username) +
                          "\",\"password\":\"" + EscapeJson(password) + "\"}";
            }

            byte[] rawBody = Encoding.UTF8.GetBytes(payload);
            string respText = "";
            long respCode = 0;

            using (UnityWebRequest req = UnityWebRequest.Put(url, rawBody))
            {
                req.method = "POST";
                req.SetRequestHeader("Content-Type", "application/json; charset=utf-8");
                req.timeout = 8;
                yield return req.SendWebRequest();
                respCode = req.responseCode;
                if (req.downloadHandler != null)
                {
                    respText = req.downloadHandler.text ?? "";
                }
            }

            _authBusy = false;
            _submitCoroutine = null;
            if (intro == null)
            {
                yield break;
            }
            SetButtonsInteractable(true);

            string gameToken = ExtractJsonString(respText, "game_token");
            if (respCode >= 200 && respCode < 300 && !string.IsNullOrEmpty(gameToken))
            {
                string respUser = ExtractJsonString(respText, "username");
                if (string.IsNullOrEmpty(respUser))
                {
                    respUser = username;
                }

                _activeToken = gameToken;
                _activeUsername = respUser;
                _forceLogin = false;

                bool remember = _tglRemember == null || _tglRemember.isOn;
                PlayerPrefs.SetString(PrefSavedUser, respUser);
                PlayerPrefs.SetInt(PrefRemember, remember ? 1 : 0);
                if (remember)
                {
                    PlayerPrefs.SetString(PrefSavedPass, password);
                    PlayerPrefs.SetString(PrefAuthToken, gameToken);
                    PlayerPrefs.SetString(PrefAccessToken, gameToken);
                }
                else
                {
                    PlayerPrefs.DeleteKey(PrefSavedPass);
                    PlayerPrefs.DeleteKey(PrefAuthToken);
                    PlayerPrefs.DeleteKey(PrefAccessToken);
                }
                PlayerPrefs.Save();

                UpdateSwitchBar();
                if (_switchBarGo != null)
                {
                    _switchBarGo.SetActive(true);
                }
                CloseLoginModal();
                Log.LogInfo("BD2AuthBridge: authenticated user=" + respUser + ", remember=" + remember);

                if (!_maintenanceResumed && _sendMaintenanceMethod != null)
                {
                    _resuming = true;
                    _sendMaintenanceMethod.Invoke(intro, new object[] { true });
                }
                StartUpdatePromptIfNeeded(intro);
                yield break;
            }

            string errMsg = ExtractJsonString(respText, "error");
            if (string.IsNullOrEmpty(errMsg))
            {
                errMsg = StrNetErr;
            }
            SetStatusText(errMsg, true);
        }

        private static void SetStatusText(string msg, bool isError)
        {
            if (_txtStatus == null)
            {
                return;
            }
            _txtStatus.text = msg ?? "";
            _txtStatus.color = isError
                ? new Color(0.98f, 0.45f, 0.48f, 1f)
                : new Color(0.58f, 0.85f, 0.98f, 1f);
        }

        private static void SetButtonsInteractable(bool enabled)
        {
            if (_btnLogin != null) _btnLogin.interactable = enabled;
            if (_btnRegister != null) _btnRegister.interactable = enabled;
        }

        // -------------------- Native Unity uGUI Construction --------------------
        private static void EnsureOverlayUi(MonoBehaviour intro)
        {
            if (_overlayCanvasGo != null)
            {
                return;
            }

            TMP_FontAsset font = ResolveGameFont(intro);
            Sprite white = GetWhiteSprite();

            _overlayCanvasGo = new GameObject("BD2AuthOverlayCanvas");
            _overlayCanvasGo.transform.SetParent(intro.transform, false);

            Canvas canvas = _overlayCanvasGo.AddComponent<Canvas>();
            canvas.renderMode = RenderMode.ScreenSpaceOverlay;
            canvas.sortingOrder = 9999;

            CanvasScaler scaler = _overlayCanvasGo.AddComponent<CanvasScaler>();
            scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
            scaler.referenceResolution = new Vector2(1920f, 1080f);
            scaler.screenMatchMode = CanvasScaler.ScreenMatchMode.MatchWidthOrHeight;
            scaler.matchWidthOrHeight = 0.5f;

            _overlayCanvasGo.AddComponent<GraphicRaycaster>();

            // Floating Top-Right Switch Account Bar (shown after authentication on Title/Touch screen)
            _switchBarGo = new GameObject("SwitchAccountBar");
            _switchBarGo.transform.SetParent(_overlayCanvasGo.transform, false);
            RectTransform barRt = _switchBarGo.AddComponent<RectTransform>();
            barRt.anchorMin = new Vector2(1f, 1f);
            barRt.anchorMax = new Vector2(1f, 1f);
            barRt.pivot = new Vector2(1f, 1f);
            barRt.anchoredPosition = new Vector2(-26f, -22f);
            barRt.sizeDelta = new Vector2(400f, 52f);

            Image barBg = _switchBarGo.AddComponent<Image>();
            barBg.sprite = white;
            barBg.color = new Color(0.06f, 0.09f, 0.17f, 0.88f);

            _txtSwitchUser = CreateTmpLabel(
                _switchBarGo.transform, "LblCurUser", StrCurAcctPrefix + "-", font, 20f,
                new Color(0.89f, 0.94f, 0.98f, 1f), TextAlignmentOptions.MidlineLeft,
                new Vector2(0f, 0f), new Vector2(1f, 1f), new Vector2(18f, 4f), new Vector2(-132f, -4f)
            );

            Button btnSwitch = CreateUiButton(
                _switchBarGo.transform, "BtnSwitchAccount", StrBtnSwitch, font, 19f,
                new Color(0.15f, 0.39f, 0.65f, 1f), Color.white, white,
                new Vector2(1f, 0.5f), new Vector2(1f, 0.5f), new Vector2(1f, 0.5f),
                new Vector2(-10f, 0f), new Vector2(114f, 36f)
            );
            btnSwitch.onClick.AddListener(delegate
            {
                if (_activeIntro != null)
                {
                    ShowLoginModal(_activeIntro, "");
                }
            });
            _switchBarGo.SetActive(false);

            // Centered Login / Register Modal Backdrop
            _modalBackdropGo = new GameObject("LoginModalBackdrop");
            _modalBackdropGo.transform.SetParent(_overlayCanvasGo.transform, false);
            RectTransform bgRt = _modalBackdropGo.AddComponent<RectTransform>();
            bgRt.anchorMin = Vector2.zero;
            bgRt.anchorMax = Vector2.one;
            bgRt.offsetMin = Vector2.zero;
            bgRt.offsetMax = Vector2.zero;
            Image dimImg = _modalBackdropGo.AddComponent<Image>();
            dimImg.sprite = white;
            dimImg.color = new Color(0.03f, 0.05f, 0.10f, 0.78f);
            dimImg.raycastTarget = true;

            GameObject card = new GameObject("LoginCard");
            card.transform.SetParent(_modalBackdropGo.transform, false);
            RectTransform cardRt = card.AddComponent<RectTransform>();
            cardRt.anchorMin = new Vector2(0.5f, 0.5f);
            cardRt.anchorMax = new Vector2(0.5f, 0.5f);
            cardRt.pivot = new Vector2(0.5f, 0.5f);
            cardRt.sizeDelta = new Vector2(560f, 524f);
            Image cardBg = card.AddComponent<Image>();
            cardBg.sprite = white;
            cardBg.color = new Color(0.08f, 0.12f, 0.21f, 0.97f);

            // Card Top Accent Bar
            GameObject accent = new GameObject("AccentBar");
            accent.transform.SetParent(card.transform, false);
            RectTransform accRt = accent.AddComponent<RectTransform>();
            accRt.anchorMin = new Vector2(0f, 1f);
            accRt.anchorMax = new Vector2(1f, 1f);
            accRt.pivot = new Vector2(0.5f, 1f);
            accRt.anchoredPosition = Vector2.zero;
            accRt.sizeDelta = new Vector2(0f, 5f);
            Image accImg = accent.AddComponent<Image>();
            accImg.sprite = white;
            accImg.color = new Color(0.16f, 0.72f, 0.58f, 1f);

            CreateTmpLabel(
                card.transform, "Title", StrTitle, font, 28f,
                new Color(0.95f, 0.97f, 1f, 1f), TextAlignmentOptions.MidlineLeft,
                new Vector2(0f, 1f), new Vector2(1f, 1f), new Vector2(36f, -66f), new Vector2(-130f, -22f)
            );

            Button btnBack = CreateUiButton(
                card.transform, "BtnBack", StrBtnBack, font, 18f,
                new Color(0.20f, 0.25f, 0.35f, 1f), new Color(0.85f, 0.90f, 0.96f, 1f), white,
                new Vector2(1f, 1f), new Vector2(1f, 1f), new Vector2(1f, 1f),
                new Vector2(-28f, -26f), new Vector2(104f, 34f)
            );
            _btnBackGo = btnBack.gameObject;
            btnBack.onClick.AddListener(delegate { CloseLoginModal(); });
            _btnBackGo.SetActive(false);

            CreateTmpLabel(
                card.transform, "Subtitle", StrPortalPrefix + GetPortalBaseUrl(), font, 17f,
                new Color(0.56f, 0.65f, 0.78f, 1f), TextAlignmentOptions.MidlineLeft,
                new Vector2(0f, 1f), new Vector2(1f, 1f), new Vector2(36f, -96f), new Vector2(-36f, -68f)
            );

            // Username row
            CreateTmpLabel(
                card.transform, "LblUser", StrUserLabel, font, 20f,
                new Color(0.82f, 0.88f, 0.96f, 1f), TextAlignmentOptions.MidlineLeft,
                new Vector2(0f, 1f), new Vector2(1f, 1f), new Vector2(36f, -138f), new Vector2(-36f, -110f)
            );
            _inpUser = CreateTmpInput(
                card.transform, "InpUser", StrUserPlaceholder, font, false, white,
                new Vector2(0.5f, 1f), new Vector2(0f, -144f), new Vector2(488f, 52f)
            );

            // Password row
            CreateTmpLabel(
                card.transform, "LblPass", StrPassLabel, font, 20f,
                new Color(0.82f, 0.88f, 0.96f, 1f), TextAlignmentOptions.MidlineLeft,
                new Vector2(0f, 1f), new Vector2(1f, 1f), new Vector2(36f, -234f), new Vector2(-36f, -206f)
            );
            _inpPass = CreateTmpInput(
                card.transform, "InpPass", StrPassPlaceholder, font, true, white,
                new Vector2(0.5f, 1f), new Vector2(0f, -240f), new Vector2(488f, 52f)
            );

            // Remember Password Toggle
            _tglRemember = CreateRememberToggle(card.transform, font, white, new Vector2(36f, -308f));

            // Status Line
            _txtStatus = CreateTmpLabel(
                card.transform, "StatusText", "", font, 19f,
                new Color(0.98f, 0.45f, 0.48f, 1f), TextAlignmentOptions.MidlineLeft,
                new Vector2(0f, 1f), new Vector2(1f, 1f), new Vector2(36f, -384f), new Vector2(-36f, -350f)
            );

            // Login + Register Buttons
            _btnLogin = CreateUiButton(
                card.transform, "BtnLogin", StrBtnLogin, font, 22f,
                new Color(0.06f, 0.65f, 0.46f, 1f), Color.white, white,
                new Vector2(0f, 0f), new Vector2(0f, 0f), new Vector2(0f, 0f),
                new Vector2(36f, 48f), new Vector2(234f, 54f)
            );
            _btnLogin.onClick.AddListener(delegate { StartAuthSubmit(false); });

            _btnRegister = CreateUiButton(
                card.transform, "BtnRegister", StrBtnRegister, font, 22f,
                new Color(0.08f, 0.48f, 0.78f, 1f), Color.white, white,
                new Vector2(1f, 0f), new Vector2(1f, 0f), new Vector2(1f, 0f),
                new Vector2(-36f, 48f), new Vector2(234f, 54f)
            );
            _btnRegister.onClick.AddListener(delegate { StartAuthSubmit(true); });

            CreateTmpLabel(
                card.transform, "AntiResaleNotice", StrAntiResale, font, 14.5f,
                new Color(0.98f, 0.78f, 0.30f, 0.95f), TextAlignmentOptions.Center,
                new Vector2(0f, 0f), new Vector2(1f, 0f), new Vector2(20f, 12f), new Vector2(-20f, 38f)
            );

            _modalBackdropGo.SetActive(false);

            // Fallback uGUI Update Prompt Modal (only shown if native MessagePopupUI cannot open)
            _updateBackdropGo = new GameObject("UpdateModalBackdrop");
            _updateBackdropGo.transform.SetParent(_overlayCanvasGo.transform, false);
            RectTransform ubgRt = _updateBackdropGo.AddComponent<RectTransform>();
            ubgRt.anchorMin = Vector2.zero;
            ubgRt.anchorMax = Vector2.one;
            ubgRt.offsetMin = Vector2.zero;
            ubgRt.offsetMax = Vector2.zero;
            Image udimImg = _updateBackdropGo.AddComponent<Image>();
            udimImg.sprite = white;
            udimImg.color = new Color(0.03f, 0.05f, 0.10f, 0.78f);
            udimImg.raycastTarget = true;

            GameObject ucard = new GameObject("UpdateCard");
            ucard.transform.SetParent(_updateBackdropGo.transform, false);
            RectTransform ucRt = ucard.AddComponent<RectTransform>();
            ucRt.anchorMin = new Vector2(0.5f, 0.5f);
            ucRt.anchorMax = new Vector2(0.5f, 0.5f);
            ucRt.pivot = new Vector2(0.5f, 0.5f);
            ucRt.sizeDelta = new Vector2(560f, 340f);
            Image ucBg = ucard.AddComponent<Image>();
            ucBg.sprite = white;
            ucBg.color = new Color(0.08f, 0.12f, 0.21f, 0.98f);

            GameObject uacc = new GameObject("UpdateAccentBar");
            uacc.transform.SetParent(ucard.transform, false);
            RectTransform uaccRt = uacc.AddComponent<RectTransform>();
            uaccRt.anchorMin = new Vector2(0f, 1f);
            uaccRt.anchorMax = new Vector2(1f, 1f);
            uaccRt.pivot = new Vector2(0.5f, 1f);
            uaccRt.anchoredPosition = Vector2.zero;
            uaccRt.sizeDelta = new Vector2(0f, 5f);
            Image uaccImg = uacc.AddComponent<Image>();
            uaccImg.sprite = white;
            uaccImg.color = new Color(0.95f, 0.70f, 0.20f, 1f);

            CreateTmpLabel(
                ucard.transform, "UpdateTitle", StrUpdateTitle, font, 26f,
                new Color(0.99f, 0.85f, 0.45f, 1f), TextAlignmentOptions.MidlineLeft,
                new Vector2(0f, 1f), new Vector2(1f, 1f), new Vector2(32f, -64f), new Vector2(-32f, -20f)
            );

            _txtFallbackUpdateBody = CreateTmpLabel(
                ucard.transform, "UpdateBody", "", font, 20f,
                new Color(0.90f, 0.94f, 0.98f, 1f), TextAlignmentOptions.TopLeft,
                new Vector2(0f, 0f), new Vector2(1f, 1f), new Vector2(32f, 96f), new Vector2(-32f, -76f)
            );
            _txtFallbackUpdateBody.enableWordWrapping = true;

            Button btnUpdCancel = CreateUiButton(
                ucard.transform, "BtnUpdCancel", StrUpdateCancelBtn, font, 20f,
                new Color(0.22f, 0.27f, 0.37f, 1f), Color.white, white,
                new Vector2(0f, 0f), new Vector2(0f, 0f), new Vector2(0f, 0f),
                new Vector2(36f, 26f), new Vector2(228f, 48f)
            );
            btnUpdCancel.onClick.AddListener(delegate { OnUpdatePopupResult(false); });

            Button btnUpdOk = CreateUiButton(
                ucard.transform, "BtnUpdOk", StrUpdateOkBtn, font, 20f,
                new Color(0.06f, 0.65f, 0.46f, 1f), Color.white, white,
                new Vector2(1f, 0f), new Vector2(1f, 0f), new Vector2(1f, 0f),
                new Vector2(-36f, 26f), new Vector2(228f, 48f)
            );
            btnUpdOk.onClick.AddListener(delegate { OnUpdatePopupResult(true); });

            _updateBackdropGo.SetActive(false);
        }

        // -------------------- Server Version Check & Native Popup --------------------
        private static void StartUpdateCheckIfNeeded(MonoBehaviour intro)
        {
            if (_updateCheckStarted || intro == null)
            {
                return;
            }
            _updateCheckStarted = true;
            if (_updateCheckCoroutine != null)
            {
                intro.StopCoroutine(_updateCheckCoroutine);
            }
            _updateCheckCoroutine = intro.StartCoroutine(CheckUpdateRoutine(intro));
        }

        private static IEnumerator CheckUpdateRoutine(MonoBehaviour intro)
        {
            string url = GetPortalBaseUrl() + "/auth/update_check";
            string body = "";
            long code = 0;
            using (UnityWebRequest req = UnityWebRequest.Get(url))
            {
                req.timeout = 3;
                yield return req.SendWebRequest();
                code = req.responseCode;
                if (req.downloadHandler != null)
                {
                    body = req.downloadHandler.text ?? "";
                }
            }

            _updateCheckCoroutine = null;
            if (code >= 200 && code < 300 && !string.IsNullOrEmpty(body))
            {
                bool hasUpd = ExtractJsonBool(body, "has_update");
                string cur = ExtractJsonString(body, "current_version") ?? "";
                string lat = ExtractJsonString(body, "latest_version") ?? "";
                string title = ExtractJsonString(body, "release_title") ?? "";
                string summary = ExtractJsonString(body, "summary") ?? "";
                string relUrl = ExtractJsonString(body, "release_url") ?? "";
                _updateHasNew = hasUpd && !string.IsNullOrEmpty(lat);
                _updateCurrentVer = cur;
                _updateLatestVer = lat;
                _updateReleaseTitle = title;
                _updateSummary = summary;
                if (!string.IsNullOrEmpty(relUrl))
                {
                    _updateUrl = relUrl;
                }
                Log.LogInfo("BD2AuthBridge: update_check current=" + cur + " latest=" + lat + " has_update=" + _updateHasNew);
            }
            _updateCheckDone = true;
        }

        private static void StartUpdatePromptIfNeeded(MonoBehaviour intro)
        {
            if (_updatePromptShown || intro == null)
            {
                return;
            }
            if (_updatePromptCoroutine != null)
            {
                intro.StopCoroutine(_updatePromptCoroutine);
            }
            _updatePromptCoroutine = intro.StartCoroutine(ShowUpdatePromptWhenReadyRoutine(intro));
        }

        private static IEnumerator ShowUpdatePromptWhenReadyRoutine(MonoBehaviour intro)
        {
            float waitCheck = 0f;
            while (!_updateCheckDone && waitCheck < 1.5f)
            {
                waitCheck += Time.unscaledDeltaTime;
                yield return null;
            }

            _updatePromptCoroutine = null;
            if (intro == null || _updatePromptShown || !_updateHasNew)
            {
                yield break;
            }

            // Wait briefly for title screen ("Touch to Start") to become active so popup sits cleanly on top
            float waitTitle = 0f;
            while (intro != null && waitTitle < 2.0f)
            {
                GameObject enterGo = GetFieldGameObject(intro, "_objEnter");
                if (enterGo != null && enterGo.activeInHierarchy)
                {
                    break;
                }
                waitTitle += Time.unscaledDeltaTime;
                yield return null;
            }

            if (intro == null || _updatePromptShown || !_updateHasNew || _loginPanelOpen)
            {
                yield break;
            }

            _updatePromptShown = true;
            _updatePopupOpen = true;

            string bodyText = BuildUpdatePopupBody();
            bool openedNative = TryOpenNativeUpdatePopup(bodyText, StrUpdateTitle, StrUpdateOkBtn);
            if (!openedNative)
            {
                ShowFallbackUpdateModal(bodyText);
                yield break;
            }

            // Guard coroutine: if Addressables failed to activate MessagePopupUI within 1.2s, fall back to built-in uGUI modal
            float guard = 0f;
            bool seenActive = false;
            while (_updatePopupOpen && guard < 1.2f)
            {
                if (IsNativeMessagePopupActive())
                {
                    seenActive = true;
                    break;
                }
                guard += Time.unscaledDeltaTime;
                yield return null;
            }
            if (_updatePopupOpen && !seenActive)
            {
                Log.LogWarning("BD2AuthBridge: native MessagePopupUI did not become active in time, showing fallback modal");
                ShowFallbackUpdateModal(bodyText);
            }
        }

        private static string BuildUpdatePopupBody()
        {
            StringBuilder sb = new StringBuilder();
            sb.Append(StrUpdateCur).Append("v").Append(_updateCurrentVer);
            sb.Append("  ->  ").Append(StrUpdateNew).Append("v").Append(_updateLatestVer);
            if (!string.IsNullOrEmpty(_updateReleaseTitle))
            {
                sb.Append("\n").Append(_updateReleaseTitle);
            }
            if (!string.IsNullOrEmpty(_updateSummary))
            {
                sb.Append("\n").Append(_updateSummary);
            }
            sb.Append("\n\n").Append(StrUpdateHint);
            return sb.ToString();
        }

        private static void OnUpdatePopupResult(bool openDownload)
        {
            _updatePopupOpen = false;
            if (_updateBackdropGo != null)
            {
                _updateBackdropGo.SetActive(false);
            }
            if (openDownload && !string.IsNullOrEmpty(_updateUrl))
            {
                try
                {
                    Application.OpenURL(_updateUrl);
                }
                catch (Exception ex)
                {
                    Log.LogWarning("BD2AuthBridge: failed to open update URL: " + ex.Message);
                }
            }
        }

        private static void ShowFallbackUpdateModal(string bodyText)
        {
            if (_activeIntro != null)
            {
                EnsureOverlayUi(_activeIntro);
            }
            if (_txtFallbackUpdateBody != null)
            {
                _txtFallbackUpdateBody.text = bodyText ?? "";
            }
            if (_updateBackdropGo != null)
            {
                _updateBackdropGo.SetActive(true);
            }
        }

        private static bool IsNativeMessagePopupActive()
        {
            if (_nativePopupType == null)
            {
                return false;
            }
            try
            {
                UnityEngine.Object obj = UnityEngine.Object.FindObjectOfType(_nativePopupType);
                Component comp = obj as Component;
                return comp != null && comp.gameObject != null && comp.gameObject.activeInHierarchy;
            }
            catch
            {
                return false;
            }
        }

        private static void FindNativeMessagePopupMethod()
        {
            if (_nativePopupSearched)
            {
                return;
            }
            _nativePopupSearched = true;
            try
            {
                Type msgType = AccessTools.TypeByName("MessagePopupUI");
                if (msgType == null)
                {
                    Log.LogWarning("BD2AuthBridge: MessagePopupUI type not found");
                    return;
                }
                Type styleEnum = null;
                Type[] nested = msgType.GetNestedTypes(BindingFlags.Public | BindingFlags.NonPublic);
                for (int i = 0; i < nested.Length; i++)
                {
                    if (nested[i].IsEnum && Enum.IsDefined(nested[i], "OK_CANCEL"))
                    {
                        styleEnum = nested[i];
                        break;
                    }
                }
                if (styleEnum == null)
                {
                    Log.LogWarning("BD2AuthBridge: MessagePopupUI OK_CANCEL enum not found");
                    return;
                }

                Type cbType = typeof(Action<,>).MakeGenericType(typeof(bool), msgType);
                Type[] allTypes = msgType.Assembly.GetTypes();
                for (int i = 0; i < allTypes.Length; i++)
                {
                    MethodInfo[] methods = allTypes[i].GetMethods(BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static);
                    for (int j = 0; j < methods.Length; j++)
                    {
                        ParameterInfo[] ps = methods[j].GetParameters();
                        if (ps.Length == 6 &&
                            ps[0].ParameterType == typeof(string) &&
                            ps[1].ParameterType == typeof(string) &&
                            ps[2].ParameterType == typeof(string) &&
                            ps[3].ParameterType == cbType &&
                            ps[4].ParameterType == typeof(bool) &&
                            ps[5].ParameterType == styleEnum)
                        {
                            _nativePopupType = msgType;
                            _nativePopupStyleEnum = styleEnum;
                            _nativePopupMethod = methods[j];
                            Log.LogInfo("BD2AuthBridge: resolved native popup helper " + allTypes[i].Name + "." + methods[j].Name);
                            return;
                        }
                    }
                }
                Log.LogWarning("BD2AuthBridge: native 6-arg MessagePopupUI helper not found");
            }
            catch (Exception ex)
            {
                Log.LogWarning("BD2AuthBridge: FindNativeMessagePopupMethod error: " + ex.Message);
            }
        }

        private static Delegate CreateTypedPopupCallback<TPopup>(Action<bool> handler)
        {
            Action<bool, TPopup> del = delegate(bool isOk, TPopup _)
            {
                if (handler != null)
                {
                    handler(isOk);
                }
            };
            return del;
        }

        private static bool TryOpenNativeUpdatePopup(string bodyText, string title, string okText)
        {
            FindNativeMessagePopupMethod();
            if (_nativePopupMethod == null || _nativePopupType == null || _nativePopupStyleEnum == null)
            {
                return false;
            }
            try
            {
                MethodInfo factory = typeof(AuthBridgePlugin)
                    .GetMethod("CreateTypedPopupCallback", BindingFlags.NonPublic | BindingFlags.Static)
                    .MakeGenericMethod(_nativePopupType);
                Action<bool> onResult = delegate(bool isOk) { OnUpdatePopupResult(isOk); };
                object typedCb = factory.Invoke(null, new object[] { onResult });
                object styleVal = Enum.ToObject(_nativePopupStyleEnum, 1); // OK_CANCEL = 1
                _nativePopupMethod.Invoke(null, new object[] { bodyText, title, okText, typedCb, true, styleVal });
                return true;
            }
            catch (Exception ex)
            {
                Log.LogWarning("BD2AuthBridge: failed to invoke native MessagePopupUI helper: " + ex.Message);
                return false;
            }
        }

        private static TMP_FontAsset ResolveGameFont(MonoBehaviour intro)
        {
            if (intro != null)
            {
                TMP_Text[] texts = intro.GetComponentsInChildren<TMP_Text>(true);
                for (int i = 0; i < texts.Length; i++)
                {
                    if (texts[i] != null && texts[i].font != null)
                    {
                        string fn = texts[i].font.name ?? "";
                        if (fn.IndexOf("Liberation", StringComparison.OrdinalIgnoreCase) < 0)
                        {
                            return texts[i].font;
                        }
                    }
                }
                for (int i = 0; i < texts.Length; i++)
                {
                    if (texts[i] != null && texts[i].font != null)
                    {
                        return texts[i].font;
                    }
                }
            }
            TMP_FontAsset[] allFonts = Resources.FindObjectsOfTypeAll<TMP_FontAsset>();
            if (allFonts != null)
            {
                for (int i = 0; i < allFonts.Length; i++)
                {
                    if (allFonts[i] != null && (allFonts[i].name ?? "").IndexOf("Liberation", StringComparison.OrdinalIgnoreCase) < 0)
                    {
                        return allFonts[i];
                    }
                }
                if (allFonts.Length > 0 && allFonts[0] != null)
                {
                    return allFonts[0];
                }
            }
            return TMP_Settings.defaultFontAsset;
        }

        private static Sprite GetWhiteSprite()
        {
            if (_whiteSprite == null)
            {
                Texture2D tex = new Texture2D(2, 2, TextureFormat.RGBA32, false);
                Color[] px = new Color[] { Color.white, Color.white, Color.white, Color.white };
                tex.SetPixels(px);
                tex.Apply();
                _whiteSprite = Sprite.Create(tex, new Rect(0f, 0f, 2f, 2f), new Vector2(0.5f, 0.5f));
            }
            return _whiteSprite;
        }

        private static TMP_Text CreateTmpLabel(
            Transform parent, string name, string text, TMP_FontAsset font, float size,
            Color color, TextAlignmentOptions align,
            Vector2 anchorMin, Vector2 anchorMax, Vector2 offsetMin, Vector2 offsetMax)
        {
            GameObject go = new GameObject(name);
            go.transform.SetParent(parent, false);
            RectTransform rt = go.AddComponent<RectTransform>();
            rt.anchorMin = anchorMin;
            rt.anchorMax = anchorMax;
            rt.offsetMin = offsetMin;
            rt.offsetMax = offsetMax;

            TextMeshProUGUI tmp = go.AddComponent<TextMeshProUGUI>();
            if (font != null) tmp.font = font;
            tmp.text = text;
            tmp.fontSize = size;
            tmp.color = color;
            tmp.alignment = align;
            tmp.raycastTarget = false;
            return tmp;
        }

        private static TMP_InputField CreateTmpInput(
            Transform parent, string name, string placeholder, TMP_FontAsset font, bool isPassword, Sprite white,
            Vector2 pivot, Vector2 pos, Vector2 size)
        {
            GameObject root = new GameObject(name);
            root.transform.SetParent(parent, false);
            RectTransform rt = root.AddComponent<RectTransform>();
            rt.anchorMin = new Vector2(0.5f, 1f);
            rt.anchorMax = new Vector2(0.5f, 1f);
            rt.pivot = pivot;
            rt.anchoredPosition = pos;
            rt.sizeDelta = size;

            Image bg = root.AddComponent<Image>();
            bg.sprite = white;
            bg.color = new Color(0.12f, 0.18f, 0.30f, 1f);

            GameObject area = new GameObject("Text Area");
            area.transform.SetParent(root.transform, false);
            RectTransform areaRt = area.AddComponent<RectTransform>();
            areaRt.anchorMin = Vector2.zero;
            areaRt.anchorMax = Vector2.one;
            areaRt.offsetMin = new Vector2(14f, 6f);
            areaRt.offsetMax = new Vector2(-14f, -6f);
            area.AddComponent<RectMask2D>();

            TMP_Text ph = CreateTmpLabel(
                area.transform, "Placeholder", placeholder, font, 19f,
                new Color(0.48f, 0.56f, 0.69f, 0.90f), TextAlignmentOptions.MidlineLeft,
                Vector2.zero, Vector2.one, Vector2.zero, Vector2.zero
            );
            TMP_Text txt = CreateTmpLabel(
                area.transform, "Text", "", font, 21f,
                new Color(0.96f, 0.98f, 1f, 1f), TextAlignmentOptions.MidlineLeft,
                Vector2.zero, Vector2.one, Vector2.zero, Vector2.zero
            );
            txt.enableWordWrapping = false;
            txt.richText = false;

            TMP_InputField inp = root.AddComponent<TMP_InputField>();
            inp.targetGraphic = bg;
            inp.textViewport = areaRt;
            inp.textComponent = txt;
            inp.placeholder = ph;
            if (font != null) inp.fontAsset = font;
            inp.pointSize = 21f;
            inp.customCaretColor = true;
            inp.caretColor = Color.white;
            inp.selectionColor = new Color(0.22f, 0.74f, 0.97f, 0.35f);
            if (isPassword)
            {
                inp.contentType = TMP_InputField.ContentType.Password;
                inp.inputType = TMP_InputField.InputType.Password;
                inp.asteriskChar = '*';
            }
            return inp;
        }

        private static Toggle CreateRememberToggle(Transform parent, TMP_FontAsset font, Sprite white, Vector2 topLeftPos)
        {
            GameObject row = new GameObject("RememberToggle");
            row.transform.SetParent(parent, false);
            RectTransform rowRt = row.AddComponent<RectTransform>();
            rowRt.anchorMin = new Vector2(0f, 1f);
            rowRt.anchorMax = new Vector2(0f, 1f);
            rowRt.pivot = new Vector2(0f, 1f);
            rowRt.anchoredPosition = topLeftPos;
            rowRt.sizeDelta = new Vector2(460f, 34f);

            Image rowHit = row.AddComponent<Image>();
            rowHit.sprite = white;
            rowHit.color = new Color(0f, 0f, 0f, 0.01f);

            GameObject box = new GameObject("Box");
            box.transform.SetParent(row.transform, false);
            RectTransform boxRt = box.AddComponent<RectTransform>();
            boxRt.anchorMin = new Vector2(0f, 0.5f);
            boxRt.anchorMax = new Vector2(0f, 0.5f);
            boxRt.pivot = new Vector2(0f, 0.5f);
            boxRt.anchoredPosition = new Vector2(0f, 0f);
            boxRt.sizeDelta = new Vector2(26f, 26f);
            Image boxBg = box.AddComponent<Image>();
            boxBg.sprite = white;
            boxBg.color = new Color(0.14f, 0.21f, 0.34f, 1f);

            GameObject check = new GameObject("Check");
            check.transform.SetParent(box.transform, false);
            RectTransform ckRt = check.AddComponent<RectTransform>();
            ckRt.anchorMin = new Vector2(0.5f, 0.5f);
            ckRt.anchorMax = new Vector2(0.5f, 0.5f);
            ckRt.pivot = new Vector2(0.5f, 0.5f);
            ckRt.sizeDelta = new Vector2(16f, 16f);
            Image ckImg = check.AddComponent<Image>();
            ckImg.sprite = white;
            ckImg.color = new Color(0.16f, 0.78f, 0.58f, 1f);

            CreateTmpLabel(
                row.transform, "Label", StrRememberLabel, font, 19f,
                new Color(0.84f, 0.90f, 0.96f, 1f), TextAlignmentOptions.MidlineLeft,
                new Vector2(0f, 0f), new Vector2(1f, 1f), new Vector2(36f, 0f), Vector2.zero
            );

            Toggle tgl = row.AddComponent<Toggle>();
            tgl.targetGraphic = boxBg;
            tgl.graphic = ckImg;
            tgl.isOn = PlayerPrefs.GetInt(PrefRemember, 1) == 1;
            return tgl;
        }

        private static Button CreateUiButton(
            Transform parent, string name, string label, TMP_FontAsset font, float fontSize,
            Color bgColor, Color txtColor, Sprite white,
            Vector2 anchorMin, Vector2 anchorMax, Vector2 pivot, Vector2 pos, Vector2 size)
        {
            GameObject go = new GameObject(name);
            go.transform.SetParent(parent, false);
            RectTransform rt = go.AddComponent<RectTransform>();
            rt.anchorMin = anchorMin;
            rt.anchorMax = anchorMax;
            rt.pivot = pivot;
            rt.anchoredPosition = pos;
            rt.sizeDelta = size;

            Image img = go.AddComponent<Image>();
            img.sprite = white;
            img.color = bgColor;

            Button btn = go.AddComponent<Button>();
            btn.targetGraphic = img;

            CreateTmpLabel(
                go.transform, "Label", label, font, fontSize, txtColor, TextAlignmentOptions.Center,
                Vector2.zero, Vector2.one, new Vector2(6f, 2f), new Vector2(-6f, -2f)
            );
            return btn;
        }

        // -------------------- Protobuf & Token Injection --------------------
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

        private static string GetEffectiveToken()
        {
            if (!string.IsNullOrEmpty(_activeToken))
            {
                return _activeToken;
            }
            if (PlayerPrefs.GetInt(PrefRemember, 1) == 1)
            {
                return PlayerPrefs.GetString(PrefAuthToken, "");
            }
            return "";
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
            string tok = GetEffectiveToken();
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
            string tok = GetEffectiveToken();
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
            string tok = GetEffectiveToken();
            if (!string.IsNullOrEmpty(tok))
            {
                __result = tok;
                LogInjectedPrefix(tok);
            }
        }

        private static bool LogoutPrefix(Action __0)
        {
            Log.LogInfo("BD2AuthBridge: clearing local session token on Logout");
            _activeToken = "";
            _activeUsername = "";
            _maintenanceResumed = false;
            _forceLogin = true;
            PlayerPrefs.DeleteKey(PrefAuthToken);
            PlayerPrefs.DeleteKey(PrefAccessToken);
            PlayerPrefs.Save();
            if (__0 != null)
            {
                __0();
            }
            return false;
        }

        // -------------------- Helpers --------------------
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

        private static string EscapeJson(string s)
        {
            if (string.IsNullOrEmpty(s))
            {
                return "";
            }
            StringBuilder sb = new StringBuilder(s.Length + 8);
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                if (c == '\\') sb.Append("\\\\");
                else if (c == '"') sb.Append("\\\"");
                else if (c == '\n') sb.Append("\\n");
                else if (c == '\r') sb.Append("\\r");
                else if (c == '\t') sb.Append("\\t");
                else sb.Append(c);
            }
            return sb.ToString();
        }

        private static bool ExtractJsonBool(string json, string key)
        {
            if (string.IsNullOrEmpty(json) || string.IsNullOrEmpty(key))
            {
                return false;
            }
            string pattern = "\"" + Regex.Escape(key) + "\"\\s*:\\s*true\\b";
            return Regex.IsMatch(json, pattern, RegexOptions.IgnoreCase);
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
            try
            {
                return Regex.Unescape(m.Groups[1].Value);
            }
            catch
            {
                return m.Groups[1].Value;
            }
        }
    }
}
