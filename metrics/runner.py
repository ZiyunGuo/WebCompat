import json
import os
import sys
from collections import defaultdict
from pathlib import Path

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tqdm import tqdm

from eval.config import DATASET_FROM_DCGEN, DATASET_FROM_D2C
from eval.discovery import iter_evaluation_inputs
from eval.visual_metrics import clip_similarity, ssim_similarity, get_bleu
from eval.html_metrics import html_tree_bleu, code_similarity
from eval.fine_grained_metrics import fine_grained_similarity
from eval.llm_metrics import compute_mlmm_metrics, compute_overall_llm, LIKERT_CRITERIA_KEYS

_DCGEN_METHODS = frozenset(DATASET_FROM_DCGEN)
_D2C_METHODS = frozenset(DATASET_FROM_D2C)

_PRIMARY_DEVICE = "win_firefox"

_FG_KEYS = ("block_match", "text", "position", "color", "fg_clip", "overall")


def _original_dataset_for(method: str) -> str | None:
    if method in _DCGEN_METHODS:
        return "dcgen"
    if method in _D2C_METHODS:
        return "d2c"
    return None


def _collect_primary_inputs(
    benchmark_root: Path,
    html_root: Path,
    device: str = _PRIMARY_DEVICE,
) -> dict[str, dict[str, object]]:
    result: dict[str, dict] = defaultdict(dict)
    for inp in iter_evaluation_inputs(benchmark_root, html_root):
        if inp.device == device:
            result[inp.method][inp.sample_id] = inp
    return result


def _missing(d: dict, key: str) -> bool:
    return key not in d or d[key] is None or key in RECOMPUTE_METRICS


