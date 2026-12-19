using System;
using System.Globalization;
using System.Windows.Media;

namespace BD2Launcher
{
    internal static class I18n
    {
        private static volatile bool _isEnglish;

        public static bool IsEnglish
        {
            get { return _isEnglish; }
        }

        public static string LangCode
        {
            get { return _isEnglish ? "en" : "zh"; }
        }

        public static void Init(string rootDir)
        {
            try
            {
                string envLang = Environment.GetEnvironmentVariable("BD2_LAUNCHER_LANG");
                if (!string.IsNullOrEmpty(envLang))
                {
                    SetLanguage(envLang);
                    return;
                }
            }
            catch { }

            try
            {
                string gd, cd, py, lang;
                bool skip;
                Backend.LoadLocalConfig(rootDir, out gd, out cd, out py, out skip, out lang);
                if (!string.IsNullOrEmpty(lang))
                {
                    SetLanguage(lang);
                    return;
                }
            }
            catch { }

            try
            {
                string uiLang = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;
                _isEnglish = !string.IsNullOrEmpty(uiLang) && !uiLang.StartsWith("zh", StringComparison.OrdinalIgnoreCase);
            }
            catch
            {
                _isEnglish = false;
            }
        }

        public static void SetLanguage(string code)
        {
            string norm = (code ?? "").Trim().ToLowerInvariant();
            _isEnglish = norm.StartsWith("en");
        }

        public static string Toggle()
        {
            _isEnglish = !_isEnglish;
            return LangCode;
        }

        public static string T(string zh, string en)
        {
            return _isEnglish ? en : zh;
        }

        public static string F(string zhFmt, string enFmt, params object[] args)
        {
            return string.Format(_isEnglish ? enFmt : zhFmt, args);
        }

        public static FontFamily UiFont()
        {
            return new FontFamily(_isEnglish ? "Segoe UI, Microsoft YaHei UI" : "Microsoft YaHei UI");
        }
    }
}
