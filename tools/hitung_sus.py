"""Menghitung skor System Usability Scale (SUS) dari jawaban kuesioner (docs/pengujian/kuesioner-sus.md).

Masukan: CSV dengan kolom q1..q10 (nilai 1-5), satu baris per responden. Kolom lain (mis. `kode`, `peran`)
dibiarkan dan ikut ditampilkan. Ekspor Google Form bisa dipakai setelah judul kolom butir diganti q1..q10.

    python tools/hitung_sus.py jawaban.csv
    python tools/hitung_sus.py jawaban.csv --group peran     # ringkasan per kelompok (mis. mahasiswa/staf)
"""

from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys

ITEMS = [f"q{i}" for i in range(1, 11)]
TARGET = 68.0
# Skala kata sifat Bangor dkk. (2009): rata-rata skor SUS per kata sifat.
ADJECTIVES = [(90.9, "Best imaginable"), (85.5, "Excellent"), (71.4, "Good"), (50.9, "OK"),
              (35.7, "Poor"), (20.3, "Awful"), (12.5, "Worst imaginable")]


def sus_score(answers: list[int]) -> float:
    """Butir ganjil: jawaban - 1; butir genap: 5 - jawaban; jumlah x 2,5."""
    if len(answers) != 10 or any(a not in (1, 2, 3, 4, 5) for a in answers):
        raise ValueError(f"perlu 10 jawaban bernilai 1-5, didapat {answers}")
    return 2.5 * sum((a - 1) if i % 2 == 0 else (5 - a) for i, a in enumerate(answers))


def grade(score: float) -> str:
    return "A" if score >= 90 else "B" if score >= 80 else "C" if score >= 70 else "D" if score >= 60 else "F"


def acceptability(score: float) -> str:
    return "Acceptable" if score >= 70 else "Marginal" if score >= 50 else "Not acceptable"


def adjective(score: float) -> str:
    return min(ADJECTIVES, key=lambda a: abs(a[0] - score))[1]


def summarize(scores: list[float]) -> dict:
    n = len(scores)
    mean = statistics.fmean(scores)
    sd = statistics.stdev(scores) if n > 1 else 0.0
    # Interval kepercayaan 95% memakai t (dua sisi); tabel kecil cukup untuk n UAT.
    t = {1: 12.71, 2: 4.30, 3: 3.18, 4: 2.78, 5: 2.57, 6: 2.45, 7: 2.36, 8: 2.31, 9: 2.26, 10: 2.23, 12: 2.18,
         15: 2.13, 20: 2.09, 25: 2.06, 30: 2.04}
    df = n - 1
    tval = t[max(k for k in t if k <= df)] if df >= 1 else float("nan")
    half = tval * sd / math.sqrt(n) if n > 1 else float("nan")
    return {"n": n, "mean": mean, "sd": sd, "ci_low": mean - half, "ci_high": mean + half,
            "min": min(scores), "max": max(scores)}


def report(name: str, scores: list[float]) -> None:
    s = summarize(scores)
    verdict = "memenuhi" if s["mean"] >= TARGET else "BELUM memenuhi"
    print(f"\n{name}: n={s['n']}, rata-rata {s['mean']:.1f} (SD {s['sd']:.1f}; IK 95% {s['ci_low']:.1f}-{s['ci_high']:.1f}), "
          f"rentang {s['min']:.1f}-{s['max']:.1f}")
    print(f"  grade {grade(s['mean'])}, {acceptability(s['mean'])}, terdekat '{adjective(s['mean'])}'; "
          f"{verdict} target >= {TARGET:.0f}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Hitung skor SUS dari CSV (kolom q1..q10).")
    ap.add_argument("csv")
    ap.add_argument("--group", default="", help="nama kolom pengelompokan, mis. peran")
    args = ap.parse_args(argv)

    with open(args.csv, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    missing = [c for c in ITEMS if rows and c not in rows[0]]
    if not rows or missing:
        print(f"CSV kosong atau kolom tidak lengkap (kurang: {', '.join(missing) or '-'})", file=sys.stderr)
        return 2

    scored = []
    for i, r in enumerate(rows, start=2):
        try:
            scored.append((r, sus_score([int(str(r[c]).strip()) for c in ITEMS])))
        except ValueError as exc:
            print(f"baris {i} dilewati: {exc}", file=sys.stderr)
    if not scored:
        return 2

    label = next((c for c in ("kode", "responden", "nama") if c in rows[0]), None)
    for i, (r, s) in enumerate(scored, start=1):
        who = r[label] if label else f"#{i}"
        print(f"{who:>12}  {s:5.1f}  {grade(s)}  {adjective(s)}")

    report("Semua responden", [s for _, s in scored])
    if args.group:
        for g in sorted({r.get(args.group, "") for r, _ in scored}):
            report(f"{args.group} = {g or '(kosong)'}", [s for r, s in scored if r.get(args.group, "") == g])
    return 0


if __name__ == "__main__":
    assert sus_score([3] * 10) == 50.0 and sus_score([5, 1] * 5) == 100.0 and sus_score([1, 5] * 5) == 0.0
    sys.exit(main())
