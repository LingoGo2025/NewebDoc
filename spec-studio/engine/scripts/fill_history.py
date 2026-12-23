"""專案的 AI 處理輪次及逐條紀錄。由 fill_apply.py 寫入，App 讀取同一份資料。"""
from __future__ import annotations

import datetime
import json
import os
from contextlib import contextmanager

from _common import ROOT

PATH = ROOT / "AI處理紀錄.json"


@contextmanager
def lock():
    """序列化會分配編號或更新回覆的指令，程序中止時由作業系統釋放。"""
    with (ROOT / ".ai_history.lock").open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def timestamp() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


class History:
    def __init__(self):
        data = json.loads(PATH.read_text(encoding="utf-8")) if PATH.exists() else {"rounds": []}
        if not isinstance(data, dict) or not isinstance(data.get("rounds"), list):
            raise ValueError(f"{PATH.name} 缺少輪次清單")
        self.rounds = data["rounds"]
        self.dirty = False
        if any(not isinstance(row, dict) for row in self.rounds):
            raise ValueError(f"{PATH.name} 的輪次格式有誤")
        first = 0 if self.rounds and self.rounds[0].get("id") == "AI-0000" else 1
        for n, row in enumerate(self.rounds, first):
            if row.get("id") != f"AI-{n:04d}" or not isinstance(row.get("entries"), list) or not row.get("title") or not row.get("started"):
                raise ValueError(f"{PATH.name} 的第 {n} 輪格式有誤")
            targets = row.get("targets")
            if "targets" in row and (not isinstance(targets, list) or not targets
                                     or any(not isinstance(key, str) or not key for key in targets)
                                     or len(set(targets)) != len(targets)):
                raise ValueError(f"{PATH.name} 的 {row['id']} 處理範圍有誤")
            for j, item in enumerate(row["entries"], 1):
                if not isinstance(item, dict) or item.get("id") != f"{row['id']}-{j:02d}":
                    raise ValueError(f"{PATH.name} 的 {row['id']} 第 {j} 筆編號有誤")
        if any(not row.get("closed") for row in self.rounds[:-1]):
            raise ValueError(f"{PATH.name} 有多個進行中的輪次")

    def save(self):
        if self.dirty:
            tmp = PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps({"rounds": self.rounds}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, PATH)
            self.dirty = False

    def active(self):
        row = self.rounds[-1] if self.rounds else None
        return row if row and not row.get("closed") else None

    def scoped_round(self) -> dict:
        row = self.active()
        if not row or "targets" not in row:
            raise ValueError("請先用 --start-round 搭配 --targets 指定對象，或明確使用 --all 鎖定本輪範圍")
        return row

    def start(self, title: str, targets: list[str] | None) -> dict:
        row = self.active()
        if row and "targets" in row:
            if targets is not None and set(row["targets"]) != set(targets):
                raise ValueError(f"{row['id']} 已鎖定範圍：{'、'.join(row['targets'])}。不同交辦請另開一輪")
            return row
        if not targets:
            raise ValueError("請用 --targets 指定對象，或明確使用 --all 鎖定本輪範圍")
        if row:
            missing = {item['target'] for item in row["entries"] if item.get('target')} - set(targets)
            if missing:
                raise ValueError(f"{row['id']} 已有紀錄：{'、'.join(sorted(missing))}。鎖定舊輪次時需保留這些對象")
            row["targets"] = targets
            self.dirty = True
            return row
        n = int(self.rounds[-1]["id"].split("-")[1]) + 1 if self.rounds else 1
        row = {"id": f"AI-{n:04d}", "title": title, "started": timestamp(), "targets": targets, "entries": []}
        self.rounds.append(row)
        self.dirty = True
        return row

    def legacy(self) -> dict:
        if self.rounds and self.rounds[0]["id"] == "AI-0000":
            return self.rounds[0]
        now = timestamp()
        row = {"id": "AI-0000", "title": "既有回覆與刪除紀錄", "started": now, "closed": now, "entries": []}
        self.rounds.insert(0, row)
        self.dirty = True
        return row

    def add(self, row: dict, **entry) -> str:
        if "targets" in row and entry.get("target") not in row["targets"]:
            raise ValueError(f"{entry.get('target')} 在 {row['id']} 的鎖定範圍外")
        # 寫入規格前先保存編號，使用相同資料重試時可沿用。
        for item in reversed(row["entries"]):
            if all(item.get(key) == value for key, value in entry.items()) and len(item) == len(entry) + 1:
                return item["id"]
        key = f"{row['id']}-{len(row['entries']) + 1:02d}"
        row["entries"].append({"id": key, **entry})
        self.dirty = True
        return key

    def finish(self, summary: str, counts: dict) -> dict:
        row = self.scoped_round()
        row.update(closed=timestamp(), summary=summary, counts=counts)
        self.dirty = True
        return row
