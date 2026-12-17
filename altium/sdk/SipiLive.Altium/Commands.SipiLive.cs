// ============================================================================
// SipiLive komutlari. Sablondaki "Source Code\Commands.cs" icindeki Commands sinifina eklenir.
// Altium'da: sag tik arac cubugu > Customize... > New: Process "SipiLive:StartLive", Caption "SI/PI canli".
// DERLENMEDI VE ALTIUM'DA DENENMEDI.
// ============================================================================
namespace SipiLive
{
    public static partial class Commands
    {
        public static void GetState_StartLive(IServerDocumentView view, ref string parameters, ref bool argEnabled,
                                              ref bool argChecked, ref bool argVisible, ref string argCaption,
                                              ref string argImageFile)                     // DOGRULA: sablondaki imza
        {
            argEnabled = LiveController.Instance == null || !LiveController.Instance.Running;
        }

        public static void GetState_StopLive(IServerDocumentView view, ref string parameters, ref bool argEnabled,
                                             ref bool argChecked, ref bool argVisible, ref string argCaption,
                                             ref string argImageFile)
        {
            argEnabled = LiveController.Instance != null && LiveController.Instance.Running;
        }

        public static void Command_StartLive(IServerDocumentView view, ref string parameters)
        {
            LiveController.Start();
        }

        public static void Command_StopLive(IServerDocumentView view, ref string parameters)
        {
            LiveController.Instance?.Stop();
        }

        public static void Command_ExportNow(IServerDocumentView view, ref string parameters)
        {
            LiveController.Instance?.ExportNow();
        }
    }
}
