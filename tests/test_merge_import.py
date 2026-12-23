# -*- coding: utf-8 -*-
"""分段提交 / 重复提交的合并导入测试。"""
import datetime as dt
import os
import shutil
import tempfile
import unittest

from core.calculator import CalcEngine
from core.db import ProjectDB
from core.importer import missing_items, new_point_messages, parse_workbook
from tests.test_importer import build_xlsx

ROUNDS = [1, 2, 3, 4]
H_ALL = {
    "JC1": {1: ("100.0000", "200.0000"), 2: ("100.0020", "200.0010"),
            3: ("100.0040", "200.0020"), 4: ("100.0060", "200.0030")},
    "JC2": {1: ("100.0000", "200.0000"), 2: ("100.0010", "200.0010"),
            4: ("100.0100", "200.0100")},  # 第3次缺失
    "JC3": {3: ("100.1000", "200.1000"), 4: ("100.1030", "200.1010")},  # 第3次新增
}
V_ALL = {
    "JC1": {1: "50.0000", 2: "49.9980", 3: "49.9970", 4: "49.9950"},
    "JC2": {1: "40.0000", 2: "39.9900", 4: "39.9800"},
    "JC3": {3: "30.0000", 4: "30.0040"},
}


class MergeImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jcmerge_")
        self.db_path = os.path.join(self.tmp, "工程.db")
        self.db = ProjectDB.create(self.db_path, "分段工程")

    def tearDown(self):
        try:
            self.db.close()
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, name, h, v, dates, n_obs, start_round=1):
        path = os.path.join(self.tmp, name)
        build_xlsx(path, h, v, dates, n_obs=n_obs, start_round=start_round)
        return path

    def _full_xlsx(self, name="完整.xlsx", h=None, v=None):
        return self._write(name, h or H_ALL, v or V_ALL,
                           {1: dt.date(2025, 3, 1)}, n_obs=4, start_round=1)

    def _split_files(self):
        # 前段：第1~2次（表中仍带 JC3 空白行）
        h1 = {
            "JC1": {k: H_ALL["JC1"][k] for k in (1, 2)},
            "JC2": {k: H_ALL["JC2"][k] for k in (1, 2)},
            "JC3": {},
        }
        v1 = {
            "JC1": {k: V_ALL["JC1"][k] for k in (1, 2)},
            "JC2": {k: V_ALL["JC2"][k] for k in (1, 2)},
            "JC3": {},
        }
        # 后段：第3~4次，表头为 第3次/第4次、观测值3/观测值4
        h2 = {
            "JC1": {k: H_ALL["JC1"][k] for k in (3, 4)},
            "JC2": {4: H_ALL["JC2"][4]},
            "JC3": {k: H_ALL["JC3"][k] for k in (3, 4)},
        }
        v2 = {
            "JC1": {k: V_ALL["JC1"][k] for k in (3, 4)},
            "JC2": {4: V_ALL["JC2"][4]},
            "JC3": {k: V_ALL["JC3"][k] for k in (3, 4)},
        }
        a = self._write("前段.xlsx", h1, v1, {1: dt.date(2025, 3, 1)}, n_obs=2, start_round=1)
        b = self._write("后段.xlsx", h2, v2, {3: dt.date(2025, 3, 3)}, n_obs=2, start_round=3)
        return parse_workbook(a), parse_workbook(b)

    def _values(self, db):
        h = db.load_h_raw()
        v = db.load_v_raw()
        return h, v

    def _count_cells(self, table):
        return self.db.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_split_import_then_duplicate_reimport(self):
        p1, p2 = self._split_files()
        self.assertEqual((p1.issues, p2.issues), ([], []))
        self.assertEqual(p1.h_span(), (1, 2))
        self.assertEqual(p2.h_span(), (3, 4))

        # 第一次导入第1~2次
        s1 = self.db.merge_import(p1, "carry")
        self.assertEqual(s1["new_rounds"], [1, 2])
        self.assertEqual(s1["duplicate_rounds"], [])
        self.assertEqual(s1["new_points"], ["JC1", "JC2"])
        self.assertEqual((s1["total_rounds"], s1["max_round"]), (2, 2))
        self.assertEqual(self.db.points(), ["JC1", "JC2"])
        e1 = CalcEngine(self.db)
        self.assertEqual((e1.h_rounds, e1.v_rounds), ([1, 2], [1, 2]))
        self.assertFalse(self.db.conn.execute(
            "SELECT 1 FROM points WHERE name='JC3'").fetchone())

        # 第二次导入第3~4次：新点提示/缺失判断基于工程已有数据
        self.assertEqual(
            new_point_messages(p2, existing_points=self.db.points()),
            ["于第3次检测开始，新增JC3（水平位移、竖向位移）"])
        miss2 = missing_items(p2, existing_starts={"H": e1.h_starts, "V": e1.v_starts})
        self.assertEqual({(m.point, tuple(m.obs)) for m in miss2}, {("JC2", (3,))})
        s2 = self.db.merge_import(p2, "carry")
        self.assertEqual(s2["new_rounds"], [3, 4])
        self.assertEqual(s2["duplicate_rounds"], [])
        self.assertEqual(s2["new_points"], ["JC3"])
        self.assertEqual((s2["total_rounds"], s2["max_round"]), (4, 4))
        self.assertEqual(self.db.points(), ["JC1", "JC2", "JC3"])

        # 与完整提交解析结果逐点逐期一致
        full = parse_workbook(self._full_xlsx())
        h, v = self._values(self.db)
        self.assertEqual(h, full.h)
        self.assertEqual(v, full.v)
        self.assertEqual(self._count_cells("h_values"), 9)
        self.assertEqual(self._count_cells("v_values"), 9)
        e2 = CalcEngine(self.db)
        self.assertEqual(e2.stats()["h_rounds"], 4)
        self.assertEqual(e2.dates[1], "2025-03-01")
        self.assertEqual(e2.dates[4], "2025-03-04")

        # 重复提交完整 1~4 次：只更新期次，不累加为 8 期，异常标记保留
        self.db.set_mark("H", 2, "JC1", "复核")
        s3 = self.db.merge_import(full, "carry")
        self.assertEqual(s3["new_rounds"], [])
        self.assertEqual(s3["duplicate_rounds"], [1, 2, 3, 4])
        self.assertEqual((s3["total_rounds"], s3["max_round"]), (4, 4))
        self.assertEqual(self.db.points(), ["JC1", "JC2", "JC3"])
        self.assertEqual(self._count_cells("h_values"), 9)
        self.assertEqual(self._count_cells("v_values"), 9)
        self.assertEqual(self.db.get_marks(), {("H", 2, "JC1"): "复核"})
        self.assertEqual(self._values(self.db)[0], full.h)

        # 已完成后段后，仅重复提交前段 1~2 次：后段 3~4 次保持不动
        s4 = self.db.merge_import(p1, "carry")
        self.assertEqual(s4["new_rounds"], [])
        self.assertEqual(s4["duplicate_rounds"], [1, 2])
        self.assertEqual((s4["total_rounds"], s4["max_round"]), (4, 4))
        self.assertEqual(self._count_cells("h_values"), 9)
        self.assertEqual(self._values(self.db)[0], full.h)

        # 重复提交的数值变更会覆盖更新，空值则清除对应旧值
        h_mod = {k: dict(mp) for k, mp in H_ALL.items()}
        h_mod["JC1"][2] = ("100.0200", "200.0010")
        v_mod = {k: dict(mp) for k, mp in V_ALL.items()}
        v_mod["JC2"].pop(4)  # 本次第4次留空 → 清除旧值
        mod = parse_workbook(self._full_xlsx("修改.xlsx", h_mod, v_mod))
        self.db.merge_import(mod, "carry")
        h2, v2 = self._values(self.db)
        self.assertEqual(h2["JC1"][2], (100.020, 200.001))
        self.assertNotIn(4, v2["JC2"])
        self.assertEqual((CalcEngine(self.db).stats()["h_rounds"], self.db.max_round()), (4, 4))

    def test_import_vertical_only_keeps_existing_horizontal(self):
        full = parse_workbook(self._full_xlsx())
        self.db.merge_import(full, "carry")
        h_before, v_before = self._values(self.db)
        # 仅竖向的后段（无水平表也无日期）
        v2 = {
            "JC1": {4: "49.9940"},
            "JC2": {4: "39.9790"},
            "JC3": {4: "30.0050"},
        }
        path = os.path.join(self.tmp, "only_v.xlsx")
        build_v_only(path, v2, rounds=[4])
        pv = parse_workbook(path)
        self.assertIsNone(pv.h)
        self.assertIsNotNone(pv.v)
        self.assertEqual(pv.v_span(), (4, 4))
        s = self.db.merge_import(pv, "carry")
        self.assertEqual(s["duplicate_rounds"], [4])
        h_after, v_after = self._values(self.db)
        self.assertEqual(h_after, h_before)
        self.assertEqual(v_after["JC1"][4], 49.994)
        self.assertEqual(v_after["JC1"][3], v_before["JC1"][3])


def build_v_only(path, v_points, rounds):
    """构造仅含“竖向位移监测数据”工作表的文件（表头 观测值N）。"""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "竖向位移监测数据"
    ws.cell(1, 1, "点名")
    for i, k in enumerate(rounds):
        ws.cell(1, i + 2, f"观测值{k}")
    for r, (name, mp) in enumerate(v_points.items(), start=2):
        ws.cell(r, 1, name)
        for k, val in mp.items():
            if k in rounds:
                ws.cell(r, rounds.index(k) + 2, val)
    wb.save(path)


if __name__ == "__main__":
    unittest.main()
