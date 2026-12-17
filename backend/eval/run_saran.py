"""Uji fitur saran pertanyaan (app/suggest.py, usulan uji 15 Des).

1. Pertanyaan contoh (app/saran_pertanyaan.txt) harus terjawab, bukan dieskalasi: saran yang berujung
   "belum ditemukan" justru menyesatkan. Pertanyaan yang gagal dikeluarkan dari daftar atau datanya dibereskan.
2. Kata kunci (eval_kata_kunci.jsonl): kata kunci yang ada di basis pengetahuan ("SAGE", "cuti akademik")
   harus terjawab, atau bila dieskalasi diberi saran "Mungkin maksud Anda"; kata di luar topik ("rendang")
   harus dieskalasi TANPA saran.
3. Topik dari autocomplete: memilih topik harus menghasilkan jawaban yang mengutip dokumen topik itu sendiri
   (untuk topik judul dokumen yang pendek, mis. "MBKM": boleh dokumen lain yang judulnya memuat nama topik itu).

Dijalankan seperti run_eval.py, di dalam container backend:
    docker compose cp backend/eval backend:/tmp/eval
    docker compose exec -T -e EVAL_EMAIL=... -e EVAL_PASSWORD=... backend python /tmp/eval/run_saran.py [--model gemini] [--sleep 6]
Tanpa --model dipakai model bawaan server (yang juga didapat mahasiswa). Hasil: /tmp/eval-results/<waktu>-saran-<label>.json
"""

import argparse
import json
import os
import pathlib
import re
import statistics
import time
import unicodedata

import httpx

HERE = pathlib.Path(__file__).parent
API = os.environ.get("EVAL_API", "http://127.0.0.1:8000/api")
QUESTION_FILES = (HERE.parent / "app" / "saran_pertanyaan.txt", pathlib.Path("/srv/app/saran_pertanyaan.txt"))
# Ketikan untuk mengumpulkan sampel topik dari autocomplete (bagian 3).
TOPIC_PROBES = (
    "cuti", "yudisium", "sidang", "kppm", "mbkm", "tak", "krs", "nonaktif", "perwalian", "beban studi", "ai", "sks",
    "laboratorium", "mata kuliah", "bpp", "dosen wali", "wisuda", "ujian", "kelulusan", "kurikulum",
)


def norm(s: str) -> str:
    return " ".join(unicodedata.normalize("NFKD", s).lower().split())


def load_questions() -> list[str]:
    for path in QUESTION_FILES:
        if path.exists():
            lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
            return [line for line in lines if line and not line.startswith("#")]
    raise SystemExit(f"daftar pertanyaan contoh tidak ditemukan di {[str(p) for p in QUESTION_FILES]}")


class Runner:
    def __init__(self, model: str | None, sleep: float):
        self.client = httpx.Client(timeout=600)
        r = self.client.post(f"{API}/auth/login", json={"email": os.environ["EVAL_EMAIL"], "password": os.environ["EVAL_PASSWORD"]})
        r.raise_for_status()
        self.model, self.sleep, self.calls = model, sleep, 0

    def ask(self, question: str) -> tuple[dict, float]:
        if self.sleep and self.calls:
            time.sleep(self.sleep)
        self.calls += 1
        payload = {"question": question, "fresh": True} | ({"model": self.model} if self.model else {})
        t = time.time()
        r = self.client.post(f"{API}/chat", json=payload)
        r.raise_for_status()
        return r.json(), round(time.time() - t, 1)

    def suggest(self, q: str, limit: int = 6) -> list[dict]:
        r = self.client.post(f"{API}/chat/suggest", json={"q": q, "limit": limit})
        r.raise_for_status()
        return r.json()


