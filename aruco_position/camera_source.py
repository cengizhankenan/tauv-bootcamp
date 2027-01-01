"""
TAUV - Kamera ve Video Kaynagi Modulu
-------------------------------------
Bu modul donanim/kaynak erisimini goruntu isleme kodundan ayirir.
Ileride laptop kamerasi yerine sualti kamerasi, USB kamera veya
kayitli video dosyasi baglandiginda yalnizca bu dosya degisir.
"""

import sys
import cv2


class CameraSource:
    def __init__(self, source=0, width=1280, height=720, fps=30, max_failures=10):
        """
        source       : Kamera indeksi (0, 1, ...) veya video dosya yolu ("test.mp4")
        width/height : Hedef cozunurluk (kalibrasyon ile ayni olmali: 1280x720)
        fps          : Hedef kare hizi
        max_failures : Arka arkaya okunamayan kare sayisi bu siniri asarsa hata verir
        """
        self.source = source
        self.width = width
        self.height = height
        self.fps = fps
        self.max_failures = max_failures
        self._failures = 0

        # --- 1. BOLUM: KAYNAK ACILISI VE PLATFORM UYUMU ---
        if isinstance(source, int):
            # Linux'ta V4L2 + MJPG kullanmak yuksek cozunurlukte 30 FPS'i korur.
            # Windows/macOS'ta V4L2 bulunmadigi icin varsayilan surucu kullanilir.
            if sys.platform.startswith("linux"):
                self.cap = cv2.VideoCapture(source, cv2.CAP_V4L2)
                self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            else:
                self.cap = cv2.VideoCapture(source)

            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            self.cap.set(cv2.CAP_PROP_FPS, fps)
        else:
            # Video dosyasi veya ag akisi (RTSP/GStreamer)
            self.cap = cv2.VideoCapture(source)

        if not self.cap.isOpened():
            raise RuntimeError(f"Kamera/kaynak acilamadi: {source}")

        # Kameranin gercekte uyguladigi degerleri oku
        self.actual_width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.actual_height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.actual_fps = float(self.cap.get(cv2.CAP_PROP_FPS))

    # --- 2. BOLUM: GUVENLI KARE OKUMA ---
    def read(self):
        """Tek bir BGR kare dondurur; gecici kopmalarda None doner."""
        ok, frame = self.cap.read()
        if not ok:
            self._failures += 1
            if self._failures >= self.max_failures:
                raise RuntimeError("Kamera akisi kesildi.")
            return None
        self._failures = 0
        return frame

    # --- 3. BOLUM: KAYNAK KAPATMA (with blogu destegi) ---
    def release(self):
        if self.cap is not None:
            self.cap.release()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.release()
