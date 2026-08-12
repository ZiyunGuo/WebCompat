import json
from pathlib import Path

from xcompat.envs import ALL_ENVS
from xcompat.loader import iter_bench_flat_pages, load_page_dir
from xcompat.models import EnvironmentInput, PageInput
from xcompat.pipeline import run_bench_flat, run_page


def _write_env(root: Path, env: str, *, with_dom: bool = True) -> None:
    env_dir = root / env
    env_dir.mkdir(parents=True)
    if with_dom:
        (env_dir / "elements.jsonl").write_text("{}", encoding="utf-8")
    (env_dir / "screenshot.png").write_bytes(b"png")
    (env_dir / "meta.json").write_text(
        json.dumps({"viewport": {"width": 390 if "iphone" in env or "pixel" in env else 1264, "height": 700}}),
        encoding="utf-8",
    )


def test_run_page_outputs_eight_results_and_summary(tmp_path):
    envs = {}
    for env in ALL_ENVS:
        dom = tmp_path / "data" / env / "elements.jsonl"
        dom.parent.mkdir(parents=True)
        dom.write_text("{}", encoding="utf-8")
        envs[env] = EnvironmentInput(name=env, dom_path=dom)

    page = PageInput(
        page_id="p1",
        environments=envs,
        metadata={
            "signals_by_target": {
                "pixel7_chrome": {"responsive_passed": True, "page_overflow": True},
                "mac_safari": {"size_diff": True},
            }
        },
    )

    out_dir = tmp_path / "out"
    results = run_page(page, out_dir=out_dir)

    assert len(results) == 8
    assert all(result.status == "ok" for result in results)

    pixel = next(result for result in results if result.target_env == "pixel7_chrome")
    assert pixel.labels["A2.1-Overflow"] == 1
    assert pixel.parents["Incompatibility"] == 1

    summary = json.loads((out_dir / "p1" / "summary.json").read_text(encoding="utf-8"))
    assert summary["page_id"] == "p1"
    assert len(summary["pairs"]) == 8
    assert "labels" not in summary["pairs"][0]
    assert "parents" not in summary["pairs"][0]
    assert "predicates" not in summary["pairs"][0]
    assert set(summary["pairs"][0]) == {
        "page_id",
        "ref_env",
        "target_env",
        "branch",
        "status",
        "skip_reason",
        "prediction",
    }


def test_disabled_page_module_keeps_element_predictions(tmp_path):
    envs = {}
    for env in ALL_ENVS:
        dom = tmp_path / env / "elements.jsonl"
        dom.parent.mkdir(parents=True)
        dom.write_text("{}", encoding="utf-8")
        envs[env] = EnvironmentInput(name=env, dom_path=dom)

    page = PageInput(
        page_id="p1",
        environments=envs,
        metadata={
            "signals_by_target": {
                "pixel7_chrome": {"responsive_passed": True, "page_overflow": True, "size_diff": True},
            }
        },
    )

    result = next(
        result
        for result in run_page(page, disabled_modules=("page",))
        if result.target_env == "pixel7_chrome"
    )

    assert result.labels["A2.1-Overflow"] is None
    assert result.labels["B1-Image Size Distortion"] == 1
    assert result.binary_prediction() == 1


def test_disabled_element_module_removes_b_predictions(tmp_path):
    envs = {}
    for env in ALL_ENVS:
        dom = tmp_path / env / "elements.jsonl"
        dom.parent.mkdir(parents=True)
        dom.write_text("{}", encoding="utf-8")
        envs[env] = EnvironmentInput(name=env, dom_path=dom)

    page = PageInput(
        page_id="p1",
        environments=envs,
        metadata={
            "signals_by_target": {
                "pixel7_chrome": {"responsive_passed": True, "size_diff": True},
            }
        },
    )

    result = next(
        result
        for result in run_page(page, disabled_modules=("element",))
        if result.target_env == "pixel7_chrome"
    )

    assert result.labels["B1-Image Size Distortion"] is None
    assert result.binary_prediction() == 0


def test_missing_dom_pair_is_skipped(tmp_path):
    envs = {}
    for env in ALL_ENVS:
        dom = tmp_path / env / "elements.jsonl"
        dom.parent.mkdir(parents=True)
        if env != "mac_safari":
            dom.write_text("{}", encoding="utf-8")
        envs[env] = EnvironmentInput(name=env, dom_path=dom)

    results = run_page(PageInput(page_id="p1", environments=envs))
    mac = next(result for result in results if result.target_env == "mac_safari")

    assert mac.status == "skipped"
    assert "DOM not found" in mac.skip_reason


def test_load_page_dir_resolves_artifacts(tmp_path):
    page_dir = tmp_path / "p1"
    for env in ALL_ENVS:
        _write_env(page_dir, env)

    page = load_page_dir(page_dir)
    results = run_page(page)

    assert page.page_id == "p1"
    assert page.environments["iphone13_chrome"].viewport["width"] == 390
    assert len(results) == 8
    assert all(result.status == "ok" for result in results)


def test_load_page_dir_ignores_page_level_ground_truth_json(tmp_path):
    page_dir = tmp_path / "p1"
    for env in ALL_ENVS:
        _write_env(page_dir, env)

    (page_dir / "p1.json").write_text(
        json.dumps(
            {
                "annotation": {
                    "environments": {
                        "pixel7_chrome": {
                            "issues": {
                                "A-Page-Level": {
                                    "A2-Responsive_Layout_Failure": {
                                        "A2.1-Overflow": 1
                                    }
                                }
                            }
                        }
                    }
                },
                "signals_by_target": {"pixel7_chrome": {"page_overflow": True}},
            }
        ),
        encoding="utf-8",
    )

    page = load_page_dir(page_dir)
    results = run_page(page)
    pixel = next(result for result in results if result.target_env == "pixel7_chrome")

    assert "signals_by_target" not in page.metadata
    assert pixel.labels["A2.1-Overflow"] == 0
    assert pixel.predicates["A2.1-Overflow"].reason == "root hasHorizontalOverflow is false"


def test_run_bench_flat_root_shape(tmp_path):
    root = tmp_path / "bench_flat"
    for page_id in ("p1", "p2"):
        page_dir = root / page_id
        for env in ALL_ENVS:
            _write_env(page_dir, env)

    pages = list(iter_bench_flat_pages(root))
    results = run_bench_flat(root)

    assert [page.page_id for page in pages] == ["p1", "p2"]
    assert set(results) == {"p1", "p2"}
    assert all(len(page_results) == 8 for page_results in results.values())
    assert all(
        result.status == "ok"
        for page_results in results.values()
        for result in page_results
    )


def test_run_split_root_shape(tmp_path):
    root = tmp_path / "test_set"
    for generator, page_id in (("direct_gpt5_dcgen", "61"), ("direct_gpt5_d2c", "g71")):
        page_dir = root / generator / page_id
        for env in ALL_ENVS:
            _write_env(page_dir, env)

    pages = list(iter_bench_flat_pages(root))
    results = run_bench_flat(root)

    assert [page.page_id for page in pages] == [
        "direct_gpt5_d2c/g71",
        "direct_gpt5_dcgen/61",
    ]
    assert set(results) == {"direct_gpt5_dcgen/61", "direct_gpt5_d2c/g71"}
    assert all(len(page_results) == 8 for page_results in results.values())

