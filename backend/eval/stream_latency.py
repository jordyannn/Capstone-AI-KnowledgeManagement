"""Ukur waktu sampai kata pertama tampil (time to first token, TTFT) dan waktu selesai pada /api/chat/stream.

    docker compose exec -T -e EVAL_EMAIL=... -e EVAL_PASSWORD=... backend python /tmp/eval/stream_latency.py \
        [--model gemini] [--label nama] [--only id1,id2]

Dengan jawaban yang muncul bertahap, yang dirasakan pengguna adalah TTFT: teks mulai tampil walau jawaban belum
selesai. Laporkan keduanya terhadap NFR <= 5 detik, beserta berapa jawaban yang dilayani model cadangan (waktu
naik bila model utama sedang sibuk atau kena batas kuota). Cache dilewati ("fresh"), percakapan uji dihapus lagi.
Hasil: EVAL_OUT (bawaan /tmp/eval-results)/<waktu>-latensi-<label>.json.
"""

import argparse
import json
import math
import os
import pathlib
import statistics
import time
from datetime import datetime

import httpx

API = os.environ.get("EVAL_API", "http://127.0.0.1:8000/api")
HERE = pathlib.Path(__file__).parent
TARGET_SECONDS = 5.0


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    return round(s[min(len(s) - 1, math.ceil(p * len(s)) - 1)], 2)


def describe(values: list[float]) -> dict:
    return {
        "n": len(values),
        "median": round(statistics.median(values), 2) if values else None,
        "p90": percentile(values, 0.90),
        "p95": percentile(values, 0.95),
        "max": round(max(values), 2) if values else None,
        "within_target": sum(v <= TARGET_SECONDS for v in values),
    }


def measure(client: httpx.Client, question: str, model: str | None) -> dict:
    t = time.perf_counter()
    ttft = None
    done: dict = {}
    event = None
    body = {"question": question, "fresh": True, **({"model": model} if model else {})}
    with client.stream("POST", f"{API}/chat/stream", json=body) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if line.startswith("event: "):
                event = line[7:].strip()
                if event == "token" and ttft is None:
                    ttft = time.perf_counter() - t
            elif line.startswith("data: ") and event == "done":
                done = json.loads(line[6:])
    return {
        "ttft": round(ttft, 2) if ttft is not None else None,
        "done": round(time.perf_counter() - t, 2),
        "llm_used": done.get("llm_used"),
        "fallback": bool(done.get("llm_note")),
        "escalate": done.get("escalate"),
        "conversation_id": done.get("conversation_id"),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None, help="kode model (kosong = model bawaan, LLM_DEFAULT)")
    ap.add_argument("--label", default="run")
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    only = {x.strip() for x in args.only.split(",") if x.strip()}

    items = [json.loads(l) for l in (HERE / "eval_set.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    items = [it for it in items if it["expect"] == "answer" and (not only or it["id"] in only)]
    client = httpx.Client(timeout=600)
    client.post(f"{API}/auth/login", json={"email": os.environ["EVAL_EMAIL"], "password": os.environ["EVAL_PASSWORD"]}).raise_for_status()

    rows = []
    try:
        for it in items:
            row = {"id": it["id"], **measure(client, it["question"], args.model)}
            rows.append(row)
            print(f'{it["id"]:10} pertama={row["ttft"]} selesai={row["done"]} {row["llm_used"]}{" (cadangan)" if row["fallback"] else ""}',
                  flush=True)
    finally:
        for row in rows:
            if row.get("conversation_id"):
                client.delete(f"{API}/chat/conversations/{row['conversation_id']}")

    ttfts = [r["ttft"] for r in rows if r["ttft"] is not None]
    summary = {
        "label": args.label,
        "model": args.model or "bawaan",
        "target_seconds": TARGET_SECONDS,
        "first_token": describe(ttfts),
        "done": describe([r["done"] for r in rows]),
        "fallback": sum(r["fallback"] for r in rows),
        "first_token_without_fallback": describe([r["ttft"] for r in rows if r["ttft"] is not None and not r["fallback"]]),
    }
    out = pathlib.Path(os.environ.get("EVAL_OUT", "/tmp/eval-results"))
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{datetime.now():%Y%m%d-%H%M}-latensi-{args.label}.json"
    path.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("SUMMARY", json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
