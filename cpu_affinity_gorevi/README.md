# CPU Affinity, Scheduling ve İzolasyon Araştırma & Deney Raporu

Bu çalışma, otonom sualtı aracındaki (ROV/AUV) kritik kontrol döngüsünün ve haberleşme görevlerinin ağır işlem yüklerinden (görüntü işleme, video akışı vb.) etkilenmesini önlemek amacıyla hazırlanmıştır.

---

## 1. Temel Kavramlar

* **Process vs. Thread ve Python GIL:** Bir *process* kendi bellek alanına sahip bağımsız programdır; *thread*'ler aynı belleği paylaşan alt iş parçacıklarıdır. Python'daki **GIL (Global Interpreter Lock)** mekanizması nedeniyle aynı Python process'indeki thread'ler CPU'ya bağlı işlerde gerçekte paralel çalışmaz. Bu yüzden kontrol, kamera ve haberleşme gibi kritik bileşenlerin ayrı process'ler (`multiprocessing` veya bağımsız düğümler/scriptler) olarak çalıştırılması gerekir.
* **CPU Affinity (`taskset` / `os.sched_setaffinity`):** Bir sürecin yalnızca belirlenen CPU çekirdeklerinde çalışmasını sağlar. İşletim sisteminin süreci sürekli çekirdekler arasında taşımasından kaynaklanan önbellek (L1/L2) kayıplarını ve gecikme sıçramalarını (jitter) azaltır.
* **Scheduling ve Öncelik (`nice`, `SCHED_OTHER`, `SCHED_FIFO`):** Standart Linux işlemleri `SCHED_OTHER` politikasıyla adil paylaşım mantığında çalışır (`nice` değeri -20 ile +19 arasında ağırlık ayarlar ama kesin öncelik garantisi vermez). **`SCHED_FIFO`** gerçek zamanlı (Real-Time) bir politikadır; bu moddaki yüksek öncelikli süreç uyandığı anda aynı çekirdekteki normal işlemlerin önüne geçer.
* **`isolcpus`:** Kernel boot parametresi olarak tanımlanır ve belirtilen çekirdekleri Linux genel zamanlayıcısından ayırır. Böylece işletim sistemi arka plan servisleri ve genel görevler izole çekirdeklere atanmaz.

---

## 2. Deney Düzeneği ve Donanım Topolojisi

Deney Ubuntu Linux ortamında yürütülmüştür. `lscpu -e` çıktısı incelenerek aynı fiziksel çekirdeği paylaşan sanal iş parçacıklarından (ör. CPU 2 ve CPU 3 → ikisi de `CORE 1`) ve farklı maksimum saat hızına sahip çekirdeklerden kaçınılmıştır.

* **Ağır İş (`agir_is.py`):** `CPU 2` (`CORE 1`, maks. `4700 MHz`, L1/L2: `4:4:1:0`) — Sürekli kayan nokta hesabı yaparak çekirdeği %100 kullanır (görüntü işleme yükünü simüle eder).
* **Kontrol Döngüsü (`kontrol_dongusu.py`):** Her **10 ms (100 Hz)** periyotta uyanarak hedeflenen zaman ile gerçek uyanma zamanı arasındaki gecikmeyi (jitter) ölçer (**500 iterasyon / 5 saniye**).
* **Ayrı Çekirdek Seçimi:** `CPU 8` (`CORE 4`, maks. `4700 MHz`, L1/L2: `16:16:4:0`) — `CPU 2` ile birebir aynı tepe hıza ve ayrı önbelleklere sahiptir.

*(Güvenlik Notu: İçinde bekleme/uyku bulunmayan `agir_is.py` gibi sonsuz döngülü süreçlere kesinlikle `SCHED_FIFO` atanmamalıdır; ilgili çekirdeği kilitleyebilir.)*

---

## 3. Deney Sonuçları (Aynı Çekirdek vs. Ayrı Çekirdek)

| Test Senaryosu | Ağır İş | Kontrol Döngüsü | Politika / Öncelik | Ortalama | P95 | Maksimum | > 1 ms Sapma | > 5 ms Sapma | Ham Veri |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `ayni_cekirdek` | CPU 2 | CPU 2 | `SCHED_OTHER / 0` | 0.061 ms | 0.054 ms | 1.971 ms | 2 / 500 | 0 / 500 | `sonuc_ayni_cekirdek.csv` |
| `ayri_cekirdek_normal` | CPU 2 | CPU 8 | `SCHED_OTHER / 0` | 0.166 ms | 0.188 ms | 2.308 ms | 6 / 500 | 0 / 500 | `sonuc_ayri_cekirdek_normal.csv` |
| `ayri_cekirdek_rt` | CPU 2 | CPU 8 | `SCHED_FIFO / 80` | 0.105 ms | 0.129 ms | **0.175 ms** | **0 / 500** | **0 / 500** | `sonuc_ayri_cekirdek_rt.csv` |

### Sonuçların Değerlendirilmesi

