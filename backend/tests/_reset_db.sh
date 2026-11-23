#!/bin/bash
# 重置开发库到初始数据集（seed.sql + M8 演示数据）
#
# 注意：seed.sql 里全是 INSERT IGNORE（可重复执行但不覆盖），
# 回归脚本若改过数据（改名、加题、合并档案等），单纯重灌无法回到基线。
# 因此这里先清空业务表再重灌，保证每次都是干净基线。
#
# 用法：
#   bash tests/_reset_db.sh          # 硬重置（清空 + 重灌）
#   bash tests/_reset_db.sh --soft   # 软重置（只 INSERT IGNORE，不清空）
set -e

DB="D:/ck666999/ck666_999/AI0824笔记/任务/db"
MYSQL="docker exec talent-mysql mysql -utalent -ptalent_dev_pwd --default-character-set=utf8mb4 talent_db"

docker cp "$DB/seed.sql" talent-mysql:/tmp/seed.sql >/dev/null
docker cp "$DB/seed_m8_demo.sql" talent-mysql:/tmp/seed_m8.sql >/dev/null

if [ "$1" != "--soft" ]; then
  # 生成清空语句：关外键检查 -> DELETE 全表 -> 开外键检查
  SQL=$($MYSQL -N -e "SELECT CONCAT('DELETE FROM \`', table_name, '\`;') FROM information_schema.tables WHERE table_schema='talent_db';" 2>/dev/null)
  $MYSQL -e "SET FOREIGN_KEY_CHECKS=0; ${SQL} SET FOREIGN_KEY_CHECKS=1;" 2>/dev/null
  echo "cleared $(echo "$SQL" | grep -c 'DELETE FROM') tables"
fi

$MYSQL -e "source /tmp/seed.sql; source /tmp/seed_m8.sql;
      INSERT IGNORE INTO sys_role_perm (role_id, perm_id)
      SELECT r.id,p.id FROM sys_role r CROSS JOIN sys_permission p
      WHERE r.code='biz_lead' AND p.code='orch:confirm';" 2>/dev/null | tail -1

echo "reset ok ($([ "$1" = "--soft" ] && echo soft || echo hard))"
