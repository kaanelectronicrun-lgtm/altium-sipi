# Windows kurulumu

## Hızlı kurulum: KUR.bat'a çift tıkla

1. `altium-sipi.zip` dosyasını bir klasöre çıkar (örnek `C:\Projeler\altium-sipi`).
   Klasör adında boşluk ya da Türkçe harf olması sorun değil.
2. Klasördeki **KUR.bat** dosyasına çift tıkla. Şunları kendisi yapar:
   - Python 3.10 veya üstü yoksa winget ile Python 3.12'yi yalnızca senin
     kullanıcın için kurar. winget senden kaynak sözleşmesi onayı isteyebilir.
   - `.venv` sanal ortamını kurar ve gereken paketleri yükler (ilk seferde
     birkaç dakika sürer).
   - Testleri sessizce çalıştırır.
   - Masaüstüne **SI-PI Panel** kısayolu koyar.
   - Sonunda "KURULUM TAMAM" ya da hatanın son satırlarını gösterir.
     Ayrıntılı kayıt aynı klasörde `kurulum.log` dosyasında.
3. Paneli aç: masaüstündeki **SI-PI Panel** kısayoluna ya da **BASLAT.bat**'a
   çift tıkla. İlk açılışta kartının klasörünü (PcbDoc'un olduğu yer) seçersin,
   sonraki açılışlarda o klasör hazır gelir. Bir klasörü BASLAT.bat'ın üzerine
   sürükleyip bırakarak da açabilirsin.
4. Altium tarafı için aşağıdaki **4. ve 5. adımları** yap (ExportSIPI.pas ve
   SIPIListener.pas betiklerini Altium'a eklemek). Bu kısım Altium'un içinde
   yapıldığı için bat dosyasıyla otomatikleştirilemiyor.

Windows indirilen bat dosyaları için "Windows bilgisayarınızı korudu" uyarısı
gösterebilir. Dosyaların içeriği düz metindir, Not Defteri ile açıp okuyabilirsin.
Klasörü başka yere taşırsan KUR.bat'ı bir kez daha çalıştır.

Panel hata verirse kayıt dosyası: `%LOCALAPPDATA%\altium-sipi\sipi.log`.

### Exe olarak (Python kurmadan)

Exe'yi Windows'ta üretmek gerekiyor; Linux'ta üretilemiyor. İki yol var:

- **Kendi bilgisayarında:** KUR.bat'tan sonra **EXE_YAP.bat**'a çift tıkla.
  `dist\altium-sipi\SIPI-Panel.exe` (panel) ve `dist\altium-sipi\sipi.exe`
  (komut satırı) oluşur, ayrıca başka bilgisayara taşımak için
  `dist\altium-sipi-win64.zip`. Bu zip'i açan biri Python kurmadan
  `SIPI-Panel.exe`'ye çift tıklayarak paneli kullanabilir.
- **GitHub ile otomatik:** Repoyu GitHub'a koyarsan
  `.github/workflows/windows-exe.yml` her `main` güncellemesinde exe'yi üretir.
  Actions sekmesinde ilgili çalışmanın altında **altium-sipi-win64** adlı
  indirilebilir dosya çıkar. `v0.2.0` gibi bir etiket gönderirsen ayrıca bir
  Release oluşturulup zip ona eklenir.

Paket 300 MB civarında tutuyor (Qt ve SciPy dahil). İlk açılış birkaç saniye sürebilir.

## Elle kurulum (PowerShell)

Hızlı kurulum çalışmazsa ya da adımları görmek istersen. Komutları **normal (yönetici olmayan) PowerShell** penceresinde sırayla çalıştır.
Sanal ortamı `Activate.ps1` ile açmıyoruz, bu yüzden Execution Policy ayarını
değiştirmen gerekmiyor; her komut `.venv\Scripts\python.exe` üzerinden çalışıyor.

### 1. Temel araçlar (winget)

```powershell
winget install -e --id Python.Python.3.12
winget install -e --id Git.Git
# İsteğe bağlı: kisi / js_2d_fields ile çapraz kontrol yapacaksan
winget install -e --id OpenJS.NodeJS.LTS
winget install -e --id KiCad.KiCad
```

Kurulumdan sonra PowerShell'i kapatıp yeniden aç, sonra kontrol et:

```powershell
py -3.12 --version
git --version
```

### 2. Projeyi yerleştir ve sanal ortamı kur

`altium-sipi` klasörünü indirip örneğin `C:\Projeler\altium-sipi` altına koy.

```powershell
cd C:\Projeler\altium-sipi
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[server,watch,dev,overlay]"
```

### 3. Çalıştığını doğrula (Altium gerekmez)

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe examples\make_demo.py
.\.venv\Scripts\sipi.exe analyze examples\demo_6L.sipi.json --rules examples\rules.json --out examples\demo_6L_sipi
start examples\demo_6L_sipi\report.html
```

Beklenen çıktı: 6 net, 1 diferansiyel çift, 2 ihlal (DDR_DQ1 daralması ve
CLK_25M ile SPI_MOSI arasındaki crosstalk). Komutu ikinci kez çalıştırınca
"6 onbellekten, 0 net degisti" görmelisin.

Tek bir kesiti hızlıca hesaplamak için:

```powershell
.\.venv\Scripts\sipi.exe xs --kind microstrip --w 0.17 --h 0.1 --t 0.035 --er 4.1
.\.venv\Scripts\sipi.exe xs --kind stripline --w 0.16 --h 0.2 --h2 0.2 --t 0.018 --er 4.1 --er2 4.4
.\.venv\Scripts\sipi.exe xs --kind microstrip --w 0.15 --h 0.1 --er 4.1 --s 0.12   # diferansiyel
```

### 4. Altium betiğini bağla

1. Altium Designer'da **File > New > Project > Script Project** oluştur
   (ör. `C:\Projeler\altium-sipi\altium\SIPI.PrjScr`).
2. Projeye sağ tıkla > **Add Existing to Project** > `altium\ExportSIPI.pas`.
3. Kartının `.PcbDoc` dosyasını aç, sonra **File > Run Script...** >
   `ExportSIPI.pas` > `ExportSIPI`.
4. PcbDoc ile aynı klasörde `KartAdi.sipi.json` oluşur.

İstersen betiği bir menü düğmesine ya da kısayola bağlayabilirsin
(DXP > Customize). Böylece her kayıttan sonra tek tıkla dışa aktarırsın.

### 5. Canlı mod: Altium açıkken anında analiz (önerilen)

1. 4. adımdaki Script Project'e sağ tıkla > **Add Existing to Project** ve şu dosyaları ekle:
   `altium\SIPIListener.pas` ve `altium\SIPILive.pas` (aynı adlı `.dfm` dosyaları onlarla gelir).
   `ExportSIPI.pas`, `SIPIListener.pas` ve `SIPILive.pas` **aynı Script Project'te** olmalı;
   canlı mod diğer ikisindeki prosedürleri kullanır.
2. Paneli aç (kartın klasöründe bir `rules.json` olsun):

   ```powershell
   .\.venv\Scripts\sipi.exe overlay "C:\Projeler\Kartim"
   ```

   Ya da BASLAT.bat ile.
3. PcbDoc açıkken **File > Run Script...** > `SIPILive.pas` > `StartLive`.
   Küçük "SI/PI canlı" penceresi açılır. Kart hemen dışa aktarılır ve panel dolar.

Bundan sonra:

- Bir izi taşıdığında, genişliğini değiştirdiğinde ya da via eklediğinde, sen durunca
  birkaç saniye içinde JSON yeniden yazılır ve panel güncellenir. Değişiklik yoksa hiçbir şey yazılmaz.
- Altium'da bir net ya da iz seçince panel **Seçili** sekmesine geçer: o netin empedansı,
  gecikmesi, kaybı, crosstalk komşuları, göz, via ve TDR eğrisi.
- Paneldeki bir ihlale ya da satıra çift tıklayınca Altium o neti seçer ve yakınlaştırır.
- "SI/PI canlı" penceresindeki **Aralık (s)** yoklama aralığıdır (varsayılan 2 s). Okuma ve yazma
  süresi aralığın beşte birini aşarsa aralık kendiliğinden uzar; süreler pencerede görünür.
- **Şimdi aktar** kartı hemen yazar. Stackup değişikliklerini (dielektrik kalınlığı, εr) imza
  yakalar, ama emin olmak için bu düğmeye basabilirsin.
- **Durdur** canlı modu kapatır.

DelphiScript'te PCB değişikliği için olay dinleyici olmadığı için canlı mod yoklama yapar.
Olay tabanlı sürüm için `altium\sdk\README.md` (Altium SDK, C#). Bu betikler henüz Altium'da
denenmedi; hata alırsan mesajı ve Altium sürümünü not et.

### 5a. Saydam panel ve yalnız dinleyici

Canlı mod istemiyorsan ExportSIPI'yi elle çalıştırıp yalnız dinleyiciyi açabilirsin:

1. Script Project'e `altium\SIPIListener.pas` ekle (`.dfm` ile).
2. PcbDoc açıkken **File > Run Script...** > `SIPIListener.pas` > `StartListener`.
   Küçük "SI/PI dinleyici" penceresi açılır; açık kaldıkça çalışır.

Panel için:

- Panel Altium'un üstünde durur. Altium'da ExportSIPI'yi her çalıştırdığında
  sonuçlar kendiliğinden yenilenir.
- Bir ihlale çift tıkla: Altium o neti seçer ve yakınlaştırır.
- **Arkaya geçir** düğmesi tıklamaları Altium'a bırakır. Geri almanın yolları
  aşağıda, "Panel kapanmıyorsa" bölümünde.
- **Analiz** düğmesi hangi analizlerin canlı modda çalışacağını seçer (bkz. 5c).
- Sadece mevcut sonuçları göstermek, analiz başlatmamak için:
  `sipi.exe overlay "C:\Projeler\Kartim\Kartim_sipi\results.json" --no-analyze`

#### Panel kapanmıyorsa

"Arkaya geçir" açıkken tıklamalar panelin içinden Altium'a geçer. Geri almak için:

1. Panelin üstünde ince bir şerit kalır: **Geri al** paneli tıklanabilir yapar, **x** kapatır.
2. **Ctrl+Alt+S**. Kısayol başka bir program tarafından alınmışsa panel bunu sarı bir uyarıyla söyler.
3. Sistem tepsisindeki SI/PI simgesine **sol tık** paneli geri getirir; sağ tık menüsündeki
   **Kapat** programı kapatır. Windows 11'de simge görünmüyorsa görev çubuğundaki **^** okuna bak.
4. Hiçbiri olmazsa: Görev Yöneticisi > `sipi.exe` (ya da `python.exe`) > Görevi sonlandır.

Panel varsayılan olarak yalnız Altium öndeyken en üstte durur; tarayıcıya geçince arkaya düşer.
Bunu tepsi menüsündeki **Yalnızca Altium öndeyken üstte kal** ile kapatabilirsin.

Dinleyici penceresi Altium sürümünde çalışmazsa: **DXP > Customize** ile
`ScriptingSystem:RunScript` komutunu bir kısayola bağla, parametre olarak
`SIPIListener.pas` içindeki `SelectNetFromBridge` prosedürünü ver. Panelde
çift tıkladıktan sonra o kısayola basman yeterli.

#### 5c. Analiz tipleri

Paneldeki **Analiz** menüsünden ya da komut satırından seçilir:

| Anahtar | Ne yapar | Ağırlık | Canlı modda |
|---|---|---|---|
| `si` | Empedans, diferansiyel çift, crosstalk, TDR, S-parametre | hafif | evet |
| `via` | Via geçişleri: analitik L/C, pi modeli, S-parametre (5 GHz'e kadar) | hafif | evet |
| `eye` | Göz diyagramı, PRBS7, kayıplar dahil | orta | hayır |
| `pdn` | PDN empedans profili ve hedef empedans (kartın yanında `pdn.json` gerekli) | hafif | evet |
| `emc` | EMC ön kontrolü: referans düzlem değişimi, dış katmanda uzun hızlı hat, çift kayması | hafif | evet |
| `circuit` | Devre analizi: göz, TDR, crosstalk, PDN ve overshoot simülasyonu (ngspice ya da numpy) | orta | hayır |
| `parasitic` | FasterCap ve FastHenry2 ile parazitik çıkarım | ağır | istenince |
| `fullwave` | openEMS tam dalga | ağır | istenince, varsayılan kapalı |

Ağır analizler menüde işaretlenip **Seçili ağır analizleri şimdi çalıştır** ile bir kez çalışır.

**Devre analizi motoru:** Analiz menüsünün altında **Otomatik / ngspice / numpy** seçilir.
Otomatik, ngspice kuruluysa onu kullanır. ngspice seçili ama kurulu değilse panel sarı bir
uyarı gösterir ve analiz numpy ile devam eder. ngspice, 7. adımdaki KUR_EMTOOLS.bat ile kurulur.
ngspice ile çalışınca her sonuç numpy ile de hesaplanır ve fark raporlanır.

Overshoot, sürücü 25 Ω (rules.json'da `driver_ohm`) ve alıcı 10 kΩ || 2 pF varsayımıyla hesaplanır.
IR drop yapılmıyor: Altium dışa aktarımı düzlem şekillerini yazmıyor. EMC bir ön kontroldür,
ölçüm yerine geçmez.

Komut satırı:

```powershell
.\.venv\Scripts\sipi.exe analyses                     # liste ve ngspice durumu
.\.venv\Scripts\sipi.exe analyze Kart.sipi.json --analyses si,pdn,circuit --engine ngspice
.\.venv\Scripts\sipi.exe watch "C:\Projeler\Kartim" --analyses si,via,pdn,emc
```

İstersen panel için masaüstü kısayolu:

```powershell
$k = "$env:USERPROFILE\Desktop\SIPI Panel.lnk"
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($k)
$s.TargetPath = "C:\Projeler\altium-sipi\.venv\Scripts\sipi.exe"
$s.Arguments = 'overlay "C:\Projeler\Kartim"'
$s.Save()
```

### 5b. Otomatik analiz, panelsiz (dosya izleme)

Kartın klasörüne bir `rules.json` koy (örnek: `examples\rules.json`), sonra:

```powershell
.\.venv\Scripts\sipi.exe watch "C:\Projeler\Kartim"
```

Altium'da ExportSIPI'yi her çalıştırdığında analiz kendiliğinden yenilenir ve
`Kartim_sipi\report.html` güncellenir. Değişmeyen kesitler yeniden çözülmez.

HTTP API (ileride panel ve Altium eklentisi için):

```powershell
.\.venv\Scripts\sipi.exe serve --port 8765
# Tarayıcıda: http://127.0.0.1:8765/docs
```

### 6. openEMS (3D doğrulama, isteğe bağlı)

openEMS her değişiklikte değil, 2D çözücünün sonuçlarını ve kritik yapıları
(via geçişi, konnektör girişi) doğrulamak için kullanılır.

1. openEMS'in GitHub sürümler sayfasından (thliebig/openEMS-Project, Releases)
   Windows x64 zip dosyasını indir. Python modülleri için belgeler **MSVC ile
   derlenmiş** sürümü istiyor.
2. Zip'i `C:\opt\openEMS` klasörüne aç.
3. Ortam değişkenini ayarla ve hangi Python sürümleri için wheel geldiğine bak:

```powershell
setx OPENEMS_INSTALL_PATH C:\opt\openEMS          # kalıcı (yeni pencerelerde geçerli)
$env:OPENEMS_INSTALL_PATH = "C:\opt\openEMS"     # bu pencere için
Get-ChildItem C:\opt\openEMS\python\*.whl
```

4. Wheel adındaki `cpXYZ` etiketi Python sürümünü söyler (ör. `cp310` = Python 3.10).
   O sürümle **ayrı** bir sanal ortam kur. Aşağıdaki örnek `cp310` içindir:

```powershell
winget install -e --id Python.Python.3.10
cd C:\Projeler\altium-sipi
py -3.10 -m venv .venv-ems
.\.venv-ems\Scripts\python.exe -m pip install numpy h5py matplotlib scikit-rf
Get-ChildItem C:\opt\openEMS\python\CSXCAD-*cp310*.whl | ForEach-Object { .\.venv-ems\Scripts\python.exe -m pip install $_.FullName }
Get-ChildItem C:\opt\openEMS\python\openEMS-*cp310*.whl | ForEach-Object { .\.venv-ems\Scripts\python.exe -m pip install $_.FullName }
.\.venv-ems\Scripts\python.exe -c "import CSXCAD, openEMS; print('openEMS hazir')"
```

5. Karttaki hatları openEMS ile doğrula (fd2d, analitik formül ve openEMS'i
   yan yana koyar):

```powershell
.\.venv\Scripts\sipi.exe openems-dogrula C:\Projeler\Kart\Kart.sipi.json --rules examples\rules.json --python .\.venv-ems\Scripts\python.exe
```

   Her empedans kuralı olan katman/genişlik, her diferansiyel çift ve her
   crosstalk uyarısı için betik üretip çalıştırır. Sonuç `Kart_openems\dogrulama.md`
   tablosuna yazılır. 6 katmanlı örnek kartta 4 iş parçacığıyla yaklaşık 6 dakika
   sürer. `--refine` ince mesh ile ikinci bir koşu ekler (mesh yakınsama kontrolü;
   örnek kartta toplam 20 dakika).

   Tek bir hat için betik üretmek istersen:

```powershell
.\.venv\Scripts\sipi.exe openems --w 0.17 --h 0.1 --t 0.035 --er 4.1 --out hat.py
.\.venv\Scripts\sipi.exe openems --kind stripline --w 0.16 --h 0.2 --h2 0.2 --t 0.018 --er 4.1 --er2 4.4 --out sl.py
.\.venv-ems\Scripts\python.exe hat.py
```

   Betik sonunda Z, eps_eff ve mesh bilgisini JSON olarak yazar. Bu adaptör
   Linux'ta kaynaktan derlenmiş openEMS (Python modülü 0.37, Aralık 2026 kaynağı) ile denendi; Windows wheel'leriyle
   henüz denenmedi. Hata çıkarsa mesajı gönder.

Klasörde wheel yoksa openEMS belgelerindeki "kaynaktan derleme" yolu gerekir
(Visual Studio Build Tools ister). O durumda haber ver.

### 7. FasterCap, FastHenry2 ve ngspice (çapraz kontrol, isteğe bağlı)

`sipi emcheck` kesitleri FasterCap ile, via ve PDN endüktansını FastHenry2 ile, crosstalk, TDR ve
göz diyagramını ngspice ile ikinci kez çözer. Programları sen kurarsın; ayrıntılı adımlar
[KURULUM_EMTOOLS.md](KURULUM_EMTOOLS.md) dosyasında.

1. FastFieldSolvers paketini (FasterCap + FastHenry2) fastfieldsolvers.com indirme sayfasından kur.
2. ngspice'ın Windows 64 bit paketini `C:\Spice64` altına aç.
3. `KUR_EMTOOLS.bat`'a çift tıkla. `pywin32`'yi kurar, araçları bulup `emtools.json`'a yazar ve testleri çalıştırır.
4. Çalıştır:

```powershell
.\.venv\Scripts\python -m sipi emcheck examples\demo_6L.sipi.json --rules examples\rules.json --pdn examples\pdn_demo.json
```

   Sonuç `demo_6L_emcheck\EMCHECK.md`. Örnek çıktı: [docs/EMCHECK_demo_6L.md](docs/EMCHECK_demo_6L.md).
   Araç eksikse `emcheck` hangisinin eksik olduğunu yazıp durur.

Dikkat:

- Kart verisinde antipad ve dönüş via'sı yok. Varsayılanlar antipad = pad + 0.3 mm ve dönüş via'sı
  1.0 mm uzakta (`--antipad`, `--return-pitch` ile değiştir).
- `examples\pdn_demo.json` içindeki kondansatör listesi, akım adımı ve VRM değerleri örnektir; kendi kartın için düzelt.
- Via'nın pi modeli 5 GHz'e kadar openEMS 3D ile uyumlu; 10 GHz'de S11 11 dB farklı. 5 GHz üstünde bu modele güvenme.
- FastHenry2 Windows'ta COM ile sürülüyor. Bu yol henüz Windows'ta denenmedi; hata çıkarsa
  `kurulum_emtools.log` dosyasını gönder.

