"""Agent / 长期记忆 / 图谱真实 HTTP 回归。默认 8013，可设置 API_BASE。"""
import os
import json
from pathlib import Path
import requests

BASE = os.getenv("API_BASE", "http://127.0.0.1:8013")
session = json.loads((Path(__file__).resolve().parents[1] / ".session.json").read_text(encoding="utf-8"))
_login = requests.post(BASE + "/api/v1/auth/login", json={"username": "admin", "password": "demo1234"}, timeout=15)
if _login.status_code == 200 and _login.json().get("code") == 0:
    TOKEN = _login.json()["data"]["access_token"]
else:
    TOKEN = session["token"]
checks = []


def call(method, path, expected=200, **kwargs):
    headers = kwargs.pop("headers", {"Authorization": f"Bearer {TOKEN}"})
    r = requests.request(method, BASE + path, headers=headers, timeout=180, **kwargs)
    assert r.status_code == expected, (path, r.status_code, r.text[:500])
    data = r.json()
    if r.status_code == 200:
        assert data.get("code") == 0, (path, data)
    checks.append(f"{method} {path} -> {r.status_code}")
    return data.get("data")


def main():
    call("GET", "/api/v1/agent/status")
    call("GET", "/api/v1/agent/memories", expected=401, headers={})
    result = call("GET", "/api/v1/graph/search?q=python")
    assert result["total"] > 0 and any(i["paths"] for i in result["items"])
    memory = call("POST", "/api/v1/agent/memories", json={"content": "验证记忆：偏好按技能检索人才", "memoryType": "semantic"})
    found = call("GET", "/api/v1/agent/memories/search?q=技能")
    assert any(m["id"] == memory["id"] for m in found)
    updated = call("PUT", f"/api/v1/agent/memories/{memory['id']}", json={"content": "验证记忆：偏好按部门检索人才"})
    assert updated["version"] == memory["version"] + 1
    call("DELETE", f"/api/v1/agent/memories/{memory['id']}")
    call("POST", "/api/v1/agent/memories", expected=400, json={"content": "密码是123456"})
    run = call("POST", "/api/v1/agent/ask", json={"question": "查找掌握Python技能的人才，列出姓名和部门"})
    assert run["runId"] > 0 and run["answer"]
    detail = call("GET", f"/api/v1/agent/runs/{run['runId']}")
    assert detail["steps"] and any(s["kind"] == "tool" for s in detail["steps"])
    print(json.dumps({"passed": len(checks), "checks": checks,
                      "agent": {"status": run["status"], "steps": len(run["steps"]),
                                "toolNames": sorted({s["tool"] for s in run["steps"]}),
                                "latencyMs": run["latencyMs"]}}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
