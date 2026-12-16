#!/usr/bin/env python3
"""
Independent Unseen Synthetic & Adversarial Fixture Generator (v2).
Designed from PROTOCOL_v2_FREEZE.md specifications (NOT tuned on v1 failures).
"""

from __future__ import annotations

import io
from typing import List
import numpy as np
import openpyxl


def wb_to_bytes(wb: openpyxl.Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def _noisy(rng: np.random.Generator, n: int, loc: float = 20.0, scale: float = 5.0) -> List[float]:
    return [round(float(v), 6) for v in rng.normal(loc, scale, size=n)]


def make_unseen_clean_workbook(rng: np.random.Generator, idx: int) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Panel 1"
    pattern = idx % 6
    n = int(rng.integers(14, 36))

    if pattern == 0:
        # Standard clean + formula + shared control + identical cross-sheet variable
        ws.append(["Wavelength (nm)", "Vehicle Control", "Compound A", "Compound B", "Compound A (norm)"])
        x = np.linspace(250.0, 650.0, n)
        ctrl = _noisy(rng, n, 1.0, 0.2)
        a = _noisy(rng, n, 3.0, 0.5)
        b = _noisy(rng, n, 5.0, 0.7)
        for i in range(n):
            ws.append([round(float(x[i]), 2), ctrl[i], a[i], b[i], f"=C{i+2}/3.0"])
        ws2 = wb.create_sheet("Panel S1")
        ws2.append(["Wavelength (nm)", "Vehicle Control", "Fig S1 | Percentage of Compound A", "Compound C"])
        c = _noisy(rng, n, 7.0, 0.8)
        for i in range(n):
            ws2.append([round(float(x[i]), 2), ctrl[i], a[i], c[i]])

    elif pattern == 1:
        # Stacked vertical panels with subheaders & blank gaps + cross-sheet lower panel match
        ws.append(["ID", "Binary_Status", "Other_Bin"])
        for i in range(n):
            ws.append([f"s{i}", int(i % 2), int((i + 1) % 2)])
        ws.append([None, None, None])
        ws.append(["Sub-panel B", None, None])
        ws.append(["ID", "Cytokine_Alpha (pg/ml)", "Cytokine_Beta (pg/ml)"])
        y1 = _noisy(rng, n, 40.0, 8.0)
        y2 = _noisy(rng, n, 85.0, 12.0)
        for i in range(n):
            ws.append([f"s{i}", y1[i], y2[i]])

        ws2 = wb.create_sheet("Panel 2")
        ws2.append(["ID", "Stage_Code"])
        for i in range(n):
            ws2.append([f"s{i}", int((i % 3) + 1)])
        ws2.append(["Lower Block", None])
        ws2.append(["ID", "Cytokine_Alpha (pg/ml)"])
        for i in range(n):
            ws2.append([f"s{i}", y1[i]])

    elif pattern == 2:
        # Stacked panels with calendar/year headers (1900-2100) in lower block + formula summary row
        ws.append(["Region", "Metric X", None, "Metric Y", None])
        ws.append([None, 2019, 2020, 2019, 2020])
        m1 = _noisy(rng, 10, 12.0, 2.5)
        m2 = _noisy(rng, 10, 15.0, 3.0)
        m3 = _noisy(rng, 10, 22.0, 4.0)
        m4 = _noisy(rng, 10, 28.0, 4.5)
        for i in range(10):
            ws.append([f"Reg_{i}", m1[i], m2[i], m3[i], m4[i]])
        ws.append(["Mean", "=AVERAGE(B3:B12)", "=AVERAGE(C3:C12)", "=AVERAGE(D3:D12)", "=AVERAGE(E3:E12)"])
        ws.append(["Region", "Metric Z", None, "Metric W", None])
        ws.append([None, 2021, 2022, 2021, 2022])
        # Copy m1 under explicit identical 2021 metric? No, distinct clean data:
        z1 = _noisy(rng, 10, 50.0, 5.0)
        z2 = _noisy(rng, 10, 60.0, 5.0)
        for i in range(10):
            ws.append([f"Reg_{i}", z1[i], z2[i], m1[i], m2[i]])

    elif pattern == 3:
        # Non-contiguous blank/formula coincidences (8 interleaved matches + 18 mismatches -> max_run=1 < 8)
        ws.append(["Time", "Arm_1", "Arm_2"])
        shared = _noisy(rng, 8, 30.0, 4.0)
        d1 = _noisy(rng, 18, 50.0, 5.0)
        d2 = _noisy(rng, 18, 90.0, 6.0)
        t = 0
        for k in range(8):
            ws.append([t, shared[k], shared[k]])
            t += 1
            if k < 7:
                if idx % 2 == 0:
                    ws.append([t, None, None])
                else:
                    ws.append([t, f"={k+10}.123", f"={k+50}.456"])
                t += 1
        for k in range(18):
            ws.append([t, d1[k], d2[k]])
            t += 1

    elif pattern == 4:
        # Sparse >50% zero single-cell matrix + Boxplot summary stat columns
        ws.append(["Cell", "Gene_1", "Gene_2", "Q1", "Median", "Q3", "Min", "Max"])
        for i in range(28):
            if i < 18:
                g1, g2 = 0.0, 0.0
            else:
                g1 = round(float(rng.uniform(0.5, 4.5)), 5)
                g2 = g1  # identical sparse normalized unit counts in >50% zero matrix -> excluded!
            q1 = round(float(rng.uniform(1.0, 2.0)), 4)
            med = round(q1 + 1.0, 4)
            q3 = round(med + 1.0, 4)
            ws.append([f"cell_{i}", g1, g2, q1, med, q3, round(q1 - 0.5, 4), round(q3 + 0.5, 4)])

    else:
        # Side-by-side panels separated by 2 blank cols + horizontal x-axis + Navg/AVG1 + sub-1e-6 D2 noise
        ws.append(["Sample", "Panel1_A", "Panel1_B", None, None, "From", "To", "Score_A", "Score_B", "Mean", "Navg", "AVG1"])
        p1a_vals, p1b_vals = [], []
        for i in range(12):
            p1a = round(float(rng.uniform(10.0, 20.0)), 3)
            p1b = round(float(rng.uniform(25.0, 35.0)), 3)
            p1a_vals.append(p1a)
            p1b_vals.append(p1b)
            s_a = round(float(rng.uniform(5.0, 15.0)), 3)
            s_b = round(float(rng.uniform(15.0, 25.0)), 3)
            mean_ab = round((s_a + s_b) / 2.0, 3)
            ws.append([f"S_{i}", p1a, p1b, None, None, i * 100, (i + 1) * 100, s_a, s_b, mean_ab, 99.123, 88.456])
        ws.append(["Average", round(float(np.mean(p1a_vals)), 3), round(float(np.mean(p1b_vals)), 3),
                   None, None, None, None, 999.9, 888.8, None, None, None])

    return wb_to_bytes(wb)


def make_unseen_seeded_workbook(rng: np.random.Generator, kind: str, idx: int) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data_A"

    if kind == "D1_vertical":
        n = int(rng.integers(14, 30))
        ws.append(["Time (min)", "Cohort_One", "Cohort_Two", "Cohort_Three"])
        vals_a = _noisy(rng, n, 25.0, 5.0)
        vals_b = _noisy(rng, n, 60.0, 6.0)
        vals_c = vals_a.copy()
        if idx % 2 == 1 and n >= 18:
            vals_c[: n // 3] = _noisy(rng, n // 3, 45.0, 4.0)
        for i in range(n):
            ws.append([float(i), vals_a[i], vals_b[i], vals_c[i]])

    elif kind == "D1_horizontal":
        m = int(rng.integers(12, 22))
        ws.append(["Sample"] + [f"TP_{k}" for k in range(m)])
        row_a = _noisy(rng, m, 30.0, 7.0)
        row_b = _noisy(rng, m, 75.0, 8.0)
        ws.append(["Condition_Alpha"] + row_a)
        ws.append(["Condition_Beta"] + row_b)
        ws.append(["Condition_Gamma"] + row_a)

    elif kind == "D2":
        n = int(rng.integers(16, 36))
        ws.append(["Idx", "Series_Ref", "Series_Other", "Series_Cloned"])
        a = [abs(v) + 5.0 for v in _noisy(rng, n, 20.0, 6.0)]
        b = [abs(v) + 5.0 for v in _noisy(rng, n, 40.0, 7.0)]
        if idx % 2 == 0:
            off = float(rng.uniform(4.0, 14.0))
            c = [round(v + off, 7) for v in a]
        else:
            rat = float(rng.uniform(1.2, 2.6))
            c = [round(v * rat, 7) for v in a]
        for i in range(n):
            ws.append([float(i), round(a[i], 7), round(b[i], 7), c[i]])

    elif kind == "D3_offset":
        n = int(rng.integers(14, 30))
        ws.append(["Wavelength", "Material_A", "Material_B"])
        a = _noisy(rng, n, 1.5, 0.4)
        b = _noisy(rng, n, 3.5, 0.6)
        for i in range(n):
            ws.append([300.0 + i * 5.0, a[i], b[i]])
        ws2 = wb.create_sheet("Data_B")
        # Put a stacked binary panel above the lower panel to test segmented D3
        ws2.append(["Sample", "Gate_Binary"])
        for i in range(8):
            ws2.append([i, i % 2])
        ws2.append(["Lower Panel", None, None])
        ws2.append(["Wavelength", "Material_C", "Material_D"])
        c = _noisy(rng, n, 5.5, 0.7)
        for i in range(n):
            ws2.append([300.0 + i * 5.0, c[i], a[i]])

    elif kind == "D3_shifted":
        n_sub = 16
        n_pad = int(rng.integers(6, 15))
        sub = _noisy(rng, n_sub, 44.0, 7.0)
        ws.append(["Index", "Sample_Left"])
        for i, v in enumerate(sub + _noisy(rng, n_pad, 10.0, 2.0)):
            ws.append([i + 1, v])
        ws2 = wb.create_sheet("Data_Shifted")
        ws2.append(["Index", "Sample_Right"])
        for i, v in enumerate(_noisy(rng, n_pad, 80.0, 3.0) + sub):
            ws2.append([i + 1, v])

    elif kind == "D4":
        m = int(rng.integers(5, 11))
        if idx % 2 == 0:
            ws.append(["Category", "Set_A", "Set_B"])
            g1 = np.round(rng.uniform(2.0, 12.0, m), 3)
            g2 = np.round(rng.uniform(2.0, 12.0, m), 3)
            for i in range(m):
                ws.append([f"Cat_{i}", float(g1[i]), float(g2[i])])
            ws.append(["Total", round(float(np.sum(g1)), 3), round(float(np.sum(g2)) * 1.22, 3)])
        else:
            ws.append(["Target", "Rep1", "Rep2", "Rep3", "Rep4", "Mean"])
            for i in range(m):
                vals = np.round(rng.uniform(10.0, 50.0, 4), 3)
                mu = float(np.mean(vals))
                printed = round(mu * 1.25, 3) if i == 1 else round(mu, 3)
                ws.append([f"T_{i}", *[float(v) for v in vals], printed])

    return wb_to_bytes(wb)
