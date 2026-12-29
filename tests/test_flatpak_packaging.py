"""The Flatpak build: what the app does inside one, and what the manifest grants.

The bundle is built and launched in CI (.github/workflows/flatpak.yml); these
tests cover what that smoke run cannot see — the update check in the sandbox, and that the manifest's folder grants still match the paths the
app actually reads. Those paths come from ``Path.home()``, not ``$XDG_*``, so a
missing grant makes the app start with an empty library rather than fail.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import yaml

from streamselect.core import app_paths, runtime_env
from streamselect.core.config import Config
from streamselect.core.runtime_env import flatpak_app_id
from streamselect.gui.main_window_updates import _UpdatesMixin

_ROOT = Path(__file__).resolve().parent.parent
_FLATPAK = _ROOT / "packaging" / "flatpak"
_MANIFEST = _FLATPAK / "io.github.streamselect.StreamSelect.yml"


def _manifest() -> dict:
    return yaml.safe_load(_MANIFEST.read_text())


def test_flatpak_app_id_reads_the_sandbox_env(monkeypatch) -> None:
    monkeypatch.setenv("FLATPAK_ID", "io.github.streamselect.StreamSelect")
    assert flatpak_app_id() == "io.github.streamselect.StreamSelect"
    monkeypatch.delenv("FLATPAK_ID")
    assert flatpak_app_id() is None


def _updates_host() -> SimpleNamespace:
    return SimpleNamespace(notification_manager=MagicMock(), update_checker=MagicMock())


def test_manual_update_check_inside_flatpak_checks_too(monkeypatch) -> None:
    """The Flatpak gets the update notice; its "Now" opens the download page."""
    monkeypatch.setenv("FLATPAK_ID", "io.github.streamselect.StreamSelect")
    host = _updates_host()
    _UpdatesMixin._manual_update_check(host)
    host.update_checker.check_async.assert_called_once_with(manual=True)


def test_flatpak_counts_as_an_installed_build(monkeypatch) -> None:
    """So it checks for updates at startup, like the macOS and Windows builds."""
    monkeypatch.setattr(runtime_env, "is_frozen", lambda: False)
    monkeypatch.setenv("FLATPAK_ID", "io.github.streamselect.StreamSelect")
    assert runtime_env.is_installed_build()
    monkeypatch.delenv("FLATPAK_ID")
    assert not runtime_env.is_installed_build()


def test_manual_update_check_outside_flatpak_still_checks(monkeypatch) -> None:
    monkeypatch.delenv("FLATPAK_ID", raising=False)
    host = _updates_host()
    _UpdatesMixin._manual_update_check(host)
    host.update_checker.check_async.assert_called_once_with(manual=True)


def test_manifest_grants_every_folder_the_app_reads(monkeypatch) -> None:
    """Each default data path must sit under a granted folder."""
    # The manifest is a Linux sandbox: read the Linux paths on any CI host.
    monkeypatch.setattr(runtime_env, "is_windows", lambda: False)
    monkeypatch.setattr(runtime_env, "is_macos", lambda: False)
    grants = {
        a.split("=", 1)[1].split(":")[0]
        for a in _manifest()["finish-args"] if a.startswith("--filesystem=")
    }
    xdg = {"xdg-config": ".config", "xdg-data": ".local/share",
           "xdg-cache": ".cache", "xdg-videos": "Videos"}
    granted = {xdg[g.split("/", 1)[0]] + "/" + g.split("/", 1)[1] for g in grants}

    defaults = Config()
    needed = [
        Path(p).relative_to(Path.home()).as_posix() for p in (
            app_paths.config_dir(),                         # config.yaml, logs
            app_paths.data_dir(),                           # streamselect.db
            defaults.deep_cache_dir,                        # ~/.cache/streamselect/deepcache
            defaults.download_dir,                          # downloads + Recordings/
        )
    ]
    for path in needed:
        assert any(path == g or path.startswith(g + "/") for g in granted), (
            f"~/{path} is read by the app but not granted in {_MANIFEST.name}")


def test_manifest_base_app_matches_the_runtime() -> None:
    """The PyQt BaseApp is built against one KDE runtime; a mismatch won't build."""
    m = _manifest()
    assert m["base-version"] == m["runtime-version"]


def test_files_the_manifest_installs_exist() -> None:
    for name in ("streamselect.sh", "io.github.streamselect.StreamSelect.desktop",
                 "io.github.streamselect.StreamSelect.metainfo.xml"):
        assert (_FLATPAK / name).is_file(), name
    assert (_ROOT / "packaging" / "icon" / "streamselect.svg").is_file()


@pytest.mark.skipif(sys.platform != "linux", reason="runs the Linux build's own shell commands")
def test_the_store_listing_gives_the_apps_version(tmp_path) -> None:
    """Runs the manifest's metainfo commands: software centers showed 1.0.1 for months."""
    from streamselect import __version__

    app = next(m for m in _manifest()["modules"] if isinstance(m, dict) and m["name"] == "streamselect")
    commands = [c for c in app["build-commands"] if "metainfo" in c]
    assert len(commands) == 2
    for command in commands:
        subprocess.run([shutil.which("sh"), "-c", command], cwd=_ROOT, check=True,
                       env={"FLATPAK_DEST": str(tmp_path), "PATH": "/usr/bin:/bin"})
    listing = ET.parse(next(tmp_path.rglob("*.metainfo.xml")))
    assert [r.get("version") for r in listing.iter("release")] == [__version__]


def test_the_update_address_is_the_same_everywhere() -> None:
    """The site builder, the README and the app id must name one address: a wrong
    one installs fine and then never updates."""
    script = (_FLATPAK / "build_update_site.sh").read_text()
    url = next(line.split("=", 1)[1] for line in script.splitlines() if line.startswith("url="))
    assert f"{url}/streamselect.flatpakref" in (_ROOT / "README.md").read_text()
    assert f"app={_manifest()['app-id']}" in script


def test_a_version_tag_starts_the_update_workflow() -> None:
    flows = _ROOT / ".github" / "workflows"
    steps = yaml.safe_load((flows / "flatpak-rolling.yml").read_text())["jobs"]["publish"]["steps"]
    step = next(s for s in steps if "flatpak-updates.yml" in s.get("run", ""))
    assert "github.ref_type == 'tag'" in step["if"] and "'-'" in step["if"], "no pre-releases"
    # PyYAML reads the bare key ``on`` as True.
    updates = yaml.safe_load((flows / "flatpak-updates.yml").read_text())
    assert "tag" in updates[True]["workflow_dispatch"]["inputs"]
