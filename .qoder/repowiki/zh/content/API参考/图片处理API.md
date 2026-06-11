# 图片处理API

<cite>
**本文引用的文件**
- [src/image_processor.py](file://src/image_processor.py)
- [src/main.py](file://src/main.py)
- [src/utils.py](file://src/utils.py)
- [src/dingtalk_sender.py](file://src/dingtalk_sender.py)
- [src/wechat_fetcher.py](file://src/wechat_fetcher.py)
- [requirements.txt](file://requirements.txt)
- [config/settings.example.json](file://config/settings.example.json)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能考虑](#性能考虑)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录](#附录)

## 简介
本文件为“图片处理模块”的API参考文档，聚焦于 ImageProcessor 类的公共方法与处理流程，重点说明以下内容：
- 构造函数的配置项与默认值
- process_article_image() 方法的参数、处理流程与输出格式
- crop_copyright_bar() 方法的智能裁剪算法、像素扫描技术与参数调优
- 性能优化建议、内存使用与处理时间统计
- 完整使用示例与调试技巧

## 项目结构
图片处理模块位于 src/image_processor.py，是“每日信息安全意识提示”自动化系统的一部分，负责下载微信文章图片、裁剪底部版权栏并保存，随后由发送模块将处理后的图片推送到钉钉群。

```mermaid
graph TB
subgraph "应用入口"
MAIN["src/main.py<br/>主程序入口"]
end
subgraph "图片处理"
IP["src/image_processor.py<br/>ImageProcessor 类"]
end
subgraph "外部服务"
WX["src/wechat_fetcher.py<br/>微信文章抓取"]
DT["src/dingtalk_sender.py<br/>钉钉发送"]
end
subgraph "配置与工具"
CFG["config/settings.example.json<br/>配置示例"]
UT["src/utils.py<br/>去重/重试/配置加载"]
end
MAIN --> WX
MAIN --> IP
MAIN --> DT
IP --> CFG
IP --> UT
```

图表来源
- [src/main.py:54-182](file://src/main.py#L54-L182)
- [src/image_processor.py:25-246](file://src/image_processor.py#L25-L246)
- [src/wechat_fetcher.py:32-155](file://src/wechat_fetcher.py#L32-L155)
- [src/dingtalk_sender.py:23-153](file://src/dingtalk_sender.py#L23-L153)
- [config/settings.example.json:17-20](file://config/settings.example.json#L17-L20)

章节来源
- [src/main.py:1-274](file://src/main.py#L1-L274)
- [src/image_processor.py:1-246](file://src/image_processor.py#L1-L246)
- [config/settings.example.json:1-31](file://config/settings.example.json#L1-L31)

## 核心组件
- ImageProcessor：提供下载、裁剪、保存等图片处理能力，核心方法包括：
  - download_image()
  - crop_copyright_bar()
  - process_article_image()

章节来源
- [src/image_processor.py:25-246](file://src/image_processor.py#L25-L246)

## 架构总览
下图展示了从主程序到图片处理模块的调用链路，以及各模块之间的协作关系。

```mermaid
sequenceDiagram
participant M as "主程序(main.py)"
participant F as "微信抓取(wechat_fetcher.py)"
participant P as "图片处理器(image_processor.py)"
participant D as "钉钉发送(dingtalk_sender.py)"
M->>F : "获取文章并解析图片URL"
F-->>M : "返回主图URL"
M->>P : "process_article_image(image_url, article_title)"
P->>P : "download_image(image_url)"
P->>P : "crop_copyright_bar(img)"
P-->>M : "返回(裁剪图路径, 原图路径)"
M->>D : "send_daily_tip(cropped_path)"
D-->>M : "发送结果"
```

图表来源
- [src/main.py:141-150](file://src/main.py#L141-L150)
- [src/image_processor.py:188-218](file://src/image_processor.py#L188-L218)
- [src/dingtalk_sender.py:108-129](file://src/dingtalk_sender.py#L108-L129)

## 详细组件分析

### ImageProcessor 类
ImageProcessor 提供了完整的图片处理流水线，包括下载、智能裁剪版权栏、保存等步骤。其公共方法如下：

- 构造函数
  - 参数
    - output_dir: 输出目录，默认 "./output"
    - crop_bottom_ratio: 底部裁剪比例，默认 0.06（即裁掉底部 6%）
  - 作用
    - 初始化输出目录
    - 尝试导入 numpy 以启用快速像素扫描；若不可用则回退到 PIL 逐行采样
  - 推荐值
    - 默认 0.06 适用于大多数图片；若版权栏较高或较低，可通过 --test-crop 测试后再调整

- download_image(image_url, save_path=None, max_retries=3)
  - 功能：下载微信文章图片（带重试），必要时保存原图
  - 关键点
    - 使用特定 User-Agent 和 Referer（来自微信公众号）以绕过防盗链
    - 支持指数退避重试（最多重试 3 次）
    - 成功时返回 PIL.Image.Image 对象
  - 返回：PIL.Image.Image 或 None

- crop_copyright_bar(img)
  - 功能：裁剪底部版权栏
  - 策略（优先级）
    1) 像素行扫描（优先）：从底部向上扫描，找到第一个“有内容”的行，向上确认连续多行，返回该行 y+1 作为裁剪边界
       - 有 numpy：整块数组向量化计算，毫秒级
       - 无 numpy：逐行采样（每 4 行采样一次），速度仍显著提升
    2) 比例裁剪（兜底）：若扫描失败，则按 crop_bottom_ratio 裁掉底部
  - 返回：PIL.Image.Image（裁剪后的图片）

- process_article_image(image_url, article_title="daily_tip")
  - 功能：完整处理流程（下载 → 裁剪 → 保存）
  - 输出命名规则
    - 原图：YYYYMMDD_文章标题_original.png
    - 裁剪图：YYYYMMDD_文章标题_cropped.png
  - 返回：(裁剪图路径, 原图路径)，失败返回 (None, None)

- 辅助函数 download_and_crop_from_local(...)
  - 功能：对本地图片进行裁剪处理（便于手动测试）
  - 参数：local_image_path, output_dir, crop_bottom_ratio
  - 返回：裁剪后图片路径

章节来源
- [src/image_processor.py:25-246](file://src/image_processor.py#L25-L246)

#### 类关系图
```mermaid
classDiagram
class ImageProcessor {
+__init__(output_dir, crop_bottom_ratio)
+download_image(image_url, save_path, max_retries) Image.Image?
+crop_copyright_bar(img) Image.Image
+process_article_image(image_url, article_title) (str?, str?)
}
```

图表来源
- [src/image_processor.py:25-246](file://src/image_processor.py#L25-L246)

#### 处理流程序列图（process_article_image）
```mermaid
sequenceDiagram
participant Caller as "调用方"
participant Proc as "ImageProcessor"
participant Net as "网络"
participant FS as "文件系统"
Caller->>Proc : "process_article_image(url, title)"
Proc->>FS : "生成原图/裁剪图文件名"
Proc->>Net : "download_image(url)"
Net-->>Proc : "返回PIL.Image 或 None"
alt "下载成功"
Proc->>Proc : "crop_copyright_bar(img)"
Proc->>FS : "保存原图"
Proc->>FS : "保存裁剪图"
Proc-->>Caller : "(裁剪图路径, 原图路径)"
else "下载失败"
Proc-->>Caller : "(None, None)"
end
```

图表来源
- [src/image_processor.py:188-218](file://src/image_processor.py#L188-L218)
- [src/image_processor.py:45-85](file://src/image_processor.py#L45-L85)

#### 智能裁剪算法流程图（crop_copyright_bar）
```mermaid
flowchart TD
Start(["进入 crop_copyright_bar"]) --> GetSize["获取图片宽高"]
GetSize --> Detect["调用 _detect_copyright_boundary_fast(img)"]
Detect --> Found{"检测到版权栏边界？"}
Found --> |是| Crop["按边界裁剪到 y"]
Found --> |否| Fallback["按比例裁剪：y = height*(1 - ratio)"]
Crop --> Save["记录裁剪信息并返回裁剪图"]
Fallback --> Save
Save --> End(["结束"])
```

图表来源
- [src/image_processor.py:87-112](file://src/image_processor.py#L87-L112)
- [src/image_processor.py:114-186](file://src/image_processor.py#L114-L186)

#### 像素扫描算法流程图（_detect_copyright_boundary_fast）
```mermaid
flowchart TD
S(["开始扫描"]) --> ROI["仅扫描底部 20% 区域"]
ROI --> Strategy{"是否存在 numpy？"}
Strategy --> |是| NumPy["向量化计算每行均值"]
Strategy --> |否| PILSample["逐行采样每 4 行一次"]
NumPy --> FindFirst["从底部向上找到第一个均值 < 阈值的行"]
PILSample --> FindFirst
FindFirst --> Confirm["向上确认至少连续 3 行均值 < 阈值"]
Confirm --> Found{"确认成功？"}
Found --> |是| ReturnY["返回 y+1 作为裁剪边界"]
Found --> |否| NoneRet["返回 None走兜底"]
ReturnY --> E(["结束"])
NoneRet --> E
```

图表来源
- [src/image_processor.py:114-186](file://src/image_processor.py#L114-L186)

### 配置与参数说明
- 构造函数参数
  - output_dir：输出目录，默认 "./output"
  - crop_bottom_ratio：底部裁剪比例，默认 0.06
- 配置文件位置与键
  - 配置文件：config/settings.example.json
  - 键：image_processing.crop_bottom_ratio
- 推荐值
  - 默认 0.06 适用于大多数图片；若版权栏较高或较低，可通过 --test-crop 测试后再调整

章节来源
- [src/image_processor.py:28-37](file://src/image_processor.py#L28-L37)
- [config/settings.example.json:17-20](file://config/settings.example.json#L17-L20)

### 使用示例与调试技巧
- 基本使用
  - 在主程序中调用 ImageProcessor.process_article_image 即可完成下载、裁剪与保存
- 本地测试
  - 使用 --test-crop IMG 测试本地图片裁剪效果，查看裁掉的高度百分比并据此调整 crop_bottom_ratio
- 调试技巧
  - 查看日志：运行时会输出下载、裁剪、保存等关键信息
  - 若 numpy 不可用，系统会自动回退到 PIL 采样，但速度较慢；建议安装 numpy 以获得更快的像素扫描

章节来源
- [src/main.py:216-241](file://src/main.py#L216-L241)
- [src/main.py:243-269](file://src/main.py#L243-L269)
- [requirements.txt:6-7](file://requirements.txt#L6-L7)

## 依赖关系分析
- 内部依赖
  - ImageProcessor 依赖于 Pillow（PIL）进行图像处理
  - 可选依赖 numpy 以加速像素扫描
  - 日志记录使用标准库 logging
- 外部依赖
  - requests 用于网络请求
  - BeautifulSoup 用于解析网页内容（在 wechat_fetcher.py 中）
- 与其他模块的关系
  - 主程序通过 ImageProcessor 完成图片处理
  - 钉钉发送模块接收裁剪后的图片并发送到群聊

```mermaid
graph LR
IP["image_processor.py"] --> PIL["Pillow(PIL)"]
IP --> REQ["requests"]
IP --> LOG["logging"]
IP -.可选.-> NUM["numpy"]
MAIN["main.py"] --> IP
MAIN --> WX["wechat_fetcher.py"]
MAIN --> DT["dingtalk_sender.py"]
```

图表来源
- [src/image_processor.py:12-22](file://src/image_processor.py#L12-L22)
- [requirements.txt:1-7](file://requirements.txt#L1-7)
- [src/main.py:62-65](file://src/main.py#L62-L65)

章节来源
- [requirements.txt:1-8](file://requirements.txt#L1-L8)
- [src/image_processor.py:12-22](file://src/image_processor.py#L12-L22)

## 性能考虑
- 像素扫描性能
  - 有 numpy：整块数组向量化计算，毫秒级
  - 无 numpy：逐行采样（每 4 行一次），速度仍显著提升
- I/O 与内存
  - 下载图片后会将整个图像加载到内存中进行处理
  - 建议确保系统有足够的可用内存，特别是处理大图时
- 网络超时与重试
  - 下载图片设置了合理的超时与重试机制，避免因网络波动导致失败
- 时间统计
  - 日志中会记录下载与裁剪后的尺寸变化，便于评估处理耗时与效果

章节来源
- [src/image_processor.py:132-186](file://src/image_processor.py#L132-L186)
- [src/image_processor.py:62-85](file://src/image_processor.py#L62-L85)

## 故障排查指南
- 下载失败
  - 现象：多次重试后仍失败
  - 排查：检查网络连通性、Referer 是否正确、目标 URL 是否有效
  - 建议：适当增加 max_retries 或检查代理设置
- 裁剪不准确
  - 现象：版权栏未完全去除或误裁正文
  - 排查：查看日志中的裁剪边界 y 值；使用 --test-crop 测试并调整 crop_bottom_ratio
  - 建议：若 numpy 不可用，裁剪速度会下降，建议安装 numpy
- 发送失败
  - 现象：钉钉发送失败
  - 排查：检查 webhook_url 与 secret 配置；确认图片大小未超过限制
  - 建议：查看钉钉返回的 errcode/errmsg 并根据错误提示修复

章节来源
- [src/image_processor.py:62-85](file://src/image_processor.py#L62-L85)
- [src/image_processor.py:105-112](file://src/image_processor.py#L105-L112)
- [src/dingtalk_sender.py:131-152](file://src/dingtalk_sender.py#L131-L152)

## 结论
ImageProcessor 提供了稳定高效的图片处理能力，结合智能裁剪算法与可选的 numpy 加速，能够在保证精度的同时提升处理速度。通过合理的参数配置与日志输出，用户可以轻松完成从下载到发送的全链路自动化任务。

## 附录
- 配置示例
  - image_processing.crop_bottom_ratio：底部裁剪比例（默认 0.06）
- 常用命令
  - 测试本地裁剪：python -m src.main --test-crop IMG
  - 启动定时任务：python -m src.main --schedule
  - 强制发送：python -m src.main --force

章节来源
- [config/settings.example.json:17-20](file://config/settings.example.json#L17-L20)
- [src/main.py:243-269](file://src/main.py#L243-L269)