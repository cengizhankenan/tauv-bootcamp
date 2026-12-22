import csv
import datetime
import os
import sys
import time

if len(sys.argv) < 3:
    print("Kullanim: python3 kontrol_dongusu.py 2 ayni_cekirdek")
    sys.exit(1)

try:
    target_core = int(sys.argv[1])
    os.sched_setaffinity(0, {target_core})
except (ValueError, OSError) as e:
    print(f"Hata: Cekirdek {sys.argv[1]} atanamadi -> {e}")
    sys.exit(1)

label = sys.argv[2]
PERIOD = 0.010  # 10 ms (100 Hz)
ITERATIONS = 500  # 5 saniyelik olcum

policy_map = {
    getattr(os, "SCHED_OTHER", 0): "SCHED_OTHER",
    getattr(os, "SCHED_FIFO", 1): "SCHED_FIFO",
    getattr(os, "SCHED_RR", 2): "SCHED_RR",
}
policy_id = os.sched_getscheduler(0)
policy_name = policy_map.get(policy_id, str(policy_id))
rt_prio = os.sched_getparam(0).sched_priority

print(
    f"Test basladi: {label} | Cekirdek: {os.sched_getaffinity(0)} | "
    f"Politika: {policy_name} (prio={rt_prio}) | PID: {os.getpid()}"
)

records = []
start_wall = time.time()
start_perf = time.perf_counter()
next_time = start_perf + PERIOD

for i in range(1, ITERATIONS + 1):
    sleep_time = next_time - time.perf_counter()
    if sleep_time > 0:
        time.sleep(sleep_time)

    actual_perf = time.perf_counter()
    delay_ms = max(0.0, (actual_perf - next_time) * 1000.0)
    actual_wall = start_wall + (actual_perf - start_perf)
    ts = datetime.datetime.fromtimestamp(actual_wall).strftime("%H:%M:%S.%f")[:-3]
    records.append((i, ts, round(delay_ms, 4)))
    next_time += PERIOD

csv_name = f"sonuc_{label}.csv"
with open(csv_name, "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["iterasyon", "zaman_damgasi", "gecikme_ms"])
    writer.writerows(records)

delays = sorted(r[2] for r in records)
avg_ms = sum(delays) / len(delays)
p95_ms = delays[int(0.95 * (len(delays) - 1))]
max_ms = delays[-1]
over_1ms = sum(1 for d in delays if d > 1.0)
over_5ms = sum(1 for d in delays if d > 5.0)

print("\nIlk 5 zaman damgasi:")
for r in records[:5]:
    print(f"  #{r[0]:03d} | {r[1]} | gecikme: {r[2]:.3f} ms")

print(f"\n=== OZET ({label}) ===")
print(f"Cekirdek         : {target_core}")
print(f"Politika / Prio  : {policy_name} / {rt_prio}")
print(f"Ortalama Gecikme : {avg_ms:.3f} ms")
print(f"P95 Gecikme      : {p95_ms:.3f} ms")
print(f"Maksimum Gecikme : {max_ms:.3f} ms")
print(f"1 ms ustu sapma  : {over_1ms} / {ITERATIONS}")
print(f"5 ms ustu sapma  : {over_5ms} / {ITERATIONS}")
print(f"Kaydedilen CSV   : {csv_name}")