def main():
    benchmark_root = Path("D:/GitHub/ASE26/benchmark")
    html_root = Path("D:/GitHub/ASE26/benchmark_html")
    original_image_base_dir = "D:/GitHub/ASE26/benchmark_html/original_data"

    mlmm_model = "gpt-5.5"

    output_dir = benchmark_root / "metrics"
    output_dir.mkdir(parents=True, exist_ok=True)

    primary_inputs = _collect_primary_inputs(benchmark_root, html_root)

    all_dataset_list = list(_DCGEN_METHODS | _D2C_METHODS)

    for dataset_name in tqdm(all_dataset_list, desc="Datasets"):
        if dataset_name not in primary_inputs:
            continue

        original_dataset = _original_dataset_for(dataset_name)
        if original_dataset is None:
            print(f"Warning: unknown reference dataset for method {dataset_name!r}, skipping")
            continue

        original_image_dir = os.path.join(original_image_base_dir, original_dataset)
        output_path = output_dir / f"{dataset_name}.json"

        details: dict = {}
        if output_path.exists():
            with open(output_path, "r", encoding="utf-8") as f:
                existing_result = json.load(f)
                details = existing_result.get("details", {})
            print(f"Loaded existing results: {output_path} ({len(details)} items)")

        sample_map = primary_inputs[dataset_name]

        visual_to_compute = []
        tree_bleu_to_compute = []
        code_similarity_to_compute = []
        fine_grained_to_compute = []
        mlmm_to_compute = []
        overall_llm_to_compute = []

        for id_part, inp in sample_map.items():
            if id_part not in details:
                visual_to_compute.append((id_part, inp))
            else:
                d = details[id_part]
                if _missing(d, "tree_bleu"):
                    tree_bleu_to_compute.append((id_part, inp))
                if _missing(d, "code_similarity"):
                    code_similarity_to_compute.append((id_part, inp))
                if _missing(d, "block_match"):
                    fine_grained_to_compute.append((id_part, inp))
                if "mlmm" not in d or "mlmm" in RECOMPUTE_METRICS:
                    mlmm_to_compute.append((id_part, inp))
                if _missing(d, "overall_llm"):
                    overall_llm_to_compute.append(id_part)

        # ── Visual metrics (CLIP, SSIM, OCR-BLEU) ────────────────────────────
        for id_part, inp in tqdm(visual_to_compute, desc=f"{dataset_name} (visual)", leave=False):
            if inp.screenshot_path is None:
                print(f"Warning: no screenshot for {dataset_name}/{id_part}/{_PRIMARY_DEVICE}, skipping")
                continue

            generated_path = str(inp.screenshot_path)
            original_path = os.path.join(original_image_dir, f"{id_part}.png")

            if not os.path.exists(generated_path) or not os.path.exists(original_path):
                continue

            from PIL import Image
            clip_score = clip_similarity(original_path, generated_path).item()
            ssim_score = ssim_similarity(original_path, generated_path)
            bleu_score = get_bleu(Image.open(original_path), Image.open(generated_path))

            original_html_path = os.path.join(original_image_base_dir, original_dataset, f"{id_part}.html")
            generated_html_path = str(inp.html_path) if inp.html_path else None
            tree_bleu_score = None
            code_sim_result = None

            if generated_html_path and os.path.exists(original_html_path) and os.path.exists(generated_html_path):
                with open(original_html_path, "r", encoding="utf-8") as f:
                    original_html = f.read()
                with open(generated_html_path, "r", encoding="utf-8") as f:
                    generated_html = f.read()
                tree_bleu_score = html_tree_bleu(original_html, generated_html)
                code_sim_result = code_similarity(original_html, generated_html)
            else:
                missing = []
                if not os.path.exists(original_html_path):
                    missing.append(f"original: {original_html_path}")
                if not generated_html_path:
                    missing.append(f"generated: missing (method={dataset_name!r}, sample_id={id_part!r})")
                elif not os.path.exists(generated_html_path):
                    missing.append(f"generated: {generated_html_path}")
                if missing:
                    print(f"Warning: {id_part} missing HTML files - {', '.join(missing)}")

            mlmm_result = None
            overall_llm = None
            if generated_html_path and os.path.exists(generated_html_path):
                try:
                    mlmm_result = compute_mlmm_metrics(
                        generated_html_path, original_path, model_name=mlmm_model
                    )
                    overall_llm = compute_overall_llm(mlmm_result)
                except Exception as e:
                    print(f"Warning: mlmm skipped for {id_part}: {e}")
            else:
                print(f"Warning: mlmm skipped for {id_part}: generated HTML not found")

            details[id_part] = {
                "clip": clip_score,
                "ssim": float(ssim_score),
                "bleu": bleu_score,
                "tree_bleu": tree_bleu_score,
                "code_similarity": code_sim_result,
                # fine-grained populated separately
                "block_match": None,
                "text": None,
                "position": None,
                "color": None,
                "fg_clip": None,
                "fg_overall": None,
                "mlmm": mlmm_result,
                "overall_llm": overall_llm,
            }
            if generated_html_path and os.path.exists(generated_html_path):
                fine_grained_to_compute.append((id_part, inp))

        # ── Tree BLEU (incremental) ───────────────────────────────────────────
        for id_part, inp in tqdm(tree_bleu_to_compute, desc=f"{dataset_name} (tree_bleu)", leave=False):
            original_html_path = os.path.join(original_image_base_dir, original_dataset, f"{id_part}.html")
            generated_html_path = str(inp.html_path) if inp.html_path else None
            if generated_html_path and os.path.exists(original_html_path) and os.path.exists(generated_html_path):
                with open(original_html_path, "r", encoding="utf-8") as f:
                    original_html = f.read()
                with open(generated_html_path, "r", encoding="utf-8") as f:
                    generated_html = f.read()
                details[id_part]["tree_bleu"] = html_tree_bleu(original_html, generated_html)

        # ── Code Similarity (incremental) ─────────────────────────────────────
        for id_part, inp in tqdm(code_similarity_to_compute, desc=f"{dataset_name} (code_sim)", leave=False):
            original_html_path = os.path.join(original_image_base_dir, original_dataset, f"{id_part}.html")
            generated_html_path = str(inp.html_path) if inp.html_path else None
            if generated_html_path and os.path.exists(original_html_path) and os.path.exists(generated_html_path):
                with open(original_html_path, "r", encoding="utf-8") as f:
                    original_html = f.read()
                with open(generated_html_path, "r", encoding="utf-8") as f:
                    generated_html = f.read()
                details[id_part]["code_similarity"] = code_similarity(original_html, generated_html)

        # ── Fine-grained metrics (block_match / text / position / color / fg_clip) ──
        for id_part, inp in tqdm(fine_grained_to_compute, desc=f"{dataset_name} (fine_grained)", leave=False):
            original_html_path = os.path.join(original_image_base_dir, original_dataset, f"{id_part}.html")
            generated_html_path = str(inp.html_path) if inp.html_path else None
            if not generated_html_path or not os.path.exists(generated_html_path):
                continue
            if not os.path.exists(original_html_path):
                continue
            fg = fine_grained_similarity(original_html_path, generated_html_path)
            if fg is not None:
                details[id_part]["block_match"] = fg["block_match"]
                details[id_part]["text"]        = fg["text"]
                details[id_part]["position"]    = fg["position"]
                details[id_part]["color"]       = fg["color"]
                details[id_part]["fg_clip"]     = fg["fg_clip"]
                details[id_part]["fg_overall"]  = fg["overall"]
            else:
                print(f"Warning: fine_grained failed for {id_part}")

        # ── MLMM (incremental) ────────────────────────────────────────────────
        for id_part, inp in tqdm(mlmm_to_compute, desc=f"{dataset_name} (mlmm)", leave=False):
            original_path = os.path.join(original_image_dir, f"{id_part}.png")
            generated_html_path = str(inp.html_path) if inp.html_path else None
            if not os.path.exists(original_path):
                print(f"Warning: mlmm skipped for {id_part}: reference image not found")
                continue
            if not generated_html_path or not os.path.exists(generated_html_path):
                print(f"Warning: mlmm skipped for {id_part}: generated HTML not found")
                continue
            try:
                mlmm_result = compute_mlmm_metrics(
                    generated_html_path, original_path, model_name=mlmm_model
                )
                details[id_part]["mlmm"] = mlmm_result
                details[id_part]["overall_llm"] = compute_overall_llm(mlmm_result)
            except Exception as e:
                print(f"Warning: mlmm skipped for {id_part}: {e}")

        # ── overall_llm (incremental) ─────────────────────────────────────────
        for id_part in tqdm(overall_llm_to_compute, desc=f"{dataset_name} (overall_llm)", leave=False):
            mlmm = details[id_part].get("mlmm")
            if mlmm is not None:
                try:
                    details[id_part]["overall_llm"] = compute_overall_llm(mlmm)
                except Exception as e:
                    print(f"Warning: overall_llm failed for {id_part}: {e}")

        # ── Aggregate averages ────────────────────────────────────────────────
        def _avg(vals):
            v = [x for x in vals if x is not None]
            return sum(v) / len(v) if v else None

        if details:
            clip_vals     = [v.get("clip")     for v in details.values()]
            ssim_vals     = [v.get("ssim")     for v in details.values()]
            bleu_vals     = [v.get("bleu")     for v in details.values()]
            tree_bleu_vals = [v.get("tree_bleu") for v in details.values()]

            # code_similarity: average the fuzz_ratio sub-field
            cs_fuzz_vals  = [
                v["code_similarity"]["fuzz_ratio"]
                for v in details.values()
                if v.get("code_similarity") is not None
            ]

            block_match_vals = [v.get("block_match") for v in details.values()]
            text_vals        = [v.get("text")        for v in details.values()]
            position_vals    = [v.get("position")    for v in details.values()]
            color_vals       = [v.get("color")       for v in details.values()]
            fg_clip_vals     = [v.get("fg_clip")     for v in details.values()]
            fg_overall_vals  = [v.get("fg_overall")  for v in details.values()]

            mlmm_entries = [
                v["mlmm"] for v in details.values()
                if v.get("mlmm") is not None and "1.1" in v["mlmm"]
            ]
            mlmm_criteria_avgs = {}
            for crit_key in LIKERT_CRITERIA_KEYS:
                vals = [e[crit_key] for e in mlmm_entries if crit_key in e]
                mlmm_criteria_avgs[f"mlmm_{crit_key}"] = _avg(vals)

            overall_llm_vals = [v.get("overall_llm") for v in details.values()]

            average = {
                "clip":                _avg(clip_vals),
                "ssim":                _avg(ssim_vals),
                "bleu":                _avg(bleu_vals),
                "tree_bleu":           _avg(tree_bleu_vals),
                "code_similarity":     _avg(cs_fuzz_vals),
                "block_match":         _avg(block_match_vals),
                "text":                _avg(text_vals),
                "position":            _avg(position_vals),
                "color":               _avg(color_vals),
                "fg_clip":             _avg(fg_clip_vals),
                "fg_overall":          _avg(fg_overall_vals),
                **mlmm_criteria_avgs,
                "overall_llm":         _avg(overall_llm_vals),
            }
        else:
            mlmm_null = {f"mlmm_{k}": None for k in LIKERT_CRITERIA_KEYS}
            average = {
                "clip": None, "ssim": None, "bleu": None,
                "tree_bleu": None, "code_similarity": None,
                "block_match": None, "text": None, "position": None,
                "color": None, "fg_clip": None, "fg_overall": None,
                **mlmm_null,
                "overall_llm": None,
            }

        result = {"details": details, "average": average}
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
        print(f"Saved: {output_path}")


# ── Metrics to force-recompute on next run ────────────────────────────────────
# Add metric names here to overwrite existing values without re-calling the LLM.
# Supported: "overall_llm", "tree_bleu", "code_similarity",
#            "block_match", "text", "position", "color", "fg_clip", "fg_overall"
RECOMPUTE_METRICS: list[str] = [
    # "overall_llm",
    "code_similarity", "block_match", "text", "position", "color", "fg_clip", "fg_overall",
]

if __name__ == "__main__":
    main()
