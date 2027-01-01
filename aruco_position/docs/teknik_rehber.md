# TAUV ArUco 3B Poz Kestirimi — Teknik Rehber

Bu rehber, OpenCV veya 3B kamera geometrisine yabancı olan ekip üyelerinin bile sistemi baştan sona anlayıp kullanabilmesi için hazırlanmıştır.

## 1. Sistem Neyi Çözer?

Normal bir kamera 3 boyutlu dünyayı 2 boyutlu bir görüntüye indirger; bu yüzden yalnızca görüntüye bakarak bir cismin gerçek mesafesi bilinemez. ArUco işaretçisinin **fiziksel kenar uzunluğunu** (ör. `13.7 cm`) ve kameranın **lens özelliklerini** (`camera_calib.npz`) bildiğimizde, 4 köşenin ekrandaki perspektifinden cismin kameraya göre gerçek 3B konumu ve açısı çözülür (**PnP — Perspective-n-Point**).

## 2. Mimari ve Modüllerin Görevi

Proje, sualtı aracındaki ana yazılıma kolayca entegre edilebilmesi için 3 bağımsız parçaya ayrılmıştır:

1. **`camera_source.py` (Görüntü Kaynağı):** Kamerayı açar ve kare okur. Linux'ta yüksek FPS için `V4L2 + MJPG`, Windows/macOS'ta varsayılan sürücüyü kullanır. İleride sualtı kamerası veya video dosyası bağlandığında yalnızca bu dosya güncellenir.
2. **`pose_estimator.py` (Matematik Çekirdeği):** Ekrana hiçbir şey çizmez; yalnızca kareyi alır ve her marker için `MarkerPose` verisi döndürür:
   - **`SOLVEPNP_IPPE_SQUARE`:** Düzlemsel kare hedefler için özel geliştirilmiş en kararlı PnP çözücüsüdür.
   - **Koordinatlar (`X, Y, Z`, `Dist`):** `X` yatay (sağ `+`), `Y` dikey (aşağı `+`), `Z` kameradan dik derinlik, `Dist` ise doğrudan kuş uçuşu mesafedir.
   - **Açılar (`Roll, Pitch, Yaw`):** Marker kameraya tam karşıdan düz baktığında tüm açılar `0°` olacak şekilde referanslanmıştır.
   - **Ters Poz (`Cam@M`):** Marker'ı sabit dünya noktası kabul edip **kameranın (aracın) marker'a göre kendi 3B konumunu** (`-R^T * t`) verir.
   - **EMA Filtresi:** Anlık piksel gürültüsünü yumuşatır; açılarda `±180°` geçişinde sıçrama olmaması için dairesel ortalama kullanır.
3. **`main.py` / `pose_estimation.py` (Arayüz ve Test):** İki modülü bağlar, eksenleri çizer ve `[t]` / `[l]` kısayollarıyla test kaydı alır.

## 3. Kamera Kalibrasyonu (`calibrate.py`)

Her kamera lensinin odak uzaklığı (`fx, fy`) ve mercek bükülmesi (`dist`) farklıdır. Farklı bir bilgisayarda veya sualtı kamerasında ölçüm yapmadan önce tek seferlik kalibrasyon gerekir:

~~~bash
python3 calibrate.py --mod chessboard --sutun 9 --satir 6 --kare 2.6 --oto
~~~

- `--oto` modu tahta yeterince sabit tutulduğunda (`3.5 px` altı titreme, `0.8 sn`) kareyi otomatik kaydeder.
- Kayıt sırasında `findChessboardCornersSB` ile alt-piksel köşe tespiti yapılır; ardından iki turlu hesaplama ile yüksek hatalı kareler otomatik elenir.

### Mevcut Kalibrasyon Özeti (`data/camera_calib.npz`)

- **Çözünürlük:** `1280x720` (`MJPG`, 30 FPS)
- **Desen:** `9x6` satranç tahtası (`8x5` iç köşe, `2.6 cm` kare), 25/25 kare
- **Final RMS Hatası:** `0.1446 px` (Min: `0.070 px`, Max: `0.294 px`) — `< 0.35 px` mükemmel seviye
- **Kamera Parametreleri:** `fx = 758.08`, `fy = 756.05`, `cx = 648.50`, `cy = 356.97` (`~80.3°` yatay görüş açısı)

## 4. Kullanım Örnekleri ve Kısayollar

~~~bash
# Tek tip marker boyutu ile calistirma (siyah dis cerceve kenari cm)
python3 main.py --sozluk 4x4 --boyut 13.7

# Farkli ID'lerde farkli boyutlar kullanma
python3 main.py --sozluk 4x4 --boyut 13.7 --boyutlar 0:13.7,1:10.0

# Harici kamera (2) veya video dosyasi ile test
python3 main.py --kaynak 2 --boyut 13.7
python3 main.py --kaynak kayit.mp4 --boyut 13.7
~~~

- **`[t]`:** 3 saniye geri sayım başlatır, ardından 15 karenin ortalamasını ve titreşimini (`±cm`) terminale basar.
- **`[l]`:** O anki (veya son 1.5 saniyedeki) poz verisini terminale yazar.
- **`[r]`:** EMA filtresini sıfırlar.
- **`[q]`:** Programdan çıkar.

## 5. Doğrulama Test Sonuçları

Test koşulları: `DICT_4X4_50`, Marker ID `27`, kenar uzunluğu `13.7 cm`, `EMA = 0.3`, 15 kare ortalaması.

| Gerçek Mesafe | Açı / Yaw | `Z` (cm) | `Dist` (cm) | Hata (`Dist`) |
| :--- | :--- | :---: | :---: | :---: |
| 50 cm | Düz (`-1.5°`) | 49.67 | 50.33 ±0.05 | %0.66 |
| 100 cm | Düz (`-3.9°`) | 99.28 | 99.50 ±0.13 | %0.50 |
| 100 cm | Sol (`-61.4°`) | 96.28 | 101.28 ±0.22 | %1.28 |
| 100 cm | Sağ (`+62.0°`) | 94.97 | 103.69 ±0.11 | %3.69 |
| 150 cm | Düz (`-1.4°`) | 150.82 | 151.52 ±0.37 | %1.01 |
| 150 cm | Sol (`-52.3°`) | 139.75 | 148.52 ±0.18 | %0.99 |
| 150 cm | Sağ (`+55.1°`) | 138.41 | 151.92 ±0.58 | %1.28 |

## 6. Sualtı Geçiş Notu

Kuru ortamda alınan kalibrasyon yalnızca havada geçerlidir. Araç havuza girdiğinde suyun kırılma indisi (`n ≈ 1.333`) nedeniyle kameranın etkin odak uzaklığı değişir; bu yüzden kamera sualtı muhafazası içindeyken su altında `calibrate.py` ile yeni bir `camera_calib.npz` üretilmelidir.
