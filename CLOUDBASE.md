# CloudBase 测试版部署与迁移

测试地址：<https://zhuyixin-memory-web-test-363490-8-1379696668.sh.run.tcloudbase.com/>。

源数据为 `backup-2026-12-07` 的三份数据备份。17 张业务表已导入 CloudBase PostgreSQL；媒体单独上传到公开读取的 `zhuyixin-media` 桶。媒体清单是 3592 个文件、3,706,314,480 字节。部署完成后仍须核对云端文件数与总字节数，才算完成媒体迁移。

云托管服务名为 `zhuyixin-memory-web-test`。容器通过 `Dockerfile` 构建，监听 `PORT`，健康检查 `/health`。运行环境变量：`APP_ENV=production`、`SESSION_SECRET`、`CLOUDBASE_ENV_ID`、`CLOUDBASE_API_KEY`、`ADMIN_EMAIL`。服务密钥只保存在云托管环境变量中，不提交到 GitHub。

后台登录使用 CloudBase 邮箱验证码，管理员邮箱以 `ADMIN_EMAIL` 白名单限制。腾讯云控制台主账号与网站用户身份分开；控制台账号 ID 不能直接当作网站管理员用户 ID。

数据库结构与服务端函数位于 `cloudbase/migrations/`。本地迁移脚本位于 `scripts/`，运行前需设置目标环境 ID；服务 API Key 通过终端隐藏输入。`scripts/import_cloudbase_pg.py` 可以从中断处继续，媒体上传脚本会跳过云端已有且大小相同的文件。保留原始 ZIP 和 SQLite 文件，直到数据库、媒体与后台操作都核验完成。

原备份存在 30 条缺失父记录的媒体关联（29 条微博媒体、1 条相册图片）。迁移保留这些记录，并在两处关联上不建立外键；正常页面的关联查询不会显示孤立记录。

