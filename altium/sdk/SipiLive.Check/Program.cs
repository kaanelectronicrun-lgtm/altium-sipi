using System.Text.Json;
using SipiLive.Core;

// Kullanim: SipiLive.Check <ornek.sipi.json> <cikti klasoru>
// 1) Ornek karti BoardData'ya okur, SipiJson ile <cikti>/Kontrol.sipi.json olarak yazar (Python ayni karti okumali).
// 2) Imza, debounce, odak ve secim koprusu davranisini dener. Hata varsa 1 ile cikar.
int fails = 0;
void Check(bool ok, string what) { Console.WriteLine((ok ? "OK   " : "HATA ") + what); if (!ok) fails++; }

var src = args[0];
var outDir = Directory.CreateDirectory(args[1]).FullName;
using var doc = JsonDocument.Parse(File.ReadAllText(src));
var r = doc.RootElement;
double D(JsonElement e, string k) => e.GetProperty(k).GetDouble();
string S(JsonElement e, string k) => e.TryGetProperty(k, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : "";

var pcb = Path.Combine(outDir, "Kontrol.PcbDoc");
var b = new BoardData { Source = pcb };
foreach (var l in r.GetProperty("layers").EnumerateArray())
{
    var ld = new LayerData { Id = S(l, "id"), Name = S(l, "name"), Kind = S(l, "kind"), CopperMm = D(l, "copper_mm") };
    var d = l.GetProperty("diel");
    if (d.ValueKind == JsonValueKind.Object)
        ld.Diel = new DielectricData { Name = S(d, "name"), Material = S(d, "material"), Type = S(d, "type"), HeightMm = D(d, "height_mm"), Er = D(d, "er") };
    b.Layers.Add(ld);
}
foreach (var n in r.GetProperty("nets").EnumerateArray()) b.Nets.Add(S(n, "name"));
foreach (var t in r.GetProperty("tracks").EnumerateArray())
    b.Tracks.Add(new TrackData { Net = S(t, "net"), Layer = S(t, "layer"), X1 = D(t, "x1"), Y1 = D(t, "y1"), X2 = D(t, "x2"), Y2 = D(t, "y2"), W = D(t, "w") });
if (r.TryGetProperty("arcs", out var arcs))
    foreach (var a in arcs.EnumerateArray())
        b.Arcs.Add(new ArcData { Net = S(a, "net"), Layer = S(a, "layer"), Xc = D(a, "xc"), Yc = D(a, "yc"), R = D(a, "r"), A0 = D(a, "a0"), A1 = D(a, "a1"), W = D(a, "w") });
foreach (var v in r.GetProperty("vias").EnumerateArray())
    b.Vias.Add(new ViaData { Net = S(v, "net"), X = D(v, "x"), Y = D(v, "y"), Hole = D(v, "hole"), D = D(v, "d"), From = S(v, "from"), To = S(v, "to") });

var path = SipiJson.Write(b);
Check(Path.GetFileName(path) == "Kontrol.sipi.json", "dosya adi " + Path.GetFileName(path));
using (var back = JsonDocument.Parse(File.ReadAllText(path)))
    Check(back.RootElement.GetProperty("tracks").GetArrayLength() == b.Tracks.Count, $"JSON gecerli, {b.Tracks.Count} iz");
Check(!File.Exists(path + ".tmp"), "gecici dosya kalmadi");
SipiJson.Write(b);   // ustune yazma
Check(File.Exists(path), "ustune atomik yazim");
Check(SipiJson.Esc("a\"b\\c") == "a\\\"b\\\\c", "kacis karakterleri");

var sig = BoardSignature.Of(b);
Check(sig == BoardSignature.Of(b), "imza kararli");
b.Tracks[0].W += 0.01;
var sig2 = BoardSignature.Of(b);
Check(sig2 != sig, "iz genisligi degisince imza degisir");
b.Tracks[0].W -= 0.01;

var ct = new ChangeTracker { Quiet = TimeSpan.FromMilliseconds(800) };
var t0 = new DateTime(2026, 1, 1);
Check(ct.ShouldExport(sig, t0), "ilk turda disa aktar");
ct.Exported(sig);
Check(!ct.ShouldExport(sig, t0.AddSeconds(1)), "degisiklik yoksa aktarma yok");
Check(!ct.ShouldExport(sig2, t0.AddSeconds(2)), "degisiklik basladi: bekle");
Check(!ct.ShouldExport(sig2, t0.AddSeconds(2.5)), "sakinlesme dolmadi: bekle");
Check(ct.ShouldExport(sig2, t0.AddSeconds(3)), "sakinlesme doldu: aktar");

var fw = new FocusWriter();
Check(fw.Update(pcb, new[] { "SPI_MOSI", "CLK_25M", "CLK_25M" }), "odak yazildi");
Check(!fw.Update(pcb, new[] { "CLK_25M", "SPI_MOSI" }), "ayni secim tekrar yazilmaz");
var fl = File.ReadAllLines(FocusWriter.FileFor(pcb));
Check(fl.Length == 3 && fl[1] == "CLK_25M" && fl[2] == "SPI_MOSI", "odak dosyasi: sira + sirali netler");

var sb = new SelectBridge();
File.WriteAllText(SelectBridge.FileFor(pcb), "100\r\nOLD\r\n");
sb.Prime(pcb);
Check(sb.Poll(pcb) == null, "eski secim uygulanmaz");
File.WriteAllText(SelectBridge.FileFor(pcb), "101\r\nDDR_DQ0\r\nDDR_DQ1\r\n");
var sel = sb.Poll(pcb);
Check(sel != null && sel.Count == 2 && sel[0] == "DDR_DQ0", "yeni secim okunur");
Check(sb.Poll(pcb) == null, "ayni istek bir kez");

Console.WriteLine(fails == 0 ? "Tum kontroller gecti." : $"{fails} kontrol basarisiz.");
return fails == 0 ? 0 : 1;
