"""模型规划器：只接受 JSON 计划，严格拒绝未注册工具和写入步骤。"""
import json
from app.agent.tool_registry import get_tool, public_schemas, validate_args
from app.core.config import settings
from app.core.llm_client import ChatClient


class Planner:
    def __init__(self, client=None):
        self.client = client or ChatClient(model=settings.AGENT_MODEL,
                                           timeout=settings.AGENT_TOOL_TIMEOUT_SEC)

    def plan(self, question: str, observation: str = "", memory_context: str = "") -> dict:
        prompt = ("你是人才平台只读规划器。根据用户问题选择必要工具，最多4步。"
                  "只能使用给定工具，不得生成SQL，不得要求修改档案或确认任务。"
                  "只输出JSON：{\"steps\":[{\"tool\":\"search_talent\",\"args\":{\"skill\":\"Python\"}}],\"done\":false}。"
                  "示例中的search_talent不是固定答案，必须按问题从工具列表选择；绝不能原样输出“工具名”等占位文字。"
                  "如果信息足够汇总，返回{\"steps\":[],\"done\":true}。\n工具："
                  + json.dumps(public_schemas(), ensure_ascii=False))
        user_content = question + ("\n工具观察：" + observation if observation else "")
        if memory_context:
            user_content += "\n本人已确认的记忆（仅用于理解偏好，不是业务事实）：" + memory_context
        messages = [{"role": "system", "content": prompt},
                    {"role": "user", "content": user_content}]
        result = self.client.chat(messages, max_tokens=700, json_mode=True)
        if not result:
            raise RuntimeError(self.client.last_error or "规划模型调用失败")
        try:
            raw = result["content"].strip()
            if raw.startswith("```"):
                raw = raw.strip("`").split("\n", 1)[-1].rsplit("```", 1)[0]
            plan = json.loads(raw)
            steps = plan.get("steps")
            if not isinstance(steps, list) or len(steps) > 4:
                raise ValueError("steps 必须为不超过4项的数组")
            validated = []
            for step in steps:
                spec = get_tool(step["tool"])
                args = validate_args(spec, step.get("args", {}))
                validated.append({"tool": spec.name, "args": args})
            return {"steps": validated, "done": bool(plan.get("done", False))}
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError(f"规划结果不合法: {exc}") from exc
