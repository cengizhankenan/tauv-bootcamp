# Geliştirme Aşamaları (`aruco_position`)

1. **Ortam ve Başlangıç Demosu:** `opencv-contrib-python` (4.7+) ve `numpy` ile `DICT_4X4_50` tespiti ve temel 3B eksen çizimi doğrulandı.
2. **Kamera Kalibrasyonu (`calibrate.py`):** `1280x720` (`MJPG`, 30 FPS) çözünürlükte `9x6` satranç tahtasıyla (`2.6 cm` kare), arka plan taraması, eller serbest otomatik çekim (`--oto`), `findChessboardCornersSB` ve 2 turlu kare elemesi eklendi. 25/25 kare ile **0.1446 px RMS** (`fx=758.08`, `fy=756.05`) elde edilip `data/camera_calib.npz` kaydedildi.
3. **Modüler Mimari:** Prototip `camera_source.py` (platform uyumlu kamera/video okuma), `pose_estimator.py` (`SOLVEPNP_IPPE_SQUARE`, 6-DoF poz, R/P/Y, ters kamera konumu `Cam@M`, ID bazlı boyut haritası, EMA) ve `main.py` / `pose_estimation.py` (görselleştirme ve ölçüm loglama) olarak ayrıldı.
4. **Doğrulama ve Dokümantasyon:** `DICT_4X4_50` (ID `27`, `13.7 cm`, `EMA=0.3`) ile 50, 100 ve 150 cm düz eksende **%0.50 – %1.01** hata oranı ve `±52°–62°` açılı kararlı algılama doğrulandı; teknik rehber ve kod içi açıklamalar tamamlandı.
