"""Explicit synthetic fixtures to demonstrate the optimization workflow offline."""
import json

from Lab29.benchmark import QUESTIONS, TEMPLATES, VARIANTS, grade, make_prompt
from Lab29.runner import markdown_report, save


def run_simulation(output):
    doc = {"schema_version": 1, "simulation": True,
           "notice": "ИМИТАЦИЯ: synthetic fixtures; no Ollama calls or hardware measurements",
           "questions": QUESTIONS, "prompt_templates": TEMPLATES, "variants": []}
    print(doc["notice"])
    print("7 configurations x 10 fixed questions. Quantization metadata is NOT verified.")
    # Illustrative fixtures, deliberately not predictions of real hardware/model behavior.
    fixtures = [
        (.32, 35, 2.4, 1.8, ()),
        (.46, 26, 3.8, 3.1, ()),
        (.17, 58, 1.5, 1.0, ("logic",)),
        (.25, 37, 2.1, 1.8, ("logic",)),
        (.43, 33, 3.2, 1.8, ()),
        (.37, 34, 2.4, 1.8, ()),
        (.29, 36, 2.4, 1.8, ()),
    ]
    for config, (ttft, tps, rss, disk, wrong) in zip(VARIANTS, fixtures):
        entry = {"config": config, "status": "complete",
                 "metadata": {"source": "synthetic fixture; not /api/show or /api/tags",
                              "disk_bytes": int(disk * 2**30)},
                 "samples": []}
        print(f"\nSIMULATED {config['name']} {config['model']} ctx={config['context']}")
        for index, question in enumerate(QUESTIONS):
            answer = question["answer"] + (1 if question["id"] in wrong else 0)
            response = json.dumps({"answer": answer})
            sample = {"source": "synthetic fixture", "question_id": question["id"],
                      "prompt": make_prompt(question["question"], config["template"]),
                      "expected": question["answer"], "response": response,
                      "correct": grade(response, question["answer"]),
                      "ttft_seconds": round(ttft + index * .001, 4),
                      "tokens_per_second": tps,
                      "ollama_rss_peak_bytes": int(rss * 2**30)}
            entry["samples"].append(sample)
            print(f"  {question['id']}: {'PASS' if sample['correct'] else 'FAIL'} "
                  f"fixture_response={response} synthetic_TTFT={sample['ttft_seconds']}s")
        doc["variants"].append(entry)
    save(doc, output)
    print("\n" + markdown_report(doc))
    print("END SIMULATION: demo choice only, no real quantization/performance claims.")
    return doc
