# this_file: tests/test_scaffold.py
import subprocess

from pypitrust import scaffold
from pypitrust.config import Settings

PYPROJECT = """
[project]
name = "Demo_Pkg"
dynamic = ["version"]
[build-system]
requires = ["hatchling", "hatch-vcs"]
build-backend = "hatchling.build"
[tool.hatch.version]
source = "vcs"
[tool.hatch.build.hooks.vcs]
version-file = "src/demo/__version__.py"
"""


def _repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "pyproject.toml").write_text(PYPROJECT)
    vf = tmp_path / "src/demo/__version__.py"
    vf.parent.mkdir(parents=True)
    vf.write_text("__version__ = '0'\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    return tmp_path


def test_version_file_when_hook_configured_then_path():
    assert scaffold.version_file(PYPROJECT) == "src/demo/__version__.py"


def test_version_file_when_missing_then_none():
    assert scaffold.version_file("[project]\nname='x'\n") is None


def test_upgrade_when_fresh_repo_then_files_written_and_version_untracked(tmp_path):
    root = _repo(tmp_path)
    (root / ".github/workflows").mkdir(parents=True)
    (root / ".github/workflows/ci.yml").write_text(
        "uses: pypa/gh-action-pypi-publish@v1\n"
    )
    msgs = scaffold.upgrade(root, "demo-pkg", Settings())
    assert "id-token: write" in (root / ".github/workflows/release.yml").read_text()
    publish = (root / "publish.sh").read_text()
    assert "gh workflow run release.yml" in publish
    assert "./release.sh" in publish, "publish must also release"
    assert "uvx gitnextver" in (root / "release.sh").read_text()
    assert "--push=False" in (root / "release.sh").read_text(), "push must be visible"
    assert "./build.sh" in (root / "release.sh").read_text(), "release must build"
    for name in ("build.sh", "release.sh", "publish.sh"):
        assert (root / name).stat().st_mode & 0o111, f"{name} must be executable"
    gitignore = (root / ".gitignore").read_text()
    assert ".DS_Store" in gitignore and "__pycache__/" in gitignore
    ignored = subprocess.run(
        ["git", "-C", str(root), "check-ignore", "-q", "src/demo/__version__.py"]
    )
    assert ignored.returncode == 0, "the hatch-vcs version file must be ignored"
    tracked = subprocess.run(
        ["git", "-C", str(root), "ls-files"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    assert "__version__.py" not in tracked
    assert any("ci.yml also publishes" in m for m in msgs), msgs


def test_upgrade_when_rerun_then_idempotent(tmp_path):
    root = _repo(tmp_path)
    scaffold.upgrade(root, "demo-pkg", Settings())
    msgs = scaffold.upgrade(root, "demo-pkg", Settings())
    assert all(m.endswith("kept") for m in msgs), msgs


def test_upgrade_when_build_sh_exists_then_replaced(tmp_path):
    root = _repo(tmp_path)
    (root / "build.sh").write_text("custom\n")
    scaffold.upgrade(root, "demo-pkg", Settings())
    assert "ALLOW_DEV" in (root / "build.sh").read_text()


def test_ensure_gitignore_when_ds_store_tracked_then_untracked(tmp_path):
    root = _repo(tmp_path)
    (root / "sub").mkdir()
    (root / "sub/.DS_Store").write_bytes(b"x")
    subprocess.run(["git", "-C", str(root), "add", "-f", "sub/.DS_Store"], check=True)
    msgs = scaffold.ensure_gitignore(root)
    tracked = subprocess.run(
        ["git", "-C", str(root), "ls-files"], capture_output=True, text=True
    ).stdout
    assert "sub/.DS_Store" not in tracked, msgs
    assert scaffold.ensure_gitignore(root) == [], "second run adds nothing"


def test_hatch_vcs_problems_when_static_version_then_warned():
    text = '[project]\nname="x"\nversion="0.1.0"\n'
    assert scaffold.hatch_vcs_problems(text)


def test_hatch_vcs_problems_when_configured_then_none():
    assert scaffold.hatch_vcs_problems(PYPROJECT) == []


def test_add_upload_helper_when_fresh_then_script_and_workflow(tmp_path):
    root = _repo(tmp_path)
    msgs = scaffold.add_upload_helper(root)
    script = root / "scripts/pypi-upload.sh"
    assert script.stat().st_mode & 0o111, "pypi-upload.sh must be executable"
    assert "gh workflow run pypi-upload.yml" in script.read_text()
    assert "id-token: write" in (root / scaffold.UPLOAD_WORKFLOW).read_text()
    assert all(m.endswith("created") for m in msgs), msgs
    assert scaffold.other_publishers(root) == [], (
        "pypi-upload.yml is OIDC, not a stray publisher"
    )
