"""Reproducible, synthetic 20-request benchmark; no model mocks."""
import argparse
import collections
import datetime
import json
import os
from pathlib import Path

from .hybrid import Hybrid, cloud_call, ollama_call, cost


_PROMPTS = [
    "What is the capital of France?",
    "Translate 'good morning' into Spanish.",
    "Summarize: Plants use sunlight to convert water and carbon dioxide into sugars.",
    "Classify sentiment: I loved the helpful support team.",
    "Explain what a Python list is.",
    "Give two safe ways to back up personal files.",
    "Synthetic private note: appointment on Monday at 10. Summarize it.",
    "Synthetic private budget: rent 900, food 300. What is the total?",
    "Synthetic private diary: I walked in the park. Summarize.",
    "Synthetic private project: launch in June. Extract the month.",
    "Compare B-tree and hash indexes for range queries, writes and memory tradeoffs.",
    "Analyze consistency versus availability during a network partition with an example.",
    "Design an idempotency strategy for a payments API including retry races.",
    "Explain why database indexes can slow down writes and discuss mitigations.",
    "Compare optimistic and pessimistic locking with deadlock and contention risks.",
    "Propose a migration plan from a monolith to services with rollback safeguards.",
    "Synthetic private long research: compare local backups and encrypted remote backups, list risks.",
    "Synthetic private complex business plan: discuss cash flow and hiring tradeoffs.",
    "Explain the difference between HTTP GET and POST.",
    "Write one sentence encouraging a beginner learning Python.",
]
CASES = [{"id": i + 1, "prompt": prompt, "private": i in (6, 7, 8, 9, 16, 17),
          "complex": 10 <= i <= 17} for i, prompt in enumerate(_PROMPTS)]


def summarize(rows, input_rate, output_rate):
    actual = sum(cost(row["cloud_usage"], input_rate, output_rate) for row in rows)
    unknown = sum(bool(row["cloud_attempted"] and not row["cloud_usage"]) for row in rows)
    theoretical = sum(cost(row["cloud_usage"] if row["cloud_attempted"] else row["local_usage"],
                           input_rate, output_rate) for row in rows)
    return {
        "routes": dict(collections.Counter(row["route"] for row in rows)),
        "tariffs_usd_per_million": {"input": input_rate, "output": output_rate},
        "actual_cloud_tariff_usd": actual if not unknown else None,
        "observed_cloud_tariff_subtotal_usd": actual,
        "unknown_cost_attempts": unknown,
        "accounting_status": "incomplete" if unknown else "observed tariff scenario; baseline estimated",
        "theoretical_allcloud_tariff_usd": theoretical if not unknown else None,
        "cloud_attempted_prompt_bytes": sum(row["cloud_attempted_prompt_bytes"] for row in rows),
        "confirmed_provider_exposure_prompt_bytes": sum(row["prompt_bytes"] for row in rows
                                                        if row["cloud_exposure"] == "confirmed"),
        "unknown_provider_exposure_prompt_bytes": sum(row["prompt_bytes"] for row in rows
                                                      if row["cloud_exposure"] == "unknown"),
        "confirmed_local_only_prompt_bytes": sum(row["prompt_bytes"] for row in rows
                                                 if not row["cloud_attempted"]),
        "requests": [{key: value for key, value in row.items() if key != "answer"} for row in rows],
        "limitations": [
            "Tariff scenario, NOT an invoice; excludes local hardware/electricity and caching.",
            "All-cloud is theoretical: observed cloud usage or local tokenizer counts when never sent.",
            "Private requests were never sent; cross-tokenizer counterfactual is only an estimate.",
            "Bytes count UTF-8 prompt content only, NOT full HTTP/TLS/system-prompt traffic.",
            "Cloud provider retention is unknown; proxy does not persist requests or responses.",
            "Report retains metadata/usage only; fixed public synthetic dataset is in source.",
            "Quality gate checks structure/basic refusal, not factual accuracy.",
            "Offline means app deny-cloud transport; physical network disconnect NOT tested.",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--model", default="qwen2.5:3b")
    parser.add_argument("--output", default="Lab30/results/online.json")
    parser.add_argument("--input-rate", type=float, default=1.0,
                        help="illustrative USD per million input tokens, not provider invoice")
    parser.add_argument("--output-rate", type=float, default=2.0)
    args = parser.parse_args()
    if args.input_rate < 0 or args.output_rate < 0:
        parser.error("tariffs must be nonnegative")
    app = Hybrid(lambda p: ollama_call(p, args.model),
                 lambda p: cloud_call(p, "http://localhost:8030",
                                      os.environ.get("LAB30_PROXY_TOKEN", ""), deny=args.offline))
    rows = []
    print(f"REAL MODELS | model={args.model} | offline deny-cloud={args.offline}", flush=True)
    for case in CASES:
        result = app.run(case["prompt"], case["private"], args.offline, case["complex"])
        result["id"] = case["id"]
        rows.append(result)
        print(f'{case["id"]:02} private={case["private"]} complex={case["complex"]} '
              f'route={result["route"]} local={result["local_usage"]} '
              f'cloud={result["cloud_usage"]} reason={result["reason"]}', flush=True)
    report = summarize(rows, args.input_rate, args.output_rate)
    report.update(model=args.model, offline=args.offline,
                  timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat())
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({key: value for key, value in report.items() if key != "requests"}, indent=2),
          flush=True)


if __name__ == "__main__":
    main()
