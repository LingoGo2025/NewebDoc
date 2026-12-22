#!/usr/bin/env python3
"""工具組版本檢查：一天最多連 GitHub 一次，看有沒有新版；幾秒內結束，連不上就安靜略過。

用法：
  python3 scripts/kit_version.py            # 一行結果；今天已查過就用上次的結果，不連線
  python3 scripts/kit_version.py --force    # 不管今天查過沒，重新連線
  python3 scripts/kit_version.py --quiet    # 只在需要詢問使用者時才印（check.py 用）

結果（第一個字是給 AI 的判斷依據）：
  有新版｜GitHub 0.31.0，本機工具組 0.30.1，本專案 0.30.1 → 照常完成使用者的請求，回覆最後問一句要不要更新
  可升級｜本機工具組 0.30.1 比本專案 0.29.0 新 → 同上，問要不要升級這個專案
  最新｜…                                    → 不用提（本專案比 GitHub 新時也是這個結果：新版還沒上傳，更新反而會變舊）
  略過｜連不上 GitHub（今天不再試）            → 不用提，不要為此要求提升權限
上次檢查的時間記在工具組資料夾的 .version_check.json（每台電腦一份，所有專案共用）。
設定環境變數 SPEC_KIT_OFFLINE=1 時不連線（評測與發版檢查用）。
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INTERVAL = datetime.timedelta(hours=24)
TIMEOUT = 5

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass


def _ver(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


def kit_dir() -> Path | None:
    cfg = json.loads((ROOT / "project.json").read_text(encoding="utf-8"))
    cands = []
    if (cfg.get("kit") or {}).get("path"):
        cands.append((ROOT / Path(cfg["kit"]["path"]).expanduser()).resolve())
    cands.append(Path("~/NewebDoc/spec-studio").expanduser())
    return next((c for c in cands if (c / "VERSION").exists()), None)


def raw_base(kit: Path | None) -> str:
    """GitHub 上的工具組位址：讀工具組 tools/update_kit.py 的 RAW（tools/set_location.py 會改它）。"""
    if os.environ.get("SSK_RAW"):
        return os.environ["SSK_RAW"].rstrip("/")
    if kit and (kit / "tools" / "update_kit.py").exists():
        m = re.search(r'RAW = os\.environ\.get\("SSK_RAW", "([^"]+)"\)', (kit / "tools" / "update_kit.py").read_text(encoding="utf-8"))
        if m:
            return m.group(1).rstrip("/")
    return "https://raw.githubusercontent.com/lingogo2025/NewebDoc/main/spec-studio"


def cache_file(kit: Path | None) -> Path:
    return (kit / ".version_check.json") if kit else Path("~/.spec-studio-version-check.json").expanduser()


def check(force: bool = False) -> dict:
    """{state: 有新版／可升級／最新／略過, remote, kit, project, checked_at, cached}"""
    kit = kit_dir()
    cfg = json.loads((ROOT / "project.json").read_text(encoding="utf-8"))
    project = cfg.get("engine_version", "")
    local = (kit / "VERSION").read_text(encoding="utf-8").strip() if kit else ""
    cache = cache_file(kit)
    now = datetime.datetime.now()
    data = {}
    if cache.exists():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
        except ValueError:
            data = {}
    last = data.get("checked_at")
    fresh = last and now - datetime.datetime.fromisoformat(last) < INTERVAL
    remote, cached = data.get("remote", ""), True
    if os.environ.get("SPEC_KIT_OFFLINE"):
        remote, cached = "", True
    elif force or not fresh:
        cached = False
        try:
            req = urllib.request.Request(raw_base(kit) + "/VERSION",
                                         headers={"User-Agent": "spec-studio-version-check", "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                remote = r.read().decode("utf-8").strip()
        except Exception:   # noqa: BLE001（離線、公司網路或沙盒擋住：今天不再試）
            remote = ""
        data = {"checked_at": now.isoformat(timespec="seconds"), "remote": remote}
        try:
            cache.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
        except OSError:
            pass
    if remote and _ver(remote) > _ver(local) and _ver(remote) >= _ver(project):   # GitHub 比本專案舊時不提醒，照做會降版
        state = "有新版"
    elif local and _ver(local) > _ver(project):
        state = "可升級"
    elif not remote and not cached and not os.environ.get("SPEC_KIT_OFFLINE"):
        state = "略過"
    else:
        state = "最新"
    return {"state": state, "remote": remote, "kit": local, "project": project,
            "checked_at": data.get("checked_at", ""), "cached": cached}


def line(r: dict) -> str:
    when = f"（{'今天已查過，' if r['cached'] else ''}查詢時間 {r['checked_at'] or '—'}）"
    if r["state"] == "有新版":
        return (f"有新版｜GitHub {r['remote']}，本機工具組 {r['kit']}，本專案 {r['project']} → 照常完成使用者的請求，"
                f"回覆最後問一句要不要更新（同意後依入門頁「更新工具組」流程：先列會變更的檔案）{when}")
    if r["state"] == "可升級":
        return (f"可升級｜本機工具組 {r['kit']} 比本專案 {r['project']} 新 → 照常完成使用者的請求，"
                f"回覆最後問一句要不要升級這個專案（upgrade_project.py，先 --dry-run 列會變更的檔案）{when}")
    if r["state"] == "略過":
        return "略過｜連不上 GitHub（今天不再試；不用告訴使用者，也不要為此要求提升權限）"
    older = r["remote"] and _ver(r["project"]) > _ver(r["remote"])
    note = "（本專案比 GitHub 新，等新版上傳後再更新工具組）" if older else ""
    return f"最新｜本專案 {r['project']}、本機工具組 {r['kit'] or '—'}、GitHub {r['remote'] or '未知'}{note}{when}"


def main() -> int:
    r = check(force="--force" in sys.argv)
    if "--quiet" in sys.argv and r["state"] not in ("有新版", "可升級"):
        return 0
    print(line(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
