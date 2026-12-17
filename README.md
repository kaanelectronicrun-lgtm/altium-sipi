<img src="SI-PI.png" width="96" alt="SI-PI Panel logosu">

# altium-sipi

Altium Designer kartları için SI/PI analiz sisteminin ilk sürümü. Sıfırdan
elektromanyetik çözücü yazılmadı: 2D kesitler için küçük bir sonlu farklar
alan çözücüsü, kanal modeli için scikit-rf, 3D doğrulama için openEMS kullanılıyor.

[Üçüncü taraf yazılımlar, lisanslar ve kaynaklar](THIRD_PARTY_NOTICES.md)

## Kullanım kılavuzu — Windows

**[ZIP indir](https://github.com/kaanelectronicrun-lgtm/altium-sipi/archive/refs/heads/main.zip)** · [Detaylı Windows kurulumu](KURULUM_WINDOWS.md) · [İsteğe bağlı EM araçları](KURULUM_EMTOOLS.md)

### 1. Önce örneğe bak (kurulum ve Altium gerekmez)

ZIP'e sağ tıkla → **Tümünü ayıkla**. İçindeki `altium-sipi-main` klasöründe
`examples\demo_6L_sipi\report.html` dosyasını tarayıcıda aç. Bu, altı katmanlı
örnek kartın hazır raporudur; kendi kartının sonucu değildir.

### 2. Paneli kur

1. Klasörü yazma iznin olan kalıcı bir konuma taşı. Kurulumdan sonra klasörü
   taşırsan masaüstü kısayolu eski konumu gösterir.
2. İnternet bağlantısı varken **KUR.bat** dosyasına çift tıkla. Python 3.10+
   aranır; yoksa kurulum `winget` üzerinden Python 3.12 yüklemeyi dener.
3. **KURULUM TAMAM** yazısını bekle. Masaüstündeki **SI-PI Panel** ile aç.
   Denemek için `examples` klasörünü **BASLAT.bat** üzerine sürükleyebilirsin.

Örnek analizi kendin çalıştırmak için `KUR.bat` ile aynı klasörde PowerShell aç:

```powershell
.\.venv\Scripts\sipi.exe analyze examples\demo_6L.sipi.json --rules examples\rules.json --out deneme
Start-Process .\deneme\report.html
```

### 3. Kendi kartını analiz et

1. Altium Designer'da bir **Script Project** oluştur. **Add Existing to Project**
   ile `altium\ExportSIPI.pas` dosyasını ekle.
2. Kaydedilmiş `.PcbDoc` dosyanı aç. **File → Run Script → ExportSIPI.pas → ExportSIPI**
   seç. Kartın yanında `KartAdi.sipi.json` oluştuğunu kontrol et.
3. Kartın bulunduğu klasörü **BASLAT.bat** üzerine sürükle. Panelde **Netler**
   ve **İhlaller** sekmelerini incele. Elle çalışırken her değişiklikten sonra
   `ExportSIPI`'yi tekrar çalıştır.
4. Otomatik güncelleme ve panelden Altium'da net seçmek için
   [Windows kılavuzunun 5. adımındaki](KURULUM_WINDOWS.md) `SIPIListener`
   ve `SIPILive` betiklerini aynı Script Project'e ekle, `StartLive` çalıştır.

![Panelde örnek ihlaller](docs/overlay_ihlaller.png)

### Sorun giderme

| Belirti | Çözüm |
| --- | --- |
| `NETSDK1045` | `dotnet` varsa C# testi de çalışır. [.NET 8 SDK](https://dotnet.microsoft.com/download/dotnet/8.0) kur (yalnızca Runtime yeterli değil). Yeni terminalde `dotnet --list-sdks` ile `8.0.x` satırını kontrol et ve `KUR.bat` dosyasını yeniden çalıştır. |
| `test_bridge_roundtrip_ansi_crlf` ve `cp1254` hatası | Türkçe Windows'ta Python UTF-8 modu zorlanıyorsa PowerShell'de `$env:PYTHONUTF8='0'; .\KUR.bat` çalıştır. Ayar yalnızca bu oturumu etkiler. |
| FasterCap, FastHenry2 veya ngspice bulunamadı | Temel panel için gerekmez. Çapraz kontrol için `KUR_EMTOOLS.bat` kullan. |
| Panel boş | Seçilen klasörde `.sipi.json` bulunduğunu kontrol et. Panel doğrudan `.PcbDoc` okumaz. |
| Kurulum durdu veya panel açılmadı | Kurulum için `kurulum.log`, panel için `%LOCALAPPDATA%\altium-sipi\sipi.log` dosyasına bak. Hata bildirirken kişisel yolları ve kart bilgilerini gizle. |

`sipi analyze` KiCad kartlarını (`.kicad_pcb`) da kabul eder; bunun için
kicad-sipi paketinin kurulu olması gerekir. Kurulu değilse komut bunu söyleyip durur.

## Mimari

```
Altium Designer (PcbDoc, stackup, routing)
   │  altium/ExportSIPI.pas  (DelphiScript, tek tık)
   │  altium/SIPILive.pas    (canlı mod: değişince kendiliğinden yazar, seçili neti bildirir)
   │  altium/sdk/            (aynı işin Altium SDK C# eklentisi iskeleti, olay tabanlı)
   ▼
KartAdi.sipi.json  ── altium-sipi/1 biçimi, mm
   │  sipi/loader.py
   ▼
Ortak PCB veri modeli (sipi/model.py: Stackup, Net, Track, Arc, Via, Rules)
   │  sipi/controller.py: iş listesi · önbellek · zamanlayıcı · artımlı analiz
   ├─► sipi/solvers/fd2d.py      2D alan çözücü: Z0, εeff, Zdiff, NEXT/FEXT
   ├─► sipi/solvers/analytic.py  Hammerstad-Jensen / Cohn hızlı tahmin
   ├─► sipi/solvers/channel.py   scikit-rf: kayıplı hat, Touchstone, TDR
   └─► sipi/solvers/openems_adapter.py  openEMS 3D doğrulama betiği
   ▼
Sonuç motoru: results.json · touchstone/*.s2p · report.html · DRC ihlalleri
   │
   ├─ sipi overlay (PySide6: Altium'un üstünde duran saydam panel)
   │     ├─ çift tık ─► KartAdi.sipi.select.txt ─► altium/SIPIListener.pas
   │     │                                         (Altium'da neti seçer, yakınlaştırır)
   │     └─ Altium'da seçim ─► KartAdi.sipi.focus.txt ─► panel "Seçili" sekmesi
   ├─ sipi watch  (watchdog: JSON değişince yeniden analiz)
   └─ sipi serve  (FastAPI: panel / Altium eklentisi için HTTP API)
```

## Saydam panel (Altium'un üstünde)

`sipi overlay C:\Projeler\Kartim` çerçevesiz, yarı saydam ve her zaman üstte
duran küçük bir pencere açar. Klasörü izler: Altium'da ExportSIPI'yi her
çalıştırdığında analiz yenilenir ve panel kendiliğinden güncellenir.

- **Sekmeler:** İhlaller, Netler (Z0, hedef, 5 GHz kaybı, gecikme), Çiftler
  (Zdiff, boy farkı), Crosstalk (NEXT/FEXT, aralık, paralel boy). Kural dışı
  satırlar kırmızı.
- **Altium'da göster:** bir ihlale ya da satıra çift tıkla. Net adı panoya
  kopyalanır ve PcbDoc'un yanına `KartAdi.sipi.select.txt` yazılır.
  Altium'da çalışan `SIPIListener.pas` bu dosyayı yarım saniyede bir okur,
  netin iz, arc, via ve padlerini seçer ve ekranı onlara yakınlaştırır.
  Dinleyici açık değilse `SelectNetFromBridge` prosedürünü bir kısayola
  bağlayıp aynı işi elle tetikleyebilirsin.
- **Saydamlık:** başlıktaki kaydırıcı (yüzde 20 ile 100 arası, hatırlanır).
- **Taşıma:** başlık çubuğundan sürükle; konum kapanınca kaydedilir.
- **Arkaya geçir:** tıklamalar panelin içinden Altium'a geçer, panel sadece
  bilgi gösterir. Geri almak için sistem tepsisindeki SI/PI simgesi ya da
  **Ctrl+Alt+S**.

Panel ayrı bir Windows penceresidir, Altium'un içine gömülmez. Altium tam
ekranken üstte kalır; Altium küçültülünce panel de görünür kalır (tepsi
menüsünden gizlenebilir).

**Panel kapanmıyorsa:** "Arkaya geçir" açıkken panelin üstünde **Geri al** ve **x** düğmeli ince
bir şerit kalır. Ayrıca Ctrl+Alt+S, tepsi simgesine sol tık ya da tepsi menüsünde **Kapat**.
Ayrıntı KURULUM_WINDOWS.md'de.

## Canlı mod (Altium açıkken anında analiz)

`altium/SIPILive.pas` içindeki `StartLive` tek komutla dışa aktarır, köprüyü açar ve kartı yoklar:
kart değişip sen durunca JSON yeniden yazılır, panel saniyeler içinde güncellenir. Altium'da seçilen
net panelde **Seçili** sekmesinde açılır (empedans, crosstalk, TDR, göz, via). Aralık ayarlanabilir
ve okuma süresi uzarsa kendiliğinden büyür. DelphiScript'te PCB olayı olmadığı için yoklama yapılır.

Olay tabanlı sürüm `altium/sdk/` altında: Altium SDK (C#) eklenti iskeleti. Altium'a bağlı olmayan
çekirdeği (JSON yazıcı, imza, köprüler) .NET 8 ile derlendi ve denendi; Altium'a bağlanan kısım
SDK burada olmadığı için derlenmedi. Ayrıntı `altium/sdk/README.md`.

Altium tarafı (SIPILive.pas, SIPIListener.pas, SDK eklentisi) henüz gerçek Altium'da denenmedi.

## Analiz tipleri

| Anahtar | Ne yapar | Canlı modda |
|---|---|---|
| `si` | Empedans, diferansiyel çift, crosstalk, TDR, S-parametre | evet |
| `via` | Via geçişleri, analitik pi modeli (5 GHz'e kadar) | evet |
| `eye` | Göz diyagramı (PRBS7, netin S-parametresi ile kayıplar dahil) | hayır |
| `pdn` | PDN empedans profili ve hedef (`pdn.json`) | evet |
| `emc` | EMC ön kontrolü (kural tabanlı, ölçüm değil) | evet |
| `circuit` | Devre analizi: göz, TDR, crosstalk, PDN, overshoot. Motor ngspice ya da numpy | hayır |
| `parasitic` | FasterCap, FastHenry2 | istenince |
| `fullwave` | openEMS | istenince, varsayılan kapalı |

Seçim panelin **Analiz** menüsünden ya da `--analyses si,pdn,circuit` ile yapılır. Devre analizi
motoru menüden ya da `--engine auto|ngspice|numpy` ile seçilir; ngspice kurulu değilse panel bunu
gösterir ve numpy ile devam eder. Örnek kartta iki motorun farkı: TDR en fazla 0,44 Ω, overshoot
en fazla 0,3 puan, crosstalk 0,2 mV içinde, PDN 3,4e-6 bağıl.

IR drop yapılmıyor: Altium dışa aktarımı düzlem şekillerini (polygon, split) yazmıyor.

## Listedeki araçların kontrolü (17 Aralık 2026)

| Araç | Durum | Bu sistemdeki yeri |
|---|---|---|
| kisi | Var, GPL-3.0, Rust/WASM, Node CLI'si var. **Yalnızca KiCad dosyası** (`.kicad_pcb`) okuyor. | Ana motor değil. Altium kartını KiCad'e içe aktarıp çapraz kontrol için kullanılabilir. |
| openEMS | Var. Windows zip'i var; Python modülleri yalnızca bazı Python sürümleri için hazır wheel olarak geliyor. | 3D doğrulama (via, konnektör). Her değişiklikte değil. |
| scikit-rf | Var, `pip install scikit-rf`. | Kanal modeli, Touchstone, TDR. Kullanılıyor. |
| "Altium Scripting Reference" | Bir repo değil, Altium'un belgesi. Örnek betikler: `altium-designer-addons/scripts-libraries`. | DelphiScript köprüsü bu API ile yazıldı. |
| js_2d_fields | Var, GPL-3.0, tarayıcıda çalışan WASM çözücü. Belgelenmiş komut satırı veya Python arayüzü yok. | Otomasyona uygun değil. Yerine `sipi/solvers/fd2d.py` yazıldı; js_2d_fields elle çapraz kontrol için kalabilir. |
| FastAPI | Var. | `sipi serve` |
| PySide | Eski "PySide" Qt4 içindir; güncel olanı **PySide6**. | `sipi overlay` saydam paneli PySide6 ile yazıldı. |
| watchdog | Var. | `sipi watch` |

## Altium veri yolu seçimi

**Seçilen: DelphiScript ile doğrudan JSON dışa aktarımı** (`altium/ExportSIPI.pas`).

- Stackup değerleri (dielektrik kalınlığı, Dk, bakır kalınlığı) doğrudan Altium'un
  Layer Stack API'sinden geliyor, ara biçim tahmini yok.
- Derleme, eklenti kaydı veya ek lisans gerektirmiyor. Altium içinden tek tıkla çalışıyor.
- watchdog ile birleşince "kaydet → dışa aktar → rapor güncellenir" döngüsü kuruluyor.

Değerlendirilen diğer yollar:

- **IPC-2581**: Altium rev A/B olarak dışa aktarıyor; netler ve bakır görüntüsü kesin
  var. Belgede stackup bilgisinin olduğu yazıyor ama Dk/Df alanlarını doğrulayamadım.
  Dosya tabanlı ve sürüm kontrolüne uygun olduğu için ikinci aşamada ayrıştırıcı eklenebilir.
- **ODB++**: benzer durum; ayrıştırması daha karmaşık.
- **KiCad içe aktarma → kisi**: KiCad'in Altium içe aktarıcısı stackup'ı okuyor ama
  bazı ped şekilleri ve polygon ayrıntıları eksik kalıyor. Yalnızca çapraz kontrol için.
- **C# SDK eklentisi**: Altium içinde kalıcı panel için en güçlü yol, ama derleme ve
  eklenti kurulumu gerektiriyor. İlk sürümden sonra düşünülebilir.

## Doğruluk

`tests/test_solvers.py` şunları kontrol ediyor:

- 2D çözücü ile Hammerstad-Jensen microstrip formülü %3 içinde uyuşuyor
  (örnek: 0.35/0.2/0.035 mm, εr 4.3 → 50.1 Ω ve 50.7 Ω).
- İnce stripline'da Cohn'un tam çözümüyle %2 içinde uyuşuyor.
- Stripline'da FEXT ≈ 0, microstrip'te negatif (fizikle tutarlı).
- Analizde fd2d ağı 8 kat inceltilmiş çalışıyor (kesit başına yaklaşık 0.1 s); kaba ağ microstrip'te
  Z0'ı %2–3 düşük veriyordu. Gömülü çiftin analitik Zdiff'i Cohn çözümüyle fd2d'ye %1.3 içinde.

### openEMS ile doğrulama (17 Aralık 2026)

Örnek karttaki hatlar openEMS 3D tam dalga simülasyonuyla da çözüldü (`sipi openems-dogrula`).
Referans ince mesh openEMS; tam tablo ve ayarlar [docs/openems_dogrulama.md](docs/openems_dogrulama.md).

| Yapı | Büyüklük | fd2d | Analitik | openEMS |
|---|---|---|---|---|
| Top microstrip 0.17 mm | Z0 | 49.27 (-0.1%) | 50.91 (+3.3%, maskesiz) | 49.30 |
| Mid-Layer 1 stripline 0.16 mm | Z0 | 50.28 (+0.8%) | 50.88 (+2.0%) | 49.88 |
| Top microstrip 0.08 mm | Z0 | 67.89 (+0.2%) | 71.39 (+5.3%, maskesiz) | 67.78 |
| USB çifti 0.15/0.12 mm | Zdiff | 86.91 (+0.5%) | 92.10 (+6.4%, IPC) | 86.52 |
| CLK/SPI 0.17/0.15 mm | NEXT Kb | %6.16 (-2.7%) | - | %6.33 |
| CLK/SPI, 30 mm | FEXT | %2.40 (-7.0%) | - | %2.58 |

εeff (tek hat ve tek/çift mod) fd2d ile openEMS arasında %0.7 içinde. Hızlı mesh openEMS ince mesh'ten
en çok %0.8 farklı; 5 yapı hızlı + ince toplam 20 dakika (4 iş parçacığı). FEXT iki küçük terimin farkı
olduğu için en hassas büyüklük; %7 fark yine de karar için yeterli.

### Harici araçlarla çapraz kontrol (`sipi emcheck`)

FasterCap (kesit C), FastHenry2 (via ve PDN endüktansı) ve ngspice (crosstalk, TDR, göz) ile ikinci
çözüm. Örnek kartta FasterCap Z0'ı fd2d'den en çok %3.0, Zdiff'i %1.9 farklı buldu; ngspice crosstalk
ve göz sonuçları numpy ile %0.3 içinde. Tam çıktı [docs/EMCHECK_demo_6L.md](docs/EMCHECK_demo_6L.md),
kurulum [KURULUM_EMTOOLS.md](KURULUM_EMTOOLS.md).

Varsayımlar: antipad = pad + 0.3 mm, dönüş via'sı 1.0 mm uzakta, PDN değerleri `examples/pdn_demo.json`
(örnek). Via modeli 5 GHz üstünde güvenilir değil. FastHenry2'nin Windows COM bağlantısı henüz denenmedi.

Bilinen sınırlar (ilk sürüm):

- Komşu bakır katmanlar referans düzlemi kabul ediliyor. Bölünmüş düzlem ve
  referans değişimi kontrolü yok.
- İz kenar eğimi (trapez) ve bakır pürüzlülüğü yok. Lehim maskesi izin üstünde ve yanlarında
  eşit kalınlıkta kabul ediliyor (gerçekte iz kenarında biraz incelir).
- İletken kaybı basit `Rs/(Z0·w)` yaklaşımı; gerçek kayıp biraz daha yüksek çıkar.
- Bir netin segmentleri (katman, genişlik) gruplarına göre sırayla kaskad ediliyor;
  gerçek iz sırası ve via modeli henüz yok.
- TDR çözünürlüğü `f_max_ghz` ile sınırlı: 20 GHz'de ~1 mm'lik daralmalar
  TDR eğrisinde tam görünmez (DRC yine yakalar).
- Df, Altium'un V7 API'sinden gelmiyor; `rules.json` içindeki malzeme tablosundan alınıyor.
- `ExportSIPI.pas` Altium'da henüz çalıştırılmadı. API adları Altium belgelerinden
  alındı; sürüm farkı varsa ilk çalıştırmada düzeltme gerekebilir.

## Kurallar (rules.json)

```json
{
  "materials_tan_d": {"FR-4 Prepreg": 0.021},
  "impedance":  [{"net_pattern": "DDR_DQ*", "z0": 50, "tolerance_pct": 10}],
  "diff_pairs": [{"pos_pattern": "USB_*_P", "zdiff": 90}],
  "crosstalk":  [{"net_patterns": ["CLK_*", "SPI_*"], "max_next_pct": 3.0}],
  "rise_time_ps": 300,
  "soldermask_mm": 0.01,
  "soldermask_er": 3.5
}
```

`soldermask_mm` / `soldermask_er`: dış katman izlerini saran lehim maskesi. Altium dışa aktarımı
maskeyi yazmadığı için buradan gelir; yazılmazsa 0.01 mm ve εr 3.5 (Altium'un varsayılan Solder
Resist değerleri) kullanılır. 10 µm maske 50 Ω'luk dış katman hattını yaklaşık %3 düşürür. Maskesiz
hesap için `"soldermask_mm": 0`.

Kural yoksa ya da `--all-nets` verilirse izi olan tüm netler analiz edilir (DRC'siz).

## Sonraki adımlar

1. ExportSIPI'yi gerçek bir kartta çalıştırıp API farklarını düzeltmek.
2. Via modelini 5 GHz üstüne taşımak (stub, gerçek antipad) ve gerçek iz sırasına göre kaskad.
3. PDN: kondansatör listesini Altium BOM'undan okumak (şimdilik `pdn_demo.json` elle).
4. Altium SDK (C#) eklentisini gerçek SDK ile derlemek (`altium/sdk/`), sonra yerleşik dock paneli.
5. IPC-2581 ayrıştırıcısı (dosya tabanlı / CI yolu).
6. Claude ile tetikleme: daha önce baktığın `altium-mcp` sunucusu Altium'a canlı
   bağlandığı için ExportSIPI benzeri bir dışa aktarımı oradan başlatmak mümkün
   olabilir (henüz denemedim).