1. **Ortalama vs. Uç Gecikme (Jitter):** `ayni_cekirdek` testinde `agir_is.py` CPU 2'yi %100 meşgul tuttuğu için çekirdek uyku moduna (C-state) geçmemiş ve yüksek frekansta çalışmaya devam etmiştir. Buna karşılık yalnızca 10 ms aralıklarla uyuyan kontrol süreci düşük CPU kullanımından ötürü Linux zamanlayıcısında hızlı öncelik almış, ancak oluşan 2 uç sıçrama (`1.971 ms`) ortalamayı (`0.061 ms`) P95 değerinin (`0.054 ms`) üstüne taşımıştır.
2. **Normal Öncelikle Ayrı Çekirdek:** `CPU 8` üzerinde ağır yük olmadığından çekirdek uyku/frekans geçişlerine girmiş; `SCHED_OTHER` altında uyanma gecikmesi `2.308 ms` maksimum ve `6 / 500` adet `1 ms` üstü sapma üretmiştir. Bu sonuç, tek başına ayrı çekirdek seçmenin deterministik kontrol için yeterli olmadığını göstermektedir.
3. **Ayrı Çekirdek + Real-Time (`SCHED_FIFO / 80`):** Kontrol döngüsü `CPU 8` üzerinde gerçek zamanlı önceliğe alındığında `1 ms` üstü sapma tamamen sıfırlanmış (`0 / 500`), maksimum gecikme **`0.175 ms`** seviyesine inmiştir (aynı çekirdeğe göre **~11,3 kat**, normal öncelikli ayrı çekirdeğe göre **~13,2 kat** iyileşme). P95 (`0.129 ms`) ile maksimum (`0.175 ms`) arasındaki dar fark (`0.046 ms`), 100 Hz kontrol döngüsünün kararlı ve öngörülebilir çalıştığını kanıtlamaktadır.

---

## 4. Jetson Orin Nano (6 Çekirdek) İçin Dağıtım Önerisi

| Çekirdek | İzolasyon (`isolcpus`) | Atanan Görev(ler) | Politika / Öncelik | Gerekçe |
| :--- | :--- | :--- | :--- | :--- |
| **Çekirdek 0** | Hayır | Ubuntu OS, SSH, systemd, ağ/USB donanım kesmeleri (IRQ) | `SCHED_OTHER` (Varsayılan) | Linux çekirdeği ve varsayılan donanım kesmeleri ağırlıklı olarak Çekirdek 0'ı kullanır; kritik kontrol süreçleri buradan uzak tutulmalıdır. |
| **Çekirdek 1** | Hayır | Loglama (telemetri / rosbag kaydı), sistem izleme | `SCHED_OTHER` (`nice +10`) | Disk yazma (I/O wait) işlemleri bloklanma yaratabilir; düşük öncelikle sistem tarafında tutularak kritik görevleri etkilememesi sağlanır. |
| **Çekirdek 2** | **Evet (`isolcpus=2`)** | **Ana Kontrol Döngüsü** (PID / durum kestirimi - 100 Hz) | **`SCHED_FIFO` (Prio: 85)** | En küçük gecikme dalgalanması sualtında salınıma yol açacağı için izole çekirdekte ve en yüksek gerçek zamanlı öncelikte tek başına çalıştırılır. |
| **Çekirdek 3** | **Evet (`isolcpus=3`)** | **Pixhawk MAVLink Haberleşmesi + DVL Sensör Okuma** | **`SCHED_FIFO` (Prio: 80)** | Kontrol komutlarının Pixhawk'a gecikmesiz ulaşması ve DVL hız verisinin kesintisiz okunması için izole çekirdekte korunur. |
| **Çekirdek 4** | Hayır | Kamera yakalama, görüntü ön işleme / video akışı | `SCHED_OTHER` (`nice -5`) | Yüksek CPU tüketebilen video işleme/aktarım süreçleri izole kontrol çekirdeklerinden ayrıştırılır. |
| **Çekirdek 5** | Hayır | Ağır görüntü işleme / nesne tespiti (GPU besleme süreci) | `SCHED_OTHER` (`nice 0`) | İşlemciyi %100'e çıkarabilen algoritmaların kontrol ve haberleşme süreçlerine sıçramadan serbestçe çalışması sağlanır. |

---

## 5. Kullanılan Komutlar ve İşlevleri

| Komut | İşlevi |
| :--- | :--- |
| `lscpu -e` | Mantıksal `CPU`, fiziksel `CORE`, önbellek (L1/L2/L3) ve `MAXMHZ` bilgilerini listeler; gerçek ayrı fiziksel çekirdekleri seçmeyi sağlar. |
| `htop` | İşlemlerin (ve `Shift + H` ile thread'lerin) hangi çekirdekte (`PROCESSOR`/`CPU` sütunu) çalıştığını ve yük dağılımını canlı izler. |
| `taskset -cp <cekirdek> <PID>` | Çalışan bir sürecin CPU affinity ayarını görüntüler veya belirli çekirdeğe bağlar. |
| `renice -n <deger> -p <PID>` | Standart (`SCHED_OTHER`) bir sürecin `nice` öncelik değerini (-20 en yüksek, +19 en düşük) değiştirir. |
| `chrt -p <PID>` / `sudo chrt -f -p <prio> <PID>` | Sürecin zamanlama politikasını okur veya gerçek zamanlı `SCHED_FIFO` politikasına (1–99) alır. |
| `os.sched_setaffinity(0, {cekirdek})` | Python scriptinin kendi içinden belirli bir çekirdeğe bağlanmasını sağlar. |
| `isolcpus=2,3` | Boot yapılandırmasına (Jetson'da `/boot/extlinux/extlinux.conf`) eklenerek belirtilen çekirdekleri OS zamanlayıcısından izole eder. |

---

## 6. Klasör İçeriği

* `agir_is.py` — Belirtilen çekirdeği %100 kullanan CPU stres scripti.
* `kontrol_dongusu.py` — 10 ms periyotlu zaman damgalı gecikme ölçüm scripti.
* `sonuc_ayni_cekirdek.csv` — Test 1 ham ölçüm kayıtları (500 satır).
* `sonuc_ayri_cekirdek_normal.csv` — Test 2 ham ölçüm kayıtları (500 satır).
* `sonuc_ayri_cekirdek_rt.csv` — Test 3 ham ölçüm kayıtları (500 satır).
