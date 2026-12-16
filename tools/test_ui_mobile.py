#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""手机端界面结构与交互完整性测试（不联网、不启服务）。"""
import os
import re
import sys
import unittest
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
INDEX = os.path.join(HERE, "..", "src", "xieyin", "app", "xieyin", "www", "index.html")


class _Doc(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.routes = []
        self.sections = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
        if tag == "button" and a.get("data-route"):
            self.routes.append(a["data-route"])
        if tag == "section" and a.get("id", "").startswith("v-"):
            self.sections.append(a["id"][2:])


class MobileUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(INDEX, encoding="utf-8") as f:
            cls.html = f.read()
        cls.doc = _Doc()
        cls.doc.feed(cls.html)

    def test_mobile_meta_and_safe_area(self):
        self.assertIn("viewport-fit=cover", self.html)
        self.assertIn("apple-mobile-web-app-capable", self.html)
        self.assertIn('name="theme-color"', self.html)
        self.assertIn("safe-area-inset-bottom", self.html)

    def test_every_nav_route_has_view(self):
        self.assertEqual(set(self.doc.routes), set(self.doc.sections))
        self.assertIn("tabbar", self.html)
        self.assertIn("max-width:760px", self.html)

    def test_no_missing_js_element_ids(self):
        ids = set(self.doc.ids)
        used = set(re.findall(r'\$\("([A-Za-z][\w-]*)"\)', self.html))
        self.assertEqual(sorted(used - ids), [])

    def test_mobile_controls_are_touch_sized(self):
        # 手机端输入/按钮至少 44px 高，避免 iOS 聚焦缩放
        self.assertIn("input,select,textarea{height:44px;font-size:16px}", self.html)
        self.assertIn(".btn{min-height:44px;padding:0 16px}", self.html)
        self.assertIn("prefers-reduced-motion:reduce", self.html)

    def test_gateway_uses_relative_assets(self):
        # 飞牛网关前缀 /app/xieyin：页面内资源与 API 不能写死根路径
        self.assertIn("API_BASE", self.html)
        self.assertIn("fetch(API_BASE + path", self.html)
        self.assertNotIn('href="/icon.png"', self.html)
        self.assertNotIn('src="/icon.png"', self.html)
        self.assertNotIn('fetch("/api', self.html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
