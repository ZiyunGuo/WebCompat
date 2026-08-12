import pytest

from xcompat.envs import ALL_ENVS, REFERENCE_ENV, TARGET_ENVS, branch_for, validate_environment_names


def test_fixed_environment_set():
    assert REFERENCE_ENV == "win_chrome"
    assert len(ALL_ENVS) == 9
    assert len(TARGET_ENVS) == 8
    assert REFERENCE_ENV not in TARGET_ENVS


def test_branch_for_targets():
    for env in ("win_edge", "win_firefox", "mac_chrome", "mac_firefox", "mac_safari"):
        assert branch_for(env) == "XBI"
    for env in ("iphone13_chrome", "iphone13_safari", "pixel7_chrome"):
        assert branch_for(env) == "XDI"


def test_unknown_environment_rejected():
    with pytest.raises(ValueError, match="unknown"):
        branch_for("linux_chrome")

    with pytest.raises(ValueError, match="missing"):
        validate_environment_names(["win_chrome"], require_all=True)

