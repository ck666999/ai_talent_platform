#!/bin/bash
# 全量回归串跑
#
# 关键点：每个模块的断言都假设「干净基线」（m2 假设 9 档案、m5 假设 17 题、
# m6/m8 假设 2 岗位）。串在同一条数据链上跑会互相污染，所以每个模块跑前
# 都重置一次基线，模块之间不共享副作用。
cd "$(dirname "$0")/.." || exit 1
PY="${PY:-D:/anaconda/python.exe}"   # 本地默认 anaconda（requests/pymysql 在此）；CI 里 export PY=python
PASS_LIST=""; FAIL_LIST=""

run() {
  name="$1"; file="$2"
  echo ""
  echo "================ $name ================"
  bash tests/_reset_db.sh >/dev/null 2>&1
  out=$($PY "tests/$file" 2>&1)
  echo "$out" > "/tmp/reg_$name.log"

  # 兼容各脚本的汇总格式：PASS n / FAIL m、通过 n 项，失败 m 项、PASS n/总 m
  summary=$(echo "$out" | grep -oE "PASS [0-9]+ / FAIL [0-9]+|通过 [0-9]+ 项，失败 [0-9]+ 项|PASS [0-9]+/[0-9]+" | tail -1)
  echo ">>> $name 汇总: ${summary:-未识别（见 /tmp/reg_$name.log）}"

  # 失败判定：任一格式下失败数 > 0，或出现 FAIL 行，或脚本异常退出
  if echo "$out" | grep -qE "FAIL [1-9]|失败 [1-9]|^FAIL |Traceback|基线被改动"; then
    FAIL_LIST="$FAIL_LIST $name"
    echo "--- 失败详情 ---"
    echo "$out" | grep -E "^FAIL |Traceback|基线被改动" | head -10
  else
    PASS_LIST="$PASS_LIST $name"
  fi
}

run m2 m2_api_regression.py
# M1 审批流：申请→待办→审批生效→驳回/撤销（自带清理，可重复执行）
run m1auth m1_auth_regression.py
# H5 链路：invite 造链接 → upload 走解析管线 → 幂等重试（各自自带前置，互不依赖）
run invite invite_api_check.py
run h5 h5_upload_check.py
run h5idem h5_upload_idempotent_check.py
run m5 m5_api_regression.py
run m6 m6_api_regression.py
run orch orch_api_regression.py
run m8 m8_api_regression.py
run kb kb_api_regression.py
run bi bi_api_regression.py
run system system_api_regression.py
run audit audit_check.py
# 候选人审计主体（user_id 不串号）+ 一次性链接提示
run candaudit candidate_audit_check.py

echo ""
echo "================== 最终汇总 =================="
echo "通过:$PASS_LIST"
echo "失败:$FAIL_LIST"

# CI 依赖退出码判定；本地交互式调用也会明显看到 FAILED
if [ -n "$FAIL_LIST" ]; then
  echo "FAILED"
  exit 1
fi
echo "ALL PASS"
