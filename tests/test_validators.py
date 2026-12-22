# -*- coding: utf-8 -*-
import unittest

from core.validators import (
    display_char,
    is_valid_point_name,
    normalize_point_name,
    point_seq,
    validate_number_cell,
)


class ValidatorTests(unittest.TestCase):
    def test_valid_numbers(self):
        for raw, expect in [(0, 0.0), (12, 12.0), (12.5, 12.5), ("0", 0.0),
                            ("123.4567", 123.4567), ("3518400.5933", 3518400.5933)]:
            val, err, chars = validate_number_cell(raw)
            self.assertIsNone(err, raw)
            self.assertEqual(chars, [])
            self.assertAlmostEqual(val, expect)

    def test_blank(self):
        for raw in (None, ""):
            self.assertEqual(validate_number_cell(raw), (None, None, []))

    def test_invalid_chars_are_described(self):
        cases = {
            "12.3m": ("m", "存在不合法字符：“m”"),
            "-12.3": ("-", "存在不合法字符：负号“-”"),
            "+12.3": ("+", "存在不合法字符：正号“+”"),
            "12 3": (" ", "存在不合法字符：空格"),
            "12\u30003": ("\u3000", "存在不合法字符：全角空格"),
            "12.3\r\n": ("\r", "存在不合法字符：回车符、换行符"),
            "12，3": ("，", "存在不合法字符：中文逗号“，”"),
            "1,234.5": (",", "存在不合法字符：逗号“,”"),
        }
        for raw, (ch, msg) in cases.items():
            val, err, chars = validate_number_cell(raw)
            self.assertIsNone(val, raw)
            self.assertEqual(err, msg, raw)
            self.assertIn(ch, chars)

    def test_multiple_invalid_chars_all_reported(self):
        val, err, chars = validate_number_cell("1a2 b")
        self.assertIsNone(val)
        self.assertEqual(chars, ["a", " ", "b"])
        self.assertEqual(err, "存在不合法字符：“a”、空格、“b”")

    def test_dot_rules(self):
        val, err, chars = validate_number_cell("1.2.3")
        self.assertIsNone(val)
        self.assertIn("多个小数点", err)
        val, err, chars = validate_number_cell("12.")
        self.assertIsNone(val)
        self.assertIn("小数点位置", err)
        val, err, chars = validate_number_cell(".5")
        self.assertIsNone(val)
        self.assertIn("小数点位置", err)

    def test_negative_numeric_cell(self):
        val, err, _ = validate_number_cell(-0.5)
        self.assertIsNone(val)
        self.assertIn("不能为负数", err)

    def test_display_char(self):
        self.assertEqual(display_char("-"), "负号“-”")
        self.assertEqual(display_char("x"), "“x”")

    def test_point_names(self):
        self.assertTrue(is_valid_point_name("JC1"))
        self.assertTrue(is_valid_point_name("JC26"))
        self.assertFalse(is_valid_point_name("JC"))
        self.assertFalse(is_valid_point_name("A1"))
        self.assertFalse(is_valid_point_name("jc1"))
        self.assertFalse(is_valid_point_name("JC 1"))
        self.assertTrue(is_valid_point_name(" JC1 "))  # 首尾空白在解析时会被去除
        self.assertEqual(point_seq("JC12"), 12)
        self.assertEqual(normalize_point_name(" JC1 "), "JC1")
        self.assertIsNone(normalize_point_name("  "))
        self.assertIsNone(normalize_point_name(None))


if __name__ == "__main__":
    unittest.main()
