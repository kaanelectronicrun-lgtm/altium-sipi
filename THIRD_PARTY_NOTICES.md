# Üçüncü taraf yazılımlar ve lisanslar

Bu liste Altium SI-PI'nin kullandığı başlıca yazılımları tanıtır. Telif hakları ilgili yazarlara aittir. Bu belge projenin kendi kaynak koduna lisans vermez. Kodun GitHub'da görünür olması tek başına yeniden dağıtım izni değildir.

## Harici araçlar

Kaynak arşivi aşağıdaki çözücülerin kurulum paketlerini içermez. Kullanıcı bunları ayrı edinir. Bu proje Altium veya çözücü üreticilerinin resmî ürünü değildir.

| Bileşen | Kullanım ve lisans kaynağı |
| --- | --- |
| [FasterCap ve FastHenry2](https://www.fastfieldsolvers.com/download.htm) | Kapasitans ve endüktans; FastFieldSolvers S.R.L. Windows paketi 5.2.0 birden fazla lisans içerir. [Üretici koşulları](https://www.fastfieldsolvers.com/license.htm), kurulumdaki `license.txt`, `license_third_party` ve kaynak dosyalarındaki bildirimler geçerlidir. |
| [ngspice](https://ngspice.sourceforge.io/) | Devre simülasyonu. Değiştirilmiş BSD ve bileşene özgü koşullar; [COPYING](https://sourceforge.net/p/ngspice/ngspice/ci/master/tree/COPYING). |
| [openEMS](https://github.com/thliebig/openEMS) | 3B FDTD çözücü, GPL v3. [Lisans](https://github.com/thliebig/openEMS/blob/master/COPYING). |
| [CSXCAD](https://github.com/thliebig/CSXCAD) | 3B geometri, LGPL v3. [Kaynak ve lisans](https://github.com/thliebig/CSXCAD). |
| [Altium Designer](https://www.altium.com/) | Ticari, ayrı lisans gerektirir. Altium markaları ilgili hak sahiplerine aittir. |

## Python, arayüz ve geliştirme araçları

| Bileşen | Ana lisans / bildirim |
| --- | --- |
| [Python](https://docs.python.org/3/license.html), [pywin32](https://github.com/mhammond/pywin32) | PSF ve dağıtımdaki ek bildirimler |
| [NumPy](https://numpy.org/doc/stable/license.html), [SciPy](https://github.com/scipy/scipy), [scikit-rf](https://github.com/scikit-rf/scikit-rf), [pandas](https://github.com/pandas-dev/pandas) | BSD-3-Clause; özellikle derlenmiş paketlerde ek lisanslar bulunur |
| [Pydantic](https://github.com/pydantic/pydantic), [FastAPI](https://github.com/fastapi/fastapi), [pytest](https://github.com/pytest-dev/pytest) | MIT |
| [Uvicorn](https://github.com/encode/uvicorn), [Starlette](https://github.com/encode/starlette) | BSD-3-Clause |
| [watchdog](https://github.com/gorakhargosh/watchdog) | Apache-2.0 |
| [PySide6 ve Shiboken6](https://doc.qt.io/qtforpython-6/licenses.html) | Açık kaynak paketleri LGPL-3.0-only veya GPL-2.0-only veya GPL-3.0-only. Qt modüllerinin ve gömülü bileşenlerin koşulları ayrıca kontrol edilmelidir. [Qt lisansları](https://www.qt.io/licensing/open-source-lgpl-obligations). |
| [Matplotlib](https://matplotlib.org/stable/project/license.html), [h5py](https://github.com/h5py/h5py) | Matplotlib lisansı ve geçmiş bildirimleri; h5py BSD-3-Clause |
| [PyInstaller](https://pyinstaller.org/en/stable/license.html) | GPL ve önyükleyici dağıtım istisnası; paketlenen kütüphanelerin koşullarını değiştirmez |
| [.NET](https://github.com/dotnet/runtime), [setuptools](https://github.com/pypa/setuptools) | MIT; dağıtıma özgü ek bildirimler geçerlidir |

## EXE veya paket dağıtmadan önce

Bu özet tam lisans metinlerinin yerine geçmez. Paketlenen sürümleri, dolaylı bağımlılıkları ve yerel DLL'leri belirleyin. Gerekli telif, lisans ve NOTICE dosyalarını dağıtıma ekleyin. LGPL kapsamındaki kütüphaneler için değiştirme/yeniden bağlama imkânını ve ilgili kaynak koduna erişimi sağlayın. GPL kapsamındaki bileşenleri dağıtıyorsanız karşılık gelen kaynak kodu sağlama koşullarını ayrıca değerlendirin. Yalnızca bu sayfaya bağlantı vermek bu yükümlülükleri karşılamaz.
