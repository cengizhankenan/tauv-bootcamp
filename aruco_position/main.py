"""
TAUV - Canli ArUco Poz Kestirimi Arayuzu ve Test Araci
------------------------------------------------------
CameraSource ve ArucoPoseEstimator modullerini birlestirir.
Ekrana 3B eksenleri ve verileri cizer; [t] ve [l] tuslariyla olcum kaydeder.
"""

import argparse
import time
import cv2
import numpy as np
from camera_source import CameraSource
from pose_estimator import ArucoPoseEstimator


# --- 1. BOLUM: YARDIMCI FONKSIYONLAR ---
def boyut_haritasi_coz(metin):
    """'0:13.7,1:10.0' gibi metni {0: 13.7, 1: 10.0} sozlugune cevirir."""
    harita = {}
    if not metin:
        return harita
    for parca in metin.split(","):
        k, v = parca.split(":")
        harita[int(k.strip())] = float(v.strip())
    return harita


def aci_ort(acilar):
    """Test sirasinda toplanan acilarin dairesel ortalamasini hesaplar."""
    rad = np.radians(acilar)
    return float(np.degrees(np.arctan2(np.mean(np.sin(rad)), np.mean(np.cos(rad)))))


# --- 2. BOLUM: ANA CALISMA DONGUSU ---
def main():
    parser = argparse.ArgumentParser(description="TAUV Moduler ArUco Poz Kestirimi")
    parser.add_argument("--kalib", default="data/camera_calib.npz", help="Kalibrasyon dosyasi")
    parser.add_argument("--sozluk", choices=["4x4", "5x5", "6x6"], default="4x4")
    parser.add_argument("--boyut", type=float, default=13.7, help="Varsayilan marker boyutu (cm)")
    parser.add_argument("--boyutlar", default="", help="ID bazli boyutlar, or: 0:13.7,1:10.0")
    parser.add_argument("--ema", type=float, default=0.3, help="EMA yumusatma katsayisi (0.1-1.0)")
    parser.add_argument("--kaynak", default="0", help="Kamera indeksi (0) veya video yolu")
    parser.add_argument("--gecikme", type=float, default=3.0, help="[t] testi geri sayim suresi (sn)")
    args = parser.parse_args()

    # Sayisal girdi kamera indeksi, metin girdi video dosya yolu kabul edilir
    kaynak = int(args.kaynak) if args.kaynak.isdigit() else args.kaynak
    size_map = boyut_haritasi_coz(args.boyutlar)

    estimator = ArucoPoseEstimator(
        calib_path=args.kalib,
        dict_name=args.sozluk,
        default_size_cm=args.boyut,
        size_map=size_map,
        ema_alpha=args.ema,
    )

    print(f"Kalibrasyon: {args.kalib} (RMS: {estimator.rms:.4f} px)")
    print(f"Sozluk: {args.sozluk} | Varsayilan boyut: {args.boyut} cm | EMA: {args.ema}")
    print("Kontroller -> [t]: 3sn gecikmeli olcum | [l]: Anlik log | [r]: EMA sifirla | [q]: Cikis")

    onceki_t = time.perf_counter()
    son_pozlar = []
    son_gorulme_t = 0.0

    # [t] tusuyla baslatilan eller serbest 15 karelik test durumu
    test_aktif = False
    test_baslangic = 0.0
    test_zaman_asimi = 0.0
    test_ornekler = []
    hedef_ornek = 15

    with CameraSource(source=kaynak) as cam:
        while True:
            kare = cam.read()
            if kare is None:
                continue

            simdi = time.perf_counter()
            fps = 1.0 / max(simdi - onceki_t, 1e-6)
            onceki_t = simdi

            # --- 3. BOLUM: TESPIT VE POZ HESAPLAMA ---
            pozlar, koseler, idler = estimator.estimate(kare)
            if pozlar:
                son_pozlar = pozlar
                son_gorulme_t = simdi

            # --- 4. BOLUM: EKRAN CIZIMLERI ---
            cv2.putText(
                kare,
                f"FPS: {fps:.1f} | {args.sozluk} ({args.boyut} cm) | RMS: {estimator.rms:.2f}px",
                (15, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65,
                (255, 255, 255),
                2,
            )

            if idler is not None and len(idler) > 0:
                cv2.aruco.drawDetectedMarkers(kare, koseler, idler)

            for satir, p in enumerate(pozlar):
                # Kirmizi=X, Yesil=Y, Mavi=Z 3B eksen cubuklarini ciz
                cv2.drawFrameAxes(
                    kare,
                    estimator.K,
                    estimator.dist,
                    p.rvec,
                    p.tvec,
                    (p.size_cm / 100.0) * 0.6,
                )
                if satir < 4:
                    y0 = 65 + satir * 58
                    cv2.putText(
                        kare,
                        f"ID:{p.marker_id} | X:{p.x_cm:+.1f} Y:{p.y_cm:+.1f} Z:{p.z_cm:.1f} cm | Dist:{p.distance_cm:.1f} cm",
                        (15, y0),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.65,
                        (0, 255, 0),
                        2,
                    )
                    cv2.putText(
                        kare,
                        f"      Roll:{p.roll_deg:+.1f} Pitch:{p.pitch_deg:+.1f} Yaw:{p.yaw_deg:+.1f} deg | Cam@M:({p.cam_pos_cm[0]:+.0f},{p.cam_pos_cm[1]:+.0f},{p.cam_pos_cm[2]:+.0f})",
                        (15, y0 + 24),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.55,
                        (0, 220, 255),
                        2,
                    )

            # --- 5. BOLUM: GECIKMELI DOGRULAMA TESTI ([t]) ---
            if test_aktif:
                if simdi < test_baslangic:
                    kalan = test_baslangic - simdi
                    cv2.putText(
                        kare,
                        f"POZISYON AL: {kalan:.1f} sn",
                        (15, cam.actual_height - 55),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        1.0,
                        (0, 220, 255),
                        3,
                    )
                else:
                    if pozlar:
                        test_ornekler.append(pozlar[0])
                    cv2.putText(
                        kare,
                        f"OLCULUYOR: {len(test_ornekler)}/{hedef_ornek}",
                        (15, cam.actual_height - 55),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        1.0,
                        (0, 255, 0),
                        3,
                    )
                    if len(test_ornekler) >= hedef_ornek:
                        z_ort = float(np.mean([p.z_cm for p in test_ornekler]))
                        d_ort = float(np.mean([p.distance_cm for p in test_ornekler]))
                        d_std = float(np.std([p.distance_cm for p in test_ornekler]))
                        x_ort = float(np.mean([p.x_cm for p in test_ornekler]))
                        y_ort = float(np.mean([p.y_cm for p in test_ornekler]))
                        r_ort = aci_ort([p.roll_deg for p in test_ornekler])
                        p_ort = aci_ort([p.pitch_deg for p in test_ornekler])
                        yaw_ort = aci_ort([p.yaw_deg for p in test_ornekler])
                        mid = test_ornekler[0].marker_id
                        print(
                            f"\a| ID:{mid} | Z:{z_ort:.2f} cm | Dist:{d_ort:.2f} ±{d_std:.2f} cm "
                            f"| X:{x_ort:+.1f} Y:{y_ort:+.1f} "
                            f"| R:{r_ort:+.1f} P:{p_ort:+.1f} Y:{yaw_ort:+.1f} |",
                            flush=True,
                        )
                        test_aktif = False
                        test_ornekler = []
                    elif simdi > test_zaman_asimi:
                        print("Test zaman asimi: Yeterli karede marker gorunmedi.")
                        test_aktif = False
                        test_ornekler = []

            cv2.putText(
                kare,
                "[t]: 3sn Test  [l]: Anlik Log  [r]: Sifirla  [q]: Cikis",
                (15, cam.actual_height - 18),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.58,
                (255, 255, 255),
                2,
            )

            cv2.imshow("TAUV ArUco Pose Estimation", kare)

            # --- 6. BOLUM: KLAVYE KONTROLLERI ---
            tus = cv2.waitKey(1) & 0xFF
            if tus == ord("t") and not test_aktif:
                test_aktif = True
                test_ornekler = []
                test_baslangic = simdi + args.gecikme
                test_zaman_asimi = test_baslangic + 5.0
                print(f"Gecikmeli olcum baslatildi ({args.gecikme:.0f} sn sonra 15 kare ortalanacak)...")
            elif tus == ord("l"):
                # Tam tusa basarken marker anlik kaybolduysa son 1.5 sn verisini kullan
                hedef = pozlar if pozlar else (son_pozlar if (simdi - son_gorulme_t) <= 1.5 else [])
                if not hedef:
                    print("Log: Son 1.5 saniyede gorunur marker yok.")
                else:
                    etiket = "" if pozlar else " (son gecerli)"
                    for p in hedef:
                        print(
                            f"| ID:{p.marker_id} | Z:{p.z_cm:.2f} cm | Dist:{p.distance_cm:.2f} cm "
                            f"| X:{p.x_cm:+.1f} Y:{p.y_cm:+.1f} "
                            f"| R:{p.roll_deg:+.1f} P:{p.pitch_deg:+.1f} Y:{p.yaw_deg:+.1f} |{etiket}"
                        )
            elif tus == ord("r"):
                estimator.reset_filter()
                print("EMA filtresi sifirlandi.")
            elif tus == ord("q"):
                break

    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
