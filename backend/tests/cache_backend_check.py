"""
缓存后端切换验证：local / redis 双模式
运行：D:/anaconda/python.exe tests/cache_backend_check.py

前置：本机 Redis（127.0.0.1:6379，密码 123456，db 0）可用。
通过 CACHE_BACKEND 环境变量切换；脚本会自动清理测试数据。
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name} {detail}")


def run_in_subprocess(code, env):
    """独立进程执行代码，返回 stdout，用于验证跨进程可见性。"""
    e = os.environ.copy()
    e.update(env)
    r = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT), env=e, capture_output=True, text=True, timeout=30,
    )
    return r.stdout.strip(), r.stderr.strip()


def main():
    # 用独立进程设置环境变量后导入配置，确保开关生效
    print("=== 1. local 模式基础行为 ===")
    out, err = run_in_subprocess(
        "from app.core import cache; cache.clear();"
        "cache.set('k1', {'n':1}, 60);"
        "print(cache.get('k1')); print(cache.stats())",
        {"CACHE_BACKEND": "local"},
    )
    check("local 写入后可读", "'n': 1" in out or '"n": 1' in out, out + err)
    check("local stats 有计数", "keys" in out, out + err)

    print("=== 2. redis 模式写入与读取 ===")
    env_redis = {"CACHE_BACKEND": "redis", "REDIS_PASSWORD": "123456"}
    out, err = run_in_subprocess(
        "from app.core import cache; cache.clear();"
        "cache.set('e2e:k1', {'n':1,'s':'值'}, 60);"
        "print('GET', cache.get('e2e:k1'));"
        "print('STATS', cache.stats())",
        env_redis,
    )
    check("redis 写入后可读（含中文）", "GET {'n': 1, 's': '值'}" in out, out + err)
    check("redis stats 有计数", "'keys':" in out, out + err)

    print("=== 3. 跨进程可见（核心收益）===")
    out2, err2 = run_in_subprocess(
        "from app.core import cache; print('XPROC', cache.get('e2e:k1'))",
        env_redis,
    )
    check("另一进程读到同一缓存", "XPROC {'n': 1, 's': '值'}" in out2, out2 + err2)

    print("=== 4. 键前缀隔离 ===")
    import redis as redis_lib
    r = redis_lib.Redis(host="127.0.0.1", port=6379, password="123456", db=0)
    check("Redis 中键带统一前缀", r.exists("talent:cache:v1:e2e:k1") == 1)

    print("=== 5. TTL 生效 ===")
    ttl = r.ttl("talent:cache:v1:e2e:k1")
    check("TTL 在 1-60 之间", 0 < ttl <= 60, f"ttl={ttl}")

    print("=== 6. 前缀失效 ===")
    out, err = run_in_subprocess(
        "from app.core import cache;"
        "cache.set('e2e:a1', {}, 60); cache.set('e2e:a2', {}, 60);"
        "print('DEL', cache.delete_prefix('e2e:a'));"
        "print('GET1', cache.get('e2e:a1')); print('GET2', cache.get('e2e:a2'))",
        env_redis,
    )
    check("delete_prefix 返回删除数", "DEL 2" in out, out + err)
    check("失效后读不到", "GET1 None" in out and "GET2 None" in out, out + err)

    print("=== 7. 故障降级（Redis 不可用时自动回退）===")
    env_bad = {"CACHE_BACKEND": "redis", "REDIS_PORT": "6399", "REDIS_CONNECT_TIMEOUT": "0.3"}
    out, err = run_in_subprocess(
        "from app.core import cache;"
        "cache.set('fb:k', {'degraded':True}, 60);"
        "print('FB', cache.get('fb:k')); print('STATS', cache.stats())",
        env_bad,
    )
    check("连接失败仍能读写（回退进程内）", "FB {'degraded': True}" in out, out + err)

    print("=== 8. 启动兼容（redis 依赖缺失不阻断）===")
    # 用一个假装没有 redis 的进程：屏蔽 import
    code = (
        "import builtins; orig=builtins.__import__;\n"
        "def fake(name,*a,**k):\n"
        "    if name=='redis': raise ImportError('no redis')\n"
        "    return orig(name,*a,**k)\n"
        "builtins.__import__=fake\n"
        "from app.core import cache;\n"
        "cache.set('nr:k',1,10); print('NO_REDIS', cache.get('nr:k'))"
    )
    out, err = run_in_subprocess(code, {"CACHE_BACKEND": "redis"})
    check("无 redis 依赖时服务逻辑不中断", "NO_REDIS 1" in out, out + err)

    # 清理测试数据
    for k in r.scan_iter(match="talent:cache:v1:e2e:*", count=100):
        r.delete(k)
    for k in r.scan_iter(match="talent:cache:v1:k1*", count=100):
        r.delete(k)

    print(f"\n=== 结果：{PASS} 通过 / {FAIL} 失败 ===")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
