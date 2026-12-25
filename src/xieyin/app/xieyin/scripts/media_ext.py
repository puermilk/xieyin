#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 xieyin contributors
"""撷引（xieyin）媒体扩展名判定 —— 全项目唯一决定点。

三个概念分开，别混：

  视频     刮削、体检、自动扫描都要认的媒体文件
  STRM     Kodi / Jellyfin 的流指针文件，几百字节的文本，内含一个播放 URL。
           刮削时当视频（nfo 要配它），但清理时当受保护文件（绝不能删）。
  受保护   清理永不删除的文件：.strm 与所有附属文件（nfo / 图片 / 字幕）

shell 脚本（clean_qh.sh / check_meta.sh）无法 import 这里，
它们的清单要与本文件保持一致；改一处就要同步另一处。
"""
from __future__ import annotations

import os
import re

# 真视频：清理「只留最大视频」只对这些生效
VIDEO_EXT = (".mp4", ".mkv", ".avi", ".ts", ".mov", ".wmv",
             ".flv", ".m4v", ".mpg", ".mpeg", ".webm", ".rmvb", ".iso")

# 流指针：刮削当视频，清理永不删
STRM_EXT = (".strm",)

# 刮削要认的媒体 = 真视频 + STRM
MEDIA_EXT = VIDEO_EXT + STRM_EXT

# 附属文件：清理永不删
SIDECAR_EXT = (".nfo", ".jpg", ".jpeg", ".png", ".srt", ".ass", ".sup",
               ".sub", ".idx", ".vtt", ".torrent")


def _lower(name: str) -> str:
    return os.path.basename(name).lower()


def is_video(name: str) -> bool:
    """刮削口径：真视频 + STRM 都算。"""
    return _lower(name).endswith(MEDIA_EXT)


def is_real_video(name: str) -> bool:
    """清理口径：只认真视频，STRM 不算（它不能被「留最大」淘汰）。"""
    return _lower(name).endswith(VIDEO_EXT)


def is_strm(name: str) -> bool:
    return _lower(name).endswith(STRM_EXT)


def is_probeable(name: str) -> bool:
    """能不能跑 ffprobe。STRM 是文本，探测没有意义。"""
    return not is_strm(name)


def is_sidecar(name: str) -> bool:
    return _lower(name).endswith(SIDECAR_EXT)


def is_protected(name: str) -> bool:
    """清理永不删除：STRM 与所有附属文件。"""
    return is_strm(name) or is_sidecar(name)


# 下载器常附带的广告视频/网页 NFO 名称特征（匹配前会去掉所有空白）。
# 广告小视频不拿去刮削或写飞牛（避免种子附带的引流短片污染媒体库）。
AD_NAME_RE = re.compile(
    r"直播|情報|情报|最新|地址|网址|網址|聚合|福利|广告|廣告|获取|獲取|社区|社區|"
    r"下载|下載|永久|备用|備用|发布|發布|推荐|推薦|苍老师|蒼老師|老司机|老司機", re.I)


def is_ad_name(name: str) -> bool:
    compact = re.sub(r"\s+", "", os.path.basename(str(name or "")))
    return bool(compact and AD_NAME_RE.search(compact))


def has_active_download(folder: str) -> bool:
    """目录里是否还有正在下载的视频（忽略 l_l.jpg.part 这类图片临时文件）。"""
    try:
        for n in os.listdir(folder):
            low = n.lower()
            if low.endswith((".!qb", ".aria2")):
                return True
            if low.endswith(".part") and is_real_video(n[:-5]):
                return True
    except OSError:
        pass
    return False


def video_for_nfo(nfo_path: str) -> str:
    """只按「与 NFO 同 stem」找视频，绝不拿目录里别的视频顶替。"""
    d = os.path.dirname(nfo_path)
    stem = os.path.splitext(os.path.basename(nfo_path))[0]
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return ""
    for name in names:
        p = os.path.join(d, name)
        if os.path.isfile(p) and os.path.splitext(name)[0] == stem and is_video(name):
            return os.path.abspath(p)
    return ""
