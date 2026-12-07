"""Agent 只读工具注册表。未注册或写入工具在任何执行路径上都不允许调用。"""
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class ToolSpec:
    name: str
    permission: str
    description: str
    parameters: dict
    handler: Callable


def _object(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required}


REGISTRY: dict[str, ToolSpec] = {}


def register(spec: ToolSpec) -> None:
    if spec.name in REGISTRY:
        raise RuntimeError(f"duplicate agent tool: {spec.name}")
    REGISTRY[spec.name] = spec


def get_tool(name: str) -> ToolSpec:
    spec = REGISTRY.get(name)
    if spec is None:
        raise ValueError(f"工具未注册: {name}")
    return spec


def public_schemas() -> list[dict]:
    return [{"name": s.name, "description": s.description, "parameters": s.parameters}
            for s in REGISTRY.values()]


def validate_args(spec: ToolSpec, args: dict) -> dict:
    if not isinstance(args, dict):
        raise ValueError("工具参数必须是对象")
    unknown = set(args) - set(spec.parameters.get("properties", {}))
    if unknown:
        raise ValueError(f"存在未声明参数: {sorted(unknown)}")
    missing = [k for k in spec.parameters.get("required", []) if k not in args]
    if missing:
        raise ValueError(f"缺少参数: {missing}")
    clean = {}
    for key, value in args.items():
        expected = spec.parameters["properties"][key].get("type")
        if expected == "string" and not isinstance(value, str):
            raise ValueError(f"参数 {key} 必须为字符串")
        if expected == "integer" and (not isinstance(value, int) or isinstance(value, bool)):
            raise ValueError(f"参数 {key} 必须为整数")
        clean[key] = value.strip() if isinstance(value, str) else value
    return clean
