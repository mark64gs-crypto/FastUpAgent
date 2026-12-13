#!/usr/bin/env python3
"""Сборка FaceUpHarness под ОС/архитектуру. Только stdlib.

Примеры:
  python3 packaging/build.py linux amd64 tar.zst
  python3 packaging/build.py linux amd64 deb
  python3 packaging/build.py linux arm64 rpm
  python3 packaging/build.py windows amd64 zip
  python3 packaging/build.py linux armv7 tar.gz   # GOARM=7
  python3 packaging/build.py linux armv8 tar.zst  # GOARCH=arm64

Результат — в dist/. Go-часть компилируется кроссплатформенно через go build.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
GO_DIR = ROOT / "go" / "faceup-tools"
VERSION = "0.1.0"

TARGETS = {
    ("linux", "i386"): ("linux", "386", ""),
    ("linux", "x86_64"): ("linux", "amd64", ""),
    ("linux", "amd64"): ("linux", "amd64", ""),
    ("linux", "armv7"): ("linux", "arm", "7"),
    ("linux", "armv8"): ("linux", "arm64", ""),
    ("linux", "aarch64"): ("linux", "arm64", ""),
    ("windows", "i386"): ("windows", "386", ""),
    ("windows", "amd64"): ("windows", "amd64", ""),
    ("windows", "arm64"): ("windows", "arm64", ""),
}


def build_go(os_name: str, arch: str, goarch: str, goarm: str,
             stage: Path) -> Path:
    exe = "faceup-tools.exe" if os_name == "windows" else "faceup-tools"
    env = {**os.environ, "GOOS": os_name, "GOARCH": goarch,
           "CGO_ENABLED": "0"}
    if goarm:
        env["GOARM"] = goarm
    out = stage / "go" / "faceup-tools" / exe
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["go", "build", "-trimpath", "-o", str(out), "."],
                   cwd=str(GO_DIR), env=env, check=True)
    return out


def stage_files(os_name: str, arch: str) -> Path:
    stage = DIST / f"stage-{os_name}-{arch}"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    shutil.copytree(ROOT / "faceup", stage / "faceup",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for name in ("pyproject.toml", "README.md", "INSTALL.md"):
        src = ROOT / name
        if src.exists():
            shutil.copy(src, stage / name)
    (stage / "faceup" / "go_binary").write_text(
        "go/faceup-tools/" + ("faceup-tools.exe" if os_name == "windows"
                              else "faceup-tools"), encoding="utf-8")
    if os_name == "windows":
        (stage / "faceup.cmd").write_text(
            "@echo off\\npy -3 -m faceup %*\\n", encoding="utf-8")
    else:
        bin_dir = stage / "bin"
        bin_dir.mkdir(exist_ok=True)
        launcher = bin_dir / "faceup"
        launcher.write_text(
            "#!/bin/sh\n"
            "DIR=$(CDPATH= cd -- \"$(dirname -- \"$0\")/..\" && pwd)\n"
            "PYTHONPATH=\"$DIR${PYTHONPATH:+:$PYTHONPATH}\" exec python3 "
            "-m faceup \"$@\"\n", encoding="utf-8")
        launcher.chmod(0o755)
    return stage


def pack(stage: Path, os_name: str, arch: str, kind: str) -> Path:
    name = f"faceup-{VERSION}-{os_name}-{arch}"
    dist = DIST / f"{name}.{kind}"
    if kind in ("tar.gz", "tar.zst"):
        mode = "w:gz" if kind == "tar.gz" else "w"
        if kind == "tar.zst":
            raw = DIST / f"{name}.tar"
            with tarfile.open(raw, "w") as t:
                t.add(stage, arcname=name)
            subprocess.run(["zstd", "-f", "-q", "-o", str(dist), str(raw)],
                           check=True)
            raw.unlink()
        else:
            with tarfile.open(dist, mode) as t:
                t.add(stage, arcname=name)
    elif kind == "zip":
        with zipfile.ZipFile(dist, "w", zipfile.ZIP_DEFLATED) as z:
            for p in stage.rglob("*"):
                if p.is_file():
                    z.write(p, str(Path(name) / p.relative_to(stage)))
    elif kind == "deb":
        if not shutil.which("dpkg-deb"):
            raise SystemExit("нужен dpkg-deb: apt install dpkg")
        root = DIST / f"{name}-deb"
        if root.exists():
            shutil.rmtree(root)
        usr = root / "usr" / "lib" / "faceup"
        shutil.copytree(stage, usr, dirs_exist_ok=True)
        bin_dir = root / "usr" / "bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "faceup").symlink_to("/usr/lib/faceup/faceup")
        meta = root / "DEBIAN"
        meta.mkdir()
        (meta / "control").write_text(
            f"Package: faceup\\nVersion: {VERSION}\\n"
            f"Architecture: {arch}\\nMaintainer: FaceUp <local>\\n"
            "Depends: python3 (>= 3.11)\\n"
            "Description: FaceUpHarness TUI agent\\n", encoding="utf-8")
        subprocess.run(["dpkg-deb", "--build", str(root), str(dist)],
                       check=True)
    elif kind == "rpm":
        if not shutil.which("rpmbuild"):
            raise SystemExit("нужен rpmbuild: dnf install rpm-build")
        spec = DIST / f"{name}.spec"
        spec.write_text(
            "Name: faceup\nVersion: " + VERSION + "\nRelease: 1\n"
            "Summary: FaceUpHarness TUI agent\nLicense: MIT\n"
            f"BuildArch: {arch}\n"
            "%description\nPython TUI agent with Go tools bridge.\n"
            "%install\nmkdir -p %{buildroot}/usr/lib/faceup\n"
            f"cp -a \"{stage}\"/* %{{buildroot}}/usr/lib/faceup/\n"
            "%files\n/usr/lib/faceup\n", encoding="utf-8")
        subprocess.run(["rpmbuild", "-bb", str(spec), "--define",
                        f"_topdir /tmp/faceup-rpmbuild"], check=True)
        built = list(Path("/tmp/faceup-rpmbuild/RPMS").rglob("*.rpm"))
        if built:
            shutil.copy(built[0], dist)
    else:
        raise SystemExit(f"неизвестный формат: {kind}")
    return dist


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("os", choices=["linux", "windows"])
    ap.add_argument("arch", choices=sorted({a for o, a in TARGETS}))
    ap.add_argument("kind",
                    choices=["tar.gz", "tar.zst", "zip", "deb", "rpm"])
    args = ap.parse_args()
    goos, goarch, goarm = TARGETS[(args.os, args.arch)]
    DIST.mkdir(exist_ok=True)
    stage = stage_files(args.os, args.arch)
    build_go(args.os, goos, goarch, goarm, stage)
    out = pack(stage, args.os, args.arch, args.kind)
    print(out)


if __name__ == "__main__":
    main()
