# 自动化方案 Prompt
# 将此文档完整复制后，直接粘贴给 Trae / Qoder / Codex 即可让其自动编写程序

---

## 需求描述

### 背景
每天需要从微信公众号「汇哲」读取其发布的「每日信息安全意识提示」文章。文章内容为一张信息安全宣传海报图片（蓝绿色卡通风格，包含标题"每日提示"、日期、主插画、安全提示文字和一个卡通机器人形象）。

**重要：** 图片底部有一行版权信息 `Copyright © 汇哲科技`，需要在发送前将这部分裁剪掉（约占图片底部 5-8% 的高度区域）。

裁剪后的图片需要发送到钉钉群。

---

## 完整需求规格

### 功能模块

#### 模块一：微信公众号文章获取
**工具依赖：** [xiaoguyu/wechatDownload](https://github.com/xiaoguyu/wechatDownload)（GitHub）

**wechatDownload 说明：**
- 这是一个基于 Electron + TypeScript 的 GUI 工具，通过本地 HTTP 代理拦截微信客户端请求
- 获取公众号文章需要三个关键参数：`_biz`（公众号ID）、`uin`（微信用户ID）、`key`（会话密钥）
- 这三个参数通过代理抓包自动获取

**采集方案（优先级顺序）：**

1. **方案 A（推荐）：通过 wechatDownload 抓包参数 + 微信接口**
   - 安装 wechatDownload，安装证书，在微信电脑版打开目标公众号任意一篇文章
   - 工具会自动抓取 `_biz`、`uin`、`key` 参数
   - 从工具日志或数据库中提取这三个参数，填入 `config/settings.json`
   - 程序调用微信接口 `https://mp.weixin.qq.com/mp/getmasssendmsg` 获取历史文章列表
   - 按关键词 `每日信息安全意识提示` 筛选最新文章
   - 解析文章页面 HTML，提取 `<div id="js_content">` 内所有 `mmbiz.qpic.cn` 图片 URL

2. **方案 B（备选）：搜狗微信搜索**
   - 使用 `https://weixin.sogou.com/weixin` 搜索 `汇哲 每日信息安全意识提示`
   - 限制时间为最近一天
   - 解析搜索结果获取文章链接
   - 注意：可能触发验证码，需加入重试和代理机制

3. **方案 C（本地）：wechatDownload 数据库读取**
   - 若已通过 wechatDownload 批量下载文章到本地 SQLite 数据库
   - 直接从数据库查询最新的文章记录，读取已保存的图片

**文章解析要求：**
- 微信文章页面使用 `<div id="js_content">` 包裹正文内容
- 图片标签使用 `data-src` 属性存储真实 URL（非标准 `src`）
- 图片 URL 格式：`https://mmbiz.qpic.cn/mmbiz_{type}/{hash}...`
- 下载图片时需要携带 `Referer: https://mp.weixin.qq.com/` 请求头

---

#### 模块二：图片裁剪处理
**依赖库：** `Pillow`（PIL）

**裁剪规则：**
- 原图底部有 `Copyright © 汇哲科技` 版权信息栏，需要裁掉
- 版权栏特征：白色/浅色背景，灰色小字，位于图片最底部
- 版权栏高度约占图片总高度的 5-8%
- 默认裁剪比例配置在 `config/settings.json` 的 `image_processing.crop_bottom_ratio`，默认 0.06（6%）

**裁剪逻辑（双策略）：**
1. **颜色检测（优先）：** 从图片底部向上逐行扫描，找到第一个 RGB 均值 < 220 的像素行（即有内容的行），以此为边界裁剪。需要向上确认连续3行以上有内容（防止误判噪声）。
2. **比例裁剪（兜底）：** 若颜色检测失败，按配置的比例直接裁剪底部。

**输出：**
- 保存原图到 `output/YYYYMMDD_标题_original.png`
- 保存裁剪图到 `output/YYYYMMDD_标题_cropped.png`

---

#### 模块三：钉钉机器人发送
**依赖库：** `requests`

**钉钉机器人配置：**
- Webhook URL 格式：`https://oapi.dingtalk.com/robot/send?access_token=YOUR_TOKEN`
- 安全方式支持：加签（HMAC-SHA256）
- 在 `config/settings.json` 的 `dingtalk.webhook_url` 和 `dingtalk.secret` 填写

**发送内容：**
1. 先发一条 Markdown 消息，标题 `每日信息安全意识提示 - YYYY-MM-DD`，正文含来源说明
2. 再发送裁剪后的图片（Base64 编码，图片限制 20MB）

**加签实现：**
```python
import time, hmac, hashlib, base64, urllib.parse

timestamp = str(round(time.time() * 1000))
string_to_sign = f"{timestamp}\n{secret}"
hmac_code = hmac.new(secret.encode(), string_to_sign.encode(), digestmod=hashlib.sha256).digest()
sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
url = f"{webhook_url}&timestamp={timestamp}&sign={sign}"
```

---

#### 模块四：定时调度
**依赖库：** `APScheduler`

- 默认每天 08:00 执行（公众号通常在早上发布）
- 支持 cron 表达式配置，可调整执行时间
- 配置项在 `config/settings.json` 的 `scheduler.cron_hour` 和 `scheduler.cron_minute`
- 支持 `misfire_grace_time=3600`（错过执行时间后1小时内补执行）

---

### 项目目录结构

```
info_sec_daily/
├── config/
│   └── settings.json          # 配置文件（微信参数、钉钉webhook、裁剪比例、定时时间）
├── src/
│   ├── __init__.py
│   ├── main.py                # 主入口（支持 --schedule / --test-crop 参数）
│   ├── wechat_fetcher.py      # 微信文章获取模块
│   ├── image_processor.py     # 图片下载+裁剪模块
│   └── dingtalk_sender.py     # 钉钉机器人发送模块
├── output/                    # 输出图片目录
├── logs/                      # 日志目录
└── requirements.txt           # Python依赖
```

---

### 配置文件 `config/settings.json` 说明

```json
{
  "wechat": {
    "account_name": "汇哲",
    "biz_id": "MzA3MjU0NDk3Ng==",
    "uin": "你的uin",
    "key": "你的key",
    "article_keyword": "每日信息安全意识提示",
    "cookie": "",
    "token": ""
  },
  "dingtalk": {
    "webhook_url": "https://oapi.dingtalk.com/robot/send?access_token=YOUR_TOKEN",
    "secret": "SEC你的加签密钥"
  },
  "image_processing": {
    "crop_bottom_ratio": 0.06
  },
  "scheduler": {
    "cron_hour": 8,
    "cron_minute": 0
  }
}
```

---

### 运行命令

```bash
# 安装依赖
pip install -r requirements.txt

# 立即执行一次（测试）
python -m src.main

# 启动定时任务（常驻进程）
python -m src.main --schedule

# 测试本地图片裁剪效果
python -m src.main --test-crop ./test_image.png
```

---

### 注意事项

1. **微信接口频率限制**：`uin/key` 参数有时效性，通常几小时内有效，需要定期通过 wechatDownload 刷新
2. **搜狗搜索反爬**：方案 B 可能触发滑块验证码，建议配置代理池或使用付费验证码识别服务
3. **钉钉图片大小限制**：单张图片最大 20MB，超大会返回错误
4. **图片裁剪校准**：首次使用建议先用 `--test-crop` 测试裁剪效果，根据实际图片调整 `crop_bottom_ratio`
5. **日志排查**：运行日志保存在 `logs/run_YYYYMMDD.log`，出错时优先查看日志

---

### 参考截图说明

- **截图1（截取后的效果图）**：裁剪掉了底部版权栏，内容完整保留到卡通机器人形象下方
- **截图2（需要裁掉的部分）**：红色矩形框标注了底部的 `Copyright © 汇哲科技` 区域，这是需要移除的部分
- **截图3（完整原图）**：展示完整文章图片，底部可见版权信息

---

### 关键技术细节

**微信文章 HTML 结构：**
```html
<div id="js_content" style="visibility: visible;">
  <section>
    <img data-src="https://mmbiz.qpic.cn/mmbiz_png/xxx" />
    <!-- 可能有多个 section/img -->
  </section>
</div>
```

**图片下载请求头：**
```
GET /mmbiz_png/xxx HTTP/1.1
Referer: https://mp.weixin.qq.com/
User-Agent: Mozilla/5.0 ...
```

**钉钉图片消息体：**
```json
{
  "msgtype": "image",
  "image": {
    "base64": "iVBORw0KGgo...(Base64编码)...",
    "md5": "d41d8cd98f00b204e9800998ecf8427e"
  }
}
```

---

## 使用步骤（给非技术用户的说明）

1. 将此 Prompt 完整复制，粘贴到 Trae / Qoder / Codex 的对话框
2. AI 会根据此规格自动生成完整的 Python 项目代码
3. 按照 `config/settings.json` 中的注释，填入你的钉钉 Webhook 地址和加签密钥
4. 使用 wechatDownload 工具获取微信参数（`_biz`/`uin`/`key`），填入配置
5. 运行 `python -m src.main` 测试一次，确认图片裁剪效果
6. 运行 `python -m src.main --schedule` 启动每日定时任务
