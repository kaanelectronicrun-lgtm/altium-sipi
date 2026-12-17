using System;
using System.Globalization;
using System.IO;
using System.Text;

namespace SipiLive.Core
{
    /// <summary>BoardData -> &lt;Kart&gt;.sipi.json. ExportSIPI.pas ile ayni bicim; Python tarafi (sipi.loader) okur.</summary>
    public static class SipiJson
    {
        static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

        public static string FileFor(string pcbPath) => Path.ChangeExtension(pcbPath, ".sipi.json");

        public static string Esc(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            var b = new StringBuilder(s.Length + 8);
            foreach (var c in s)
            {
                switch (c)
                {
                    case '"': b.Append("\\\""); break;
                    case '\\': b.Append("\\\\"); break;
                    case '\n': b.Append("\\n"); break;
                    case '\r': b.Append("\\r"); break;
                    case '\t': b.Append("\\t"); break;
                    default:
                        if (c < 0x20) b.Append("\\u").Append(((int)c).ToString("x4"));
                        else b.Append(c);
                        break;
                }
            }
            return b.ToString();
        }

        static string N(double v) => v.ToString("0.######", Inv);

        public static string Serialize(BoardData b)
        {
            var o = new StringBuilder(1 << 16);
            o.Append("{\n\"format\": \"altium-sipi/1\",\n");
            o.Append("\"source\": \"").Append(Esc(b.Source)).Append("\",\n\"units\": \"mm\",\n");
            o.Append("\"layers\": [\n");
            for (int i = 0; i < b.Layers.Count; i++)
            {
                var l = b.Layers[i];
                o.Append("  {\"id\": \"").Append(Esc(l.Id)).Append("\", \"name\": \"").Append(Esc(l.Name))
                 .Append("\", \"kind\": \"").Append(l.Kind).Append("\", \"copper_mm\": ").Append(N(l.CopperMm))
                 .Append(", \"diel\": ");
                if (l.Diel == null) o.Append("null}");
                else o.Append("{\"name\": \"").Append(Esc(l.Diel.Name)).Append("\", \"material\": \"").Append(Esc(l.Diel.Material))
                      .Append("\", \"type\": \"").Append(l.Diel.Type).Append("\", \"height_mm\": ").Append(N(l.Diel.HeightMm))
                      .Append(", \"er\": ").Append(N(l.Diel.Er)).Append("}}");
                o.Append(i < b.Layers.Count - 1 ? ",\n" : "\n");
            }
            o.Append("],\n\"nets\": [\n");
            for (int i = 0; i < b.Nets.Count; i++)
                o.Append("  {\"name\": \"").Append(Esc(b.Nets[i])).Append(i < b.Nets.Count - 1 ? "\"},\n" : "\"}\n");
            o.Append("],\n\"tracks\": [\n");
            for (int i = 0; i < b.Tracks.Count; i++)
            {
                var t = b.Tracks[i];
                o.Append("  {\"net\": \"").Append(Esc(t.Net)).Append("\", \"layer\": \"").Append(Esc(t.Layer))
                 .Append("\", \"x1\": ").Append(N(t.X1)).Append(", \"y1\": ").Append(N(t.Y1))
                 .Append(", \"x2\": ").Append(N(t.X2)).Append(", \"y2\": ").Append(N(t.Y2))
                 .Append(", \"w\": ").Append(N(t.W)).Append(i < b.Tracks.Count - 1 ? "},\n" : "}\n");
            }
            o.Append("],\n\"arcs\": [\n");
            for (int i = 0; i < b.Arcs.Count; i++)
            {
                var a = b.Arcs[i];
                o.Append("  {\"net\": \"").Append(Esc(a.Net)).Append("\", \"layer\": \"").Append(Esc(a.Layer))
                 .Append("\", \"xc\": ").Append(N(a.Xc)).Append(", \"yc\": ").Append(N(a.Yc))
                 .Append(", \"r\": ").Append(N(a.R)).Append(", \"a0\": ").Append(N(a.A0)).Append(", \"a1\": ").Append(N(a.A1))
                 .Append(", \"w\": ").Append(N(a.W)).Append(i < b.Arcs.Count - 1 ? "},\n" : "}\n");
            }
            o.Append("],\n\"vias\": [\n");
            for (int i = 0; i < b.Vias.Count; i++)
            {
                var v = b.Vias[i];
                o.Append("  {\"net\": \"").Append(Esc(v.Net)).Append("\", \"x\": ").Append(N(v.X)).Append(", \"y\": ").Append(N(v.Y))
                 .Append(", \"hole\": ").Append(N(v.Hole)).Append(", \"d\": ").Append(N(v.D))
                 .Append(", \"from\": \"").Append(Esc(v.From)).Append("\", \"to\": \"").Append(Esc(v.To))
                 .Append(i < b.Vias.Count - 1 ? "\"},\n" : "\"}\n");
            }
            o.Append("]\n}\n");
            return o.ToString();
        }

        /// <summary>Atomik yazim: once .tmp, sonra yer degistirme. Python yarim dosya okumaz.</summary>
        public static string Write(BoardData b, string pcbPath = null)
        {
            var path = FileFor(pcbPath ?? b.Source);
            AtomicFile.WriteAllText(path, Serialize(b));
            return path;
        }
    }

    public static class AtomicFile
    {
        public static void WriteAllText(string path, string text, Encoding enc = null)
        {
            var tmp = path + ".tmp";
            File.WriteAllText(tmp, text, enc ?? new UTF8Encoding(false));
            if (File.Exists(path))
            {
                try { File.Replace(tmp, path, null); return; }
                catch (PlatformNotSupportedException) { File.Delete(path); }
                catch (IOException) { File.Delete(path); }
            }
            File.Move(tmp, path);
        }
    }
}
