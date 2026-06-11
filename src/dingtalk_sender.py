"""
钉钉机器人消息发送模块
支持：
1. 文本消息
2. Markdown 消息
3. 图片消息（Base64 方式）
4. 图文消息（ActionCard）
"""
import os
import time
import hmac
import hashlib
import base64
import urllib.parse
import logging
from typing import Optional

import requests

logger = logging.getLogger(__name__)


class DingTalkSender:
    """钉钉群机器人消息发送器"""

    def __init__(self, webhook_url: str, secret: str = "", github_config: dict = None):
        """
        Args:
            webhook_url: 钉钉机器人 Webhook 地址
                格式：https://oapi.dingtalk.com/robot/send?access_token=xxx
            secret: 加签密钥（钉钉机器人安全设置中选择"加签"时需要）
            github_config: GitHub 图片托管配置 {token, owner, repo, branch}
        """
        self.webhook_url = webhook_url
        self.secret = secret
        self.github_config = github_config or {}

    def _get_signed_url(self) -> str:
        """生成加签后的 Webhook URL"""
        if not self.secret:
            return self.webhook_url

        timestamp = str(round(time.time() * 1000))
        string_to_sign = f"{timestamp}\n{self.secret}"
        hmac_code = hmac.new(
            self.secret.encode("utf-8"),
            string_to_sign.encode("utf-8"),
            digestmod=hashlib.sha256,
        ).digest()
        sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))

        separator = "&" if "?" in self.webhook_url else "?"
        return f"{self.webhook_url}{separator}timestamp={timestamp}&sign={sign}"

    def send_text(self, content: str, at_all: bool = False) -> bool:
        """发送文本消息"""
        data = {
            "msgtype": "text",
            "text": {"content": content},
            "at": {"isAtAll": at_all},
        }
        return self._send(data)

    def send_markdown(self, title: str, text: str, at_all: bool = False) -> bool:
        """
        发送 Markdown 消息
        注意：钉钉 Markdown 不支持图片，如需发送图片请用 send_image
        """
        data = {
            "msgtype": "markdown",
            "markdown": {"title": title, "text": text},
            "at": {"isAtAll": at_all},
        }
        return self._send(data)

    def send_image(self, image_path: str, at_all: bool = False) -> bool:
        """
        发送图片消息（Base64 编码）
        钉钉机器人 webhook 限制请求体 20KB，需要压缩图片
        """
        try:
            from PIL import Image
            import io

            img = Image.open(image_path).convert("RGB")

            # 逐步压缩直到小于 14KB（base64 编码后约 18.6KB，留余量给 JSON 结构）
            target_size = 14 * 1024  # 14KB
            quality = 85
            scale = 1.0

            for _ in range(20):  # 最多尝试 20 次
                buf = io.BytesIO()
                scaled_img = img
                if scale < 1.0:
                    new_size = (int(img.size[0] * scale), int(img.size[1] * scale))
                    scaled_img = img.resize(new_size, Image.LANCZOS)
                scaled_img.save(buf, "JPEG", quality=quality)
                image_data = buf.getvalue()

                if len(image_data) <= target_size:
                    break

                # 先降质量
                if quality > 30:
                    quality -= 10
                else:
                    # 再降尺寸
                    scale *= 0.8

            logger.info(f"图片压缩后：{len(image_data) / 1024:.1f}KB，尺寸：{scaled_img.size}，质量：{quality}")

            image_base64 = base64.b64encode(image_data).decode("utf-8")
            image_md5 = hashlib.md5(image_data).hexdigest()

            data = {
                "msgtype": "image",
                "image": {
                    "base64": image_base64,
                    "md5": image_md5,
                },
                "at": {"isAtAll": at_all},
            }
            return self._send(data)

        except FileNotFoundError:
            logger.error(f"图片文件不存在：{image_path}")
            return False
        except Exception as e:
            logger.error(f"发送图片失败：{e}")
            return False

    def _upload_to_github(self, image_path: str) -> Optional[str]:
        """
        上传图片到 GitHub 仓库，返回 raw URL
        使用 GitHub Contents API
        """
        if not self.github_config:
            return None

        token = self.github_config.get("token", "")
        owner = self.github_config.get("owner", "")
        repo = self.github_config.get("repo", "")
        branch = self.github_config.get("branch", "main")

        if not all([token, owner, repo]):
            logger.warning("GitHub 配置不完整，跳过上传")
            return None

        try:
            from datetime import datetime
            today = datetime.now().strftime("%Y%m%d")
            filename = f"daily_{today}.jpg"
            path = f"daily/{filename}"

            with open(image_path, "rb") as f:
                content = base64.b64encode(f.read()).decode("utf-8")

            url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}"
            headers = {
                "Authorization": f"token {token}",
                "Accept": "application/vnd.github.v3+json",
            }
            data = {
                "message": f"Upload daily security tip image - {today}",
                "content": content,
                "branch": branch,
            }

            resp = requests.put(url, json=data, headers=headers, timeout=30)

            if resp.status_code in (200, 201):
                raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}"
                logger.info(f"图片上传成功 (GitHub)：{raw_url}")
                return raw_url
            else:
                logger.warning(f"GitHub 上传失败：{resp.status_code} - {resp.text[:200]}")

        except Exception as e:
            logger.warning(f"GitHub 上传异常：{e}")

        return None

    def _upload_image(self, image_path: str) -> Optional[str]:
        """
        上传图片到图床，返回公开 URL
        优先使用 GitHub 仓库，失败则尝试其他图床
        """
        # 方案 1：GitHub 仓库（最稳定）
        github_url = self._upload_to_github(image_path)
        if github_url:
            return github_url

        # 方案 2：国内图床 tuapi.eees.cc（无需注册）
        try:
            with open(image_path, "rb") as f:
                files = {"file": (os.path.basename(image_path), f, "image/jpeg")}
                resp = requests.post("https://tuapi.eees.cc/api.php?family=upload", files=files, timeout=30)
                if resp.status_code == 200:
                    result = resp.json()
                    url = result.get("url", "")
                    if url:
                        logger.info(f"图片上传成功 (tuapi)：{url}")
                        return url
                    else:
                        logger.warning(f"tuapi 返回无 URL：{result}")
        except Exception as e:
            logger.warning(f"tuapi 上传失败：{e}")

        # 方案 2：imgbb.com（免费，无需注册）
        try:
            import base64
            with open(image_path, "rb") as f:
                image_b64 = base64.b64encode(f.read()).decode("utf-8")
            data = {"key": "6d207e02198a847aa98d0a2a901485a5", "image": image_b64}
            resp = requests.post("https://api.imgbb.com/1/upload", data=data, timeout=30)
            if resp.status_code == 200:
                result = resp.json()
                if result.get("success"):
                    url = result["data"]["url"]
                    logger.info(f"图片上传成功 (imgbb)：{url}")
                    return url
        except Exception as e:
            logger.warning(f"imgbb 上传失败：{e}")

        # 方案 3：0x0.st（无需注册）
        try:
            with open(image_path, "rb") as f:
                files = {"file": (os.path.basename(image_path), f, "image/jpeg")}
                resp = requests.post("https://0x0.st", files=files, timeout=30)
                if resp.status_code == 200:
                    url = resp.text.strip()
                    logger.info(f"图片上传成功 (0x0.st)：{url}")
                    return url
        except Exception as e:
            logger.warning(f"0x0.st 上传失败：{e}")

        logger.error("所有图床上传均失败")
        return None

    def send_daily_tip(self, image_path: str, title: str, content: str = "", keyword: str = "", image_url: str = "") -> bool:
        """
        发送每日安全意识提示
        尝试上传裁剪图到图床，失败则使用微信原图 URL
        在 Markdown 中嵌入图片直接显示
        """
        from datetime import datetime
        today = datetime.now().strftime("%Y-%m-%d")

        # 尝试上传裁剪图到图床
        uploaded_url = self._upload_image(image_path)
        display_url = uploaded_url or image_url  # 优先用裁剪图，失败则用原图 URL

        # 构建 Markdown 消息
        markdown_text = f"## {title}\n\n**日期：{today}**"
        if display_url:
            markdown_text += f"\n\n![每日安全提示]({display_url})"
        if content:
            markdown_text += f"\n\n---\n\n{content}"
        if keyword:
            markdown_text += f"\n\n{keyword}"

        return self.send_markdown(
            title=f"每日安全提示 - {today}",
            text=markdown_text,
        )

    def _send(self, data: dict) -> bool:
        """发送消息到钉钉"""
        url = self._get_signed_url()
        try:
            resp = requests.post(
                url,
                json=data,
                headers={"Content-Type": "application/json"},
                timeout=30,
            )
            result = resp.json()

            if result.get("errcode") == 0:
                logger.info("钉钉消息发送成功")
                return True
            else:
                logger.error(f"钉钉消息发送失败：errcode={result.get('errcode')}，errmsg={result.get('errmsg')}")
                return False

        except Exception as e:
            logger.error(f"请求钉钉接口异常：{e}")
            return False
