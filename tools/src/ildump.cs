using System;
using dnlib.DotNet;
using dnlib.DotNet.Emit;

// 用法: ildump.exe <dll> <类名片段> <方法名片段>
class Program
{
    static void Main(string[] args)
    {
        try
        {
            string dllPath = args[0];
            string classPart = args[1];
            string methodPart = args[2];

            var mod = ModuleDefMD.Load(dllPath);
            var sw = new System.IO.StreamWriter(args[3], false, System.Text.Encoding.UTF8);
            sw.WriteLine("模块已加载: " + mod.Name);
            
            int hit = 0;
            foreach (var type in mod.GetTypes())
            {
                if (classPart != "-" && type.Name.String.IndexOf(classPart, StringComparison.Ordinal) < 0) continue;
                foreach (var m in type.Methods)
                {
                    if (m.Name.String.IndexOf(methodPart, StringComparison.Ordinal) < 0) continue;
                    hit++;
                    sw.WriteLine("=== " + type.FullName + "::" + m.Name + " ===");
                    if (!m.HasBody) { sw.WriteLine("(无方法体)"); continue; }
                    foreach (var ins in m.Body.Instructions)
                    {
                        sw.WriteLine("  IL_{0:X4}  {1,-12} {2}", ins.Offset, ins.OpCode, Format(ins.Operand));
                    }
                }
            }
            sw.WriteLine("命中方法数: " + hit); sw.Close();
        }
        catch (Exception e)
        {
            Console.WriteLine("ERROR: " + e.GetType().Name + " / " + e.Message);
        }
    }

    static string Format(object op)
    {
        if (op == null) return "";
        string s = op as string;
        if (s != null) return "\"" + s + "\"";
        IMethod md = op as IMethod;
        if (md != null) return md.FullName;
        IField fd = op as IField;
        if (fd != null) return fd.FullName;
        IType td = op as IType;
        if (td != null) return td.FullName;
        Instruction target = op as Instruction;
        if (target != null) return "IL_" + target.Offset.ToString("X4");
        return op.ToString();
    }
}

