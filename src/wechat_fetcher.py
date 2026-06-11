"""
微信公众号文章获取模块
使用方式：
  方案A：通过 wechatDownload 工具配合获取文章 URL 后，调用 parse_article()
  方案B：通过微信公众平台接口获取文章列表
"""
import os
import re
import json
import time
import hashlib
import hmac
import base64
import urllib.parse
import logging
from datetime import datetime
from typing import Optional

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# ============================================================
# 方案 A：通过 wechatDownload 抓包参数获取文章列表
# ============================================================

WECHAT_MP_URL = "https://mp.weixin.qq.com/mp/profile_ext"
WECHAT_BIZ_URL = "https://mp.weixin.qq.com/mp/getmasssendmsg"


class WeChatArticleFetcher:
    """
    微信公众号文章获取器

    获取文章所需参数说明：
    - _biz: 公众号唯一标识，可通过 wechatDownload 抓包获得
    - uin:  微信用户 ID，通过 wechatDownload 抓包获得
    - key:  会话密钥，通过 wechatDownload 抓包获得

    使用方法（配合 wechatDownload）：
    1. 安装 wechatDownload（https://github.com/xiaoguyu/wechatDownload）
    2. 安装证书，打开微信电脑版，打开目标公众号文章
    3. wechatDownload 会在本地代理抓包，记录请求参数
    4. 从 wechatDownload 数据库或日志中提取 _biz / uin / key
    5. 填入 config/settings.json 对应字段
    """

    def __init__(self, biz_id: str, uin: str, key: str, cookie: str = "", token: str = ""):
        self.biz_id = biz_id
        self.uin = uin
        self.key = key
        self.cookie = cookie
        self.token = token
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Referer": "https://mp.weixin.qq.com/",
        })

    def get_article_list(self, offset: int = 0, count: int = 5) -> list:
        """
        获取公众号历史文章列表
        返回格式：[{"title": "...", "url": "...", "cover": "...", "create_time": ...}, ...]
        """
        params = {
            "action": "getmsg",
            "__biz": self.biz_id,
            "f": "json",
            "offset": offset,
            "count": count,
            "is_ok": 1,
            "scene": 124,
            "uin": self.uin,
            "key": self.key,
            "pass_ticket": "",
            "wxtoken": "",
            "appmsg_token": self.token,
            "x5": 0,
            "f": "json",
        }
        try:
            resp = self.session.get(WECHAT_BIZ_URL, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()

            if data.get("ret") != 0:
                logger.error(f"获取文章列表失败，返回码：{data.get('ret')}，消息：{data.get('errmsg')}")
                return []

            msg_list = json.loads(data.get("general_msg_list", "{}")).get("list", [])
            articles = []
            for msg in msg_list:
                info = msg.get("app_msg_ext_info", {})
                articles.append({
                    "title": info.get("title", ""),
                    "url": info.get("content_url", "").replace("&amp;", "&"),
                    "cover": info.get("cover", "").replace("&amp;", "&"),
                    "create_time": msg.get("comm_msg_data", {}).get("datetime", 0),
                    "digest": info.get("digest", ""),
                })
            return articles

        except Exception as e:
            logger.error(f"获取文章列表异常：{e}")
            return []

    def find_daily_tip(self, keyword: str = "每日信息安全意识提示") -> Optional[dict]:
        """查找最新的每日安全意识提示文章"""
        articles = self.get_article_list(count=10)
        today = datetime.now().strftime("%Y-%m-%d")

        for article in articles:
            if keyword in article.get("title", ""):
                logger.info(f"找到目标文章：{article['title']}，URL：{article['url']}")
                return article

        logger.warning(f"未找到包含关键词「{keyword}」的文章，使用最新一篇")
        return articles[0] if articles else None

    @staticmethod
    def parse_article_images(article_url: str) -> list:
        """
        解析文章页面，提取所有图片 URL
        微信文章图片格式：https://mmbiz.qpic.cn/mmbiz_...
        """
        try:
            resp = requests.get(article_url, timeout=30, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                              "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Referer": "https://mp.weixin.qq.com/",
            })
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")

            # 微信文章主图通常在 js_content 容器内
            content_div = soup.find("div", id="js_content") or soup.find("div", class_="rich_media_content")
            if not content_div:
                logger.warning("未找到文章内容容器，尝试解析所有图片")
                content_div = soup

            images = []
            for img in content_div.find_all("img"):
                src = img.get("data-src") or img.get("src", "")
                if "mmbiz.qpic.cn" in src or "mmbiz_png" in src:
                    images.append(src)

            logger.info(f"文章中共找到 {len(images)} 张图片")
            return images

        except Exception as e:
            logger.error(f"解析文章图片失败：{e}")
            return []


# ============================================================
# 方案 B：通过搜狗微信搜索获取文章（备选方案）
# ============================================================

class SogouWeChatSearch:
    """
    通过搜狗微信搜索接口查找公众号文章
    注意：此方式存在反爬限制，可能需要处理验证码
    """

    SEARCH_URL = "https://weixin.sogou.com/weixin"

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        })

    def search_account(self, account_name: str) -> Optional[str]:
        """搜索公众号，返回公众号列表页 URL"""
        params = {
            "type": 1,  # 搜公众号
            "query": account_name,
            "ie": "utf8",
        }
        try:
            resp = self.session.get(self.SEARCH_URL, params=params, timeout=30)
            soup = BeautifulSoup(resp.text, "html.parser")
            # 找到第一个结果的文章链接
            first_result = soup.find("a", href=True)
            if first_result:
                return first_result["href"]
        except Exception as e:
            logger.error(f"搜索公众号失败：{e}")
        return None

    def get_latest_article(self, account_name: str, keyword: str) -> Optional[dict]:
        """搜索公众号最新文章"""
        params = {
            "type": 2,  # 搜文章
            "query": f"{account_name} {keyword}",
            "ie": "utf8",
            "tsn": 1,  # 最近一天
        }
        try:
            resp = self.session.get(self.SEARCH_URL, params=params, timeout=30)
            soup = BeautifulSoup(resp.text, "html.parser")
            articles = []
            for item in soup.find_all("div", class_="txt-box"):
                title_tag = item.find("a")
                if title_tag:
                    articles.append({
                        "title": title_tag.get_text(strip=True),
                        "url": title_tag.get("href", ""),
                    })
            return articles[0] if articles else None
        except Exception as e:
            logger.error(f"搜索文章失败：{e}")
            return None


# ============================================================
# 方案 C：通过本地 wechatDownload 数据库读取（已下载的文章）
# ============================================================

class WechatDownloadDB:
    """
    从 wechatDownload 本地 SQLite 数据库中读取已下载的文章
    wechatDownload 会将文章保存到本地数据库
    """

    def __init__(self, db_path: str):
        self.db_path = db_path

    def get_latest_article(self, keyword: str = "每日信息安全意识提示") -> Optional[dict]:
        import sqlite3
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM articles WHERE title LIKE ? ORDER BY create_time DESC LIMIT 1",
                (f"%{keyword}%",)
            )
            row = cursor.fetchone()
            conn.close()
            if row:
                return dict(row)
        except Exception as e:
            logger.error(f"从数据库读取文章失败：{e}")
        return None
