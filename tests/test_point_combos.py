# -*- coding: utf-8 -*-
"""工程专属 JC 点组合：数据库持久化与校验。"""
import os
import shutil
import tempfile
import unittest

from core.db import ProjectDB, ProjectError


class PointComboDBTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jccombo_")
        self.path = os.path.join(self.tmp, "工程.db")
        self.db = ProjectDB.create(self.path, "组合测试工程")

    def tearDown(self):
        try:
            self.db.close()
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_create_order_points_and_reopen_persistence(self):
        cid1 = self.db.add_point_combo("组合（1）", "第一条备注", ["JC21", "JC1", "JC12", "JC1"])
        cid2 = self.db.add_point_combo("组合（2）", "", ["JC24", "JC2", "JC11", "JC22"])
        self.assertLess(cid1, cid2)

        combos = self.db.list_point_combos()
        self.assertEqual([c["name"] for c in combos], ["组合（1）", "组合（2）"])
        self.assertEqual(combos[0]["points"], ["JC1", "JC12", "JC21"])
        self.assertEqual(combos[0]["note"], "第一条备注")
        self.assertEqual(combos[1]["points"], ["JC2", "JC11", "JC22", "JC24"])
        self.assertEqual(combos[1]["note"], "")

        # 重新打开工程后组合仍保留，且创建顺序不变
        self.db.close()
        self.db = ProjectDB.open(self.path)
        again = self.db.list_point_combos()
        self.assertEqual([c["name"] for c in again], ["组合（1）", "组合（2）"])
        self.assertEqual(again[0]["points"], ["JC1", "JC12", "JC21"])
        self.assertEqual(again[0]["note"], "第一条备注")
        self.assertEqual(again[1]["points"], ["JC2", "JC11", "JC22", "JC24"])

    def test_validation_rejects_empty_or_duplicate(self):
        with self.assertRaises(ProjectError):
            self.db.add_point_combo("   ", "备注", ["JC1"])
        with self.assertRaises(ProjectError):
            self.db.add_point_combo("组合A", "备注", [])
        self.db.add_point_combo("组合A", "备注", ["JC1"])
        with self.assertRaises(ProjectError) as ctx:
            self.db.add_point_combo("组合A", "另一条", ["JC2"])
        self.assertIn("同名", str(ctx.exception))
        self.assertEqual(len(self.db.list_point_combos()), 1)

    def test_combos_are_project_specific(self):
        self.db.add_point_combo("工程1组合", "备注", ["JC1", "JC2"])
        other_path = os.path.join(self.tmp, "另一工程.db")
        other = ProjectDB.create(other_path, "另一工程")
        self.addCleanup(other.close)
        self.assertEqual(other.list_point_combos(), [])
        other.add_point_combo("工程2组合", "", ["JC5"])
        self.assertEqual([c["name"] for c in self.db.list_point_combos()], ["工程1组合"])
        self.assertEqual([c["name"] for c in other.list_point_combos()], ["工程2组合"])


if __name__ == "__main__":
    unittest.main()
