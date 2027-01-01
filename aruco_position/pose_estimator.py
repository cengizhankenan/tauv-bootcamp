"""
TAUV - ArUco 3B Poz Kestirimi Modulu
------------------------------------
Gorsellestirme veya kamera donanimindan tamamen bagimsizdir.
Bir BGR kare alir; tespit edilen her marker icin 6 serbestlik dereceli
(X, Y, Z, Roll, Pitch, Yaw) ve EMA ile yumusatilmis verileri dondurur.
"""

from dataclasses import dataclass
import cv2
import numpy as np

# --- 1. BOLUM: SOZLUKLER VE REFERANS EKSEN ---
SOZLUKLER = {
    "4x4": cv2.aruco.DICT_4X4_50,
    "5x5": cv2.aruco.DICT_5X5_250,
    "6x6": cv2.aruco.DICT_6X6_250,
}

# OpenCV'de marker kameraya duz baktiginda donus matrisi diag(1, -1, -1) olur.
# Bu referans matrisle carparak "tam karsidan bakan duz marker = 0 derece"
# olacak sekilde Roll, Pitch, Yaw acilarini sifirliyoruz.
R_REF = np.diag([1.0, -1.0, -1.0])


@dataclass
class MarkerPose:
    """Tek bir ArUco marker icin hesaplanan tum 3B poz ciktilarini tutar."""
    marker_id: int
    x_cm: float          # Kameraya gore yatay konum (+ sag, - sol)
    y_cm: float          # Kameraya gore dikey konum (+ asagi, - yukari)
    z_cm: float          # Kameradan marker duzlemine dik derinlik
    distance_cm: float   # Kus ucusu Oklid mesafesi: sqrt(X^2 + Y^2 + Z^2)
    roll_deg: float      # Kendi ekseninde donme (saat yonu / tersi)
    pitch_deg: float     # One / arkaya egilme
    yaw_deg: float       # Saga / sola donme
    cam_pos_cm: tuple    # Ters poz: Kameranin marker merkezine gore (X, Y, Z) konumu
    size_cm: float       # Hesaplamada kullanilan fiziksel marker kenari
    rvec: np.ndarray     # OpenCV donus vektoru (eksen cizimi icin)
    tvec: np.ndarray     # OpenCV oteleme vektoru, metre cinsinden


# --- 2. BOLUM: MATEMATIKSEL YARDIMCI FONKSIYONLAR ---
def rvec_to_rpy(rvec):
    """Rodrigues donus vektorunu (rvec) Roll, Pitch, Yaw acilarina (derece) cevirir."""
    R, _ = cv2.Rodrigues(rvec)
    R_rel = R @ R_REF
    sy = np.sqrt(R_rel[0, 0] ** 2 + R_rel[1, 0] ** 2)

    # Gimbal lock (tekillik) kontrolu
    if sy > 1e-6:
        pitch = np.degrees(np.arctan2(R_rel[2, 1], R_rel[2, 2]))
        yaw = np.degrees(np.arctan2(-R_rel[2, 0], sy))
        roll = np.degrees(np.arctan2(R_rel[1, 0], R_rel[0, 0]))
    else:
        pitch = np.degrees(np.arctan2(-R_rel[1, 2], R_rel[1, 1]))
        yaw = np.degrees(np.arctan2(-R_rel[2, 0], sy))
        roll = 0.0
    return float(roll), float(pitch), float(yaw), R


def aci_ema(eski, yeni, alpha):
    """
    Acilar icin dairesel Ustsel Hareketli Ortalama (EMA).
    +179 ile -179 derece gecisinde ortalamanin 0 dereceye sicramasini onler.
    """
    fark = (yeni - eski + 180.0) % 360.0 - 180.0
    sonuc = eski + alpha * fark
    return float((sonuc + 180.0) % 360.0 - 180.0)


