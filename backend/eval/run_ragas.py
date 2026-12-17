"""Evaluasi RAGAS: faithfulness, answer relevancy, dan context precision (target Bab III: masing-masing >= 0,80).

Jawaban dibuat dengan alur yang sama dengan endpoint chat (app/api/chat.py:answer_from: pencarian hybrid,
model penjawab dengan rantai cadangan, pencarian ulang bila tidak ditemukan), tanpa cache. Penilai (LLM-as-judge)
sebaiknya dari keluarga model yang berbeda dari penjawab, untuk menghindari bias menilai jawaban sendiri;
bawaan: penjawab = model bawaan sistem (Gemini), penilai = Groq (gpt-oss-120b). Rumus: eval/ragas_metrics.py.

Soal: eval_set.jsonl, hanya yang diharapkan dijawab (expect answer / answer_or_escalate); jawaban rujukan =
kolom "expected". Soal yang dieskalasi sistem dicatat tetapi tidak ikut dirata-rata (tidak ada jawaban untuk
dinilai); jumlahnya dilaporkan.

Kuota: per soal +-1-3 panggilan penjawab dan 4 panggilan penilai. Free tier Groq gpt-oss-120b dibatasi token
per menit dan per hari, jadi set lengkap bisa perlu dua hari: hasil disimpan per soal (.jsonl) dan bisa
dilanjutkan dengan --resume. Bila kuota harian penilai habis, skrip berhenti rapi (kode keluar 3).

Dijalankan di dalam container backend (perlu layanan rag):
    powershell -File tools\\run_ragas.ps1 --limit 3 --label coba
    powershell -File tools\\run_ragas.ps1 --label lengkap
    powershell -File tools\\run_ragas.ps1 --label lengkap --resume /tmp/eval/results/<berkas>.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _root in (HERE.parent, Path.cwd(), Path("/srv")):
    if (_root / "app").is_dir():
        sys.path.insert(0, str(_root))
        break

import httpx  # noqa: E402

import ragas_metrics as rm  # noqa: E402
from app import llm  # noqa: E402
from app.api.chat import _search, answer_from  # noqa: E402
from app.core.config import get_settings  # noqa: E402

TARGET = 0.80
METRICS = ("faithfulness", "answer_relevancy", "context_precision")


class QuotaExhausted(Exception):
    pass


def provider(spec: str) -> llm.Provider:
    """"groq" atau "kode:model" (mis. "gemini:gemini-flash-latest"), seperti LLM_FALLBACKS."""
    code, _, model = spec.partition(":")
    found = {p.code: p for p in llm.available()}
    if code not in found:
        raise SystemExit(f"Penyedia {code!r} tidak tersedia. Pilihan: {', '.join(found)}")
    base = found[code]
    return llm.Provider(base.code, base.label, model or base.model, base.url, base.api_key)


def _call(p: llm.Provider, messages: list[dict]) -> str:
    """Satu panggilan penilai dengan temperature 0 (keputusan penilai harus bisa diulang)."""
    s = get_settings()
    try:
        if p.code == llm.LOCAL:
            payload = {"model": p.model, "messages": messages, "stream": False, "format": "json",
                       "options": {"temperature": 0, "num_ctx": max(s.ollama_num_ctx, 8192)}}
            r = httpx.post(f"{s.ollama_url}/api/chat", json=payload, timeout=s.ollama_timeout_seconds)
            r.raise_for_status()
            return r.json()["message"]["content"]
        body = {"model": p.model, "messages": messages, "temperature": 0, "max_tokens": 4096}
        if "gpt-oss" in p.model:
            body["reasoning_effort"] = "low"
        r = httpx.post(p.url, json=body, headers={"Authorization": f"Bearer {p.api_key}"}, timeout=180)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"] or ""
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        raise llm._error(exc) from exc  # klasifikasi galat yang sama dengan rantai penyedia


def judge(p: llm.Provider, messages: list[dict], parse, pause: float, format_tries: int = 3):
    """Panggil penilai sampai keluarannya bisa diurai `parse` (None = format salah, minta ulang).
    Batas laju per menit ditunggu; kuota harian habis -> QuotaExhausted."""
    bad_format = transient = 0
    while True:
        time.sleep(pause)
        try:
            text = _call(p, messages)
        except llm.LLMError as exc:
            if exc.reason == "batas kuota harian":
                raise QuotaExhausted(str(exc)) from exc
            transient += 1
            if transient > 6:
                raise
            wait = max(exc.cooldown, 5.0)
            print(f"    penilai: {exc.reason}, menunggu {wait:.0f} dtk", flush=True)
            time.sleep(wait)
            continue
        try:
            value = parse(text)
        except (ValueError, KeyError, TypeError, AttributeError):
            value = None
        if value is not None:
            return value
        bad_format += 1
        if bad_format >= format_tries:
            raise ValueError(f"keluaran penilai tidak sesuai format setelah {format_tries} percobaan: {text[:300]!r}")


def embed(texts: list[str]) -> list[list[float]]:
    r = httpx.post(f"{get_settings().rag_url}/embed", json={"texts": texts}, timeout=120)
    r.raise_for_status()
    return r.json()["vectors"]


def _statements(text: str) -> list[str] | None:
    items = rm.parse_json(text).get("pernyataan")
    if not isinstance(items, list):
        return None
    return [s.strip() for s in items if isinstance(s, str) and s.strip()]


def _questions(text: str) -> tuple[list[str], bool] | None:
    data = rm.parse_json(text)
    qs = [q.strip() for q in data.get("pertanyaan") or [] if isinstance(q, str) and q.strip()]
    if not qs:
        return None
    return qs[: rm.N_QUESTIONS], int(data.get("noncommittal", 0)) == 1


def evaluate(item: dict, judge_p: llm.Provider, generator: str | None, pause: float) -> dict:
    q = item["question"]
    row: dict = {"id": item["id"], "topic": item["topic"], "question": q, "reference": item.get("expected", "")}
    gen, note = llm.choose(generator, q, [])
    t = time.time()
    hits, _ = _search(q)
    resp, contexts = answer_from(q, hits, gen, note)
    row.update(seconds=round(time.time() - t, 1), llm_used=resp.llm_used, llm_note=resp.llm_note, answer=resp.answer,
               escalated=resp.escalate,
               contexts=[{"title": c["title"], "page": c["page_number"], "chars": len(c["text"])} for c in contexts])
    row["same_family_as_judge"] = (resp.llm_used or "").lower().startswith(judge_p.label.lower())
    if resp.escalate:
        return row

    statements = judge(judge_p, rm.statements_prompt(q, resp.answer), _statements, pause)
    if statements:
        vs = judge(judge_p, rm.faithfulness_prompt(statements, contexts),
                   lambda t: rm.verdicts(rm.parse_json(t), len(statements)), pause)
        row["statements"] = [{"text": s, "verdict": v} for s, v in zip(statements, vs)]
        row["faithfulness"] = rm.faithfulness(vs)
    else:
        row["statements"], row["faithfulness"] = [], None

    questions, noncommittal = judge(judge_p, rm.relevancy_prompt(resp.answer), _questions, pause)
    vecs = embed([q] + questions)
    row.update(generated_questions=questions, noncommittal=noncommittal,
               answer_relevancy=rm.answer_relevancy(vecs[0], vecs[1:], noncommittal))

    if row["reference"]:
        vs = judge(judge_p, rm.precision_prompt(q, row["reference"], contexts),
                   lambda t: rm.verdicts(rm.parse_json(t), len(contexts)), pause)
        row.update(context_verdicts=vs, context_precision=rm.context_precision(vs))
    return row


def random_baseline(rows: list[dict]) -> float | None:
    """Pembanding answer relevancy: kemiripan pertanyaan dengan pertanyaan buatan dari jawaban soal bertopik LAIN.
    Embedding e5 memberi cosine yang tinggi bahkan untuk teks tak berhubungan, jadi skor answer relevancy
    perlu dibaca relatif terhadap angka ini, bukan hanya terhadap ambang 0,80."""
    scored = [r for r in rows if r.get("generated_questions")]
    sims = []
    for i, r in enumerate(scored):
        # Pasangan = soal berikutnya dari topik LAIN (set soal dikelompokkan per topik; soal bertetangga sering
        # hampir sama, mis. akd-01 dan akd-02, sehingga bukan pembanding "tak berhubungan").
        others = [o for o in scored[i + 1:] + scored[:i] if o["topic"] != r["topic"]]
        if not others:
            continue
        vecs = embed([r["question"]] + others[0]["generated_questions"])
        sims.extend(rm.cosine(vecs[0], v) for v in vecs[1:])
    return round(sum(sims) / len(sims), 3) if sims else None


def summarize(rows: list[dict], label: str, judge_p: llm.Provider, generator: str | None, complete: bool) -> dict:
    answered = [r for r in rows if not r["escalated"]]
    summary: dict = {
        "label": label,
        "complete": complete,
        "generator_requested": generator or get_settings().llm_default,
        "answered_by": dict(Counter(r["llm_used"] for r in answered)),
        "judge": f"{judge_p.label} ({judge_p.model})",
        "same_family_as_judge": sum(1 for r in answered if r.get("same_family_as_judge")),
        "n": len(rows),
        "answered": len(answered),
        "escalated": [r["id"] for r in rows if r["escalated"]],
        "target": TARGET,
    }
    for m in METRICS:
        summary[m] = rm.mean([r.get(m) for r in answered])
        summary[f"{m}_n"] = sum(1 for r in answered if r.get(m) is not None)
        summary[f"{m}_pass"] = summary[m] is not None and summary[m] >= TARGET
    summary["answer_relevancy_random_baseline"] = random_baseline(answered)
    secs = [r["seconds"] for r in rows]
    if secs:
        summary["seconds_median"] = statistics.median(secs)
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", default="eval_set.jsonl")
    ap.add_argument("--label", default="ragas")
    ap.add_argument("--only", default="", help="id dipisah koma")
    ap.add_argument("--limit", type=int, default=0, help="hanya N soal pertama (uji coba)")
    ap.add_argument("--model", default=None, help="penjawab (bawaan: model bawaan sistem)")
    ap.add_argument("--judge", default="groq", help='penilai: "groq", "gemini:gemini-flash-latest", "lokal", ...')
    ap.add_argument("--pause", type=float, default=2.0, help="jeda sebelum tiap panggilan penilai (detik)")
    ap.add_argument("--resume", default="", help="berkas .jsonl hasil sebelumnya; soal yang sudah dinilai dilewati")
    args = ap.parse_args()

    judge_p = provider(args.judge)
    items = [json.loads(line) for line in (HERE / args.set).read_text(encoding="utf-8").splitlines() if line.strip()]
    items = [it for it in items if it.get("expect") in ("answer", "answer_or_escalate")]
    if args.only:
        keep = set(args.only.split(","))
        items = [it for it in items if it["id"] in keep]
    if args.limit:
        items = items[: args.limit]

    out_dir = Path(os.environ.get("EVAL_OUT", "/tmp/eval-results"))
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    if args.resume:
        partial = Path(args.resume)
        rows = [json.loads(line) for line in partial.read_text(encoding="utf-8").splitlines() if line.strip()]
        print(f"melanjutkan {partial.name}: {len(rows)} soal sudah dinilai")
        stem = partial.stem
    else:
        stem = f"{time.strftime('%Y%m%d-%H%M')}-ragas-{args.label}"
    jsonl = out_dir / f"{stem}.jsonl"
    if args.resume and Path(args.resume) != jsonl:
        jsonl.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    done = {r["id"] for r in rows}
    todo = [it for it in items if it["id"] not in done]
    print(f"penilai: {judge_p.label} ({judge_p.model}); soal: {len(todo)} baru dari {len(items)}", flush=True)
    complete = True
    for i, it in enumerate(todo, start=1):
        try:
            row = evaluate(it, judge_p, args.model, args.pause)
        except QuotaExhausted as exc:
            print(f"\nKuota harian penilai habis ({exc}). Lanjutkan besok dengan --resume {jsonl}", flush=True)
            complete = False
            break
        rows.append(row)
        with jsonl.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        scores = " ".join(f"{m[:5]}={row.get(m) if row.get(m) is None else round(row[m], 2)}" for m in METRICS)
        print(f"[{i}/{len(todo)}] {it['id']}: {'DIESKALASI' if row['escalated'] else scores} ({row['llm_used']}, {row['seconds']} dtk)", flush=True)

    summary = summarize(rows, args.label, judge_p, args.model, complete and len(rows) >= len(items))
    print("SUMMARY", json.dumps(summary, ensure_ascii=False))
    (out_dir / f"{stem}.json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    return 0 if complete else 3


if __name__ == "__main__":
    sys.exit(main())
