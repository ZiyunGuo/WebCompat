from pathlib import Path

from xcompat.envs import ALL_ENVS
from xcompat.models import EnvironmentInput, PageInput
from xcompat.pairs import build_pairs


def _page(tmp_path: Path) -> PageInput:
    envs = {}
    for env in ALL_ENVS:
        dom = tmp_path / env / "elements.jsonl"
        dom.parent.mkdir(parents=True)
        dom.write_text("{}", encoding="utf-8")
        envs[env] = EnvironmentInput(name=env, dom_path=dom)
    return PageInput(page_id="p1", environments=envs)


def test_builds_eight_reference_pairs(tmp_path):
    pairs = build_pairs(_page(tmp_path))

    assert len(pairs) == 8
    assert all(pair.ref_name == "win_chrome" for pair in pairs)
    assert {pair.target_name for pair in pairs} == set(ALL_ENVS) - {"win_chrome"}
    assert not any(pair.target_name == pair.ref_name for pair in pairs)


def test_pair_branches_are_fixed(tmp_path):
    pairs = {pair.target_name: pair for pair in build_pairs(_page(tmp_path))}

    assert pairs["mac_safari"].branch == "XBI"
    assert pairs["win_edge"].branch == "XBI"
    assert pairs["iphone13_safari"].branch == "XDI"
    assert pairs["pixel7_chrome"].branch == "XDI"

