"""Lightweight requested simulation. Never invokes a real model or transport."""
import collections
import json
from pathlib import Path

from .benchmark import CASES
from .hybrid import Hybrid, cost


def run_simulation():
    def local(prompt):
        return '{"answer":"Fixture local answer for demonstration."}', {"input": 40, "output": 12}

    def cloud(prompt):
        return '{"answer":"Fixture cloud answer for demonstration."}', {"input": 45, "output": 15}

    app = Hybrid(local, cloud)
    report = {"mode": "SIMULATION - FIXTURES, NOT REAL MODEL CALLS", "actual_network_calls": 0,
              "tariff_scenario_usd_per_million": {"input": 1, "output": 2},
              "limitations": [
                  "All 40 online/offline model responses and token counts are fixed fixtures.",
                  "No actual cloud cost, provider exposure or retention is measured here.",
                  "Real cloud smoke is separate in cloud-smoke.json, not this benchmark.",
                  "No Ollama inference or physical disconnect tested; real CLI remains runnable.",
              ]}
    for offline in (False, True):
        rows = []
        for case in CASES:
            row = app.run(case["prompt"], case["private"], offline, case["complex"])
            row.pop("answer")
            row["cloud_exposure"] = "fixture-only; no actual provider exposure"
            row["id"] = case["id"]
            rows.append(row)
        report["offline" if offline else "online"] = {
            "routes": dict(collections.Counter(row["route"] for row in rows)),
            "fixture_cloud_tariff_scenario_usd": sum(cost(r["cloud_usage"], 1, 2) for r in rows),
            "fixture_allcloud_tariff_scenario_usd": 20 * cost({"input": 45, "output": 15}, 1, 2),
            "fixture_cloud_attempted_prompt_bytes": sum(r["cloud_attempted_prompt_bytes"] for r in rows),
            "fixture_local_only_prompt_bytes": sum(r["prompt_bytes"] for r in rows if not r["cloud_attempted"]),
            "requests": rows,
        }
    return report


def main():
    report = run_simulation()
    directory = Path("Lab30/results")
    directory.mkdir(exist_ok=True)
    (directory / "simulation.json").write_text(json.dumps(report, indent=2) + "\n")
    lines = [report["mode"], "No real local/cloud inference. Token counts are fixtures."]
    for mode in ("online", "offline"):
        lines.append(f"\n{mode.upper()} / fixture scenarios")
        for row in report[mode]["requests"]:
            lines.append(f'{row["id"]:02} private={str(row["private"]):5} '
                         f'route={row["route"]:5} reason={row["reason"]}')
        lines.append(f'Routes: {report[mode]["routes"]}')
        lines.append(f'FIXTURE tariff scenario: ${report[mode]["fixture_cloud_tariff_scenario_usd"]:.6f}; '
                     f'allcloud fixture: ${report[mode]["fixture_allcloud_tariff_scenario_usd"]:.6f}')
    lines.extend(["", "REAL CLOUD SMOKE (separate prior run): coder; 46 input / 94 output tokens.",
                  "Private: never cloud. Offline: deny-cloud app policy; physical disconnect not tested.",
                  "Cloud provider retention unknown. No real GPU benchmark in this simulation."])
    text = "\n".join(lines) + "\n"
    (directory / "demo.log").write_text(text)
    print(text, end="")


if __name__ == "__main__":
    main()
