"""Evaluasi memori percakapan (eval_followup.jsonl): pertanyaan lanjutan dan pergantian topik.

Pertanyaan terakhir tiap kasus ditanyakan dua kali: tanpa percakapan (pembanding: perilaku tanpa memori)
dan di dalam percakapan. Aturan lolos sama dengan run_eval.py. Cara menjalankan juga sama:
    docker compose exec -T -e EVAL_EMAIL=... -e EVAL_PASSWORD=... backend python /tmp/eval/run_followup.py
"""

import argparse
import json
import os
import pathlib
import statistics
import time

import httpx
from run_eval import API, HERE, norm, source_match


PAUSE = 0.0


def ask(client: httpx.Client, question: str, conversation_id: str | None, model: str | None) -> tuple[dict, float]:
    time.sleep(PAUSE)  # di luar pengukuran waktu
    t = time.time()
    r = client.post(f"{API}/chat", json={"question": question, "conversation_id": conversation_id, "model": model, "fresh": True})
    r.raise_for_status()
    return r.json(), round(time.time() - t, 1)


def passed(body: dict, case: dict) -> bool:
    if case["expect"] == "escalate":
        return body["escalate"]
    ans = norm(body["answer"])
    return (
        not body["escalate"]
        and all(any(norm(k) in ans for k in grp) for grp in case["must"])
        and any(source_match(s["title"], s["page"], case["sources"]) for s in body["sources"])
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="lanjutan")
    ap.add_argument("--model", default="lokal")
    ap.add_argument("--sleep", type=float, default=0.0, help="jeda sebelum tiap pertanyaan (kuota model cloud)")
    args = ap.parse_args()
    global PAUSE
    PAUSE = args.sleep
    cases = [json.loads(l) for l in (HERE / "eval_followup.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    client = httpx.Client(timeout=600)
    client.post(f"{API}/auth/login", json={"email": os.environ["EVAL_EMAIL"], "password": os.environ["EVAL_PASSWORD"]}).raise_for_status()

    rows = []
    for c in cases:
        *first, last = c["turns"]
        alone, _ = ask(client, last, None, args.model)
        cid = None
        for q in first:
            cid = ask(client, q, cid, args.model)[0]["conversation_id"]
        body, seconds = ask(client, last, cid, args.model)
        rows.append({
            "id": c["id"], "question": last, "interpreted_as": body.get("interpreted_as"),
            "pass_without_memory": passed(alone, c), "pass": passed(body, c), "escalate": body["escalate"],
            "answer": body["answer"][:400], "cited": [f'{s["title"][:40]} hal. {s["page"]}' for s in body["sources"]],
            "seconds": seconds, "llm_used": body.get("llm_used"),
        })
        print(json.dumps({k: rows[-1][k] for k in ("id", "pass_without_memory", "pass", "interpreted_as", "seconds")}, ensure_ascii=False), flush=True)

    summary = {
        "label": args.label, "model": args.model or "lokal", "n": len(rows),
        "pass_without_memory": sum(r["pass_without_memory"] for r in rows), "pass": sum(r["pass"] for r in rows),
        "seconds_median": statistics.median(r["seconds"] for r in rows),
    }
    print("SUMMARY", json.dumps(summary, ensure_ascii=False))
    out = pathlib.Path(os.environ.get("EVAL_OUT", "/tmp/eval-results"))
    out.mkdir(exist_ok=True)
    (out / f"{time.strftime('%Y%m%d-%H%M')}-{args.label}.json").write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
