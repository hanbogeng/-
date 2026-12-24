# -*- coding: utf-8 -*-
"""工程数据库（SQLite）访问层。

一个监测工程对应一个 .db 文件，报表等产物默认输出到该文件所在目录。
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from .importer import ParsedWorkbook
from .validators import point_seq

DEFAULT_META: Dict[str, str] = {
    "name": "",
    "weather": "多云",
    "observer": "XXX",
    "calculator": "XXX",
    "checker": "XXX",
    "recorder": "XXX",
    "leader": "",
    "unit": "XXXX有限责任公司",
    "main_slide_angle": "",
    "missing_policy": "carry",
    "schema_version": "2",
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS rounds (
    round_no INTEGER PRIMARY KEY,
    obs_date TEXT
);
CREATE TABLE IF NOT EXISTS points (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    seq INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS h_values (
    point_id INTEGER NOT NULL,
    round_no INTEGER NOT NULL,
    x REAL,
    y REAL,
    PRIMARY KEY (point_id, round_no),
    FOREIGN KEY (point_id) REFERENCES points(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS v_values (
    point_id INTEGER NOT NULL,
    round_no INTEGER NOT NULL,
    h REAL,
    PRIMARY KEY (point_id, round_no),
    FOREIGN KEY (point_id) REFERENCES points(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS marks (
    type TEXT NOT NULL,
    round_no INTEGER NOT NULL,
    point TEXT NOT NULL,
    note TEXT,
    marked_at TEXT,
    PRIMARY KEY (type, round_no, point)
);
CREATE TABLE IF NOT EXISTS point_combos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    note TEXT,
    points TEXT NOT NULL,
    created_at TEXT
);
"""


def _same_number(a: Optional[float], b: Optional[float]) -> bool:
    """比较两个坐标/高程数值是否一致（容忍浮点存储误差）。"""
    if a is None or b is None:
        return a is None and b is None
    try:
        fa, fb = float(a), float(b)
    except (TypeError, ValueError):
        return a == b
    return abs(fa - fb) <= 1e-9 * max(1.0, abs(fa), abs(fb))


class ProjectError(Exception):
    pass


