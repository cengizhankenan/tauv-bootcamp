import os
import sys

if len(sys.argv) < 2:
    print("Kullanim: python3 agir_is.py 2")
    sys.exit(1)

try:
    target_core = int(sys.argv[1])
    os.sched_setaffinity(0, {target_core})
except (ValueError, OSError) as e:
    print(f"Hata: Cekirdek {sys.argv[1]} atanamadi -> {e}")
    sys.exit(1)

print(f"Agir is basladi | PID: {os.getpid()} | Bagli cekirdek: {os.sched_getaffinity(0)}")
print("Durdurmak icin Ctrl+C tuslarina basin.")

x = 1.0001
try:
    while True:
        x = (x * 1.000001) ** 0.5
        if x > 1000.0:
            x = 1.0001
except KeyboardInterrupt:
    print("\nAgir is durduruldu.")
