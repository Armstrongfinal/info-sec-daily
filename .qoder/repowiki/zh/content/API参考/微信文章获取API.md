# 微信文章获取API

<cite>
**本文引用的文件**
- [src/wechat_fetcher.py](file://src/wechat_fetcher.py)
- [src/main.py](file://src/main.py)
- [src/utils.py](file://src/utils.py)
- [src/image_processor.py](file://src/image_processor.py)
- [src/dingtalk_sender.py](file://src/dingtalk_sender.py)
- [config/settings.example.json](file://config/settings.example.json)
- [requirements.txt](file://requirements.txt)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖分析](#依赖分析)
7. [性能考虑](#性能考虑)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录](#附录)

## 简介
本文件为“微信文章获取模块”的API参考文档，聚焦以下核心能力：
- WeChatArticleFetcher 类的公共方法：get_article_list()、find_daily_tip()、parse_article_images() 的参数、返回值、异常处理与使用场景
- SogouWeChatSearch 类的 get_latest_article() 方法签名、参数配置与适用场景
- 各种获取策略的实现细节、错误码与重试机制
- 完整的集成示例与最佳实践

## 项目结构
该项目围绕“获取微信公众号文章→解析图片→裁剪版权栏→发送到钉钉群”的完整链路构建，核心模块如下：
- wechat_fetcher.py：微信文章抓取与解析
- main.py：主流程编排与调度
- utils.py：重试装饰器、去重记录、配置加载
- image_processor.py：图片下载、裁剪与保存
- dingtalk_sender.py：钉钉机器人消息发送
- config/settings.example.json：运行配置示例
- requirements.txt：依赖清单

```mermaid
graph TB
A["src/main.py<br/>主流程编排"] --> B["src/wechat_fetcher.py<br/>WeChatArticleFetcher/SogouWeChatSearch"]
A --> C["src/image_processor.py<br/>图片处理"]
A --> D["src/dingtalk_sender.py<br/>钉钉发送"]
A --> E["src/utils.py<br/>重试/去重/配置"]
F["config/settings.example.json<br/>配置示例"] --> A
G["requirements.txt<br/>依赖清单"] --> A
```

图表来源
- [src/main.py:1-274](file://src/main.py#L1-L274)
- [src/wechat_fetcher.py:1-249](file://src/wechat_fetcher.py#L1-L249)
- [src/image_processor.py:1-246](file://src/image_processor.py#L1-L246)
- [src/dingtalk_sender.py:1-153](file://src/dingtalk_sender.py#L1-L153)
- [src/utils.py:1-137](file://src/utils.py#L1-L137)
- [config/settings.example.json:1-31](file://config/settings.example.json#L1-L31)
- [requirements.txt:1-8](file://requirements.txt#L1-L8)

章节来源
- [src/main.py:1-274](file://src/main.py#L1-L274)
- [config/settings.example.json:1-31](file://config/settings.example.json#L1-L31)

## 核心组件
本节对关键类与方法进行深入解析，涵盖参数、返回值、异常处理与典型用法。

- WeChatArticleFetcher
  - get_article_list(offset: int = 0, count: int = 5) -> list
    - 功能：获取公众号历史文章列表
    - 参数
      - offset：偏移量，默认 0
      - count：拉取数量，默认 5
    - 返回：文章信息列表，元素为包含标题、URL、封面、发布时间、摘要等键的字典
    - 异常处理：网络/JSON解析异常时记录错误并返回空列表
    - 关键点：内部使用微信公众号后台接口，依赖 biz_id、uin、key、token 等参数
  - find_daily_tip(keyword: str = "每日信息安全意识提示") -> Optional[dict]
    - 功能：查找符合关键词的最新文章；若未找到则返回最近一篇文章
    - 参数：keyword 默认为“每日信息安全意识提示”
    - 返回：匹配文章字典或 None
    - 异常处理：内部调用 get_article_list()，异常时记录告警并返回 None
  - parse_article_images(article_url: str) -> list
    - 功能：解析文章页面，提取微信图片 URL
    - 参数：article_url 文章地址
    - 返回：图片 URL 列表
    - 异常处理：网络/解析异常时记录错误并返回空列表
    - 关键点：优先在 js_content 或 rich_media_content 容器内解析，过滤 mmbiz.qpic.cn 与 mmbiz_png 图片

- SogouWeChatSearch
  - get_latest_article(account_name: str, keyword: str) -> Optional[dict]
    - 功能：通过搜狗微信搜索获取公众号最新文章
    - 参数
      - account_name：公众号名称
      - keyword：关键词（如“每日信息安全意识提示”）
    - 返回：包含标题与 URL 的字典，或 None
    - 异常处理：网络/解析异常时记录错误并返回 None
    - 关键点：存在反爬限制，可能需要处理验证码

- WechatDownloadDB（备选方案）
  - get_latest_article(keyword: str = "每日信息安全意识提示") -> Optional[dict]
    - 功能：从本地 wechatDownload SQLite 数据库读取已下载文章
    - 参数：keyword 默认为“每日信息安全意识提示”
    - 返回：数据库记录字典或 None
    - 异常处理：数据库异常时记录错误并返回 None

章节来源
- [src/wechat_fetcher.py:32-249](file://src/wechat_fetcher.py#L32-L249)

## 架构总览
下图展示主流程如何调用各组件以完成“获取→解析→裁剪→发送”的闭环。

```mermaid
sequenceDiagram
participant Main as "主流程(main.py)"
participant Fetcher as "WeChatArticleFetcher"
participant Sogou as "SogouWeChatSearch"
participant Parser as "parse_article_images()"
participant ImgProc as "ImageProcessor"
participant Ding as "DingTalkSender"
Main->>Fetcher : "find_daily_tip(keyword)"
alt "方案A成功"
Fetcher-->>Main : "返回文章URL"
else "方案A失败"
Main->>Sogou : "get_latest_article(account_name, keyword)"
Sogou-->>Main : "返回文章URL"
end
Main->>Parser : "parse_article_images(article_url)"
Parser-->>Main : "返回图片URL列表"
Main->>ImgProc : "process_article_image(image_url, title)"
ImgProc-->>Main : "返回(裁剪图路径, 原图路径)"
Main->>Ding : "send_daily_tip(image_path, title, content)"
Ding-->>Main : "返回发送结果"
```

图表来源
- [src/main.py:54-182](file://src/main.py#L54-L182)
- [src/wechat_fetcher.py:109-154](file://src/wechat_fetcher.py#L109-L154)
- [src/image_processor.py:188-218](file://src/image_processor.py#L188-L218)
- [src/dingtalk_sender.py:108-129](file://src/dingtalk_sender.py#L108-L129)

## 详细组件分析

### WeChatArticleFetcher 类
- 角色定位：封装微信公众号文章获取与解析逻辑
- 关键属性
  - biz_id、uin、key：抓包参数，用于构造微信后台接口请求
  - cookie、token：可选参数，用于增强请求合法性
  - session：复用 HTTP 会话，设置 UA 与 Referer
- 方法详解
  - get_article_list(offset, count)
    - 请求微信后台接口，解析 JSON 并提取文章列表
    - 返回字段：title、url、cover、create_time、digest
    - 错误码：ret 非 0 时记录错误并返回空列表
  - find_daily_tip(keyword)
    - 先拉取若干文章，匹配标题包含 keyword 的文章
    - 若未命中，退回最近一篇文章
  - parse_article_images(article_url)
    - 使用 BeautifulSoup 解析 HTML，定位文章内容容器
    - 提取图片 URL，过滤微信域名图片
- 重试与异常
  - 内部捕获异常并记录日志，返回空结果以保证流程继续
  - 建议在外部结合重试装饰器使用

```mermaid
classDiagram
class WeChatArticleFetcher {
+string biz_id
+string uin
+string key
+string cookie
+string token
+get_article_list(offset : int=0, count : int=5) list
+find_daily_tip(keyword : str="每日信息安全意识提示") dict?
+parse_article_images(article_url : str) list
}
```

图表来源
- [src/wechat_fetcher.py:32-154](file://src/wechat_fetcher.py#L32-L154)

章节来源
- [src/wechat_fetcher.py:32-154](file://src/wechat_fetcher.py#L32-L154)

### SogouWeChatSearch 类
- 角色定位：提供基于搜狗微信搜索的备选获取方案
- 方法详解
  - get_latest_article(account_name, keyword)
    - 组装搜狗搜索参数，type=2（搜文章）、tsn=1（最近一天）
    - 解析搜索结果，返回第一条匹配文章的标题与 URL
- 适用场景
  - 当方案A不可用（缺少 biz_id/uin/key）时启用
  - 注意：存在反爬风险，可能需要验证码处理
- 重试与异常
  - 捕获异常并记录错误，返回 None

```mermaid
classDiagram
class SogouWeChatSearch {
+get_latest_article(account_name : str, keyword : str) dict?
}
```

图表来源
- [src/wechat_fetcher.py:161-216](file://src/wechat_fetcher.py#L161-L216)

章节来源
- [src/wechat_fetcher.py:161-216](file://src/wechat_fetcher.py#L161-L216)

### WechatDownloadDB 类（备选方案）
- 角色定位：从本地 wechatDownload SQLite 数据库读取已下载文章
- 方法详解
  - get_latest_article(keyword)
    - 查询标题包含 keyword 的最新文章
    - 返回数据库记录字典
- 适用场景
  - 本地已有文章缓存时的快速获取
- 重试与异常
  - 捕获异常并记录错误，返回 None

章节来源
- [src/wechat_fetcher.py:223-249](file://src/wechat_fetcher.py#L223-L249)

### 图片解析与处理流程
- parse_article_images(article_url)
  - 输入：文章 URL
  - 输出：图片 URL 列表
  - 处理逻辑：解析 HTML，定位内容容器，提取微信域名图片
- ImageProcessor
  - download_image(image_url, save_path=None, max_retries=3)
    - 支持带重试的图片下载，自动设置 Referer
  - crop_copyright_bar(img)
    - 双策略裁剪：优先 numpy/PIL 行扫描检测版权栏边界；失败则按比例裁剪
  - process_article_image(image_url, article_title="daily_tip")
    - 完整流程：下载→裁剪→保存，返回(裁剪图路径, 原图路径)

```mermaid
flowchart TD
Start(["开始"]) --> Parse["解析文章页面<br/>提取图片URL"]
Parse --> HasImages{"是否有图片？"}
HasImages --> |否| EndFail["返回空列表"]
HasImages --> |是| Filter["过滤微信域名图片"]
Filter --> ReturnList["返回图片URL列表"]
EndFail --> End(["结束"])
ReturnList --> End
```

图表来源
- [src/wechat_fetcher.py:122-154](file://src/wechat_fetcher.py#L122-L154)

章节来源
- [src/wechat_fetcher.py:122-154](file://src/wechat_fetcher.py#L122-L154)
- [src/image_processor.py:25-218](file://src/image_processor.py#L25-L218)

### 钉钉发送流程
- DingTalkSender.send_daily_tip(image_path, title, content="")
  - 先发送 Markdown 标题，再发送图片
  - 返回布尔值表示发送是否成功
- 错误码
  - errcode=0 表示成功；非 0 时记录错误码与错误信息

```mermaid
sequenceDiagram
participant Main as "主流程"
participant Ding as "DingTalkSender"
Main->>Ding : "send_daily_tip(image_path, title, content)"
Ding->>Ding : "发送Markdown标题"
Ding->>Ding : "发送图片(Base64)"
Ding-->>Main : "返回发送结果"
```

图表来源
- [src/dingtalk_sender.py:108-129](file://src/dingtalk_sender.py#L108-L129)

章节来源
- [src/dingtalk_sender.py:108-129](file://src/dingtalk_sender.py#L108-L129)

## 依赖分析
- 外部依赖
  - requests：HTTP 请求
  - beautifulsoup4：HTML 解析
  - lxml：BeautifulSoup 解析器（requirements 中声明）
  - Pillow：图像处理
  - APScheduler：定时任务
  - numpy：可选，加速像素扫描
- 内部模块耦合
  - main.py 依赖 wechat_fetcher、image_processor、dingtalk_sender、utils
  - utils 提供重试装饰器与去重记录，被 main.py 间接使用

```mermaid
graph TB
Main["src/main.py"] --> WF["src/wechat_fetcher.py"]
Main --> IP["src/image_processor.py"]
Main --> DS["src/dingtalk_sender.py"]
Main --> UT["src/utils.py"]
WF --> Req["requests/beautifulsoup4"]
IP --> Pillow["Pillow"]
IP --> Numpy["numpy(可选)"]
DS --> Req
UT --> Req
```

图表来源
- [src/main.py:62-65](file://src/main.py#L62-L65)
- [requirements.txt:1-8](file://requirements.txt#L1-8)

章节来源
- [requirements.txt:1-8](file://requirements.txt#L1-L8)
- [src/main.py:62-65](file://src/main.py#L62-L65)

## 性能考虑
- 图像处理
  - 优先使用 numpy 进行整块数组操作，显著提升像素扫描速度；无 numpy 时采用逐行采样策略
  - 建议安装 numpy 以获得毫秒级扫描性能
- 网络请求
  - 设置合理的超时与重试间隔，避免阻塞主流程
  - 复用 Session 与固定 UA/Referer，减少握手开销
- 去重与日志
  - 去重记录按天清理，避免文件膨胀
  - 日志级别 INFO/ERROR，便于问题定位

## 故障排查指南
- 常见错误与处理
  - 文章列表为空：检查 biz_id/uin/key/token 是否正确；确认公众号后台接口可用
  - 搜索不到文章：关键词不匹配或搜狗反爬；可尝试调整关键词或更换账号
  - 图片解析失败：文章页面结构变化；可降级到解析所有图片或人工核验
  - 图片下载失败：Referer 缺失或网络异常；增加重试与日志
  - 钉钉发送失败：Webhook 地址或加签密钥错误；检查 errcode/errmsg
- 重试机制
  - utils.retry 装饰器支持最大重试次数、初始延迟与指数退避
  - 建议对外部网络请求（下载图片、发送消息）使用该装饰器
- 去重策略
  - is_already_sent_today 与 mark_as_sent 防止同一天重复发送
  - 历史记录按 30 天清理，避免无限增长

章节来源
- [src/utils.py:27-61](file://src/utils.py#L27-L61)
- [src/utils.py:86-117](file://src/utils.py#L86-L117)
- [src/dingtalk_sender.py:131-152](file://src/dingtalk_sender.py#L131-L152)

## 结论
本模块提供了三种获取策略：微信官方接口（方案A）、搜狗搜索（方案B）与本地数据库（方案C）。WeChatArticleFetcher 提供了稳定的文章列表与图片解析能力；SogouWeChatSearch 作为备选方案应对接口不可用场景；ImageProcessor 与 DingTalkSender 完成图片处理与消息发送。通过重试与去重机制，系统具备较好的鲁棒性与可维护性。

## 附录

### API 参考速查
- WeChatArticleFetcher
  - get_article_list(offset=0, count=5) -> list
  - find_daily_tip(keyword="每日信息安全意识提示") -> Optional[dict]
  - parse_article_images(article_url) -> list
- SogouWeChatSearch
  - get_latest_article(account_name, keyword) -> Optional[dict]
- ImageProcessor
  - download_image(image_url, save_path=None, max_retries=3) -> Optional[Image]
  - crop_copyright_bar(img) -> Image
  - process_article_image(image_url, article_title="daily_tip") -> Tuple[Optional[str], Optional[str]]
- DingTalkSender
  - send_daily_tip(image_path, title, content="") -> bool

### 配置项说明
- wechat.account_name：公众号名称
- wechat.biz_id、uin、key：抓包参数（方案A）
- wechat.article_keyword：关键词（默认“每日信息安全意识提示”）
- dingtalk.webhook_url：钉钉机器人 Webhook 地址
- dingtalk.secret：加签密钥（可选）
- image_processing.crop_bottom_ratio：底部裁剪比例（默认 0.06）
- scheduler.cron_hour/cron_minute：定时任务执行时间（默认 8:00）

章节来源
- [config/settings.example.json:1-31](file://config/settings.example.json#L1-L31)