class ProjectDB:
    def __init__(self, path: str, init_schema: bool = True):
        self.path = os.path.abspath(path)
        self.conn = sqlite3.connect(self.path)
        try:
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA foreign_keys = ON")
            if init_schema:
                self._init_schema()
        except Exception:
            self.conn.close()
            raise

    def _init_schema(self):
        try:
            self.conn.executescript(_SCHEMA)
            self.conn.commit()
        except Exception:
            raise

    # ------------------------------------------------------------------ meta
    def get_meta(self) -> Dict[str, str]:
        meta = dict(DEFAULT_META)
        for row in self.conn.execute("SELECT key, value FROM meta"):
            meta[row["key"]] = row["value"] if row["value"] is not None else ""
        return meta

    def get_meta_value(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        if row is None or row["value"] is None:
            return default
        return row["value"]

    def set_meta(self, updates: Dict[str, Any]):
        with self.conn:
            for k, v in updates.items():
                self.conn.execute(
                    "INSERT INTO meta(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (str(k), "" if v is None else str(v)),
                )

    def is_initialized(self) -> bool:
        meta = self.get_meta()
        return bool(meta.get("name"))

    # ---------------------------------------------------------------- project
    @classmethod
    def create(cls, path: str, name: str) -> "ProjectDB":
        path = os.path.abspath(path)
        parent = os.path.dirname(path)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        if os.path.exists(path):
            os.remove(path)
        db = cls(path)
        now = _dt.datetime.now().isoformat(timespec="seconds")
        meta = dict(DEFAULT_META)
        meta.update({"name": name.strip(), "created_at": now, "updated_at": now})
        db.set_meta(meta)
        return db

    @classmethod
    def open(cls, path: str) -> "ProjectDB":
        """打开已有工程；不会向非工程数据库写入任何表结构。"""
        if not os.path.isfile(path):
            raise ProjectError("工程文件不存在")
        try:
            db = cls(path, init_schema=False)
        except sqlite3.DatabaseError as exc:
            raise ProjectError(f"无法打开工程数据库：{exc}") from exc
        try:
            row = db.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='meta'"
            ).fetchone()
            if row is None:
                raise ProjectError("所选文件不是有效的监测工程数据库（缺少工程信息）")
            db._init_schema()
            if not db.is_initialized():
                raise ProjectError("所选文件不是有效的监测工程数据库（缺少工程信息）")
            db._migrate()
        except ProjectError:
            db.close()
            raise
        except sqlite3.DatabaseError as exc:
            db.close()
            raise ProjectError(f"无法打开工程数据库：{exc}") from exc
        return db

    def _migrate(self):
        """向后兼容旧工程：v1 默认把监测负责人写成了“黄涛”，升级时清空该旧默认值。"""
        row = self.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        try:
            ver = int(row["value"]) if row and row["value"] else 0
        except (TypeError, ValueError):
            ver = 0
        if ver >= 2:
            return
        if self.get_meta_value("leader", "") == "黄涛":
            self.set_meta({"leader": ""})
        self.set_meta({"schema_version": "2"})

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass

    def touch(self):
        self.set_meta({"updated_at": _dt.datetime.now().isoformat(timespec="seconds")})

    # ---------------------------------------------------------------- points
    def ensure_point(self, name: str) -> int:
        row = self.conn.execute("SELECT id FROM points WHERE name=?", (name,)).fetchone()
        if row:
            return int(row["id"])
        cur = self.conn.execute(
            "INSERT INTO points(name, seq) VALUES(?, ?)", (name, point_seq(name))
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def points(self) -> List[str]:
        rows = self.conn.execute("SELECT name FROM points ORDER BY seq, id").fetchall()
        return [r["name"] for r in rows]

    def max_point_seq(self) -> int:
        names = self.points()
        return max([point_seq(n) for n in names], default=0)

    # ---------------------------------------------------------------- rounds
    def ensure_round(self, round_no: int):
        self.conn.execute(
            "INSERT OR IGNORE INTO rounds(round_no, obs_date) VALUES(?, NULL)", (int(round_no),)
        )

    def set_round_date(self, round_no: int, date_iso: Optional[str]):
        self.ensure_round(round_no)
        self.conn.execute(
            "UPDATE rounds SET obs_date=? WHERE round_no=?", (date_iso or None, int(round_no))
        )
        self.conn.commit()

    def db_dates(self) -> Dict[int, str]:
        out: Dict[int, str] = {}
        for row in self.conn.execute("SELECT round_no, obs_date FROM rounds"):
            if row["obs_date"]:
                out[int(row["round_no"])] = str(row["obs_date"])
        return out

    def max_round(self) -> int:
        vals = [0]
        for table in ("rounds", "h_values", "v_values"):
            row = self.conn.execute(f"SELECT MAX(round_no) AS m FROM {table}").fetchone()
            if row and row["m"] is not None:
                vals.append(int(row["m"]))
        return max(vals)

    def rounds_overview(self) -> List[Tuple[int, Optional[str]]]:
        dates = self.db_dates()
        return [(k, dates.get(k)) for k in range(1, self.max_round() + 1)]

    def last_date(self) -> Optional[_dt.date]:
        dates = self.db_dates()
        if not dates:
            return None
        try:
            return _dt.date.fromisoformat(dates[max(dates)])
        except Exception:
            return None

    # ---------------------------------------------------------------- values
    def load_h_raw(self) -> Dict[str, Dict[int, Tuple[Optional[float], Optional[float]]]]:
        out: Dict[str, Dict[int, Tuple[Optional[float], Optional[float]]]] = {}
        sql = ("SELECT p.name AS name, v.round_no AS round_no, v.x AS x, v.y AS y "
               "FROM h_values v JOIN points p ON p.id = v.point_id")
        for row in self.conn.execute(sql):
            out.setdefault(row["name"], {})[int(row["round_no"])] = (row["x"], row["y"])
        return out

    def load_v_raw(self) -> Dict[str, Dict[int, Optional[float]]]:
        out: Dict[str, Dict[int, Optional[float]]] = {}
        sql = ("SELECT p.name AS name, v.round_no AS round_no, v.h AS h "
               "FROM v_values v JOIN points p ON p.id = v.point_id")
        for row in self.conn.execute(sql):
            out.setdefault(row["name"], {})[int(row["round_no"])] = row["h"]
        return out

    def locate_h_pair(self, point: str, round_no: int) -> Tuple[Optional[float], Optional[float]]:
        row = self.conn.execute(
            "SELECT v.x AS x, v.y AS y FROM h_values v JOIN points p ON p.id=v.point_id "
            "WHERE p.name=? AND v.round_no=?",
            (point, round_no),
        ).fetchone()
        if row is None:
            return None, None
        return row["x"], row["y"]

    def set_h_component(self, point: str, round_no: int, comp: str, value: Optional[float]):
        pid = self.ensure_point(point)
        x, y = self.locate_h_pair(point, round_no)
        if comp == "x":
            x = value
        else:
            y = value
        if x is None and y is None:
            self.conn.execute(
                "DELETE FROM h_values WHERE point_id=? AND round_no=?", (pid, int(round_no))
            )
        else:
            self.ensure_round(round_no)
            self.conn.execute(
                "INSERT INTO h_values(point_id, round_no, x, y) VALUES(?,?,?,?) "
                "ON CONFLICT(point_id, round_no) DO UPDATE SET x=excluded.x, y=excluded.y",
                (pid, int(round_no), x, y),
            )
        self.conn.commit()
        self.touch()

    def set_v_value(self, point: str, round_no: int, value: Optional[float]):
        pid = self.ensure_point(point)
        if value is None:
            self.conn.execute(
                "DELETE FROM v_values WHERE point_id=? AND round_no=?", (pid, int(round_no))
            )
            self.conn.commit()
            self.touch()
            return
        self.ensure_round(round_no)
        self.conn.execute(
            "INSERT INTO v_values(point_id, round_no, h) VALUES(?,?,?) "
            "ON CONFLICT(point_id, round_no) DO UPDATE SET h=excluded.h",
            (pid, int(round_no), float(value)),
        )
        self.conn.commit()
        self.touch()

    # ---------------------------------------------------------------- marks
    def get_marks(self) -> Dict[Tuple[str, int, str], str]:
        out: Dict[Tuple[str, int, str], str] = {}
        for row in self.conn.execute("SELECT type, round_no, point, note FROM marks"):
            out[(row["type"], int(row["round_no"]), row["point"])] = row["note"] or ""
        return out

    def set_mark(self, kind: str, round_no: int, point: str, note: str = ""):
        now = _dt.datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            "INSERT INTO marks(type, round_no, point, note, marked_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(type, round_no, point) DO UPDATE SET note=excluded.note, marked_at=excluded.marked_at",
            (kind, int(round_no), point, note or "", now),
        )
        self.conn.commit()
        self.touch()

    def remove_mark(self, kind: str, round_no: int, point: str):
        self.conn.execute(
            "DELETE FROM marks WHERE type=? AND round_no=? AND point=?",
            (kind, int(round_no), point),
        )
        self.conn.commit()
        self.touch()

    # ------------------------------------------------------ bulk data replace
    def clear_all_data(self, clear_marks: bool = True):
        with self.conn:
            self.conn.execute("DELETE FROM h_values")
            self.conn.execute("DELETE FROM v_values")
            self.conn.execute("DELETE FROM rounds")
            self.conn.execute("DELETE FROM points")
            if clear_marks:
                self.conn.execute("DELETE FROM marks")

    def replace_all(self, parsed: ParsedWorkbook, policy: Optional[str] = None):
        """用导入结果整体替换工程数据。"""
        h = parsed.h or {}
        v = parsed.v or {}
        names = sorted(set(h.keys()) | set(v.keys()), key=point_seq)
        max_obs = max(parsed.h_max_obs, parsed.v_max_obs)
        with self.conn:
            self.conn.execute("DELETE FROM marks")
            self.conn.execute("DELETE FROM h_values")
            self.conn.execute("DELETE FROM v_values")
            self.conn.execute("DELETE FROM rounds")
            self.conn.execute("DELETE FROM points")
            id_map: Dict[str, int] = {}
            for name in names:
                cur = self.conn.execute(
                    "INSERT INTO points(name, seq) VALUES(?, ?)", (name, point_seq(name))
                )
                id_map[name] = int(cur.lastrowid)
            for k in range(1, max_obs + 1):
                d = parsed.dates.get(k)
                self.conn.execute(
                    "INSERT INTO rounds(round_no, obs_date) VALUES(?, ?)", (k, d)
                )
            for name, mp in h.items():
                pid = id_map[name]
                for k, (x, y) in mp.items():
                    self.conn.execute(
                        "INSERT INTO h_values(point_id, round_no, x, y) VALUES(?,?,?,?)",
                        (pid, int(k), float(x), float(y)),
                    )
            for name, mp in v.items():
                pid = id_map[name]
                for k, hv in mp.items():
                    self.conn.execute(
                        "INSERT INTO v_values(point_id, round_no, h) VALUES(?,?,?)",
                        (pid, int(k), float(hv)),
                    )
        if policy in ("carry", "blank"):
            self.set_meta({"missing_policy": policy})
        self.touch()

    def add_manual_round(
        self,
        round_no: int,
        date_iso: Optional[str],
        rows: List[Dict[str, Any]],
    ):
        """新增一次人工输入的观测。

        rows: [{'point': str, 'x': float|None, 'y': float|None, 'h': float|None}, ...]
        X/Y 必须成对（调用方已校验）；新建点位同时写入 points。
        """
        with self.conn:
            self.conn.execute(
                "INSERT INTO rounds(round_no, obs_date) VALUES(?, ?) "
                "ON CONFLICT(round_no) DO UPDATE SET obs_date=excluded.obs_date",
                (int(round_no), date_iso or None),
            )
            for row in rows:
                name = row["point"]
                cur = self.conn.execute("SELECT id FROM points WHERE name=?", (name,)).fetchone()
                if cur:
                    pid = int(cur["id"])
                else:
                    c = self.conn.execute(
                        "INSERT INTO points(name, seq) VALUES(?, ?)", (name, point_seq(name))
                    )
                    pid = int(c.lastrowid)
                x, y, hv = row.get("x"), row.get("y"), row.get("h")
                if x is not None and y is not None:
                    self.conn.execute(
                        "INSERT INTO h_values(point_id, round_no, x, y) VALUES(?,?,?,?) "
                        "ON CONFLICT(point_id, round_no) DO UPDATE SET x=excluded.x, y=excluded.y",
                        (pid, int(round_no), float(x), float(y)),
                    )
                if hv is not None:
                    self.conn.execute(
                        "INSERT INTO v_values(point_id, round_no, h) VALUES(?,?,?) "
                        "ON CONFLICT(point_id, round_no) DO UPDATE SET h=excluded.h",
                        (pid, int(round_no), float(hv)),
                    )
        self.touch()

    # ---------------------------------------------------------------- stats
    def has_any_data(self) -> bool:
        row = self.conn.execute("SELECT COUNT(*) AS c FROM h_values").fetchone()
        if row and row["c"]:
            return True
        row = self.conn.execute("SELECT COUNT(*) AS c FROM v_values").fetchone()
        return bool(row and row["c"])

    def observed_rounds(self) -> set:
        """返回已有有效观测数据的期次集合（水平或竖向任一有值）。"""
        out = set()
        for table in ("h_values", "v_values"):
            for row in self.conn.execute(f"SELECT DISTINCT round_no FROM {table}"):
                out.add(int(row["round_no"]))
        return out

    def inspect_rounds(self, parsed: ParsedWorkbook) -> Dict[str, Any]:
        """按绝对期次检查重复提交，并对同期次下所有数据字段逐项比对。

        比对范围仅包含本次表格实际覆盖的工作表与期次：
          * 观测日期（文件提供日期时）；
          * 水平位移：表中出现点位的 X、Y（空白视为该期无值）；
          * 竖向位移：表中出现点位的 H（空白视为该期无值）。
        返回重复期次中“完全一致”与“存在差异（附逐项差异）”两类结果。
        """
        h = parsed.h or {}
        v = parsed.v or {}
        imported: set = set()
        for mp in h.values():
            imported.update(int(k) for k in mp)
        for mp in v.values():
            imported.update(int(k) for k in mp)
        old_rounds = self.observed_rounds()
        new_rounds = sorted(imported - old_rounds)
        dup_rounds = sorted(imported & old_rounds)
        if not dup_rounds:
            return {
                "imported_rounds": sorted(imported),
                "existing_rounds": sorted(old_rounds),
                "new_rounds": new_rounds,
                "duplicate_rounds": [],
                "identical_rounds": [],
                "conflict_rounds": [],
                "conflicts": [],
                "conflict_details": [],
            }

        existing_dates = self.db_dates()
        existing_h = self.load_h_raw()
        existing_v = self.load_v_raw()
        h_present = list(parsed.h_present_points) if parsed.h is not None else []
        if parsed.h is not None and not h_present:
            h_present = list(h.keys())
        v_present = list(parsed.v_present_points) if parsed.v is not None else []
        if parsed.v is not None and not v_present:
            v_present = list(v.keys())

        identical: List[int] = []
        conflicts: List[Dict[str, Any]] = []
        flat: List[Dict[str, Any]] = []
        for k in dup_rounds:
            diffs: List[Dict[str, Any]] = []
            # 观测日期
            if k in parsed.dates:
                old_d = existing_dates.get(k)
                new_d = parsed.dates.get(k)
                if (old_d or None) != (new_d or None):
                    diffs.append({
                        "round": k, "kind": "date", "point": "", "field": "观测日期",
                        "old": old_d, "new": new_d,
                    })
            # 水平位移 X / Y
            if parsed.h is not None and parsed.h_min_obs and parsed.h_min_obs <= k <= parsed.h_max_obs:
                for pt in sorted(set(h_present), key=point_seq):
                    new_xy = (h.get(pt) or {}).get(k)
                    old_xy = existing_h.get(pt, {}).get(k)
                    if old_xy is None and new_xy is None:
                        continue
                    old_x = old_xy[0] if old_xy is not None else None
                    old_y = old_xy[1] if old_xy is not None else None
                    new_x = new_xy[0] if new_xy is not None else None
                    new_y = new_xy[1] if new_xy is not None else None
                    if not _same_number(old_x, new_x):
                        diffs.append({
                            "round": k, "kind": "h", "point": pt, "field": "X",
                            "old": old_x, "new": new_x,
                        })
                    if not _same_number(old_y, new_y):
                        diffs.append({
                            "round": k, "kind": "h", "point": pt, "field": "Y",
                            "old": old_y, "new": new_y,
                        })
            # 竖向位移 H
            if parsed.v is not None and parsed.v_min_obs and parsed.v_min_obs <= k <= parsed.v_max_obs:
                for pt in sorted(set(v_present), key=point_seq):
                    new_h = (v.get(pt) or {}).get(k)
                    old_h = existing_v.get(pt, {}).get(k)
                    if _same_number(old_h, new_h):
                        continue
                    diffs.append({
                        "round": k, "kind": "v", "point": pt, "field": "H",
                        "old": old_h, "new": new_h,
                    })
            if diffs:
                conflicts.append({"round": k, "diffs": diffs})
                flat.extend(diffs)
            else:
                identical.append(k)

        return {
            "imported_rounds": sorted(imported),
            "existing_rounds": sorted(old_rounds),
            "new_rounds": new_rounds,
            "duplicate_rounds": dup_rounds,
            "identical_rounds": identical,
            "conflict_rounds": [c["round"] for c in conflicts],
            "conflicts": conflicts,
            "conflict_details": flat,
        }

    def merge_import(self, parsed: ParsedWorkbook, policy: Optional[str] = None,
                     conflict_action: str = "keep") -> Dict[str, Any]:
        """按绝对期次合并导入表格，支持分段提交与重复期次逐项校验。

        * 以表格表头中的第 N 次（或 观测值N）为准写入对应期次，不重排为第 1 次；
        * 重复期次数据逐项比对：完全一致的期次一律跳过，不新增也不重复累加；
        * 存在不一致的重复期次按 conflict_action 处理：
          - "keep"：保留原本数据，跳过这些期次；
          - "overwrite"：仅用本次数据覆盖这些期次；
        * 本次新增期次正常导入；表格范围之外的原有数据、点位及异常标记保持不变。
        """
        if conflict_action not in ("keep", "overwrite"):
            raise ValueError("conflict_action 必须为 keep 或 overwrite")
        comparison = self.inspect_rounds(parsed)
        h = parsed.h or {}
        v = parsed.v or {}
        h_labels = list(range(parsed.h_min_obs, parsed.h_max_obs + 1)) if parsed.h_max_obs else []
        v_labels = list(range(parsed.v_min_obs, parsed.v_max_obs + 1)) if parsed.v_max_obs else []
        date_map = dict(parsed.dates or {})
        imported_rounds = set(comparison["imported_rounds"])
        old_rounds = set(comparison["existing_rounds"])
        new_rounds = list(comparison["new_rounds"])
        dup_rounds = list(comparison["duplicate_rounds"])
        identical_rounds = list(comparison["identical_rounds"])
        conflict_rounds = list(comparison["conflict_rounds"])
        if conflict_action == "overwrite":
            kept_rounds: List[int] = []
            overwritten_rounds = list(conflict_rounds)
        else:
            kept_rounds = list(conflict_rounds)
            overwritten_rounds = []
        # 仅写入新增期次（以及选择覆盖的不一致重复期次）；一致重复期次与保留期次完全不触碰
        write_rounds = set(new_rounds) | set(overwritten_rounds)
        h_label_set, v_label_set = set(h_labels), set(v_labels)
        h_write_labels = [k for k in h_labels if k in write_rounds]
        v_write_labels = [k for k in v_labels if k in write_rounds]

        old_point_names = set(self.points())
        obs_names = set()
        for pt, mp in h.items():
            if any(int(k) in write_rounds for k in mp):
                obs_names.add(pt)
        for pt, mp in v.items():
            if any(int(k) in write_rounds for k in mp):
                obs_names.add(pt)
        new_points = sorted(obs_names - old_point_names, key=point_seq)

        if write_rounds:
            with self.conn:
                name_to_id: Dict[str, int] = {}
                for row in self.conn.execute("SELECT id, name FROM points"):
                    name_to_id[row["name"]] = int(row["id"])
                for name in sorted(obs_names, key=point_seq):
                    if name not in name_to_id:
                        cur = self.conn.execute(
                            "INSERT INTO points(name, seq) VALUES(?, ?)",
                            (name, point_seq(name)))
                        name_to_id[name] = int(cur.lastrowid)

                # 期次与日期：仅处理本次写入期次；文件未提供日期时覆盖期次保留原日期
                for k in sorted(write_rounds):
                    if k in date_map:
                        self.conn.execute(
                            "INSERT INTO rounds(round_no, obs_date) VALUES(?, ?) "
                            "ON CONFLICT(round_no) DO UPDATE SET obs_date=excluded.obs_date",
                            (int(k), date_map[k]))
                    else:
                        self.conn.execute(
                            "INSERT OR IGNORE INTO rounds(round_no, obs_date) VALUES(?, NULL)", (int(k),))

                if parsed.h is not None:
                    present = list(parsed.h_present_points) if parsed.h_present_points else list(h.keys())
                    for pt in present:
                        pid = name_to_id.get(pt)
                        if pid is None:
                            continue
                        mp = h.get(pt, {})
                        for k in h_write_labels:
                            if k in mp:
                                x, y = mp[k]
                                self.conn.execute(
                                    "INSERT INTO h_values(point_id, round_no, x, y) VALUES(?,?,?,?) "
                                    "ON CONFLICT(point_id, round_no) DO UPDATE SET x=excluded.x, y=excluded.y",
                                    (pid, int(k), float(x), float(y)))
                            else:
                                self.conn.execute(
                                    "DELETE FROM h_values WHERE point_id=? AND round_no=?",
                                    (pid, int(k)))
                    for pt, mp in h.items():
                        pid = name_to_id.get(pt)
                        if pid is None:
                            continue
                        for k, (x, y) in mp.items():
                            ik = int(k)
                            if ik in write_rounds and ik not in h_label_set:
                                self.conn.execute(
                                    "INSERT INTO h_values(point_id, round_no, x, y) VALUES(?,?,?,?) "
                                    "ON CONFLICT(point_id, round_no) DO UPDATE SET x=excluded.x, y=excluded.y",
                                    (pid, ik, float(x), float(y)))

                if parsed.v is not None:
                    present = list(parsed.v_present_points) if parsed.v_present_points else list(v.keys())
                    for pt in present:
                        pid = name_to_id.get(pt)
                        if pid is None:
                            continue
                        mp = v.get(pt, {})
                        for k in v_write_labels:
                            if k in mp:
                                self.conn.execute(
                                    "INSERT INTO v_values(point_id, round_no, h) VALUES(?,?,?) "
                                    "ON CONFLICT(point_id, round_no) DO UPDATE SET h=excluded.h",
                                    (pid, int(k), float(mp[k])))
                            else:
                                self.conn.execute(
                                    "DELETE FROM v_values WHERE point_id=? AND round_no=?",
                                    (pid, int(k)))
                    for pt, mp in v.items():
                        pid = name_to_id.get(pt)
                        if pid is None:
                            continue
                        for k, hv in mp.items():
                            ik = int(k)
                            if ik in write_rounds and ik not in v_label_set:
                                self.conn.execute(
                                    "INSERT INTO v_values(point_id, round_no, h) VALUES(?,?,?) "
                                    "ON CONFLICT(point_id, round_no) DO UPDATE SET h=excluded.h",
                                    (pid, ik, float(hv)))

        if write_rounds:
            if policy in ("carry", "blank"):
                self.set_meta({"missing_policy": policy})
            self.touch()
        after_rounds = self.observed_rounds()
        return {
            "imported_rounds": sorted(imported_rounds),
            "new_rounds": sorted(new_rounds),
            "duplicate_rounds": sorted(dup_rounds),
            "identical_rounds": sorted(identical_rounds),
            "conflict_rounds": sorted(conflict_rounds),
            "kept_rounds": sorted(kept_rounds),
            "overwritten_rounds": sorted(overwritten_rounds),
            "conflicts": comparison["conflicts"],
            "new_points": new_points,
            "total_rounds": len(after_rounds),
            "max_round": max(after_rounds) if after_rounds else 0,
            "h_rounds": sorted({int(k) for mp in h.values() for k in mp}),
            "v_rounds": sorted({int(k) for mp in v.values() for k in mp}),
        }

    # ------------------------------------------------------------ point combos
    def list_point_combos(self) -> List[Dict[str, Any]]:
        """按创建顺序返回本工程自定义 JC 点组合（水平/竖向曲线共用）。"""
        rows = self.conn.execute(
            "SELECT id, name, note, points, created_at FROM point_combos ORDER BY id ASC"
        ).fetchall()
        out: List[Dict[str, Any]] = []
        for row in rows:
            try:
                raw_pts = json.loads(row["points"] or "[]")
            except (TypeError, ValueError):
                raw_pts = []
            if not isinstance(raw_pts, list):
                raw_pts = []
            names: List[str] = []
            seen = set()
            for p in raw_pts:
                s = str(p).strip()
                if s and s not in seen:
                    seen.add(s)
                    names.append(s)
            names.sort(key=point_seq)
            out.append({
                "id": int(row["id"]),
                "name": row["name"] or "",
                "note": row["note"] or "",
                "points": names,
                "created_at": row["created_at"] or "",
            })
        return out

    def add_point_combo(self, name: str, note: str, points: List[str]) -> int:
        """保存一个本工程专属的 JC 点组合，返回组合 id。"""
        name = (name or "").strip()
        if not name:
            raise ProjectError("组合名称不能为空")
        names: List[str] = []
        seen = set()
        for p in points or []:
            s = str(p).strip()
            if s and s not in seen:
                seen.add(s)
                names.append(s)
        if not names:
            raise ProjectError("请至少选择一个监测点")
        names.sort(key=point_seq)
        row = self.conn.execute("SELECT id FROM point_combos WHERE name=?", (name,)).fetchone()
        if row is not None:
            raise ProjectError(f"已存在同名组合“{name}”，请更换名称")
        now = _dt.datetime.now().isoformat(timespec="seconds")
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO point_combos(name, note, points, created_at) VALUES(?,?,?,?)",
                (name, (note or "").strip(), json.dumps(names, ensure_ascii=False), now),
            )
        self.touch()
        return int(cur.lastrowid)

    def update_point_combo(self, combo_id: int, name: str, note: str,
                           points: List[str]) -> bool:
        """修改已有组合的名称、备注与包含点位（保持创建顺序不变）。"""
        row = self.conn.execute("SELECT id FROM point_combos WHERE id=?", (int(combo_id),)).fetchone()
        if row is None:
            raise ProjectError("组合不存在或已被删除")
        name = (name or "").strip()
        if not name:
            raise ProjectError("组合名称不能为空")
        names: List[str] = []
        seen = set()
        for p in points or []:
            s = str(p).strip()
            if s and s not in seen:
                seen.add(s)
                names.append(s)
        if not names:
            raise ProjectError("请至少选择一个监测点")
        names.sort(key=point_seq)
        dup = self.conn.execute(
            "SELECT id FROM point_combos WHERE name=? AND id<>?", (name, int(combo_id))
        ).fetchone()
        if dup is not None:
            raise ProjectError(f"已存在同名组合“{name}”，请更换名称")
        with self.conn:
            self.conn.execute(
                "UPDATE point_combos SET name=?, note=?, points=? WHERE id=?",
                (name, (note or "").strip(), json.dumps(names, ensure_ascii=False), int(combo_id)),
            )
        self.touch()
        return True

    def delete_point_combo(self, combo_id: int) -> bool:
        """删除一个自定义 JC 点组合。"""
        with self.conn:
            cur = self.conn.execute("DELETE FROM point_combos WHERE id=?", (int(combo_id),))
        if cur.rowcount:
            self.touch()
        return bool(cur.rowcount)
