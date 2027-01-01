# TAUV ArUco 3B Poz Kestirimi (`aruco_position`)

Tek kamera ile ArUco işaretçilerini algılayıp 3 boyutlu konum (`X, Y, Z`, mesafe) ve yönelim (`Roll, Pitch, Yaw`) hesaplayan modüler Python yazılımı.

## Hızlı Başlangıç

~~~bash
pip install -r requirements.txt
python3 main.py --sozluk 4x4 --boyut 13.7
~~~

*(Alternatif olarak `python3 pose_estimation.py --sozluk 4x4 --boyut 13.7` de aynı şekilde çalışır.)*

## Klasör Yapısı

- `camera_source.py` — Kamera ve video akışı okuma modülü
- `pose_estimator.py` — ArUco tespiti, 3B poz kestirimi ve EMA filtresi
- `main.py` & `pose_estimation.py` — Canlı görselleştirme ve ölçüm arayüzü
- `calibrate.py` — Eller serbest kamera kalibrasyon aracı
- `data/camera_calib.npz` — Kalibre edilmiş kamera parametreleri (`0.1446 px` RMS)

## Dokümantasyon

- **[Teknik Rehber ve Doğrulama Sonuçları](docs/teknik_rehber.md):** Sistemin çalışma mantığı, koordinat eksenleri, kalibrasyon adımları ve 50–150 cm doğrulama tablosu.
- **[Geliştirme Aşamaları](docs/gunluk_adimlar.md):** Projenin ilk demoda başlayıp son haline gelme özeti.
