"""
每日信息安全意识提示 - 自动化主程序
功能：
1. 从微信公众号「汇哲」获取最新"每日信息安全意识提示"文章
2. 下载文章中的主图
3. 裁剪掉图片底部版权栏（"Copyright © 汇哲科技"）
4. 将处理后的图片发送到钉钉群

使用方式：
  python -m src.main                  # 立即执行一次
  python -m src.main --schedule       # 启动定时任务
  python -m src.main --test-crop IMG  # 测试本地图片裁剪效果
  python -m src.main --force          # 强制发送（忽略去重）
"""
import os
import sys
import argparse
import logging
from datetime import datetime
from pathlib import Path

# 项目根目录
BASE_DIR = Path(__file__).parent.parent

# 确保日志目录存在
(BASE_DIR / "logs").mkdir(exist_ok=True)

# 初始化日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    handlers=[
        logging.FileHandler(BASE_DIR / "logs" / f"run_{datetime.now().strftime('%Y%m%d')}.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger(__name__)


def _send_error_notification(config: dict, error_msg: str):
    """发送错误通知到钉钉群"""
    from src.dingtalk_sender import DingTalkSender

    dingtalk_cfg = config["dingtalk"]
    keyword = dingtalk_cfg.get("keyword", "")
    github_cfg = config.get("github", {})
    sender = DingTalkSender(
        webhook_url=dingtalk_cfg["webhook_url"],
        secret=dingtalk_cfg.get("secret", ""),
        github_config=github_cfg,
    )
    today_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    text = f"## ⚠️ 每日安全提示自动化异常\n\n**时间：** {today_str}\n\n**错误原因：** {error_msg}\n\n请及时检查处理。"
    if keyword:
        text += f"\n\n{keyword}"
    sender.send_markdown(title="自动化异常通知", text=text)


def run_once(config: dict, force: bool = False, article_url: str = None) -> bool:
    """
    执行一次完整的 获取→裁剪→发送 流程

    Args:
        config: 配置字典
        force: True = 忽略去重，强制发送（用于手动测试）
        article_url: 直接指定文章 URL（跳过自动获取）
    """
    from src.wechat_fetcher import WeChatArticleFetcher, SogouWeChatSearch
    from src.image_processor import ImageProcessor
    from src.dingtalk_sender import DingTalkSender
    from src.utils import is_already_sent_today, mark_as_sent

    wechat_cfg = config["wechat"]
    dingtalk_cfg = config["dingtalk"]
    img_cfg = config["image_processing"]
    paths_cfg = config["paths"]

    output_dir = BASE_DIR / paths_cfg["output_dir"]

    # ========== 第 1 步：获取文章 ==========
    logger.info("=" * 55)
    logger.info(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 开始执行每日安全意识提示自动化任务")
    logger.info("=" * 55)

    article = None
    error_reasons = []

    # 方案 0：直接指定文章 URL（手动模式）
    if article_url:
        logger.info(f"▶ 使用指定 URL：{article_url}")
        article = {"title": "每日信息安全意识提示", "url": article_url}
    else:
        # 方案 A：通过微信接口参数获取（需要 biz_id/uin/key）
        if wechat_cfg.get("biz_id") and wechat_cfg.get("uin") and wechat_cfg.get("key"):
            logger.info("▶ 使用方案 A：通过微信接口参数获取文章")
            fetcher = WeChatArticleFetcher(
                biz_id=wechat_cfg["biz_id"],
                uin=wechat_cfg["uin"],
                key=wechat_cfg["key"],
                cookie=wechat_cfg.get("cookie", ""),
                token=wechat_cfg.get("token", ""),
            )
            article = fetcher.find_daily_tip(keyword=wechat_cfg["article_keyword"])
            if article:
                article_url = article.get("url")
            else:
                error_reasons.append("方案A（微信接口）：未找到目标文章")
        else:
            error_reasons.append("方案A（微信接口）：biz_id/uin/key 参数未配置，已跳过")

        # 方案 B：搜狗微信搜索（备选）
        if not article_url:
            logger.info("▶ 使用方案 B：搜狗微信搜索")
            sogou = SogouWeChatSearch()
            article = sogou.get_latest_article(
                account_name=wechat_cfg["account_name"],
                keyword=wechat_cfg["article_keyword"],
            )
            if article:
                article_url = article.get("url")
            else:
                error_reasons.append("方案B（搜狗搜索）：未搜索到目标文章")

    if not article_url:
        error_msg = "未能获取到目标文章，任务终止\n\n" + "\n".join(f"- {r}" for r in error_reasons)
        logger.error(f"✗ {error_msg}")
        _send_error_notification(config, error_msg)
        return False

    logger.info(f"✓ 目标文章：{article.get('title', 'Unknown')}")
    logger.info(f"  文章 URL：{article_url}")

    # ========== 去重检查 ==========
    if not force and is_already_sent_today(article_url):
        logger.info(f"⊘ 该文章今天已发送，跳过（使用 --force 可强制重发）：{article_url}")
        return True

    # ========== 第 2 步：解析文章图片 ==========
    images = WeChatArticleFetcher.parse_article_images(article_url)

    if not images:
        logger.error("✗ 文章中没有找到图片，任务终止")
        return False

    # 取第一张图（通常是主图，即安全意识提示海报）
    main_image_url = images[0]
    logger.info(f"✓ 主图 URL：{main_image_url[:80]}...")

    # ========== 第 3 步：下载并裁剪图片 ==========
    logger.info("▶ 开始下载并裁剪图片...")
    processor = ImageProcessor(
        output_dir=str(output_dir),
        crop_bottom_ratio=img_cfg["crop_bottom_ratio"],
    )

    title = article.get("title", "每日信息安全意识提示") if article else "每日信息安全意识提示"
    cropped_path, original_path = processor.process_article_image(
        image_url=main_image_url,
        article_title=title,
    )

    if not cropped_path:
        logger.error("✗ 图片处理失败，任务终止")
        return False

    logger.info(f"✓ 原图路径：{original_path}")
    logger.info(f"✓ 裁剪图路径：{cropped_path}")

    # ========== 第 4 步：发送到钉钉群 ==========
    logger.info("▶ 开始发送到钉钉群...")
    sender = DingTalkSender(
        webhook_url=dingtalk_cfg["webhook_url"],
        secret=dingtalk_cfg.get("secret", ""),
        github_config=config.get("github", {}),
    )

    today_str = datetime.now().strftime("%Y-%m-%d")
    send_title = f"每日信息安全意识提示 - {today_str}"

    keyword = dingtalk_cfg.get("keyword", "")
    success = sender.send_daily_tip(
        image_path=cropped_path,
        title=send_title,
        content="",
        keyword=keyword,
        image_url=main_image_url,
    )

    if success:
        # 记录已发送，防止重复
        mark_as_sent(article_url)
        logger.info("✓ 任务完成：图片已成功发送到钉钉群")
    else:
        logger.error("✗ 任务失败：发送到钉钉群时出错，未记录去重状态，下次可重试")

    return success


def run_scheduler(config: dict):
    """启动定时任务调度器"""
    from apscheduler.schedulers.blocking import BlockingScheduler

    scheduler_cfg = config["scheduler"]
    scheduler = BlockingScheduler(timezone="Asia/Shanghai")

    hour = scheduler_cfg.get("cron_hour", 8)
    minute = scheduler_cfg.get("cron_minute", 0)

    scheduler.add_job(
        run_once,
        trigger="cron",
        hour=hour,
        minute=minute,
        args=[config],
        id="daily_security_tip",
        name="每日信息安全意识提示",
        misfire_grace_time=3600,  # 错过1小时内补执行
        replace_existing=True,
    )

    logger.info(f"⏰ 定时任务已启动，每天 {hour:02d}:{minute:02d}（Asia/Shanghai）执行")
    logger.info("按 Ctrl+C 停止")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("定时任务已停止")


def test_crop(image_path: str, config: dict):
    """测试本地图片裁剪效果，并显示对比信息"""
    from src.image_processor import ImageProcessor
    from PIL import Image

    img_cfg = config["image_processing"]
    output_dir = BASE_DIR / config["paths"]["output_dir"]

    processor = ImageProcessor(
        output_dir=str(output_dir),
        crop_bottom_ratio=img_cfg["crop_bottom_ratio"],
    )

    img = Image.open(image_path).convert("RGB")
    print(f"原图尺寸：{img.size}（宽×高）")

    cropped = processor.crop_copyright_bar(img)

    out_path = output_dir / f"test_crop_{datetime.now().strftime('%H%M%S')}.png"
    cropped.save(str(out_path), "PNG")

    print(f"裁剪后尺寸：{cropped.size}")
    print(f"裁掉高度：{img.size[1] - cropped.size[1]}px（{((img.size[1]-cropped.size[1])/img.size[1]*100):.1f}%）")
    print(f"裁剪结果已保存：{out_path}")
    print("请打开文件检查裁剪效果是否正确，如需调整请修改 config/settings.json 中的 crop_bottom_ratio")


def main():
    parser = argparse.ArgumentParser(
        description="每日信息安全意识提示自动化工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例：
  python -m src.main                    # 立即执行一次
  python -m src.main --force            # 强制执行（忽略去重）
  python -m src.main --schedule         # 启动定时任务（每天8:00）
  python -m src.main --test-crop img.png  # 测试图片裁剪效果
        """,
    )
    parser.add_argument("--schedule", action="store_true", help="启动定时任务模式（常驻进程）")
    parser.add_argument("--force", action="store_true", help="强制发送，忽略今日已发送检查")
    parser.add_argument("--url", type=str, metavar="URL", help="直接指定文章 URL（跳过自动获取）")
    parser.add_argument("--test-crop", type=str, metavar="IMG", help="测试本地图片裁剪效果")
    args = parser.parse_args()

    from src.utils import load_config
    config = load_config()

    if args.test_crop:
        test_crop(args.test_crop, config)
    elif args.schedule:
        run_scheduler(config)
    else:
        success = run_once(config, force=args.force, article_url=args.url)
        sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
