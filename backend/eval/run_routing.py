"""Evaluasi klasifikasi niat dan routing (F-07) pada eval/eval_routing.jsonl.

    python eval/run_routing.py [--links app/etl/tautan_layanan.json] [--save]

Klasifikasinya deterministik (aturan + kata kunci, tanpa model bahasa), jadi tidak butuh server: tautan dibaca dari
file daftar awal F-08. Hasil: akurasi, presisi/recall per jalur, matriks kebingungan, kesalahan, dan untuk jalur
"layanan" apakah tautan teratasnya tepat.

Catatan metodologi: set ini disusun bersamaan dengan aturannya, jadi angkanya cenderung optimistis. Untuk laporan,
uji ulang dengan pertanyaan yang ditulis orang lain (mis. pertanyaan mahasiswa saat UAT).
"""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
# Di host: backend/. Di container (skrip disalin ke /tmp/eval): kode aplikasi ada di /srv.
ROOT = next((r for r in (HERE.parent, Path.cwd(), Path("/srv")) if (r / "app").is_dir()), HERE.parent)
sys.path.insert(0, str(ROOT))
# Modul app membaca pengaturan saat diimpor; evaluasi ini tidak memakai secret apa pun.
os.environ.setdefault("SECRET_KEY", "eval-routing-tanpa-rahasia-0123456789abcdef")

from app import routing  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", default=str(HERE / "eval_routing.jsonl"))
    parser.add_argument("--links", default=str(ROOT / "app" / "etl" / "tautan_layanan.json"))
    parser.add_argument("--save", action="store_true", help="simpan hasil ke eval/results/")
    args = parser.parse_args()

    links = [SimpleNamespace(title=e["judul"], keywords=e["kata_kunci"])
             for e in json.loads(Path(args.links).read_text(encoding="utf-8"))]
    items = [json.loads(line) for line in Path(args.set).read_text(encoding="utf-8").splitlines() if line.strip()]

    confusion = {a: dict.fromkeys(routing.ROUTES, 0) for a in routing.ROUTES}
    wrong, link_ok, link_total, rows = [], 0, 0, []
    for it in items:
        d = routing.classify(it["question"], it["question"], links)
        got = [link.title for link in d.links]
        confusion[it["expect"]][d.route] += 1
        if d.route != it["expect"]:
            wrong.append(f'{it["id"]}: diharapkan {it["expect"]}, didapat {d.route} :: {it["question"]}')
        if it["expect"] == routing.ROUTE_SERVICE and d.route == routing.ROUTE_SERVICE:
            link_total += 1
            link_ok += bool(got) and got[0] in it["links"]
        rows.append({**it, "route": d.route, "got_links": got})

    correct = sum(confusion[r][r] for r in routing.ROUTES)
    print(f"Akurasi: {correct}/{len(items)} = {correct / len(items):.1%}\n")
    header = "diharapkan / didapat"
    print(f"{header:22}" + "".join(f"{r:>13}" for r in routing.ROUTES))
    for a in routing.ROUTES:
        print(f"{a:22}" + "".join(f"{confusion[a][b]:>13}" for b in routing.ROUTES))
    print()
    per_route = {}
    for r in routing.ROUTES:
        tp = confusion[r][r]
        predicted = sum(confusion[a][r] for a in routing.ROUTES)
        actual = sum(confusion[r].values())
        p = tp / predicted if predicted else 0.0
        rc = tp / actual if actual else 0.0
        per_route[r] = {"precision": round(p, 3), "recall": round(rc, 3), "n": actual}
        print(f"{r:12} presisi {p:.1%}  recall {rc:.1%}  (n={actual})")
    if link_total:
        print(f"\nTautan teratas tepat (jalur layanan yang benar): {link_ok}/{link_total}")
    if wrong:
        print("\nSalah:")
        print("\n".join(f"  {w}" for w in wrong))

    if args.save:
        out_dir = Path(os.environ.get("EVAL_OUT", HERE / "results"))
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"{datetime.now():%Y%m%d-%H%M}-routing.json"
        out.write_text(json.dumps({"accuracy": correct / len(items), "n": len(items), "confusion": confusion,
                                   "per_route": per_route, "top_link_correct": [link_ok, link_total], "rows": rows},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\nDisimpan: {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
