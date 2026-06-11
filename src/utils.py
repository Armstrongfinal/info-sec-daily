"""
公共工具模块
- 重试装饰器
- 发送去重记录器（避免同一天重复推送）
- 配置加载工具
"""
import os
import json
import time
import logging
import functools
from datetime import datetime, date
from pathlib import Path
from typing import Callable, Any

logger = logging.getLogger(__name__)

# 去重记录文件路径
BASE_DIR = Path(__file__).parent.parent
DEDUP_FILE = BASE_DIR / "output" / ".sent_history.json"


# ============================================================
# 重试装饰器
# ============================================================

def retry(max_attempts: int = 3, delay: float = 5.0, backoff: float = 2.0,
          exceptions: tuple = (Exception,)) -> Callable:
    """
    带指数退避的重试装饰器

    Args:
        max_attempts: 最大重试次数
        delay: 初始等待秒数
        backoff: 每次等待时间的倍数
        exceptions: 捕获的异常类型元组
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            _delay = delay
            last_exception = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    if attempt < max_attempts:
                        logger.warning(
                            f"[{func.__name__}] 第 {attempt} 次执行失败：{e}，"
                            f"{_delay:.1f}s 后重试..."
                        )
                        time.sleep(_delay)
                        _delay *= backoff
                    else:
                        logger.error(
                            f"[{func.__name__}] 已重试 {max_attempts} 次，全部失败：{e}"
                        )
            raise last_exception  # type: ignore
        return wrapper
    return decorator


# ============================================================
# 去重记录器
# ============================================================

def load_sent_history() -> dict:
    """加载已发送历史记录"""
    if not DEDUP_FILE.exists():
        return {}
    try:
        with open(DEDUP_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_sent_history(history: dict) -> None:
    """保存已发送历史记录"""
    DEDUP_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(DEDUP_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


def is_already_sent_today(article_url: str) -> bool:
    """
    检查指定文章今天是否已经发送过

    Args:
        article_url: 文章 URL

    Returns:
        True = 今天已发送，跳过
    """
    history = load_sent_history()
    today_str = date.today().isoformat()

    # 记录格式：{"article_url": "2025-06-10", ...}
    sent_date = history.get(article_url, "")
    return sent_date == today_str


def mark_as_sent(article_url: str) -> None:
    """将文章标记为已发送（今天）"""
    history = load_sent_history()
    today_str = date.today().isoformat()
    history[article_url] = today_str

    # 清理 30 天前的旧记录，避免文件膨胀
    cutoff = datetime.now().timestamp() - 30 * 86400
    history = {
        k: v for k, v in history.items()
        if _date_str_to_ts(v) > cutoff
    }
    save_sent_history(history)
    logger.info(f"已记录发送：{article_url} -> {today_str}")


def _date_str_to_ts(date_str: str) -> float:
    """将 YYYY-MM-DD 字符串转为时间戳"""
    try:
        return datetime.strptime(date_str, "%Y-%m-%d").timestamp()
    except Exception:
        return 0.0


# ============================================================
# 配置加载
# ============================================================

def load_config() -> dict:
    """加载 config/settings.json"""
    config_path = BASE_DIR / "config" / "settings.json"
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)
