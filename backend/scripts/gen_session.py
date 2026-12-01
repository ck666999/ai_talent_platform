"""生成浏览器会话（token + userInfo），供前端自动化截图使用。

不做 HTTP 登录，直接调用服务层：避免把口令写进命令行，
也避免验证码/限流等无关因素干扰截图。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.session import SessionLocal  # noqa: E402
from app.services.auth_service import AuthService  # noqa: E402


def main(username: str = "hrlead") -> None:
    db = SessionLocal()
    try:
        data = AuthService(db).login(username, "demo1234")
        out = {
            "token": data["access_token"],
            "refreshToken": data.get("refresh_token"),
            "user": data["user"],
        }
        path = Path(__file__).resolve().parents[1] / ".session.json"
        path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        print(f"session written for {username}: {path}")
    finally:
        db.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "hrlead")
