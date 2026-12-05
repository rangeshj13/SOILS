"""Evaluate crop-guide search (and optionally the answers) on eval/questions.jsonl.

Run from backend/:
    python -m eval.run_eval                 # search only: fast, no LLM calls
    python -m eval.run_eval --answers       # also generate answers with the configured LLM chain

Search metrics (per question with an expected guide):
  guide@1   the top source is from the expected crop's guide
  guide@k   any of the k sources is from it
  keyword@k one of the expected keywords appears in the sources' text
Out-of-scope questions (expect_guide null) pass when no source clears RETRIEVAL_MIN_SCORE.

Answer checks (--answers):
  cites      in-scope answer cites a source like [1]
  short      at most 160 words (the prompt asks for 120)
  declines   out-of-scope answer points to KVK / says it can't help
  no_dose    every "number + unit" dose in the answer also appears in the sources
Results go to eval/results/<timestamp>.json and a summary is printed.
"""
import argparse
import asyncio
import json
import re
import time
from collections import defaultdict
from pathlib import Path

from app.config import settings
from app.services.language import search_queries
from app.services.llm import llm
from app.services.prompts import LANGUAGE_NAMES, SYSTEM_PROMPT
from app.services.prompts import build_prompt
from app.services.retrieval import retrieve

HERE = Path(__file__).resolve().parent
DOSE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|to)?\s*(?:\d+(?:\.\d+)?)?\s*(ml|g|kg|l|litre|liter|lit|%)\b", re.I)
DECLINE = re.compile(r"kvk|krishi vigyan|1800|kisan call|not sure|can(?:'|no)t help|only help|farming|"
                     r"கேவிகே|விவசாய|किसान|केवीके|खेती", re.I)


def guide_of(title: str) -> str:
    return title.split("–", 1)[-1].split("(")[0].strip().lower() if "–" in title else title.lower()


async def run(args) -> dict:
    questions = [json.loads(line) for line in (HERE / "questions.jsonl").read_text().splitlines() if line.strip()]
    if args.every > 1:
        questions = questions[:: args.every]
    if args.limit:
        questions = questions[: args.limit]
    rows = []
    for q in questions:
        started = time.perf_counter()
        extra = await search_queries(q["question"])
        sources = await asyncio.to_thread(retrieve, q["question"], args.k, extra)
        search_ms = int((time.perf_counter() - started) * 1000)
        guides = [guide_of(s["title"]) for s in sources]
        text = " ".join(s["snippet"] for s in sources).lower()
        exp = (q["expect_guide"] or "").lower()
        row = {
            "id": q["id"], "lang": q["lang"], "question": q["question"], "expect_guide": q["expect_guide"],
            "searched_as": extra, "sources": [f"{s['title']} p.{s['page']} ({s['score']})" for s in sources],
            "search_ms": search_ms,
        }
        if exp:
            row["guide@1"] = bool(guides) and guides[0] == exp
            row["guide@k"] = exp in guides
            row["keyword@k"] = any(k.lower() in text for k in q["keywords"])
        else:
            row["rejects"] = not sources

        if args.answers:
            system = SYSTEM_PROMPT.format(language=LANGUAGE_NAMES[q["lang"]])
            prompt = build_prompt({"district": "Coimbatore", "crops": []}, q["question"], [], sources)
            t0 = time.perf_counter()
            result = await llm.complete(system, prompt)
            row["answer_ms"] = int((time.perf_counter() - t0) * 1000)
            answer = result[1] if result else ""
            row["model"] = result[0] if result else None
            row["answer"] = answer
            row["short"] = len(answer.split()) <= 160
            if exp:
                row["cites"] = bool(re.search(r"\[\d\]", answer))
            else:
                row["declines"] = bool(DECLINE.search(answer))
            src_text = " ".join(s["snippet"] for s in sources).lower().replace(" ", "")
            doses = [m.group(0) for m in DOSE.finditer(answer)]
            row["doses"] = doses
            row["no_dose"] = all(d.lower().replace(" ", "") in src_text or d.split()[0] in src_text for d in doses)
        rows.append(row)
        mark = "".join("✓" if row.get(m) else "✗" for m in ("guide@1", "guide@k", "keyword@k", "rejects") if m in row)
        print(f"{q['id']} {q['lang']} {mark:4s} {q['question'][:60]}")
    return summarise(rows, args)


def summarise(rows: list[dict], args) -> dict:
    metrics = ["guide@1", "guide@k", "keyword@k", "rejects", "cites", "short", "declines", "no_dose"]
    by_lang: dict[str, dict] = defaultdict(dict)
    overall = {}
    for m in metrics:
        vals = [r[m] for r in rows if m in r]
        if vals:
            overall[m] = round(sum(vals) / len(vals), 3)
        for lang in ("en", "ta", "hi"):
            lv = [r[m] for r in rows if m in r and r["lang"] == lang]
            if lv:
                by_lang[lang][m] = round(sum(lv) / len(lv), 3)
    ms = sorted(r["search_ms"] for r in rows)
    summary = {
        "questions": len(rows), "k": args.k, "min_score": settings.retrieval_min_score,
        "embedding": settings.embedding_backend, "providers": [p["name"] for p in llm.status() if p["configured"]],
        "overall": overall, "by_language": by_lang,
        "search_ms_p50": ms[len(ms) // 2], "search_ms_p95": ms[int(len(ms) * 0.95) - 1],
        "failures": [{"id": r["id"], "question": r["question"], "expect": r["expect_guide"], "got": r["sources"][:2]}
                     for r in rows if r.get("guide@k") is False or r.get("rejects") is False],
    }
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    path = out / f"{time.strftime('%Y%m%d-%H%M%S')}{'-answers' if args.answers else ''}.json"
    path.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2))
    print("\n== summary ==")
    print(json.dumps({k: v for k, v in summary.items() if k != "failures"}, ensure_ascii=False, indent=2))
    if summary["failures"]:
        print("\nmisses:")
        for f in summary["failures"]:
            print(f"  {f['id']} {f['question'][:55]} -> {f['got'][:1]}")
    print(f"\nwrote {path}")
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--answers", action="store_true", help="also generate and check answers (uses the LLM)")
    ap.add_argument("--k", type=int, default=settings.retrieval_k)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--every", type=int, default=1, help="take every Nth question (an even sample)")
    asyncio.run(run(ap.parse_args()))


if __name__ == "__main__":
    main()
