#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""app_server 模式矩阵与配置守卫的离线测试（1.7.0：以刮削为主，无 PT 保护）。"""
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "src", "xieyin", "app", "xieyin")
sys.path.insert(0, os.path.abspath(APP))
os.environ.setdefault("XIEYIN_DATA", tempfile.mkdtemp(prefix="xieyin-as-test-"))

import app_server as a  # noqa: E402


def fake_conf(en=True, url="http://127.0.0.1:1", exp=False, meta="/tmp/meta"):
    return {"media_root": tempfile.gettempdir(),
            "fnos": {"enabled": en, "export_nfo": exp,
                     "url": url, "token": "T", "meta_dir": meta}}


class SinkMatrixTest(unittest.TestCase):
    def _job(self, conf, kind="jav"):
        orig = a.load_conf
        a.load_conf = lambda: conf
        try:
            return a.build_job({"kind": kind, "root": tempfile.gettempdir(),
                                "dirs": [tempfile.gettempdir()]})
        finally:
            a.load_conf = orig

    def test_matrix(self):
        """1.7.0：inplace 恒在；push/export 仅在配置齐全时叠加，缺失即跳过。"""
        cases = [
            (fake_conf(), "push+inplace"),
            (fake_conf(en=False), "inplace"),
            (fake_conf(en=False, exp=True), "export+inplace"),
            (fake_conf(en=True, exp=True), "push+export+inplace"),
        ]
        for conf, want in cases:
            k, t_, cmd, env, meta = self._job(conf)
            sink = cmd[cmd.index("--sink") + 1]
            self.assertEqual(sink, want)
            self.assertEqual("--fnos-url" in cmd, "push" in want)
            self.assertEqual("--meta-dir" in cmd, "export" in want)

    def test_push_without_url_skips_not_raises(self):
        """目标未配置不再 E004 阻塞：跳过推送，刮削照常（以刮削为主）。"""
        conf = fake_conf(url="")
        k, t_, cmd, env, meta = self._job(conf)
        self.assertEqual(cmd[cmd.index("--sink") + 1], "inplace")
        self.assertNotIn("--fnos-url", cmd)

    def test_export_without_meta_dir_skips(self):
        conf = fake_conf(en=False, exp=True, meta="")
        k, t_, cmd, env, meta = self._job(conf)
        self.assertEqual(cmd[cmd.index("--sink") + 1], "inplace")
        self.assertNotIn("--meta-dir", cmd)

    def test_tmdb_branch_same_sink(self):
        k, t_, cmd, env, meta = self._job(fake_conf(en=True, exp=True), kind="tmdb")
        self.assertEqual(cmd[cmd.index("--sink") + 1], "push+export+inplace")


class VolumeRootsTest(unittest.TestCase):
    """存储空间不能写死 vol1/vol2；/vol3、/vol4 也要能发现。"""

    def test_volume_roots_include_all_volumes(self):
        with mock.patch.object(a.os, "listdir",
                               return_value=["proc", "vol02", "vol1", "vol3", "vol4", "vol00"]), \
             mock.patch.object(a.os.path, "isdir",
                               side_effect=lambda p: p in
                               ("/vol00", "/vol02", "/vol1", "/vol3", "/vol4")):
            self.assertEqual(a.volume_roots(),
                             ["/vol1", "/vol02", "/vol3", "/vol4", "/vol00"])

    def test_detect_default_root_finds_vol3(self):
        existing = {"/vol1", "/vol3", "/vol3/1000", "/vol3/1000/Media"}
        nonempty = {"/vol3/1000"}
        with mock.patch.object(a, "volume_roots", return_value=["/vol1", "/vol3"]), \
             mock.patch.object(a.os.path, "isdir",
                               side_effect=lambda p: p in existing), \
             mock.patch.object(a.os, "listdir",
                               side_effect=lambda p: ["x"] if p in nonempty else []):
            self.assertEqual(a.detect_default_root(), "/vol3/1000")

    def test_known_roots_lists_vol3_children(self):
        existing = {"/vol3", "/vol3/1000", "/vol3/1000/Media", "/vol3/1000/AV"}
        listing = {"/vol3/1000": ["Media", "AV"]}
        with mock.patch.object(a, "volume_roots", return_value=["/vol3"]), \
             mock.patch.object(a.os.path, "isdir",
                               side_effect=lambda p: p in existing), \
             mock.patch.object(a.os, "listdir",
                               side_effect=lambda p: listing.get(p, [])):
            paths = [x["path"] for x in a.known_roots()]
        self.assertIn("/vol3/1000", paths)
        self.assertIn("/vol3/1000/Media", paths)
        self.assertIn("/vol3/1000/AV", paths)


