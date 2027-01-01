"""
TAUV - Yuksek Hassasiyetli Kamera Kalibrasyon Araci
---------------------------------------------------
Kameranin ic parametrelerini (odak uzakligi fx/fy, optik merkez cx/cy) ve
lens bukulme katsayilarini (dist) hesaplayip data/camera_calib.npz olarak kaydeder.

Ozellikler:
- Satranc tahtasi (chessboard) ve ChArUco tahtasi destegi
- Onizleme 30 FPS aksin diye arka plan is parcacigi (thread) ile tarama
- Tek kisiyle rahat cekim icin sabitlik kontrollu otomatik cekim (--oto)
- Kayit aninda alt-piksel hassasiyetli findChessboardCornersSB kullanimi
- Iki turlu otomatik eleme: Bulanik/hatali kareleri cikarip yeniden hesaplama
"""

import argparse
import os
import sys
import threading
import time
import cv2
import numpy as np

SOZLUKLER = {
    "4x4": cv2.aruco.DICT_4X4_50,
    "5x5": cv2.aruco.DICT_5X5_250,
    "6x6": cv2.aruco.DICT_6X6_250,
}

# --- 1. BOLUM: KOMUT SATIRI PARAMETRELERI ---
parser = argparse.ArgumentParser(description="TAUV Yuksek Hassasiyetli Kamera Kalibrasyonu")
parser.add_argument("--mod", choices=["chessboard", "charuco"], default="chessboard")
parser.add_argument("--sutun", type=int, default=9, help="Tahtadaki toplam yatay kare sayisi")
parser.add_argument("--satir", type=int, default=6, help="Tahtadaki toplam dikey kare sayisi")
parser.add_argument("--kare", type=float, default=2.6, help="Tek bir karenin kenari (cm)")
parser.add_argument("--marker", type=float, default=2.05, help="ChArUco ic marker kenari (cm)")
parser.add_argument("--sozluk", choices=["4x4", "5x5", "6x6"], default="6x6")
parser.add_argument("--legacy", action="store_true", help="Eski tip ChArUco duzeni icin")
parser.add_argument("--kamera", type=int, default=0, help="Kamera indeksi")
parser.add_argument("--cikti", default="data/camera_calib.npz", help="Kayit yolu")
parser.add_argument("--oto", action="store_true", help="Eller serbest otomatik cekim modu")
parser.add_argument("--hedef", type=int, default=25, help="Otomatik mod hedef kare sayisi")
parser.add_argument("--bekle", type=float, default=0.8, help="Sabit tutma suresi (saniye)")
parser.add_argument("--titreme", type=float, default=3.5, help="Maksimum izin verilen titreme (px)")
args = parser.parse_args()

kare_m = args.kare / 100.0
marker_m = args.marker / 100.0

# --- 2. BOLUM: KALIBRASYON TAHTASI TANIMI ---
if args.mod == "chessboard":
    # 9x6 karelik bir tahtada 8x5 = 40 adet ic kose bulunur
    ic_kose = (args.sutun - 1, args.satir - 1)
    objp = np.zeros((ic_kose[0] * ic_kose[1], 3), np.float32)
    objp[:, :2] = np.mgrid[0:ic_kose[0], 0:ic_kose[1]].T.reshape(-1, 2) * kare_m
    kriter = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.0005)
    tahta = charuco_det = None
else:
    ic_kose = objp = kriter = None
    sozluk = cv2.aruco.getPredefinedDictionary(SOZLUKLER[args.sozluk])
    tahta = cv2.aruco.CharucoBoard((args.sutun, args.satir), kare_m, marker_m, sozluk)
    tahta.setLegacyPattern(args.legacy)
    charuco_det = cv2.aruco.CharucoDetector(tahta)


