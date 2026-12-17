# SipiLive: Altium SDK (C#) eklentisi iskeleti

DelphiScript canlı modu (`altium/SIPILive.pas`, komut `StartLive`) kartı birkaç saniyede bir yoklar.
Bu klasördeki eklenti aynı işi olay tabanlı yapmak için hazırlandı: Altium bir belge bildirimi
gönderince kart "değişmiş olabilir" diye işaretlenir, imza değişmişse ve kullanıcı durunca
`<Kart>.sipi.json` yeniden yazılır. Seçili net ve panelden seçim aynı köprü dosyalarıyla çalışır,
yani panel (BASLAT.bat) hiçbir değişiklik istemez.

## Durum

| Parça | Ne yapar | Denendi mi |
|---|---|---|
| `SipiLive.Core` | JSON yazıcı (ExportSIPI.pas ile aynı biçim), değişiklik imzası, sakinleşme, seçili net ve panel seçimi dosyaları | Evet. Linux'ta .NET 8 ile derlendi; `SipiLive.Check` 18 kontrolü geçti. Yazdığı JSON'dan Python aynı empedans ve ihlal sonuçlarını üretti. |
| `SipiLive.Altium` | Altium'a bağlanan dosyalar: komutlar, bildirim, PCB okuma, seçim | Hayır. Altium SDK burada yok; derlenmedi, Altium'da çalıştırılmadı. `DOGRULA` işaretli satırlar SDK'daki adlarla karşılaştırılmalı. |

Altium'un yeni C# SDK'sı Altium Developer Center belgelerinde "Closed Beta" olarak geçiyor ve yalnız
seçilmiş erken erişim müşterilerine açık. SDK'ya erişiminiz yoksa DelphiScript canlı modunu kullanın;
aynı işi yoklamayla yapar.

## Gerekenler

- Altium Designer 24 ya da yenisi, lisanslı
- Altium Developer Center kaydı ve Altium Designer SDK erişimi
- .NET SDK 8 (Altium Designer 26.12 ve sonrası için .NET SDK 10), Visual Studio ya da VS Code (C#)

## Kurulum

1. Şablonu kurun ve proje oluşturun (Altium'un System klasörünü kendi sürümünüze göre yazın):

   ```
   dotnet new install Altium.Designer.Extension.Templates
   dotnet new ad-extension -n SipiLive --altium-system-dir "C:\Program Files\Altium\AD25\System"
   ```

   Altium içinden de olur: File > New > Other > Extension, Extension ID `SipiLive`, dil C#.

2. Çekirdeği projeye bağlayın:

   ```
   cd SipiLive
   dotnet add reference <bu klasör>\SipiLive.Core\SipiLive.Core.csproj
   ```

3. `SipiLive.Altium` içindeki dosyaları projenin `Source Code` klasörüne kopyalayın.
   - `LiveController.cs` ve `AltiumBoardReader.cs` olduğu gibi eklenir.
   - `Main.SipiLive.cs` ve `Commands.SipiLive.cs`, şablonun ürettiği `Main.cs` ve `Commands.cs` ile
     birleştirilmeli: şablonda `InitializeCommands` zaten varsa üç `RegisterCommand` satırını oraya
     taşıyın, `ReceiveNotification` geçersiz kılmasını `PluginServerModule` sınıfına ekleyin.
     Şablondaki komut imzaları (`GetState_...`, `Command_...`) bizimkinden farklıysa şablondakini esas alın.

4. Derleyin (`dotnet build` ya da Visual Studio). Altium belgesine göre derleme eklentiyi Altium'a kurar.
   Derleme hataları büyük olasılıkla `DOGRULA` satırlarından gelir: ad alanı, `TObjectSet` kurulumu,
   `BoardIterator_Destroy` imzası, `SelectecObject` erişimi, `Layer2String`. SDK Reference'taki adlarla düzeltin.

5. Altium'da bir araç çubuğuna sağ tıklayın > Customize... > New:
   Process `SipiLive:StartLive`, Caption `SI/PI canlı`. Aynı şekilde `SipiLive:StopLive` ve `SipiLive:ExportNow`.

6. Paneli BASLAT.bat ile açın, PCB'yi açın, `SI/PI canlı` düğmesine basın.

## Çekirdeği denemek (Altium gerekmez)

```
cd SipiLive.Check
dotnet run -- ..\..\..\examples\demo_6L.sipi.json %TEMP%\sipilive_kontrol
```

Çıktının sonunda "Tum kontroller gecti." yazmalı. Aynı kontrol `tests/test_sdk_core.py` içinde de var;
bilgisayarda `dotnet` yoksa o test atlanır.

## Davranış

- Altium bildirimi gelince ya da en geç "aralık" dolunca (varsayılan 2 s) kart okunur ve imzası hesaplanır.
- İmza değişmişse, 0,8 s boyunca aynı kalınca (sürükleme bitince) JSON yazılır. Değişiklik yoksa yazılmaz.
- Okuma + yazma süresi aralığın beşte birini aşarsa aralık kendiliğinden uzar; Altium donmasın diye.
- Her turda seçili netler `<Kart>.sipi.focus.txt` dosyasına yazılır (yalnız değişince); panel "Seçili" sekmesine geçer.
- Paneldeki çift tıklama `<Kart>.sipi.select.txt` ile gelir; eklenti o netin iz, arc ve via'larını seçer.
- Yalnız değişen netleri yazmak yerine kartın tamamı yazılır. Python tarafı önbellekle yalnız değişen kesitleri ve netleri yeniden hesaplar.

Kaynak: Altium Developer Center, Altium Designer SDK Quick Start Guide ve IServerModule (ReceiveNotification) belgeleri.
