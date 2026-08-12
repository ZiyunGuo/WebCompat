"""
Summarize metrics across 6 generators by combining DCGEN and D2C dataset results.
Computes weighted averages (by item count) and writes generator_summary.json.
"""

import json
import os

METRICS_DIR = os.path.join(os.path.dirname(__file__), "..", "dataset", "metrics")

METRIC_KEYS = [
    "clip", "ssim", "bleu", "tree_bleu", "code_similarity",
    # Fine-grained visual metrics (Design2Code)
    "block_match", "text", "position", "color", "fg_clip", "fg_overall",
    # Likert sub-criteria averages (from MLLM-as-a-judge, 5-point scale per criterion)
    "mlmm_1.1", "mlmm_1.2", "mlmm_1.3", "mlmm_1.4",
    "mlmm_2.1", "mlmm_2.2", "mlmm_2.3",
    "mlmm_3.1", "mlmm_3.2", "mlmm_3.3",
    "mlmm_4.1", "mlmm_4.2", "mlmm_4.3",
    "overall_llm",
]

# Each generator maps to its two source JSON files (dcgen/original source + d2c source)
# Folder names match D:/GitHub/ASE26/benchmark/ and the metrics JSON files in dataset/metrics/
GENERATORS = {
    "Direct-GPT4":         ["direct_gpt4_original",       "direct_gpt4_d2c"],
    "Direct-GPT5":         ["direct_gpt5_dcgen",           "direct_gpt5_d2c"],
    "Direct-Gemini3Flash":  ["direct_gemini3flash_dcgen",   "direct_gemini3flash_d2c"],
    "DCGen-GPT4":          ["dcgen_gpt4_dcgen",            "dcgen_gpt4_d2c"],
    "DCGen-GPT5":          ["dcgen_gpt5_dcgen",            "dcgen_gpt5_d2c"],
    "DCGen-Gemini3Flash":   ["dcgen_gemini3flash_dcgen",    "dcgen_gemini3flash_d2c"],
    "Agent-V0":            ["agent_v0_dcgen",              "agentc_v0_d2c"],
    "Agent-Cursor":        ["agent_cursor_dcgen",          "agent_cursor_d2c"],
}


def load_file(name):
    path = os.path.join(METRICS_DIR, f"{name}.json")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    item_count = len(data["details"])
    averages = data["average"]
    return item_count, averages


def weighted_average(sources):
    """Compute weighted average of metrics across multiple source files."""
    total_items = 0
    weighted_sums = {k: 0.0 for k in METRIC_KEYS}

    for name in sources:
        n, avgs = load_file(name)
        total_items += n
        for k in METRIC_KEYS:
            val = avgs.get(k)
            if val is not None:
                weighted_sums[k] += val * n

    result = {}
    for k in METRIC_KEYS:
        result[k] = weighted_sums[k] / total_items if total_items > 0 else None

    return total_items, result


def main():
    summary = {}
    for generator, sources in GENERATORS.items():
        item_count, metrics = weighted_average(sources)
        summary[generator] = {
            "item_count": item_count,
            "sources": sources,
            **metrics,
        }
        print(f"{generator}: {item_count} items, overall_llm={metrics['overall_llm']:.4f}")

    output_path = os.path.join(METRICS_DIR, "generator_summary.json")
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print(f"\nSaved to {output_path}")


if __name__ == "__main__":
    main()
