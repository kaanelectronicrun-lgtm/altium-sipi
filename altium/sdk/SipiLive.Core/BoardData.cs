using System.Collections.Generic;

namespace SipiLive.Core
{
    /// <summary>Altium kartindan okunan, SI/PI icin gereken veri. Birimler mm, acilar derece.
    /// ExportSIPI.pas ile ayni alanlar ("altium-sipi/1" bicimi).</summary>
    public sealed class BoardData
    {
        public string Source = "";
        public List<LayerData> Layers = new List<LayerData>();
        public List<string> Nets = new List<string>();
        public List<TrackData> Tracks = new List<TrackData>();
        public List<ArcData> Arcs = new List<ArcData>();
        public List<ViaData> Vias = new List<ViaData>();
    }

    public sealed class LayerData
    {
        public string Id = "", Name = "", Kind = "signal";   // kind: signal | plane
        public double CopperMm;
        public DielectricData Diel;                           // bu bakirin ALTINDAKI dielektrik; son katmanda null
    }

    public sealed class DielectricData
    {
        public string Name = "", Material = "", Type = "";    // type: core | prepreg | ""
        public double HeightMm, Er;
    }

    public sealed class TrackData { public string Net = "", Layer = ""; public double X1, Y1, X2, Y2, W; }
    public sealed class ArcData { public string Net = "", Layer = ""; public double Xc, Yc, R, A0, A1, W; }
    public sealed class ViaData { public string Net = "", From = "", To = ""; public double X, Y, Hole, D; }
}
