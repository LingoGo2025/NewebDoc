#!/usr/bin/env python3
"""維護者：從 app/（Go 原始碼）產生「開啟設計文件」執行檔，放到 engine/app/，建立與升級專案時複製到專案根目錄。

用法：
  python3 tools/build_app.py

產生：
  engine/app/開啟設計文件_Mac.app   Mac（Apple 晶片與 Intel 合成一個檔，ad-hoc 簽章）
  engine/app/開啟設計文件_Win.exe   Windows（x64；ARM 版 Windows 也能執行）

需要 Go（~/NewebDoc/env/go 或 PATH 上的 go）；Mac 版需要在 Mac 上產生（lipo、codesign）。
執行檔刻意只做本機服務與開視窗，要寫什麼由專案的 scripts/fill.js 決定，所以平常不需要重新產生；
只有改了 app/*.go 才需要執行本工具並發版。
"""
from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
SRC = KIT / "app"
OUT = KIT / "engine" / "app"
NAME = "開啟設計文件"
BIN = "open-spec"


def go() -> str:
    for cand in (Path.home() / "NewebDoc" / "env" / "go" / "bin" / "go", shutil.which("go")):
        if cand and Path(cand).exists():
            return str(cand)
    raise SystemExit("找不到 Go：請先安裝（https://go.dev/dl/），或放在 ~/NewebDoc/env/go")


def build(goos: str, arch: str, out: Path, extra: str = "") -> None:
    env = {**os.environ, "GOOS": goos, "GOARCH": arch, "CGO_ENABLED": "0"}
    if goos == "darwin":
        env["MACOSX_DEPLOYMENT_TARGET"] = "11.0"
    subprocess.run([go(), "build", "-trimpath", "-ldflags", f"-s -w {extra}".strip(), "-o", str(out), "."],
                   cwd=SRC, env=env, check=True)


def main() -> int:
    if sys.platform != "darwin":
        print("Mac 版需要在 Mac 上產生（lipo、codesign）")
        return 1
    shutil.rmtree(OUT, ignore_errors=True)   # 舊名稱的執行檔一起清掉
    OUT.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        build("darwin", "arm64", tmp / "arm64")
        build("darwin", "amd64", tmp / "amd64")
        app = OUT / f"{NAME}_Mac.app"
        shutil.rmtree(app, ignore_errors=True)
        (app / "Contents" / "MacOS").mkdir(parents=True)
        subprocess.run(["lipo", "-create", "-output", str(app / "Contents" / "MacOS" / BIN), str(tmp / "arm64"), str(tmp / "amd64")],
                       check=True)
        resources = app / "Contents" / "Resources"
        resources.mkdir()
        shutil.copy2(SRC / "app-icon.icns", resources / "AppIcon.icns")
        with open(app / "Contents" / "Info.plist", "wb") as f:
            plistlib.dump({
                "CFBundleIconFile": "AppIcon.icns",
                "CFBundleName": f"{NAME}_Mac", "CFBundleDisplayName": f"{NAME}_Mac", "CFBundleExecutable": BIN,
                "CFBundleIdentifier": "com.lingogo.spec-studio.open", "CFBundlePackageType": "APPL",
                "CFBundleShortVersionString": "1.0", "CFBundleVersion": "1", "LSMinimumSystemVersion": "11.0",
                "LSUIElement": True,   # Dock 圖示由原生視窗的 bundle 提供
                "NSHighResolutionCapable": True,
            }, f)
        helper = app / "Contents" / "Helpers" / f"{NAME}.app" / "Contents"
        (helper / "MacOS").mkdir(parents=True)
        (helper / "Resources").mkdir()
        shutil.copy2(resources / "AppIcon.icns", helper / "Resources" / "AppIcon.icns")
        for arch in ("arm64", "x86_64"):
            subprocess.run(["xcrun", "swiftc", "-O", "-target", f"{arch}-apple-macos11.3",
                            str(SRC / "window.swift"), "-o", str(tmp / f"window-{arch}")], check=True)
        subprocess.run(["lipo", "-create", "-output", str(helper / "MacOS" / "document-window"),
                        str(tmp / "window-arm64"), str(tmp / "window-x86_64")], check=True)
        with (helper / "Info.plist").open("wb") as f:
            plistlib.dump({
                "CFBundleIconFile": "AppIcon.icns", "CFBundleName": f"{NAME}_Mac", "CFBundleDisplayName": f"{NAME}_Mac",
                "CFBundleExecutable": "document-window", "CFBundleIdentifier": "com.lingogo.spec-studio.window",
                "CFBundlePackageType": "APPL", "CFBundleVersion": "1", "LSMinimumSystemVersion": "11.3",
                "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
            }, f)
        subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True, capture_output=True)
    build("windows", "amd64", OUT / f"{NAME}_Win.exe", "-H windowsgui")
    for p in sorted(OUT.rglob("*")):
        if p.is_file():
            print(f"  {p.relative_to(KIT)}（{p.stat().st_size / 1e6:.1f} MB）")
    print("完成。改過 app/*.go 才需要重新產生；之後照常發版，升級專案時會複製到專案根目錄。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
