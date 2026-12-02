"""Score the RAG layer on the frozen bench.

Three measurements, all leave-one-out for precedents (a case never
retrieves itself):
  1. Typology hit@3 - is the case's true scenario card among the top-3
     typology hits? Reported for attempt 1 alone vs after all attempts
     (the multi-attempt delta is the agentic part's measured value).
  2. Precedent decision-class agreement - does the majority decision
     class (escalate-side vs dismiss) among the top-5 precedents match
     the case's expected class? A signal-quality measure for the evidence
     pack, not a decision maker.
  3. Attempt distribution - how often reformulation fired.

Run: python -m agent.rag.build && python evals/run_rag_eval.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.rag.embeddings import get_embedder  # noqa: E402
from agent.rag.knowledge import verbalise_case  # noqa: E402
from agent.rag.retriever import retrieve_for_case, ESCALATE_SIDE  # noqa: E402
from agent.rag.store import search  # noqa: E402


def main() -> None:
    cases = [json.loads(p.read_text()) for p in sorted((ROOT / "evals" / "cases").glob("*.json"))]
    embedder = get_embedder()
    hit1 = hit_all = agree = n = 0
    attempts_used = {}
    for case in cases:
        scenarios = {a.get("scenario") for a in case["alerts"]}
        # Attempt-1-only typology retrieval
        qv = embedder.embed([verbalise_case(case, include_outcome=False)])[0]
        tops = search(qv, k=3, kind="typology")
        if scenarios & {t["meta"].get("scenario") for t in tops}:
            hit1 += 1
        pack = retrieve_for_case(case)
        attempts_used[pack["attempts_used"]] = attempts_used.get(pack["attempts_used"], 0) + 1
        if scenarios & {t["doc_id"].split(":")[1] for t in pack["typologies"]}:
            hit_all += 1
        classes = ["esc" if p["decision"] in ESCALATE_SIDE else "dis" for p in pack["precedents"]]
        if classes:
            majority = max(set(classes), key=classes.count)
            expected_class = "esc" if case["expected"]["decision"] in ESCALATE_SIDE else "dis"
            if majority == expected_class:
                agree += 1
        n += 1
    print(f"cases                       {n}")
    print(f"typology hit@3 attempt-1    {hit1}/{n} = {hit1 / n:.1%}")
    print(f"typology hit@3 all attempts {hit_all}/{n} = {hit_all / n:.1%}")
    print(f"precedent class agreement   {agree}/{n} = {agree / n:.1%}")
    print(f"attempts used               {dict(sorted(attempts_used.items()))}")
    out = {"n": n, "typology_hit3_attempt1": hit1, "typology_hit3_all": hit_all,
           "precedent_class_agreement": agree, "attempts_used": attempts_used,
           "embedder": embedder.name}
    (ROOT / "evals" / "results" / "rag-scorecard.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