# --- 3. BOLUM: KOSE TARAMA VE SABITLIK FONKSIYONLARI ---
def poz_farki(p1, p2):
    """Iki karedeki kose konumlarinin ortalama piksel kaymasini olcer."""
    a = np.asarray(p1, dtype=np.float32).reshape(-1, 2)
    b = np.asarray(p2, dtype=np.float32).reshape(-1, 2)
    if a.shape == b.shape:
        # Tahta 180 derece donmus algilansa bile ters sirayi kiyasla
        fark_duz = float(np.mean(np.linalg.norm(a - b, axis=1)))
        fark_ters = float(np.mean(np.linalg.norm(a - b[::-1], axis=1)))
        return min(fark_duz, fark_ters)
    ozet_a = np.array([a[:, 0].mean(), a[:, 1].mean(), np.ptp(a[:, 0]), np.ptp(a[:, 1])])
    ozet_b = np.array([b[:, 0].mean(), b[:, 1].mean(), np.ptp(b[:, 0]), np.ptp(b[:, 1])])
    return float(np.linalg.norm(ozet_a - ozet_b))


def tahta_tara(gri, hassas=True):
    """
    hassas=False : Canli onizleme icin yari cozunurlukte hizli tarama (30 FPS)
    hassas=True  : Kayit aninda tam cozunurlukte yuksek hassasiyetli kose bulma
    """
    if args.mod == "chessboard":
        if hassas:
            bulundu = False
            koseler = None
            try:
                # SB (Sector Based) algoritmasi klasik yonteme gore daha dusuk RMS verir
                bulundu, koseler = cv2.findChessboardCornersSB(
                    gri,
                    ic_kose,
                    cv2.CALIB_CB_NORMALIZE_IMAGE | cv2.CALIB_CB_ACCURACY,
                )
            except Exception:
                bulundu = False

            if not bulundu:
                bulundu, koseler = cv2.findChessboardCorners(
                    gri,
                    ic_kose,
                    cv2.CALIB_CB_ADAPTIVE_THRESH + cv2.CALIB_CB_NORMALIZE_IMAGE,
                )
                if bulundu:
                    koseler = cv2.cornerSubPix(gri, koseler, (11, 11), (-1, -1), kriter)

            if not bulundu or koseler is None:
                return False, None, None, None
            anlik_obj = objp.reshape(-1, 1, 3).astype(np.float32)
            anlik_img = np.asarray(koseler, dtype=np.float32).reshape(-1, 1, 2)
            return True, anlik_obj, anlik_img, koseler
        else:
            kucuk = cv2.resize(gri, (0, 0), fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
            bulundu, koseler = cv2.findChessboardCorners(
                kucuk,
                ic_kose,
                cv2.CALIB_CB_ADAPTIVE_THRESH + cv2.CALIB_CB_NORMALIZE_IMAGE + cv2.CALIB_CB_FAST_CHECK,
            )
            if not bulundu:
                return False, None, None, None
            koseler = (koseler * 2.0).astype(np.float32)
            anlik_obj = objp.reshape(-1, 1, 3).astype(np.float32)
            anlik_img = np.asarray(koseler, dtype=np.float32).reshape(-1, 1, 2)
            return True, anlik_obj, anlik_img, koseler
    else:
        c_kose, c_id, _, _ = charuco_det.detectBoard(gri)
        if c_kose is None or c_id is None:
            return False, None, None, None
        pts_2d = np.asarray(c_kose, dtype=np.float32).reshape(-1, 2)
        ids_1d = np.asarray(c_id, dtype=np.int32).flatten()
        if len(ids_1d) < 6 or len(pts_2d) != len(ids_1d):
            return False, None, None, None
        obj_pts, img_pts = tahta.matchImagePoints(c_kose, c_id)
        if obj_pts is None or img_pts is None or len(obj_pts) < 6:
            return False, None, None, None
        pts_3d = np.asarray(obj_pts, dtype=np.float32).reshape(-1, 3)
        pts_img = np.asarray(img_pts, dtype=np.float32).reshape(-1, 2)
        # Tum koseler tek bir dogru uzerindeyse OpenCV matrisi cozemez
        if len(np.unique(np.round(pts_3d[:, 0], 4))) < 2 or len(np.unique(np.round(pts_3d[:, 1], 4))) < 2:
            return False, None, None, None
        return True, pts_3d.reshape(-1, 1, 3), pts_img.reshape(-1, 1, 2), pts_2d


# --- 4. BOLUM: IKI TURLU KALIBRASYON VE HATALI KARE ELEME ---
def kare_hatalarini_bul(obj_listesi, img_listesi, K, dist, rvecs, tvecs):
    """Her bir karenin tekil geri yansitma (reprojection) hatasini piksel olarak dondurur."""
    hatalar = []
    for i in range(len(obj_listesi)):
        proj, _ = cv2.projectPoints(obj_listesi[i], rvecs[i], tvecs[i], K, dist)
        fark = np.linalg.norm(
            img_listesi[i].reshape(-1, 2) - proj.reshape(-1, 2), axis=1
        )
        hatalar.append(float(np.sqrt(np.mean(fark ** 2))))
    return hatalar


def kalibrasyonu_hesapla(obj_listesi, img_listesi, w, h, cikti):
    """
    Tur 1: Tum karelerle kalibrasyon yapar ve her karenin hatasini olcer.
    Tur 2: Esik degerini asan bulanik/parlamali kareleri eleyip yeniden hesaplar.
    CALIB_FIX_K3: Standart lenslerde 6. derece bukulme katsayisinin asiri uydurmasini onler.
    """
    flags = cv2.CALIB_FIX_K3
    rms1, K1, dist1, rvecs1, tvecs1 = cv2.calibrateCamera(
        obj_listesi, img_listesi, (w, h), None, None, flags=flags
    )
    hatalar = kare_hatalarini_bul(obj_listesi, img_listesi, K1, dist1, rvecs1, tvecs1)
    medyan = float(np.median(hatalar))

    print(f"\n--- TUR 1 (Ham: {len(obj_listesi)} kare) ---")
    print(f"Ham RMS: {rms1:.4f} px | Min: {min(hatalar):.3f} | Medyan: {medyan:.3f} | Max: {max(hatalar):.3f}")

    esik = max(0.55, medyan * 1.35)
    temiz_idx = [i for i, e in enumerate(hatalar) if e <= esik]
    if len(temiz_idx) < 12 and len(obj_listesi) >= 14:
        sirali = np.argsort(hatalar)
        tutulacak = max(12, int(len(obj_listesi) * 0.7))
        temiz_idx = sorted(sirali[:tutulacak].tolist())

    rms, K, dist = rms1, K1, dist1
    kullanilan = len(obj_listesi)

    if len(temiz_idx) < len(obj_listesi) and len(temiz_idx) >= 10:
        elenen = [(i + 1, round(hatalar[i], 3)) for i in range(len(obj_listesi)) if i not in temiz_idx]
        print(f"Elenen yuksek hatali kareler (No, px): {elenen}")

        t_obj = [obj_listesi[i] for i in temiz_idx]
        t_img = [img_listesi[i] for i in temiz_idx]
        rms2, K2, dist2, _, _ = cv2.calibrateCamera(
            t_obj, t_img, (w, h), None, None, flags=flags
        )
        print(f"--- TUR 2 (Temiz: {len(t_obj)} kare) ---")
        print(f"Temiz RMS: {rms2:.4f} px")
        if rms2 < rms1:
            rms, K, dist = rms2, K2, dist2
            kullanilan = len(t_obj)

    os.makedirs(os.path.dirname(cikti) or ".", exist_ok=True)
    np.savez(
        cikti,
        camera_matrix=K,
        dist_coeffs=dist,
        reprojection_error=rms,
        image_size=np.array([w, h]),
    )

    fov_x = 2.0 * np.degrees(np.arctan(w / (2.0 * K[0, 0])))
    print("\n=== FINAL KALIBRASYON ===")
    print(f"Kaydedilen dosya : {cikti}")
    print(f"Kullanilan kare  : {kullanilan}/{len(obj_listesi)}")
    print(f"Final RMS hatasi : {rms:.4f} piksel")
    print(f"Yatay gorus acisi: {fov_x:.1f} derece")
    if rms < 0.35:
        print("Durum: MUKEMMEL (< 0.35 px)")
    elif rms < 0.55:
        print("Durum: IYI (< 0.55 px)")
    elif rms < 1.0:
        print("Durum: KABUL EDILEBILIR (0.55 - 1.0 px)")
    else:
        print("Durum: ZAYIF (> 1.0 px) - Sabitleme ve parlamayi kontrol et.")
    print("Kamera Matrisi (K):\n", K)
    print("Bukulme Katsayilari (dist):\n", dist.ravel())


# --- 5. BOLUM: KAMERA ACILISI VE ARKA PLAN TARAMA ---
if sys.platform.startswith("linux"):
    kamera = cv2.VideoCapture(args.kamera, cv2.CAP_V4L2)
    kamera.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
else:
    kamera = cv2.VideoCapture(args.kamera)

kamera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
kamera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
kamera.set(cv2.CAP_PROP_FPS, 30)

if not kamera.isOpened():
    print(f"HATA: Kamera ({args.kamera}) acilamadi.")
    raise SystemExit(1)

w = int(kamera.get(cv2.CAP_PROP_FRAME_WIDTH))
h = int(kamera.get(cv2.CAP_PROP_FRAME_HEIGHT))
hedef_fps = kamera.get(cv2.CAP_PROP_FPS)
fourcc_int = int(kamera.get(cv2.CAP_PROP_FOURCC))
fourcc_str = "".join([chr((fourcc_int >> (8 * i)) & 0xFF) for i in range(4)])

print(f"Mod: {args.mod} | {w}x{h} | Format: {fourcc_str} | FPS: {hedef_fps:.1f} | Oto: {args.oto}")
print(f"Ayarlar -> Hedef: {args.hedef} kare | Bekleme: {args.bekle}s | Titreme siniri: {args.titreme} px")
print("Kontroller -> [a]: Oto ac/kapat | [s/BOSLUK]: Manuel | [u]: Geri al | [c]: Hesapla | [q]: Cikis")

kilit = threading.Lock()
dur = False
son_gri = None
onizleme_gecerli = False
onizleme_koseler = None
onizleme_no = 0


def tarama_iscisi():
    """Ana goruntu dongusunu dondurmadan arka planda surekli tahta arar."""
    global onizleme_gecerli, onizleme_koseler, onizleme_no
    while not dur:
        with kilit:
            g = None if son_gri is None else son_gri.copy()
        if g is None:
            time.sleep(0.01)
            continue
        ok_t, _, _, cizim_pts = tahta_tara(g, hassas=False)
        with kilit:
            onizleme_gecerli = ok_t
            onizleme_koseler = cizim_pts
            onizleme_no += 1


isci = threading.Thread(target=tarama_iscisi, daemon=True)
isci.start()

# --- 6. BOLUM: CANLI CEKIM DONGUSU ---
obj_listesi, img_listesi = [], []
oto_aktif = args.oto
hata_sayaci = 0
kayit_flas = 0
son_islenen_no = -1
referans_pts = None
sabit_baslangic = None
oto_durum = "TAHTA ARANIYOR"
dolum_orani = 0.0
onceki_t = time.perf_counter()

try:
    while True:
        ok, kare = kamera.read()
        if not ok:
            hata_sayaci += 1
            if hata_sayaci >= 10:
                print("HATA: Kamera akisi koptu.")
                break
            continue
        hata_sayaci = 0

        simdi = time.perf_counter()
        fps = 1.0 / max(simdi - onceki_t, 1e-6)
        onceki_t = simdi

        gri = cv2.cvtColor(kare, cv2.COLOR_BGR2GRAY)
        with kilit:
            son_gri = gri
            gecerli = onizleme_gecerli
            cizim = None if onizleme_koseler is None else onizleme_koseler.copy()
            guncel_no = onizleme_no

        # Otomatik mod: Yeni bir acida yeterince sabit tutulursa otomatik kaydeder
        otomatik_cek = False
        if oto_aktif and guncel_no != son_islenen_no:
            son_islenen_no = guncel_no
            if not gecerli or cizim is None:
                referans_pts = None
                sabit_baslangic = None
                dolum_orani = 0.0
                oto_durum = "TAHTA ARANIYOR"
            elif len(img_listesi) > 0 and min(poz_farki(cizim, p) for p in img_listesi[-3:]) < 30.0:
                referans_pts = None
                sabit_baslangic = None
                dolum_orani = 0.0
                oto_durum = "YENI ACIYA / KOSEYE GEC"
            else:
                if referans_pts is None or poz_farki(cizim, referans_pts) > args.titreme:
                    referans_pts = cizim.copy()
                    sabit_baslangic = simdi
                    dolum_orani = 0.0
                    oto_durum = "SABIT TUT..."
                else:
                    gecen = simdi - sabit_baslangic
                    dolum_orani = min(gecen / args.bekle, 1.0)
                    oto_durum = "SABIT TUT..."
                    if gecen >= args.bekle:
                        otomatik_cek = True
                        referans_pts = None
                        sabit_baslangic = None
                        dolum_orani = 0.0

        if otomatik_cek:
            ok_s, a_obj, a_img, _ = tahta_tara(gri, hassas=True)
            if ok_s:
                obj_listesi.append(a_obj)
                img_listesi.append(a_img)
                kayit_flas = 8
                print(f"\aOTO kare kaydedildi ({len(obj_listesi)}/{args.hedef}) - {len(a_obj)} kose", flush=True)
                if len(obj_listesi) >= args.hedef:
                    kalibrasyonu_hesapla(obj_listesi, img_listesi, w, h, args.cikti)
                    break

        ekran = kare.copy()

        # Daha once kapsanan ekran bolgelerini mavi noktalarla goster
        for kayitli_img in img_listesi:
            for pt in kayitli_img.reshape(-1, 2):
                cv2.circle(ekran, (int(pt[0]), int(pt[1])), 3, (255, 180, 0), -1)

        if gecerli and cizim is not None:
            if args.mod == "chessboard":
                cv2.drawChessboardCorners(ekran, ic_kose, cizim, True)
            else:
                for px, py in cizim:
                    cv2.circle(ekran, (int(round(px)), int(round(py))), 5, (0, 255, 0), -1)

        if kayit_flas > 0:
            cv2.rectangle(ekran, (0, 0), (w - 1, h - 1), (0, 255, 0), 18)
            kayit_flas -= 1
        elif oto_aktif and dolum_orani > 0.0:
            cv2.rectangle(ekran, (0, 0), (w - 1, h - 1), (0, 220, 255), 10)
            bar_w = int(w * dolum_orani)
            cv2.rectangle(ekran, (0, 0), (bar_w, 18), (0, 220, 255), -1)

        ust_yazi = oto_durum if oto_aktif else ("HAZIR" if gecerli else "TAHTA ARANIYOR")
        renk = (0, 255, 0) if (kayit_flas > 0 or (not oto_aktif and gecerli)) else ((0, 220, 255) if dolum_orani > 0 else (0, 100, 255))
        cv2.putText(
            ekran,
            f"{len(obj_listesi)}/{args.hedef} | {ust_yazi}",
            (20, 62),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.25,
            renk,
            3,
        )
        cv2.putText(
            ekran,
            f"FPS: {fps:.1f} | Mod: {'OTO' if oto_aktif else 'MANUEL'} | [a]: Oto  [u]: Geri Al  [c]: Hesapla  [q]: Cikis",
            (20, h - 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.62,
            (255, 255, 255),
            2,
        )

        cv2.imshow("TAUV Kamera Kalibrasyonu", ekran)
        tus = cv2.waitKey(1) & 0xFF

        if tus == ord("a"):
            oto_aktif = not oto_aktif
            referans_pts = None
            sabit_baslangic = None
            dolum_orani = 0.0
            print(f"Otomatik cekim: {'ACIK' if oto_aktif else 'KAPALI'}")
        elif tus in (ord(" "), ord("s")):
            ok_s, a_obj, a_img, _ = tahta_tara(gri, hassas=True)
            if ok_s:
                obj_listesi.append(a_obj)
                img_listesi.append(a_img)
                kayit_flas = 8
                print(f"Manuel kare kaydedildi ({len(obj_listesi)}/{args.hedef}) - {len(a_obj)} kose")
            else:
                print("UYARI: Tahta net degil, kare kaydedilemedi.")
        elif tus == ord("u") and len(obj_listesi) > 0:
            obj_listesi.pop()
            img_listesi.pop()
            print(f"Son kare silindi. Kalan: {len(obj_listesi)}")
        elif tus in (ord("c"), 13, 10):
            if len(obj_listesi) < 10:
                print(f"En az 10 kare gerekli (su an: {len(obj_listesi)}).")
                continue
            kalibrasyonu_hesapla(obj_listesi, img_listesi, w, h, args.cikti)
            break
        elif tus == ord("q"):
            break
finally:
    dur = True
    isci.join(timeout=1.0)
    kamera.release()
    cv2.destroyAllWindows()
