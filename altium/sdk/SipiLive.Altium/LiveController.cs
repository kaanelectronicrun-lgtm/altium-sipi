// ============================================================================
// Canli mod: Altium bildirimi ya da zamanlayici -> imza -> sakinlesme -> <Kart>.sipi.json
//            Altium secimi -> <Kart>.sipi.focus.txt (panel "Secili" sekmesi)
//            panel cift tiklama -> <Kart>.sipi.select.txt -> Altium'da secim
// Mantik SipiLive.Core'dadir (Linux'ta derlenip denendi); burasi yalnizca Altium'a baglanir.
// DERLENMEDI VE ALTIUM'DA DENENMEDI.
// ============================================================================
using System;
using System.Diagnostics;
using System.Windows.Forms;
using SipiLive.Core;

namespace SipiLive
{
    public sealed class LiveController
    {
        public static LiveController Instance { get; private set; }
        public bool Running { get; private set; }
        public int IntervalMs { get; set; } = 2000;      // imza yoklama araligi (bildirim gelmezse)
        public long LastExportMs { get; private set; }
        public long LastSignatureMs { get; private set; }

        readonly Timer _timer = new Timer { Interval = 500 };   // UI is parcacigi: Altium API'si guvenle cagrilir
        readonly ChangeTracker _tracker = new ChangeTracker();
        readonly FocusWriter _focus = new FocusWriter();
        readonly SelectBridge _select = new SelectBridge();
        string _pcb;
        DateTime _nextCheck = DateTime.MinValue;

        public static void Start()
        {
            if (Instance == null) Instance = new LiveController();
            Instance.Run();
        }

        LiveController() { _timer.Tick += (s, e) => Tick(); }

        void Run()
        {
            if (Running) return;
            Running = true;
            _pcb = null;
            _timer.Start();
            Tick();
        }

        public void Stop()
        {
            Running = false;
            _timer.Stop();
        }

        public void OnNotification(string kind)
        {
            // Herhangi bir belge bildirimi: kart degismis olabilir. Imza ayniysa aktarma yapilmaz.
            _tracker.MarkDirty();
        }

        public void ExportNow()
        {
            var b = AltiumBoardReader.ReadCurrent();
            if (b == null) return;
            Export(b, BoardSignature.Of(b));
        }

        void Export(BoardData b, ulong sig)
        {
            var sw = Stopwatch.StartNew();
            SipiJson.Write(b);
            LastExportMs = sw.ElapsedMilliseconds;
            _tracker.Exported(sig);
        }

        void Tick()
        {
            if (!Running) return;
            _timer.Stop();
            try
            {
                var pcb = AltiumBoardReader.CurrentPcbPath();
                if (pcb == null) return;
                if (!string.Equals(pcb, _pcb, StringComparison.OrdinalIgnoreCase))
                {
                    _pcb = pcb;
                    _select.Prime(pcb);
                    _tracker.MarkDirty();
                    _nextCheck = DateTime.MinValue;
                }

                var nets = _select.Poll(pcb);                       // panel -> Altium
                if (nets != null && nets.Count > 0) AltiumBoardReader.SelectNets(nets);

                _focus.Update(pcb, AltiumBoardReader.SelectedNets());   // Altium -> panel

                var now = DateTime.Now;
                if (!_tracker.Dirty && now < _nextCheck) return;
                var sw = Stopwatch.StartNew();
                var b = AltiumBoardReader.ReadCurrent();
                if (b == null) return;
                var sig = BoardSignature.Of(b);
                LastSignatureMs = sw.ElapsedMilliseconds;
                if (_tracker.ShouldExport(sig, now)) Export(b, sig);
                // Uyarlanir aralik: okuma + yazma suresi araligin 1/5'ini asarsa araligi uzat (Altium donmasin).
                var cost = LastSignatureMs + LastExportMs;
                var eff = Math.Max(IntervalMs, (int)(5 * cost));
                _nextCheck = now.AddMilliseconds(eff);
            }
            catch (Exception ex)
            {
                Debug.WriteLine("SipiLive: " + ex);              // bir sonraki turda tekrar dener
            }
            finally
            {
                if (Running) _timer.Start();
            }
        }
    }
}
