using System;
using System.Reflection;
using BepInEx;
using UnityEngine;

namespace BD2TokenFix
{
    [BepInPlugin("bd2.tokenfix", "BD2 Token Fix", "1.0.0")]
    public class TokenFixPlugin : BaseUnityPlugin
    {
        private Type _type;
        private FieldInfo _field;
        private int _n;

        private void Update()
        {
            _n++;
            try
            {
                if (_field == null)
                {
                    Assembly asm = null;
                    Assembly[] all = AppDomain.CurrentDomain.GetAssemblies();
                    for (int i = 0; i < all.Length; i++)
                    {
                        if (all[i].GetName().Name == "Assembly-CSharp") { asm = all[i]; break; }
                    }
                    if (asm == null) { if (_n % 300 == 1) Logger.LogWarning("[TokenFix] 还没找到 Assembly-CSharp"); return; }
                    _type = asm.GetType("ὩὣὦὮὡὬὦὮὦὭὢ", false);
                    if (_type == null) { if (_n % 300 == 1) Logger.LogWarning("[TokenFix] 类型没找到"); return; }
                    _field = _type.GetField("ὫὥὢὢὣὪὢὣὣὡὨ", BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static);
                    if (_field == null) { if (_n % 300 == 1) Logger.LogWarning("[TokenFix] 字段没找到"); return; }
                    Logger.LogInfo("[TokenFix] 定位成功: " + _type.Name + "." + _field.Name);
                }
                string cur = _field.GetValue(null) as string;
                if (string.IsNullOrEmpty(cur))
                {
                    string token = "32000001|5063|WINDOWS|KR|" + new string('0', 40) + "|" + DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
                    _field.SetValue(null, token);
                    Logger.LogInfo("[TokenFix] AccessToken 已填充");
                }
            }
            catch (Exception e) { Logger.LogError("[TokenFix] " + e); }
        }
    }
}
