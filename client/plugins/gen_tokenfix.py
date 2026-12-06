import re, os

SRC = r'D:\Work\Unity\UnitySandbox2022\Assets\Scripts\ILSpy\ὩὣὦὮὡὬὦὮὦὭὢ.cs'
OUT = r'D:\BD2SelfHost\client\plugins\BD2TokenFix.cs'

src = open(SRC, encoding='utf-8').read()

# 类名
mc = re.search(r'^public\s+static\s+class\s+(\S+)', src, re.M)
cls = mc.group(1)

# 调用点：... , X, serverConnectInfo);  → 第 4 个参数就是 token 静态字段
call = re.search(r'\(([^()]*),\s*([^,()]+),\s*serverConnectInfo\)\s*;', src)
field = call.group(2).strip() if call else None
assert field, '没能从调用点提取 token 字段'

# 确认它是 static string 字段
assert re.search(r'public\s+static\s+string\s+' + re.escape(field), src), '不是 public static string 字段'

print('class =', cls)
print('field =', field)

code = '''using System;
using System.Linq;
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
        private int _tick;

        private void Update()
        {
            if (++_tick % 10 != 0) return;
            try
            {
                if (_field == null)
                {
                    var asm = AppDomain.CurrentDomain.GetAssemblies()
                        .FirstOrDefault(a => a.GetName().Name == "Assembly-CSharp");
                    if (asm == null) return;
                    _type = asm.GetType("%(cls)s", false);
                    if (_type == null) return;
                    _field = _type.GetField("%(field)s",
                        BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static);
                    if (_field == null) return;
                    Logger.LogInfo("[TokenFix] 找到 AccessToken 静态字段");
                }

                var cur = _field.GetValue(null) as string;
                if (string.IsNullOrEmpty(cur))
                {
                    var token = "32000001|5063|WINDOWS|KR|" + new string('0', 40) + "|"
                                + DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
                    _field.SetValue(null, token);
                    Logger.LogInfo("[TokenFix] AccessToken 已填充");
                }
            }
            catch (Exception e)
            {
                Logger.LogError("[TokenFix] " + e);
            }
        }
    }
}
''' % {'cls': cls, 'field': field}

os.makedirs(os.path.dirname(OUT), exist_ok=True)
open(OUT, 'w', encoding='utf-8').write(code)
print('written', OUT, len(code), 'chars')