def row_of(kind: str, question: str, body: dict, seconds: float) -> dict:
    return {
        "kind": kind,
        "question": question,
        "escalate": body["escalate"],
        "reason": body.get("reason"),
        "llm_used": body.get("llm_used"),
        "suggestions": [s["text"] for s in body.get("suggestions", [])],
        "cited": [f'{s["title"]} hal. {s["page"]}' for s in body["sources"]],
        "answer": body["answer"][:400],
        "seconds": seconds,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="run")
    ap.add_argument("--model", default=None, help="kode model; kosong = model bawaan server")
    ap.add_argument("--sleep", type=float, default=0.0, help="jeda antar pertanyaan (detik), untuk kuota model cloud gratis")
    ap.add_argument("--parts", default="1,2,3", help="bagian yang dijalankan, mis. 2,3")
    ap.add_argument("--topics", type=int, default=20, help="jumlah sampel topik (bagian 3)")
    args = ap.parse_args()
    parts = set(args.parts.split(","))
    run = Runner(args.model, args.sleep)
    rows: list[dict] = []

    def show(row: dict) -> None:
        rows.append(row)
        print(json.dumps({k: row.get(k) for k in ("kind", "pass", "escalate", "question", "suggestions", "llm_used", "seconds")},
                         ensure_ascii=False), flush=True)

    if "1" in parts:
        for q in load_questions():
            body, secs = run.ask(q)
            row = row_of("pertanyaan_contoh", q, body, secs)
            row["pass"] = not body["escalate"]
            show(row)

    if "2" in parts:
        items = [json.loads(line) for line in (HERE / "eval_kata_kunci.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        for it in items:
            body, secs = run.ask(it["question"])
            row = row_of("kata_kunci", it["question"], body, secs) | {"id": it["id"], "expect": it["expect"]}
            answer = norm(body["answer"])
            row["keywords_ok"] = all(any(norm(k) in answer for k in grp) for grp in it.get("must", [])) if not body["escalate"] else None
            if it["expect"] == "escalate_no_suggest":
                row["pass"] = body["escalate"] and not row["suggestions"]
            else:  # answer_or_suggest
                row["pass"] = (not body["escalate"] and row["keywords_ok"] is not False) or (body["escalate"] and bool(row["suggestions"]))
            show(row)

    if "3" in parts:
        topics: dict[str, dict] = {}
        for probe in TOPIC_PROBES:
            for s in run.suggest(probe):
                if s["kind"] == "topik":
                    topics.setdefault(s["text"], s)
        sample = list(topics.values())[: args.topics]
        print(f"topik terkumpul: {len(topics)}, diuji: {len(sample)}", flush=True)
        for s in sample:
            # Judul dokumen = label (judul dokumen) atau bagian sebelum ", hal. N" (judul bagian).
            title = s["source"].rsplit(", hal. ", 1)[0] if s.get("source") else s["label"]
            body, secs = run.ask(s["text"])
            row = row_of("topik", s["text"], body, secs) | {"document": title}
            row["cites_own_document"] = any(norm(c).startswith(norm(title)) for c in row["cited"])
            # Topik berupa judul dokumen yang pendek ("MBKM") boleh dijawab dokumen lain yang judulnya memuat nama
            # topik itu ("Panduan ... (MBKM) 2024"). Topik judul bagian tetap harus mengutip dokumennya sendiri.
            same_topic = not s.get("source") and any(
                re.search(rf"\b{re.escape(norm(title))}\b", norm(c)) for c in row["cited"]
            )
            row["pass"] = not body["escalate"] and (row["cites_own_document"] or same_topic)
            show(row)

    summary: dict = {"label": args.label, "model": args.model or "bawaan server", "n": len(rows)}
    for kind in ("pertanyaan_contoh", "kata_kunci", "topik"):
        part = [r for r in rows if r["kind"] == kind]
        if part:
            summary[kind] = {
                "pass": sum(1 for r in part if r["pass"]),
                "n": len(part),
                "gagal": [r["question"] for r in part if not r["pass"]],
            }
    secs = [r["seconds"] for r in rows]
    if secs:
        summary["seconds_median"] = statistics.median(secs)
        summary["seconds_max"] = max(secs)
    summary["dijawab_model_lokal"] = sum(1 for r in rows if (r.get("llm_used") or "").lower().startswith("lokal"))
    print("SUMMARY", json.dumps(summary, ensure_ascii=False, indent=1), flush=True)
    out = pathlib.Path(os.environ.get("EVAL_OUT", "/tmp/eval-results"))
    out.mkdir(exist_ok=True)
    (out / f"{time.strftime('%Y%m%d-%H%M')}-saran-{args.label}.json").write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
