"""The installable package ships everything the simulator reads at run time."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
SETUPTOOLS = PYPROJECT["tool"]["setuptools"]


def shipped(package: str) -> set[Path]:
    patterns = SETUPTOOLS["package-data"][package]
    return {f for p in patterns for f in (ROOT / package).glob(p) if f.is_file()}


def test_every_board_config_and_gui_layout_is_in_the_package():
    configs = {f for f in (ROOT / "simulator").glob("*/config.yaml")}
    layouts = set((ROOT / "simulator_gui" / "boards").glob("*.yaml"))
    assert configs and layouts
    assert configs <= shipped("simulator")
    assert layouts <= shipped("simulator_gui")


def test_every_picture_a_layout_names_is_in_the_package():
    pictures = {f for f in (ROOT / "simulator_gui" / "assets").iterdir() if f.is_file()}
    assert pictures <= shipped("simulator_gui")


def test_only_the_runtime_packages_are_installed():
    include = SETUPTOOLS["packages"]["find"]["include"]
    assert {"simulator", "simulator_gui"} <= set(include)
    assert not {"tests", "quality", "tools"} & set(include)


def test_the_gui_can_be_started_from_the_installed_command():
    target = PYPROJECT["project"]["scripts"]["virtual-hardware-board"]
    assert target == "simulator_gui.app:main"
    from simulator_gui import app  # the entry point must exist

    assert callable(app.main)
