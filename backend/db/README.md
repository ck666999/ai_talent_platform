# CI 用数据库脚本镜像

此目录是 `AI0824笔记/任务/db/` 下三个脚本的**只读镜像**，供 GitHub Actions
在 checkout 后初始化数据库使用（仓库外文件 CI 拿不到）。

**规范来源仍是 `任务/db/`**：修改 schema/seed 请先改那边，再同步到本目录。
CI 里跑的 pytest（tests/unit/test_db_services.py）依赖这里的 schema + seed。