class CoverSyncHookTest(unittest.TestCase):
    """1.8.1：刮削成功后自动同步封面缓存（不删库）；删库重建不再自动触发。"""

    def _job(self, kind="jav", meta=None, status="success"):
        j = a.Job(kind, "t", ["true"],
                  meta=meta if meta is not None else {"root": "/vol1/1000/Media"})
        j.status = status
        return j

    def test_success_calls_rebuild_and_logs(self):
        j = self._job()
        import img_cache_sync, mbd_rebuild
        with mock.patch.object(img_cache_sync, "sync_covers",
                               return_value=(True, ["[封面缓存] INFO 已同步"])) as sc, \
             mock.patch.object(mbd_rebuild, "rebuild") as rb:
            j._after_success()
        self.assertEqual(sc.call_count, 1)
        self.assertEqual(sc.call_args[0][0], "/vol1/1000/Media")
        rb.assert_not_called()          # 删库不再是自动行为
        self.assertIn("[封面缓存] INFO 已同步", j.lines)

    def test_dry_run_skips(self):
        j = self._job(meta={"root": "/vol1/1000/Media", "dry": True})
        import img_cache_sync
        with mock.patch.object(img_cache_sync, "sync_covers") as sc:
            j._after_success()
        sc.assert_not_called()

    def test_failed_or_other_kind_skips(self):
        import img_cache_sync
        for kind, status in (("jav", "stopped"),
                             ("net", "success"), ("clean", "success"),
                             ("check", "success")):
            j = self._job(kind=kind, status=status)
            with mock.patch.object(img_cache_sync, "sync_covers") as sc:
                j._after_success()
            self.assertEqual(sc.call_count, 0, "%s/%s" % (kind, status))

    def test_partial_failed_jav_still_syncs_cover_keeps_failed_status(self):
        import img_cache_sync
        j = self._job(kind="jav", status="failed")
        with mock.patch.object(a, "load_conf", return_value={"fnos": {"enabled": False}}), \
             mock.patch.object(img_cache_sync, "sync_covers",
                               return_value=(True, ["[封面缓存] INFO ok"])) as sc:
            j._after_success()
        self.assertEqual(sc.call_count, 1)
        self.assertEqual(j.status, "failed")

    def test_empty_root_skips(self):
        j = self._job(meta={"root": ""})
        import img_cache_sync
        with mock.patch.object(img_cache_sync, "sync_covers") as sc:
            j._after_success()
        sc.assert_not_called()

    def test_rebuild_exception_is_warn_only(self):
        j = self._job()
        import img_cache_sync
        with mock.patch.object(img_cache_sync, "sync_covers",
                               side_effect=RuntimeError("boom")):
            j._after_success()          # 不得冒泡
        self.assertTrue(any("WARN" in x and "boom" in x for x in j.lines))


class GatewayTest(unittest.TestCase):
    """飞牛统一网关：/app/xieyin 前缀 + Unix Socket。"""

    def test_prefix_constant(self):
        self.assertEqual(a.GATEWAY_PREFIX, "/app/xieyin")

    def test_ui_config_uses_iframe_gateway(self):
        import json
        ui = os.path.join(HERE, "..", "src", "xieyin", "app", "ui", "config")
        with open(ui, encoding="utf-8") as f:
            entry = json.load(f)[".url"]["xieyin.Application"]
        self.assertEqual(entry["type"], "iframe")
        self.assertEqual(entry["gatewayPrefix"], "/app/xieyin")
        self.assertEqual(entry["gatewaySocket"], "app.sock")
        self.assertEqual(entry["url"], "/app/xieyin/")
        self.assertIn("app", entry["feature"])

    def test_gateway_paths_over_tcp(self):
        import threading
        import urllib.error
        import urllib.request
        from http.server import ThreadingHTTPServer

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), a.Handler)
        httpd.daemon_threads = True
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        base = "http://127.0.0.1:%d" % httpd.server_address[1]
        try:
            with urllib.request.urlopen(base + "/app/xieyin/api/status") as r:
                self.assertEqual(r.status, 200)
                self.assertIn(b'"ok": true', r.read())

            # 页面与静态资源同样走前缀
            with urllib.request.urlopen(base + "/app/xieyin/") as r:
                html = r.read()
            self.assertIn(b"tabbar", html)
            self.assertIn(b"API_BASE", html)
            with urllib.request.urlopen(base + "/app/xieyin/icon.png") as r:
                self.assertEqual(r.headers.get("Content-Type"), "image/png")

            # 无尾斜杠重定向，保留查询串
            class _NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, *args, **kwargs):
                    return None

            opener = urllib.request.build_opener(_NoRedirect)
            with self.assertRaises(urllib.error.HTTPError) as cm:
                opener.open(base + "/app/xieyin?x=1")
            self.assertEqual(cm.exception.code, 301)
            self.assertEqual(cm.exception.headers["Location"], "/app/xieyin/?x=1")

            # POST 同样剥前缀（tcache 清空是幂等的）
            req = urllib.request.Request(base + "/app/xieyin/api/tcache",
                                         data=b"{}", method="POST",
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req) as r:
                self.assertEqual(r.status, 200)
                self.assertIn(b'"ok": true', r.read())
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_unix_socket_serves_gateway(self):
        import socket
        import tempfile
        import threading

        path = os.path.join(tempfile.mkdtemp(prefix="xieyin-sock-"), "app.sock")
        srv = a.UnixHTTPServer(path, a.Handler)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            cli = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            cli.settimeout(5)
            cli.connect(path)
            cli.sendall(b"GET /app/xieyin/api/status HTTP/1.1\r\nHost: localhost\r\n"
                        b"Connection: close\r\n\r\n")
            data = b""
            while True:
                chunk = cli.recv(65536)
                if not chunk:
                    break
                data += chunk
            cli.close()
            head, _, body = data.partition(b"\r\n\r\n")
            self.assertIn(b" 200 ", head.split(b"\r\n", 1)[0])
            self.assertIn(b'"ok": true', body)
        finally:
            srv.shutdown()
            srv.server_close()
            try:
                os.unlink(path)
            except OSError:
                pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
