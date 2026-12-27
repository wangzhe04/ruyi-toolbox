import os
from pathlib import Path
import subprocess

import pytest

import model_update

ROOT = Path(__file__).resolve().parents[2]


def test_no_unrestricted_recursive_purge():
    for name in ("tools/package-bundle.ps1", "asr-stream/scripts/download-model.ps1",
                 "asr-stream/scripts/install.ps1", "asr-shim/scripts/install.ps1"):
        script = (ROOT / name).read_text(encoding="utf-8-sig")
        for line in script.splitlines():
            if not line.strip().startswith("#"):
                assert "/MIR" not in line and not ("Remove-Item" in line and "-Recurse" in line), name


def test_model_update_does_not_resolve_a_redirect(tmp_path):
    target = tmp_path / "other"
    target.mkdir()
    link = tmp_path / "model"
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)
    try:
        with pytest.raises(ValueError):
            model_update.child(tmp_path, "model")
    finally:
        os.rmdir(link) if os.name == "nt" else link.unlink()


def test_bundle_cleanup_ignores_existing_directories_and_nested_junctions(tmp_path):
    if os.name != "nt":
        pytest.skip("Windows junction")
    family = tmp_path / "family"
    family.mkdir()
    photo = family / "photo.jpg"
    photo.write_bytes(b"photo")
    stage = tmp_path / "scratch"
    bundle = ROOT / "tools/package-bundle.ps1"
    command = f"""
    $ErrorActionPreference = 'Stop'
    . '{bundle}'
    Remove-DirLongPathSafe '{family}'
    New-BundleScratch '{stage}'
    New-Item -ItemType Junction -Path '{stage / "redirect"}' -Target '{family}' | Out-Null
    Remove-DirLongPathSafe '{stage}'
    """
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command], check=True)
    try:
        assert photo.read_bytes() == b"photo"
        assert (stage / "redirect").lstat().st_file_attributes & 0x400
    finally:
        os.rmdir(stage / "redirect")
