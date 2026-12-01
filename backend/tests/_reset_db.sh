#!/bin/bash
# 重置开发库到初始数据集（schema + seed + M8 演示数据）
#
# 注意：seed.sql 里全是 INSERT IGNORE（可重复执行但不覆盖），
# 回归脚本若改过数据（改名、加题、合并档案等），单纯重灌无法回到基线。
# 因此这里先清空业务表再重灌，保证每次都是干净基线。
#
# 用法：
#   bash tests/_reset_db.sh          # 硬重置（建表[如空] + 清空 + 重灌）
#   bash tests/_reset_db.sh --soft   # 软重置（只 INSERT IGNORE，不清空）
#
# 两种执行模式（自动探测）：
#   1) 本地：容器 talent-mysql 存在 → docker exec（无需本机 mysql 客户端）
#   2) CI  ：无该容器 → mysql 客户端连 TCP（MYSQL_HOST/MYSQL_PORT 可覆盖）
set -e

HERE="$(cd "$(dirname "$0")" && pwd)"
# 默认用仓库内镜像（backend/db），本地也可指回 任务/db
DB="${RESET_DB_DIR:-$HERE/../db}"
MYSQL_HOST="${MYSQL_HOST:-127.0.0.1}"
MYSQL_PORT="${MYSQL_PORT:-3307}"
MYSQL_USER="${MYSQL_USER:-talent}"
MYSQL_PASSWORD="${MYSQL_PASSWORD:-talent_dev_pwd}"
MYSQL_DB="${MYSQL_DB:-talent_db}"

[ -f "$DB/seed.sql" ] || { echo "找不到 $DB/seed.sql（可用 RESET_DB_DIR 指定目录）"; exit 1; }

MYSQL_OPTS="-u$MYSQL_USER -p$MYSQL_PASSWORD --default-character-set=utf8mb4 $MYSQL_DB"

if [ "${RESET_MODE:-auto}" = "docker" ] || { [ "${RESET_MODE:-auto}" = "auto" ] && command -v docker >/dev/null 2>&1 && docker ps --format '{{.Names}}' 2>/dev/null | grep -qx talent-mysql; }; then
  MODE="docker"
  MYSQL="docker exec talent-mysql mysql $MYSQL_OPTS"
  load_sql() {  # $1=本地文件 [$2=容器内文件名，默认取 basename]
    local name="${2:-$(basename "$1")}"
    docker cp "$1" talent-mysql:/tmp/"$name" >/dev/null
    $MYSQL -e "source /tmp/$name" 2>/dev/null
  }
else
  MODE="tcp"
  command -v mysql >/dev/null 2>&1 || { echo "既无 talent-mysql 容器也无 mysql 客户端，无法重置"; exit 1; }
  export MYSQL_PWD="$MYSQL_PASSWORD"
  MYSQL="mysql -h$MYSQL_HOST -P$MYSQL_PORT -u$MYSQL_USER --default-character-set=utf8mb4 $MYSQL_DB"
  load_sql() { $MYSQL < "$1" 2>/dev/null; }
fi

# 空库（CI 首次）先建表，否则 seed 无表可插
table_cnt=$($MYSQL -N -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='$MYSQL_DB';" 2>/dev/null || echo 0)
if [ "${table_cnt:-0}" -eq 0 ]; then
  load_sql "$DB/schema.sql"
  echo "schema loaded"
fi

if [ "$1" != "--soft" ]; then
  # 生成清空语句：关外键检查 -> DELETE 全表 -> 开外键检查
  SQL=$($MYSQL -N -e "SELECT CONCAT('DELETE FROM \`', table_name, '\`;') FROM information_schema.tables WHERE table_schema='$MYSQL_DB';" 2>/dev/null)
  $MYSQL -e "SET FOREIGN_KEY_CHECKS=0; ${SQL} SET FOREIGN_KEY_CHECKS=1;" 2>/dev/null
  echo "cleared $(echo "$SQL" | grep -c 'DELETE FROM') tables"
fi

load_sql "$DB/seed.sql"
load_sql "$DB/seed_m8_demo.sql"
$MYSQL -e "INSERT IGNORE INTO sys_role_perm (role_id, perm_id)
      SELECT r.id,p.id FROM sys_role r CROSS JOIN sys_permission p
      WHERE r.code='biz_lead' AND p.code='orch:confirm';" 2>/dev/null | tail -1

echo "reset ok ($([ "$1" = "--soft" ] && echo soft || echo hard), mode=$MODE)"
