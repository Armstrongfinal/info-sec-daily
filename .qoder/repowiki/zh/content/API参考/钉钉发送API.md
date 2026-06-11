# 钉钉发送API

<cite>
**本文引用的文件**
- [dingtalk_sender.py](file://src/dingtalk_sender.py)
- [main.py](file://src/main.py)
- [utils.py](file://src/utils.py)
- [image_processor.py](file://src/image_processor.py)
- [wechat_fetcher.py](file://src/wechat_fetcher.py)
- [settings.example.json](file://config/settings.example.json)
- [requirements.txt](file://requirements.txt)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖分析](#依赖分析)
7. [性能考量](#性能考量)
8. [故障排除指南](#故障排除指南)
9. [结论](#结论)
10. [附录](#附录)

## 简介
本文件为“钉钉消息发送模块”的API参考文档，聚焦于DingTalkSender类及其send_daily_tip()方法，涵盖以下要点：
- send_daily_tip()方法签名、参数要求与调用方式
- webhook_url与secret参数的配置方法与安全注意事项
- 钉钉机器人Webhook加签机制、加签算法与时间戳校验
- Markdown消息格式支持、图片消息处理与错误处理策略
- 完整集成示例、常见错误码说明与故障排除指南
- 钉钉机器人API限制与最佳实践

## 项目结构
该项目围绕“每日信息安全意识提示”自动化流程构建，其中钉钉发送模块位于src/dingtalk_sender.py，被主流程src/main.py调用以完成消息发送。

```mermaid
graph TB
subgraph "应用层"
MAIN["src/main.py<br/>主流程与调度"]
UTILS["src/utils.py<br/>去重与配置加载"]
IMGPROC["src/image_processor.py<br/>图片下载与裁剪"]
WCFETCH["src/wechat_fetcher.py<br/>微信文章抓取"]
end
subgraph "消息发送层"
DTSEND["src/dingtalk_sender.py<br/>DingTalkSender 类"]
end
subgraph "配置与依赖"
CFG["config/settings.example.json<br/>配置示例"]
REQ["requirements.txt<br/>依赖声明"]
end
MAIN --> DTSEND
MAIN --> UTILS
MAIN --> IMGPROC
MAIN --> WCFETCH
DTSEND -.-> REQ
MAIN -.-> CFG
```

图表来源
- [main.py:1-274](file://src/main.py#L1-L274)
- [dingtalk_sender.py:1-153](file://src/dingtalk_sender.py#L1-L153)
- [utils.py:1-137](file://src/utils.py#L1-L137)
- [image_processor.py:1-246](file://src/image_processor.py#L1-L246)
- [wechat_fetcher.py:1-249](file://src/wechat_fetcher.py#L1-L249)
- [settings.example.json:1-31](file://config/settings.example.json#L1-L31)
- [requirements.txt:1-8](file://requirements.txt#L1-L8)

章节来源
- [main.py:1-274](file://src/main.py#L1-L274)
- [dingtalk_sender.py:1-153](file://src/dingtalk_sender.py#L1-L153)
- [settings.example.json:1-31](file://config/settings.example.json#L1-L31)
- [requirements.txt:1-8](file://requirements.txt#L1-L8)

## 核心组件
- DingTalkSender：封装钉钉机器人消息发送能力，支持文本、Markdown、图片等消息类型，并内置加签URL生成与统一发送逻辑。
- send_daily_tip()：组合发送“Markdown标题+正文”与“图片”的复合消息，内部分两次调用发送。

章节来源
- [dingtalk_sender.py:23-153](file://src/dingtalk_sender.py#L23-L153)

## 架构总览
下图展示从主流程到钉钉发送模块的消息发送链路，以及加签URL生成与HTTP请求交互。

```mermaid
sequenceDiagram
participant Main as "主流程(main.py)"
participant Sender as "DingTalkSender"
participant DingTalk as "钉钉机器人Webhook"
Main->>Sender : "构造(webhook_url, secret)"
Main->>Sender : "send_daily_tip(image_path, title, content)"
Sender->>Sender : "_get_signed_url() 生成带时间戳与签名的URL"
Sender->>DingTalk : "POST JSON 消息体"
DingTalk-->>Sender : "返回JSON响应(errcode, errmsg)"
Sender-->>Main : "布尔结果(True/False)"
```

图表来源
- [main.py:161-173](file://src/main.py#L161-L173)
- [dingtalk_sender.py:36-51](file://src/dingtalk_sender.py#L36-L51)
- [dingtalk_sender.py:131-153](file://src/dingtalk_sender.py#L131-L153)

## 详细组件分析

### DingTalkSender 类
- 职责
  - 维护webhook_url与secret
  - 生成带时间戳与签名的URL（当secret非空时）
  - 统一发送消息体，解析钉钉返回的errcode/errmsg并记录日志
  - 提供send_text、send_markdown、send_image、send_daily_tip等便捷方法

- 关键方法
  - _get_signed_url()：生成带timestamp与sign的URL
  - send_text(content, at_all)：发送文本消息
  - send_markdown(title, text, at_all)：发送Markdown消息
  - send_image(image_path, at_all)：发送图片（Base64编码，含MD5）
  - send_daily_tip(image_path, title, content)：发送“标题+正文”+“图片”的组合消息
  - _send(data)：通用发送逻辑，负责HTTP请求与错误码判断

```mermaid
classDiagram
class DingTalkSender {
+string webhook_url
+string secret
+__init__(webhook_url, secret)
+_get_signed_url() string
+send_text(content, at_all) bool
+send_markdown(title, text, at_all) bool
+send_image(image_path, at_all) bool
+send_daily_tip(image_path, title, content) bool
-_send(data) bool
}
```

图表来源
- [dingtalk_sender.py:23-153](file://src/dingtalk_sender.py#L23-L153)

章节来源
- [dingtalk_sender.py:23-153](file://src/dingtalk_sender.py#L23-L153)

### send_daily_tip() 方法详解
- 方法签名与行为
  - 输入：image_path（图片路径）、title（Markdown标题）、content（可选正文）
  - 行为：先发送Markdown标题（含日期与来源说明），再发送图片；最终返回两次发送是否都成功的布尔值
  - 内部日期格式化：使用当前日期字符串作为标题与正文的一部分

- 调用方式
  - 在主流程中由DingTalkSender实例调用，传入处理好的图片路径与标题
  - 主流程还会根据返回结果更新去重记录，避免重复发送

- 参数要求
  - image_path：必须存在且大小不超过20MB
  - title：Markdown标题，建议简洁明确
  - content：可选，追加在Markdown正文中的说明

- 错误处理
  - 若图片过大或读取失败，会记录错误并返回False
  - 若钉钉接口返回非0 errcode，会记录错误并返回False
  - 若网络异常或请求抛出异常，会记录异常并返回False

章节来源
- [dingtalk_sender.py:108-129](file://src/dingtalk_sender.py#L108-L129)
- [main.py:161-173](file://src/main.py#L161-L173)

### 配置与安全：webhook_url 与 secret
- 配置位置
  - 配置文件示例位于config/settings.example.json，包含dingtalk.webhook_url与dingtalk.secret字段
  - 运行时由主流程加载config/settings.json并传递给DingTalkSender

- webhook_url
  - 格式形如：https://oapi.dingtalk.com/robot/send?access_token=xxx
  - 由钉钉群机器人控制台生成，用于标识具体群聊

- secret
  - 当钉钉机器人安全设置选择“加签”时，需要填写该密钥
  - 若未启用加签，保持为空字符串即可

- 安全注意事项
  - secret属于敏感信息，不应硬编码在源码中
  - 建议通过环境变量或安全的配置管理服务注入
  - 避免将配置文件提交到版本控制系统

章节来源
- [settings.example.json:12-16](file://config/settings.example.json#L12-L16)
- [main.py:44-48](file://src/main.py#L44-L48)
- [main.py:161-164](file://src/main.py#L161-L164)

### 认证机制与加签算法
- 加签触发条件
  - 当secret非空时，_get_signed_url()会生成带timestamp与sign的URL
  - 当secret为空时，直接使用原始webhook_url

- 加签算法
  - 时间戳：当前Unix毫秒时间戳
  - 待签名字符串：timestamp + 换行符 + secret
  - 使用SHA256对secret进行HMAC计算，得到二进制摘要
  - 将摘要进行Base64编码，再进行URL安全编码（百分号编码）
  - 将timestamp与sign拼接到URL查询参数中

- 时间戳校验
  - 代码中生成的时间戳为毫秒级，符合钉钉要求
  - 由于签名仅基于timestamp与secret，不包含请求体，因此无需对请求体做额外校验

- 安全建议
  - secret务必保密，避免泄露
  - 若secret变更，请同步更新配置
  - 避免在日志中打印完整URL（含sign）

章节来源
- [dingtalk_sender.py:36-51](file://src/dingtalk_sender.py#L36-L51)

### 消息类型与格式
- 文本消息（send_text）
  - 支持@所有人开关
  - 结构简单，适合简短提示

- Markdown消息（send_markdown）
  - 支持标题与正文，适合富文本展示
  - 钉钉Markdown不支持图片，如需图片请改用send_image

- 图片消息（send_image）
  - 支持Base64编码与MD5校验
  - 钉钉机器人支持直接发送Base64图片，单张图片大小限制为20MB以内
  - 发送前会校验文件大小并记录错误日志

- 组合消息（send_daily_tip）
  - 先发Markdown标题+正文，再发图片
  - 适用于“图文并茂”的每日提示场景

章节来源
- [dingtalk_sender.py:53-106](file://src/dingtalk_sender.py#L53-L106)
- [dingtalk_sender.py:108-129](file://src/dingtalk_sender.py#L108-L129)

### 错误处理策略
- 统一错误处理
  - _send()方法捕获HTTP请求异常与JSON解析异常
  - 根据钉钉返回的errcode判断发送是否成功，非0则记录错误并返回False
  - 对图片发送增加文件大小与读取异常处理

- 日志记录
  - 成功与失败均有对应日志输出，便于排障
  - 错误通知也会通过钉钉Markdown发送到群内

- 去重与幂等
  - 主流程使用去重记录避免重复发送
  - 即使发送失败也不会更新去重记录，保证下次可重试

章节来源
- [dingtalk_sender.py:131-153](file://src/dingtalk_sender.py#L131-L153)
- [utils.py:86-117](file://src/utils.py#L86-L117)
- [main.py:123-127](file://src/main.py#L123-L127)
- [main.py:175-181](file://src/main.py#L175-L181)

### 集成示例
- 基本用法
  - 在主流程中构造DingTalkSender实例，传入webhook_url与secret
  - 调用send_daily_tip(image_path, title, content)完成发送
  - 根据返回值决定是否记录去重

- 示例流程（主流程）
  - 获取文章与图片
  - 裁剪图片
  - 发送到钉钉群
  - 记录去重

```mermaid
flowchart TD
Start(["开始"]) --> LoadCfg["加载配置"]
LoadCfg --> BuildSender["构造DingTalkSender"]
BuildSender --> SendDailyTip["调用 send_daily_tip()"]
SendDailyTip --> Ok{"发送成功？"}
Ok --> |是| MarkSent["记录去重"]
Ok --> |否| LogErr["记录错误并返回"]
MarkSent --> End(["结束"])
LogErr --> End
```

图表来源
- [main.py:161-173](file://src/main.py#L161-L173)
- [main.py:175-181](file://src/main.py#L175-L181)

章节来源
- [main.py:161-173](file://src/main.py#L161-L173)
- [main.py:175-181](file://src/main.py#L175-L181)

## 依赖分析
- 外部依赖
  - requests：用于HTTP请求
  - Pillow：用于图片处理（下载与裁剪）
  - APScheduler：用于定时任务
  - lxml、beautifulsoup4：用于网页解析
  - numpy（可选）：加速图片像素扫描

- 内部依赖
  - utils：去重与配置加载
  - image_processor：图片下载与裁剪
  - wechat_fetcher：微信文章抓取

```mermaid
graph LR
DT["DingTalkSender<br/>src/dingtalk_sender.py"] --> REQ["requests"]
IMG["ImageProcessor<br/>src/image_processor.py"] --> PIL["Pillow"]
IMG --> REQ
MAIN["主流程<br/>src/main.py"] --> DT
MAIN --> IMG
MAIN --> UTL["utils<br/>src/utils.py"]
MAIN --> WCF["wechat_fetcher<br/>src/wechat_fetcher.py"]
WCF --> BS4["beautifulsoup4"]
WCF --> LXML["lxml"]
MAIN --> SCH["APScheduler"]
```

图表来源
- [requirements.txt:1-8](file://requirements.txt#L1-L8)
- [dingtalk_sender.py:1-18](file://src/dingtalk_sender.py#L1-L18)
- [image_processor.py:1-246](file://src/image_processor.py#L1-L246)
- [main.py:1-274](file://src/main.py#L1-L274)
- [utils.py:1-137](file://src/utils.py#L1-L137)
- [wechat_fetcher.py:1-249](file://src/wechat_fetcher.py#L1-L249)

章节来源
- [requirements.txt:1-8](file://requirements.txt#L1-L8)
- [main.py:1-274](file://src/main.py#L1-L274)

## 性能考量
- 图片大小限制
  - 钉钉机器人图片大小限制为20MB以内，发送前会进行校验
- 请求超时
  - HTTP请求设置超时时间为30秒，避免长时间阻塞
- 去重策略
  - 采用本地JSON文件记录发送历史，清理30天前旧记录，避免文件膨胀
- 定时任务
  - 使用APScheduler在固定时间执行，避免频繁轮询

章节来源
- [dingtalk_sender.py:84-86](file://src/dingtalk_sender.py#L84-L86)
- [dingtalk_sender.py:139-140](file://src/dingtalk_sender.py#L139-L140)
- [utils.py:110-117](file://src/utils.py#L110-L117)
- [main.py:185-214](file://src/main.py#L185-L214)

## 故障排除指南
- 常见问题与排查步骤
  - Webhook地址无效或access_token错误
    - 检查webhook_url格式与access_token是否正确
    - 确认群机器人已启用并处于可用状态
  - 加签失败（sign错误）
    - 确认secret已正确配置且未被修改
    - 检查时间戳生成与URL编码是否符合钉钉规范
  - 图片发送失败
    - 检查图片路径是否存在且小于20MB
    - 查看日志中关于文件读取与Base64编码的错误信息
  - 网络异常或超时
    - 检查网络连通性与防火墙设置
    - 调整超时参数或重试策略
  - 重复发送
    - 检查去重记录文件是否被清理或损坏
    - 使用--force参数强制发送以验证流程

- 错误码说明（基于返回结构）
  - errcode为0表示成功
  - 非0表示失败，需结合errmsg定位问题
  - 常见失败原因包括：参数错误、权限不足、网络异常、频率限制等

- 日志与监控
  - 关注钉钉发送模块的日志输出
  - 如遇异常，可先在本地复现并查看详细日志

章节来源
- [dingtalk_sender.py:143-148](file://src/dingtalk_sender.py#L143-L148)
- [dingtalk_sender.py:150-152](file://src/dingtalk_sender.py#L150-L152)
- [utils.py:86-117](file://src/utils.py#L86-L117)

## 结论
DingTalkSender提供了简洁可靠的钉钉机器人消息发送能力，支持多种消息类型与加签机制。通过send_daily_tip()方法，可以方便地实现“图文并茂”的每日提示发送。结合去重与错误处理策略，整体流程具备良好的稳定性与可维护性。建议在生产环境中妥善管理secret与配置，遵循钉钉机器人API限制与最佳实践，确保消息稳定送达。

## 附录

### API定义与参数说明
- DingTalkSender.__init__(webhook_url, secret)
  - webhook_url：钉钉机器人Webhook地址（含access_token）
  - secret：加签密钥（启用“加签”时必填）

- send_daily_tip(image_path, title, content="")
  - image_path：图片路径（PNG/JPG均可，建议PNG）
  - title：Markdown标题
  - content：Markdown正文（可选）

- send_text(content, at_all=False)
  - content：文本内容
  - at_all：是否@所有人

- send_markdown(title, text, at_all=False)
  - title：Markdown标题
  - text：Markdown正文
  - at_all：是否@所有人

- send_image(image_path, at_all=False)
  - image_path：图片路径
  - at_all：是否@所有人

章节来源
- [dingtalk_sender.py:26-34](file://src/dingtalk_sender.py#L26-L34)
- [dingtalk_sender.py:53-106](file://src/dingtalk_sender.py#L53-L106)
- [dingtalk_sender.py:108-129](file://src/dingtalk_sender.py#L108-L129)

### 钉钉机器人API限制与最佳实践
- 限制
  - 图片大小≤20MB
  - 频率限制与风控策略（建议合理安排发送节奏）
- 最佳实践
  - 启用加签并妥善保管secret
  - 使用去重机制避免重复发送
  - 控制消息长度与复杂度，提升阅读体验
  - 在定时任务中预留容错与重试机制

章节来源
- [dingtalk_sender.py:84-86](file://src/dingtalk_sender.py#L84-L86)
- [utils.py:86-117](file://src/utils.py#L86-L117)