# --- 3. BOLUM: ANA POZ KESTIRICI SINIFI ---
class ArucoPoseEstimator:
    def __init__(
        self,
        calib_path="data/camera_calib.npz",
        dict_name="4x4",
        default_size_cm=13.7,
        size_map=None,
        ema_alpha=0.3,
    ):
        # Kalibrasyon matrisini (K) ve lens bukulme katsayilarini (dist) yukle
        veri = np.load(calib_path)
        self.K = veri["camera_matrix"].astype(np.float64)
        self.dist = veri["dist_coeffs"].astype(np.float64)
        self.rms = float(veri["reprojection_error"]) if "reprojection_error" in veri else -1.0

        self.dict_name = dict_name
        self.default_size_cm = float(default_size_cm)
        self.size_map = size_map or {}     # Ornek: {0: 13.7, 1: 10.0}
        self.ema_alpha = float(ema_alpha)  # Kucuk alpha = daha yumusak ama daha yavas tepki

        # OpenCV 4.7+ modern ArUco dedektor API'si
        sozluk = cv2.aruco.getPredefinedDictionary(SOZLUKLER[dict_name])
        self.detector = cv2.aruco.ArucoDetector(sozluk, cv2.aruco.DetectorParameters())
        self._filtre_durum = {}

    def reset_filter(self):
        """Tum marker'larin gecmis EMA belleğini temizler."""
        self._filtre_durum.clear()

    def _obje_noktalari(self, size_cm):
        """
        Marker'in kendi 3B koordinat sistemindeki 4 kosesini (metre) uretir.
        Sira OpenCV'nin tespit sirasina uyar: Sol-Ust, Sag-Ust, Sag-Alt, Sol-Alt.
        """
        yarim = (size_cm / 100.0) / 2.0
        return np.array(
            [
                [-yarim,  yarim, 0.0],
                [ yarim,  yarim, 0.0],
                [ yarim, -yarim, 0.0],
                [-yarim, -yarim, 0.0],
            ],
            dtype=np.float32,
        )

    def estimate(self, frame_bgr):
        """Karedeki tum ArUco marker'lari bulur ve 3B poz listesi dondurur."""
        gri = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        koseler, idler, _ = self.detector.detectMarkers(gri)
        sonuclar = []

        if idler is None or len(idler) == 0:
            return sonuclar, koseler, idler

        id_listesi = np.asarray(idler).flatten()
        for i, mid in enumerate(id_listesi):
            mid = int(mid)
            size_cm = float(self.size_map.get(mid, self.default_size_cm))
            obj_pts = self._obje_noktalari(size_cm)

            # SOLVEPNP_IPPE_SQUARE: Duzlemsel kare hedefler icin ozel olarak
            # tasarlanmis, ayna belirsizligini en aza indiren PnP cozucusudur.
            basarili, rvec, tvec = cv2.solvePnP(
                obj_pts,
                koseler[i][0],
                self.K,
                self.dist,
                flags=cv2.SOLVEPNP_IPPE_SQUARE,
            )
            if not basarili:
                continue

            # Konumu metreden santimetreye cevir ve acilari hesapla
            x, y, z = (tvec.flatten() * 100.0).tolist()
            roll, pitch, yaw, R = rvec_to_rpy(rvec)

            # EMA filtresi: Anlik piksel titremelerini bastirir
            if mid not in self._filtre_durum:
                self._filtre_durum[mid] = [x, y, z, roll, pitch, yaw]
            else:
                a = self.ema_alpha
                ex, ey, ez, er, ep, eyaw = self._filtre_durum[mid]
                self._filtre_durum[mid] = [
                    ex + a * (x - ex),
                    ey + a * (y - ey),
                    ez + a * (z - ez),
                    aci_ema(er, roll, a),
                    aci_ema(ep, pitch, a),
                    aci_ema(eyaw, yaw, a),
                ]

            fx, fy, fz, fr, fp, fyaw = self._filtre_durum[mid]
            mesafe = float(np.sqrt(fx**2 + fy**2 + fz**2))

            # Ters poz donusumu: P_cam_in_marker = -R^T * t
            # Sualti aracinin sabit bir kapıya/hedefe gore kendi konumunu verir.
            cam_pos = tuple(((-R.T @ tvec).flatten() * 100.0).tolist())

            sonuclar.append(
                MarkerPose(
                    marker_id=mid,
                    x_cm=fx,
                    y_cm=fy,
                    z_cm=fz,
                    distance_cm=mesafe,
                    roll_deg=fr,
                    pitch_deg=fp,
                    yaw_deg=fyaw,
                    cam_pos_cm=cam_pos,
                    size_cm=size_cm,
                    rvec=rvec,
                    tvec=tvec,
                )
            )

        return sonuclar, koseler, idler
