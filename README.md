# 朱怡欣舞台合集

一个可部署到云服务器的朱怡欣资料档案网站。首页可以进入舞台合集或口袋消息合集；舞台页按年份浏览记录，消息页浏览大房间全部消息，并可以按日期查看图片/视频。管理员从页面底部入口登录后，可以导入 Excel 和 JSONL。

## 本地运行

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --reload
```

## 猪国科举考试

首页的“猪国科举考试”进入 `/exam`；原有管理员账号登录后，从 `/admin` 进入“问卷管理”创建、编辑、发布问卷，或进入“答卷记录”查看匿名编号、分数、开始/结束时间、用时、对错题详情以及 IP/地区。题目支持单选、多选、完全一致的填空；题干可上传图片、音频、视频，解析可选填并可附图片。每道题和问卷设置分别保存，不需要另存整张问卷。只有完成答题并看到成绩才写入答卷记录。

旧版问卷的 30 道题、72 份答卷和 13 个媒体文件已迁入 `data/quiz.sqlite`、`data/quiz-media/`。这两个位置在项目的 `data/` 目录下，部署或迁移服务器时必须连同其他数据文件一并复制并备份；只复制代码会丢失题目和答卷。新站无需单独安装 Node.js 或启动第二个服务，运行本网站的 Python 命令即可。若更换域名/代理，页面仍使用相对链接。

直接访问时，答卷记录请求的客户端 IP。只有在确认请求全部经过 Cloudflare 且应用端口不直接对外开放时，才设置 `TRUST_CLOUDFLARE_HEADERS=1`；普通反向代理的可信转发可设置 `TRUST_PROXY_HEADERS=1`。未确认代理可信时不要打开这两个开关，否则请求头可伪造 IP。IP 地理位置是尽力查询，查不到时只保留 IP。

## 大房间消息 JSONL

后台的“导入大房间消息 JSONL”用于导入频道 `1279521` 的完整消息记录。导入成功后会替换当前大房间消息归档；如果 JSONL 存在坏行、重复消息 key 或缺少必要字段，导入会失败并保留旧归档。

消息页展示房间内所有发送者的消息。`图片/视频` 页面同时展示图片和视频，视频卡片带有 `▶` 播放提示。当前导出文件中朱怡欣消息实际使用的 `sender.userId` 是 `530452`，但第一期不按发送者隐藏普通消息。直播消息只显示占位卡片，暂不跳转直播渠道。

媒体使用 JSONL 中的外部 `http/https` 地址直接加载，网站不会自动下载或永久保存媒体。地址失效时页面会显示加载失败提示。

第一期只接入大房间 `1279521`。小房间 `24515139` 暂不启用，等有稳定的历史导出数据后再接入。

## 补齐 2022 年起的 msg48 历史

牙牙 msg 的导出最早只能到 2025 年底；要补齐更早的大房间历史，可在本机手动运行下面的工具。它使用 msg48 的公开检索接口，只抓“小偶像”发送的所有消息类型；她回复粉丝的消息会保留，但普通粉丝独立发言不会抓取。工具不会自动联网或定时运行，只有你执行 `fetch` 时才会开始请求。

先列出可确认的来源房间（默认成员 ID 是朱怡欣当前导出中使用的 `530452`）：

```powershell
.venv\Scripts\python tools\fetch_msg48_history.py discover
```

抓取大房间历史。大房间默认使用已验证的 msg48 来源 ID `1099633`，时间默认为 `2022-07-18` 到 `2025-12-31`。中断后用完全相同的命令再次执行，会从检查点继续；检查点和输出文件请保留在原处。

```powershell
.venv\Scripts\python tools\fetch_msg48_history.py fetch --scope large --output data\msg48-large-history.jsonl
```

如发现小房间，先从 `discover` 输出中人工确认来源 ID，再单独抓取，绝不要和大房间混用同一个输出或检查点：

```powershell
.venv\Scripts\python tools\fetch_msg48_history.py fetch --scope small --source-room-id 这里替换为确认后的ID --output data\msg48-small-history.jsonl
```

抓完大房间历史后，将它和牙牙导出的 JSONL 合并；后列出的牙牙文件在重复消息时优先保留。合并程序会先检查全部输入，若有坏行不会覆盖已有合并结果。

```powershell
.venv\Scripts\python tools\fetch_msg48_history.py merge --input data\msg48-large-history.jsonl --input "C:\路径\GNZ48-朱怡欣-1279521.jsonl" --output data\large-room-combined.jsonl
```

最后在网站后台把 `large-room-combined.jsonl` 作为“大房间消息 JSONL”导入。小房间文件暂不导入主站，等后续单独做小房间页面时再接入。

```

## Excel 格式

表头使用：`日期`、`队伍`、`公演名称`、`曲目名称`；`备注` 和 `主链接` 为可选列。一个 Excel 文件可以按年份放在多个工作表中，导入时会自动读取全部工作表。日期、队伍和公演名称任一项为空时，会继承上一条记录中对应的内容；曲目名称可以留空，用于记录“参加了公演但没有单独舞台”的情况。后台日期支持直接输入 `YYYYMMDD`，例如 `20200101`。

导入成功后会替换当前数据库中的舞台记录。建议正式导入前保留一份原始 Excel 备份。


## 测试

```powershell
.venv\Scripts\python -m pytest -q
```
