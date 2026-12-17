// ============================================================================
// SipiLive Altium eklentisi: komut kaydi ve Altium bildirimleri.
//
// Bu dosya, "dotnet new ad-extension -n SipiLive" ile uretilen projenin "Source Code\Main.cs"
// dosyasina eklenecek parcalari gosterir. Sablonun urettigi sinif adi PluginServerModule'dur
// (Altium Developer Center, Altium Designer SDK Quick Start Guide).
//
// DERLENMEDI VE ALTIUM'DA DENENMEDI. "DOGRULA" isaretli satirlar, kurulu SDK surumundeki
// adlarla karsilastirilmalidir (SDK Reference > API conventions).
// ============================================================================
namespace SipiLive
{
    public partial class PluginServerModule
    {
        // Sablondaki InitializeCommands icine bu uc satiri ekleyin (sablondaki ShowNets ornegi gibi).
        protected override void InitializeCommands()
        {
            base.InitializeCommands();
            ((CommandLauncher)CommandLauncher).RegisterCommand("StartLive", Commands.Command_StartLive, Commands.GetState_StartLive);
            ((CommandLauncher)CommandLauncher).RegisterCommand("StopLive", Commands.Command_StopLive, Commands.GetState_StopLive);
            ((CommandLauncher)CommandLauncher).RegisterCommand("ExportNow", Commands.Command_ExportNow, Commands.GetState_StopLive);
        }

        // Altium her sunucu modulune sistem bildirimlerini gonderir (IServerModule.ReceiveNotification).
        // Belge degisikligi bildirimi geldiginde kart "kirli" isaretlenir; LiveController bir sonraki
        // turda imzayi hesaplar ve gerekiyorsa disa aktarir. Bildirim gelmese bile zamanlayici yedek
        // olarak her aralikta imzaya bakar, yani bildirim turleri yanlis eslense de canli mod calisir.
        public override void ReceiveNotification(INotification notification)    // DOGRULA: imza ve tur adi
        {
            base.ReceiveNotification(notification);
            LiveController.Instance?.OnNotification(notification?.GetType().Name ?? "");
        }
    }
}
