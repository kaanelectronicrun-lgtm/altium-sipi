// ============================================================================
// Altium PCB API -> SipiLive.Core.BoardData. ExportSIPI.pas ile ayni alanlar ve filtreler.
//
// DERLENMEDI VE ALTIUM'DA DENENMEDI. PCB API adlari DelphiScript'teki adlardan (IPCB_Board,
// BoardIterator_Create, LayerStack_V7, SelectecObject...) uyarlandi. C# SDK'da ad alani ve
// yazimlari farkli olabilir: "DOGRULA" isaretli her satiri SDK Reference ile karsilastirin.
// ============================================================================
using System.Collections.Generic;
using SipiLive.Core;
// using PCB;      // DOGRULA: PCB arayuzlerinin ad alani
// using EDP;      // DOGRULA: birim donusumu (CoordToMMs) ve katman yardimcilari

namespace SipiLive
{
    public static class AltiumBoardReader
    {
        static IPCB_Board Board() => PCBServer.GetCurrentPCBBoard();          // DOGRULA

        public static string CurrentPcbPath() => Board()?.FileName;

        static double MM(int coord) => coord / 10000.0 * 0.0254;           // 1 mil = 10000 iç birim (DelphiScript CoordToMMs ile ayni)

        public static BoardData ReadCurrent()
        {
            var B = Board();
            if (B == null) return null;
            var d = new BoardData { Source = B.FileName };
            int x0 = B.XOrigin, y0 = B.YOrigin;

            var stack = B.LayerStack_V7;                                       // DOGRULA
            for (var l = stack.FirstLayer; l != null; l = stack.NextLayer(l))
            {
                var id = l.LayerID;
                var ld = new LayerData
                {
                    Id = Layer2String(id), Name = l.Name, CopperMm = MM(l.CopperThickness),
                    Kind = (id >= TV6_Layer.eInternalPlane1 && id <= TV6_Layer.eInternalPlane16) ? "plane" : "signal",   // DOGRULA
                };
                if (stack.NextLayer(l) != null)
                {
                    var de = l.Dielectric;
                    ld.Diel = new DielectricData
                    {
                        Name = de.Name, Material = de.DielectricMaterial, HeightMm = MM(de.DielectricHeight), Er = de.DielectricConstant,
                        Type = de.DielectricType == TDielectricType.eCore ? "core" : de.DielectricType == TDielectricType.ePrePreg ? "prepreg" : "",
                    };
                }
                d.Layers.Add(ld);
            }

            foreach (IPCB_Net n in Iterate(B, TObjectId.eNetObject)) d.Nets.Add(n.Name);
            foreach (IPCB_Track t in Iterate(B, TObjectId.eTrackObject))
                if (!t.InPolygon && !t.IsKeepout)
                    d.Tracks.Add(new TrackData { Net = t.Net?.Name ?? "", Layer = Layer2String(t.Layer),
                        X1 = MM(t.x1 - x0), Y1 = MM(t.y1 - y0), X2 = MM(t.x2 - x0), Y2 = MM(t.y2 - y0), W = MM(t.Width) });
            foreach (IPCB_Arc a in Iterate(B, TObjectId.eArcObject))
                if (!a.InPolygon && !a.IsKeepout)
                    d.Arcs.Add(new ArcData { Net = a.Net?.Name ?? "", Layer = Layer2String(a.Layer),
                        Xc = MM(a.XCenter - x0), Yc = MM(a.YCenter - y0), R = MM(a.Radius), A0 = a.StartAngle, A1 = a.EndAngle, W = MM(a.LineWidth) });
            foreach (IPCB_Via v in Iterate(B, TObjectId.eViaObject))
                d.Vias.Add(new ViaData { Net = v.Net?.Name ?? "", X = MM(v.x - x0), Y = MM(v.y - y0), Hole = MM(v.HoleSize), D = MM(v.Size),
                    From = Layer2String(v.LowLayer), To = Layer2String(v.HighLayer) });
            return d;
        }

        static IEnumerable<object> Iterate(IPCB_Board b, TObjectId kind)
        {
            var it = b.BoardIterator_Create();                                  // DOGRULA
            it.AddFilter_ObjectSet(new TObjectSet(kind));                       // DOGRULA: kume olusturma
            it.AddFilter_LayerSet(PCBConstant.V6AllLayersSet);                  // DOGRULA
            it.AddFilter_Method(TIterationMethod.eProcessAll);
            try
            {
                for (var p = it.FirstPCBObject(); p != null; p = it.NextPCBObject()) yield return p;
            }
            finally { b.BoardIterator_Destroy(ref it); }                        // DOGRULA: ref ya da degil
        }

        static string Layer2String(TV6_Layer l) => EDP.Utils.Layer2String(l); // DOGRULA

        public static List<string> SelectedNets()
        {
            var B = Board();
            var r = new List<string>();
            if (B == null) return r;
            int n = System.Math.Min(B.SelectecObjectCount, 500);              // Altium'un yazimi: "Selectec"
            for (int i = 0; i < n; i++)
            {
                var p = B.SelectecObject[i];                                    // DOGRULA: indeksleyici ya da metot
                if (p == null) continue;
                if (p.ObjectId == TObjectId.eNetObject) r.Add(((IPCB_Net)p).Name);
                else if (p.InNet) r.Add(p.Net.Name);
            }
            return r;
        }

        /// <summary>Paneldeki cift tiklama: netin iz, arc ve via'larini sec, onlara yakinlastir.
        /// SIPIListener.pas'taki SelectNets ile ayni is.</summary>
        public static void SelectNets(IList<string> nets)
        {
            var B = Board();
            if (B == null) return;
            var set = new HashSet<string>(nets);
            B.NewUndo();                                                        // DOGRULA (gerekli degilse kaldirin)
            foreach (object o in Iterate(B, TObjectId.eTrackObject)) Sel((IPCB_Primitive)o, set);
            foreach (object o in Iterate(B, TObjectId.eArcObject)) Sel((IPCB_Primitive)o, set);
            foreach (object o in Iterate(B, TObjectId.eViaObject)) Sel((IPCB_Primitive)o, set);
            Client.SendMessage("PCB:Zoom", "Action=Selected", 255, Client.CurrentView);   // DOGRULA
        }

        static void Sel(IPCB_Primitive p, HashSet<string> set)
        {
            p.Selected = p.InNet && set.Contains(p.Net.Name);
        }
    }
}
