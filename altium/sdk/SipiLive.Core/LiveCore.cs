using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;

namespace SipiLive.Core
{
    /// <summary>Kart geometrisi + stackup imzasi. Degisiklik yoksa disa aktarma yapilmaz.</summary>
    public static class BoardSignature
    {
        public static ulong Of(BoardData b)
        {
            // FNV-1a 64; geometri ve stackup alanlari, sirali. Ayni kart -> ayni imza.
            ulong h = 1469598103934665603UL;
            void Add(string s) { foreach (var c in s ?? "") { h ^= c; h *= 1099511628211UL; } h ^= 0xFF; h *= 1099511628211UL; }
            void D(double v) => Add(v.ToString("R", CultureInfo.InvariantCulture));
            foreach (var l in b.Layers) { Add(l.Id); Add(l.Kind); D(l.CopperMm); if (l.Diel != null) { D(l.Diel.HeightMm); D(l.Diel.Er); } }
            foreach (var t in b.Tracks) { Add(t.Net); Add(t.Layer); D(t.X1); D(t.Y1); D(t.X2); D(t.Y2); D(t.W); }
            foreach (var a in b.Arcs) { Add(a.Net); Add(a.Layer); D(a.Xc); D(a.Yc); D(a.R); D(a.A0); D(a.A1); D(a.W); }
            foreach (var v in b.Vias) { Add(v.Net); Add(v.From); Add(v.To); D(v.X); D(v.Y); D(v.Hole); D(v.D); }
            return h;
        }
    }

    /// <summary>Degisiklik -> sakinlesme (debounce) -> disa aktarma karari. Zaman disaridan verilir (test edilebilir).</summary>
    public sealed class ChangeTracker
    {
        public TimeSpan Quiet { get; set; } = TimeSpan.FromMilliseconds(800);
        ulong _exported; bool _hasExported; ulong _pending; DateTime _pendingSince;
        bool _dirty = true;

        /// <summary>Altium bildirimi (belge degisti) geldiginde cagrilir.</summary>
        public void MarkDirty() => _dirty = true;
        public bool Dirty => _dirty;

        /// <summary>Imza hesaplandi; true donerse simdi disa aktar.</summary>
        public bool ShouldExport(ulong signature, DateTime now)
        {
            if (_hasExported && signature == _exported) { _dirty = false; _pending = 0; return false; }
            if (signature != _pending) { _pending = signature; _pendingSince = now; return !_hasExported; }
            return now - _pendingSince >= Quiet;
        }

        public void Exported(ulong signature) { _exported = signature; _hasExported = true; _pending = 0; _dirty = false; }
    }

    /// <summary>Altium -> panel: secili netler (&lt;Kart&gt;.sipi.focus.txt). Ilk satir sira no, sonra netler.</summary>
    public sealed class FocusWriter
    {
        string _last; long _seq = DateTime.UtcNow.Ticks / 10000;
        public static string FileFor(string pcbPath) => Path.ChangeExtension(pcbPath, ".sipi.focus.txt");

        public bool Update(string pcbPath, IEnumerable<string> nets)
        {
            var list = nets.Where(n => !string.IsNullOrEmpty(n)).Distinct().OrderBy(n => n, StringComparer.Ordinal).ToList();
            var key = string.Join("\n", list);
            if (key == _last) return false;
            _last = key;
            _seq++;
            var sb = new StringBuilder().Append(_seq.ToString(CultureInfo.InvariantCulture)).Append("\r\n");
            foreach (var n in list) sb.Append(n).Append("\r\n");
            AtomicFile.WriteAllText(FileFor(pcbPath), sb.ToString(), Encoding.Default);   // panel ANSI okur
            return true;
        }
    }

    /// <summary>Panel -> Altium: paneldeki cift tiklama (&lt;Kart&gt;.sipi.select.txt). Yeni sira no gelince netleri dondurur.</summary>
    public sealed class SelectBridge
    {
        string _lastSeq;
        public static string FileFor(string pcbPath) => Path.ChangeExtension(pcbPath, ".sipi.select.txt");

        /// <summary>Baslangicta mevcut istegi "goruldu" say (eski secimi uygulama).</summary>
        public void Prime(string pcbPath) { var r = Read(pcbPath); _lastSeq = r?.Item1; }

        public IList<string> Poll(string pcbPath)
        {
            var r = Read(pcbPath);
            if (r == null || r.Item1 == _lastSeq) return null;
            _lastSeq = r.Item1;
            return r.Item2;
        }

        static Tuple<string, IList<string>> Read(string pcbPath)
        {
            var f = FileFor(pcbPath);
            if (!File.Exists(f)) return null;
            string[] lines;
            try { lines = File.ReadAllLines(f, Encoding.Default); } catch (IOException) { return null; }
            if (lines.Length == 0) return null;
            return Tuple.Create(lines[0].Trim(), (IList<string>)lines.Skip(1).Select(s => s.Trim()).Where(s => s.Length > 0).ToList());
        }
    }
}
