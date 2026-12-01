"""H5 动态验证码回归辅助：发码后从系统短信消息页取开发验证码。"""
from urllib.parse import quote


def issue_dev_code(api, invite_token, phone, admin_token, invite_id=None):
    """返回 (dev_code, detail)。api 是各回归脚本里的请求函数。"""
    st, d = api("POST", "/h5/sms/send", None, {
        "inviteToken": invite_token,
        "phone": phone,
    })
    if st != 200:
        return None, {"send": (st, d)}

    st2, m = api("GET", f"/system/sms-messages?phone={quote(phone)}&pageSize=10", admin_token)
    rows = (m.get("data") or {}).get("list") or []
    if invite_id is not None:
        rows = [r for r in rows if str(r.get("inviteId")) == str(invite_id)]
    row = next((r for r in rows if r.get("devCode")), None)
    return (row or {}).get("devCode"), {"send": (st, d), "list": (st2, m)}
