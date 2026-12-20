import argparse
import csv
import time
from collections import deque
import numpy as np
import serial
import matplotlib.pyplot as plt


PULSE_CORRECTION = 0.7
HB_CORRECTION = 1.0


def calc_spo2(r_val: float) -> int:
    spo2 = 100.0 - (r_val - 0.5) * 4.0
    return int(np.clip(spo2, 70, 100))


def calc_hb(r_val: float) -> float:
    hb = (13.5 * r_val + 4.0) * HB_CORRECTION
    return float(np.clip(hb, 8.0, 20.0))


def calc_stress(bpm: float, avg_hr: float, hrv: float, stable: bool) -> int:
    stress = 0
    if stable:
        if bpm > 100:
            stress += 35
        elif bpm > 90:
            stress += 25
        elif bpm > 85:
            stress += 15
        elif bpm > 80:
            stress += 10
        elif bpm < 55:
            stress += 15

    if stable and hrv < 25:
        stress += 40
    elif hrv < 35:
        stress += 25
    elif hrv < 45:
        stress += 10

    if stable and avg_hr > 0:
        diff = abs(bpm - avg_hr)
        if diff > 20:
            stress += 20
        elif diff > 15:
            stress += 10

    return int(np.clip(stress, 0, 100))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", required=True, help="COM3 или /dev/ttyUSB0")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--log", default="session.csv", help="CSV для сохранения сырых данных")
    args = parser.parse_args()

    ser = serial.Serial(args.port, args.baud, timeout=1)
    time.sleep(2.0)
    ser.reset_input_buffer()

    print("Калибровка 5 сек: держите палец на датчике...")
    cal_ir = []
    t_cal_start = time.monotonic()
    while time.monotonic() - t_cal_start < 5.0:
        line = ser.readline().decode("utf-8", errors="ignore").strip()
        parts = line.split(",")
        if len(parts) == 3:
            try:
                ir = float(parts[0])
                cal_ir.append(ir)
            except ValueError:
                pass

    if not cal_ir:
        raise RuntimeError("Не пришли данные во время калибровки. Проверь порт и скетч.")

    min_ir, max_ir = min(cal_ir), max(cal_ir)
    print(f"Готово. Диапазон ИК: [{min_ir:.0f}, {max_ir:.0f}]")

    win_ir = deque(maxlen=3)
    win_red = deque(maxlen=3)
    buf_ir = deque(maxlen=40)
    buf_red = deque(maxlen=40)
    rr_intervals = deque(maxlen=30)
    hr_history = deque(maxlen=30)
    r_history = deque(maxlen=6)
    period_history = deque(maxlen=6)

    prev_ir = None
    rise_count = 0
    rising = False
    last_beat_ms = 0
    last_bpm = 70.0
    stable_counter = 0

    plot_t = deque(maxlen=200)
    plot_bpm = deque(maxlen=200)
    plot_spo2 = deque(maxlen=200)
    plot_hb = deque(maxlen=200)
    plot_stress = deque(maxlen=200)

    plt.ion()
    fig, axes = plt.subplots(2, 1, figsize=(9, 6), sharex=True)
    line_bpm, = axes[0].plot([], [], label="BPM")
    line_stress, = axes[0].plot([], [], label="Stress (%)")
    axes[0].set_ylim(0, 160)
    axes[0].legend(loc="upper right")
    axes[0].grid(True)

    line_spo2, = axes[1].plot([], [], label="SpO2 (%)")
    line_hb, = axes[1].plot([], [], label="Hb (g/dL)")
    axes[1].set_ylim(0, 105)
    axes[1].legend(loc="upper right")
    axes[1].grid(True)
    axes[1].set_xlabel("Время, с")

    t0 = time.monotonic()
    last_draw = 0.0

    with open(args.log, "w", newline="", encoding="utf-8") as f_csv:
        writer = csv.writer(f_csv)
        writer.writerow(["ir", "red", "arduino_ms", "bpm", "spo2", "hb", "stress"])

        try:
            while True:
                line = ser.readline().decode("utf-8", errors="ignore").strip()
                parts = line.split(",")
                if len(parts) != 3:
                    continue
                try:
                    ir_raw = float(parts[0])
                    red_raw = float(parts[1])
                    ms = int(parts[2])
                except ValueError:
                    continue

                win_ir.append(ir_raw)
                win_red.append(red_raw)
                ir = float(np.mean(win_ir))
                red = float(np.mean(win_red))

                finger = (min_ir - 50) <= ir <= (max_ir + 50)
                bpm = np.nan
                spo2 = np.nan
                hb = np.nan
                stress = np.nan

                if not finger:
                    buf_ir.clear()
                    buf_red.clear()
                    r_history.clear()
                    period_history.clear()
                    hr_history.clear()
                    rr_intervals.clear()
                    stable_counter = 0
                    prev_ir = ir
                else:
                    buf_ir.append(ir)
                    buf_red.append(red)

                    if prev_ir is not None and ir > prev_ir:
                        rise_count += 1
                        if not rising and rise_count > 3:
                            rising = True
                            if last_beat_ms == 0 or (ms - last_beat_ms) > 200:
                                if len(buf_ir) >= 10:
                                    ir_arr = np.array(buf_ir)
                                    red_arr = np.array(buf_red)
                                    ir_min, ir_max = ir_arr.min(), ir_arr.max()
                                    red_min, red_max = red_arr.min(), red_arr.max()

                                    if ir_max > ir_min and red_max > red_min and ir_min > 0 and red_min > 0:
                                        r_val = ((red_max - red_min) / red_min) / ((ir_max - ir_min) / ir_min)
                                        r_history.append(r_val)

                                        if last_beat_ms > 0:
                                            period = ms - last_beat_ms
                                            if 0 < period < 2000:
                                                period_history.append(period)
                                                rr_intervals.append(period)
                                                inst_hr = 60000.0 / period
                                                if 40 < inst_hr < 150:
                                                    hr_history.append(inst_hr)

                                        last_beat_ms = ms

                                        if len(period_history) > 2:
                                            mean_p = float(np.mean(period_history))
                                            mean_r = float(np.mean(r_history))
                                            bpm = float(np.clip((60000.0 / mean_p) * PULSE_CORRECTION, 40, 150))
                                            spo2 = calc_spo2(mean_r)
                                            hb = calc_hb(mean_r)

                                            if abs(bpm - last_bpm) < 10:
                                                stable_counter += 1
                                            else:
                                                stable_counter = 0
                                            is_stable = stable_counter > 5
                                            last_bpm = bpm

                                            if len(rr_intervals) > 5:
                                                diffs = np.abs(np.diff(np.array(rr_intervals)))
                                                diffs = diffs[diffs < 200]
                                                hrv = float(np.clip(50.0 - np.mean(diffs) / 10.0, 0, 100)) if len(diffs) else 50.0
                                            else:
                                                hrv = 50.0

                                            avg_hr = float(np.mean(hr_history)) if len(hr_history) > 5 else bpm
                                            stress = calc_stress(bpm, avg_hr, hrv, is_stable)

                                            print(
                                                f"BPM={bpm:.0f} SpO2={spo2}% Hb={hb:.1f} "
                                                f"Stress={stress}% ({'stable' if is_stable else 'init'})"
                                            )
                    else:
                        rising = False
                        rise_count = 0

                    prev_ir = ir

                writer.writerow([ir, red, ms, bpm, spo2, hb, stress])

                now_s = time.monotonic() - t0
                plot_t.append(now_s)
                plot_bpm.append(bpm)
                plot_spo2.append(spo2)
                plot_hb.append(hb)
                plot_stress.append(stress)

                if time.monotonic() - last_draw > 0.25:
                    t_arr = np.array(plot_t)
                    line_bpm.set_data(t_arr, np.array(plot_bpm))
                    line_stress.set_data(t_arr, np.array(plot_stress))
                    line_spo2.set_data(t_arr, np.array(plot_spo2))
                    line_hb.set_data(t_arr, np.array(plot_hb))
                    axes[1].set_xlim(max(0.0, now_s - 30.0), max(30.0, now_s))
                    fig.canvas.draw_idle()
                    fig.canvas.flush_events()
                    last_draw = time.monotonic()
        except KeyboardInterrupt:
            print("\nОстановлено. Лог сохранён в", args.log)
        finally:
            ser.close()


if __name__ == "__main__":
    main()