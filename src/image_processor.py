"""
图片处理模块
功能：
1. 下载图片（带重试）
2. 裁剪图片底部版权栏（"Copyright © 汇哲科技" 区域）
3. 保存处理后的图片

裁剪策略（双策略，按优先级）：
1. 像素行扫描：从底部向上找内容边界（快速 numpy 实现）
2. 比例裁剪：直接裁掉底部 N%（兜底方案）
"""
import os
import io
import logging
import re
from datetime import datetime
from typing import Optional, Tuple

import requests
from PIL import Image

logger = logging.getLogger(__name__)


class ImageProcessor:
    """图片下载与裁剪处理器"""

    def __init__(self, output_dir: str = "./output", crop_bottom_ratio: float = 0.06):
        """
        Args:
            output_dir: 图片保存目录
            crop_bottom_ratio: 底部裁剪比例（0.06 = 裁掉底部 6%）
                根据实际图片调整，版权栏通常占底部 5-8%
        """
        self.output_dir = output_dir
        self.crop_bottom_ratio = crop_bottom_ratio
        os.makedirs(output_dir, exist_ok=True)
        # 尝试导入 numpy 用于快速像素扫描
        try:
            import numpy as np
            self._has_numpy = True
        except ImportError:
            self._has_numpy = False

    def download_image(self, image_url: str, save_path: Optional[str] = None,
                       max_retries: int = 3) -> Optional[Image.Image]:
        """
        下载微信文章图片（带重试）
        微信图片需要带 Referer 才能正常下载

        Args:
            image_url: 图片 URL
            save_path: 保存路径（可选，用于同时保存原图）
            max_retries: 最大重试次数
        """
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Referer": "https://mp.weixin.qq.com/",
        }
        last_error = None
        for attempt in range(1, max_retries + 1):
            try:
                resp = requests.get(image_url, headers=headers, timeout=60)
                resp.raise_for_status()

                img = Image.open(io.BytesIO(resp.content)).convert("RGB")

                if save_path:
                    img.save(save_path, "PNG")
                    logger.info(f"图片已保存：{save_path}")

                logger.info(f"图片下载成功（第 {attempt} 次），尺寸：{img.size}")
                return img

            except Exception as e:
                last_error = e
                if attempt < max_retries:
                    import time
                    wait = attempt * 5
                    logger.warning(f"下载图片失败（第 {attempt} 次），{wait}s 后重试：{e}")
                    time.sleep(wait)

        logger.error(f"下载图片失败，已重试 {max_retries} 次：{last_error}")
        return None

    def crop_copyright_bar(self, img: Image.Image) -> Image.Image:
        """
        裁剪底部版权栏

        原始图片底部有 "Copyright © 汇哲科技" 的版权信息栏，
        需要裁剪掉这部分内容，保留上方所有内容。

        裁剪策略（按优先级）：
        1. 像素行扫描：从底部向上找到最后一个"有内容"的行，以此为裁剪边界
           - 有 numpy 时：整块数组操作，毫秒级
           - 无 numpy 时：逐行采样（每 5 行采样一次，速度提升 5 倍）
        2. 比例裁剪：若扫描失败，按 crop_bottom_ratio 裁掉底部
        """
        width, height = img.size

        # 策略 1：像素行扫描检测版权栏边界
        crop_y = self._detect_copyright_boundary_fast(img)

        if crop_y is None or crop_y >= height - 5:
            # 策略 2：按比例裁剪（扫描未检测到或检测到边界在图片最底部）
            crop_y = int(height * (1 - self.crop_bottom_ratio))
            logger.info(f"[兜底] 使用比例裁剪，裁掉底部 {self.crop_bottom_ratio*100:.1f}%")

        cropped = img.crop((0, 0, width, crop_y))
        logger.info(f"裁剪完成：{img.size} → {cropped.size}（裁掉 {height - crop_y}px）")
        return cropped

    def _detect_copyright_boundary_fast(self, img: Image.Image) -> Optional[int]:
        """
        快速检测版权栏边界（优先使用 numpy，回退 PIL 采样）

        原理：
        - 版权栏区域特征：接近纯白/浅色背景（RGB 均值 > 220）
        - 从图片底部向上逐行扫描，找到第一个 RGB 均值 < 220 的行
        - 向上确认连续 3 行都有内容（防止噪声误判）
        - 返回该行 y+1 作为裁剪边界

        Returns:
            裁剪 y 坐标（保留 [0, y) 范围），无法检测返回 None
        """
        width, height = img.size
        # 只扫描图片底部 20% 区域，避免误判正文内容
        scan_start_y = int(height * 0.80)
        threshold = 220  # 背景亮度阈值，低于此值视为"有内容"

        if self._has_numpy:
            return self._detect_with_numpy(img, scan_start_y, threshold)
        else:
            return self._detect_with_pil_sample(img, scan_start_y, threshold)

    def _detect_with_numpy(self, img: Image.Image, scan_start_y: int, threshold: int) -> Optional[int]:
        """使用 numpy 进行快速批量像素扫描"""
        import numpy as np

        # 将整张图转为 numpy 数组，只取扫描区域
        arr = np.array(img)  # shape: (H, W, 3)
        scan_region = arr[scan_start_y:, :, :]  # 底部 20%

        # 计算每行的 RGB 均值（向量化操作，极快）
        row_means = scan_region.mean(axis=(1, 2))  # shape: (scan_height,)

        # 从底部向上找第一个均值 < threshold 的行
        scan_height = len(row_means)
        for i in range(scan_height - 1, -1, -1):
            if row_means[i] < threshold:
                # 向上确认连续 3 行有内容
                confirm_count = 0
                for j in range(i, max(i - 5, -1), -1):
                    if row_means[j] < threshold:
                        confirm_count += 1
                if confirm_count >= 3:
                    actual_y = scan_start_y + i + 1
                    logger.info(f"[numpy] 检测到版权栏边界：y={actual_y}（图片高度 {img.size[1]}）")
                    return actual_y

        return None

    def _detect_with_pil_sample(self, img: Image.Image, scan_start_y: int, threshold: int) -> Optional[int]:
        """PIL 逐行采样扫描（无 numpy 时回退，每 4 行采样一次提速）"""
        width, height = img.size
        step = 4  # 每隔 4 行采样一次，大幅提升速度

        for y in range(height - 1, scan_start_y, -step):
            # 取一行的所有像素
            row_pixels = list(img.crop((0, y, width, y + 1)).getdata())
            avg = sum(sum(p) for p in row_pixels) / (len(row_pixels) * 3)

            if avg < threshold:
                # 向上确认连续 3 个采样点有内容
                confirm = 0
                for cy in range(y, max(y - step * 5, scan_start_y), -step):
                    row2 = list(img.crop((0, cy, width, cy + 1)).getdata())
                    avg2 = sum(sum(p) for p in row2) / (len(row2) * 3)
                    if avg2 < threshold:
                        confirm += 1
                if confirm >= 3:
                    logger.info(f"[PIL采样] 检测到版权栏边界：y={y+1}（图片高度 {height}）")
                    return y + 1

        return None

    def erase_copyright_text(self, img: Image.Image) -> Image.Image:
        """
        擦除图片底部的 "Copyright©汇哲科技" 版权文字
        通过检测底部白色小标签区域，用周围背景色覆盖
        """
        import numpy as np
        arr = np.array(img)
        height, width = arr.shape[:2]

        # 扫描底部 15% 区域，找白色/浅色矩形标签
        scan_region = arr[int(height * 0.85):, :, :]
        scan_h = scan_region.shape[0]

        # 计算每行的白色像素占比（RGB 均值 > 200 视为白色）
        row_white_ratio = (scan_region.mean(axis=2) > 200).mean(axis=1)

        # 从底部向上找连续的白色行（标签区域）
        label_rows = []
        for i in range(scan_h - 1, -1, -1):
            if row_white_ratio[i] > 0.3:  # 该行超过 30% 是白色
                label_rows.append(i)
            elif label_rows and len(label_rows) > 3:
                break  # 连续白色行结束
            elif label_rows:
                label_rows = []  # 重置

        if label_rows:
            label_top = min(label_rows) + int(height * 0.85)
            label_bottom = max(label_rows) + int(height * 0.85) + 2

            # 找标签的左右边界（在标签行中找白色像素的范围）
            label_region = arr[label_top:label_bottom, :, :]
            col_white = (label_region.mean(axis=2) > 200).mean(axis=0)
            white_cols = np.where(col_white > 0.5)[0]
            if len(white_cols) > 0:
                label_left = max(0, white_cols[0] - 5)
                label_right = min(width, white_cols[-1] + 5)

                # 用标签上方的背景色填充（上下各多扩 3px 确保完全覆盖）
                if label_top > 5:
                    bg_y = max(0, label_top - 5)
                    bg_color = arr[bg_y, (label_left + label_right) // 2]
                    erase_top = max(0, label_top - 3)
                    erase_bottom = min(height, label_bottom + 3)
                    arr[erase_top:erase_bottom, label_left:label_right] = bg_color
                    logger.info(f"版权文字已擦除：区域 [{label_left}:{label_right}, {label_top}:{label_bottom}]")

        return Image.fromarray(arr)

    def process_article_image(
        self,
        image_url: str,
        article_title: str = "daily_tip"
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        完整处理流程：下载 → 擦除版权文字 → 保存

        Returns:
            (cropped_path, original_path) 处理图和原图路径，失败返回 (None, None)
        """
        today_str = datetime.now().strftime("%Y%m%d")
        safe_title = re.sub(r'[\\/*?:"<>|]', "", article_title)[:30] or "article"

        original_filename = f"{today_str}_{safe_title}_original.png"
        cropped_filename = f"{today_str}_{safe_title}_cropped.png"

        original_path = os.path.join(self.output_dir, original_filename)
        cropped_path = os.path.join(self.output_dir, cropped_filename)

        # 1. 下载原图
        img = self.download_image(image_url, save_path=original_path)
        if img is None:
            return None, None

        # 2. 擦除版权文字
        processed_img = self.erase_copyright_text(img)
        # 保存为 JPEG 以减小体积（钉钉发送需要）
        processed_img.save(cropped_path, "JPEG", quality=90)
        logger.info(f"处理图已保存：{cropped_path}")

        return cropped_path, original_path


def download_and_crop_from_local(
    local_image_path: str,
    output_dir: str = "./output",
    crop_bottom_ratio: float = 0.06
) -> str:
    """
    对本地已有图片进行裁剪处理（用于手动测试）

    Args:
        local_image_path: 本地图片路径
        output_dir: 输出目录
        crop_bottom_ratio: 底部裁剪比例

    Returns:
        裁剪后图片路径
    """
    processor = ImageProcessor(output_dir=output_dir, crop_bottom_ratio=crop_bottom_ratio)
    img = Image.open(local_image_path).convert("RGB")
    cropped = processor.crop_copyright_bar(img)

    base, ext = os.path.splitext(local_image_path)
    output_path = f"{base}_cropped{ext}"
    cropped.save(output_path, "PNG")
    logger.info(f"本地图片裁剪完成：{output_path}")
    return output_path
