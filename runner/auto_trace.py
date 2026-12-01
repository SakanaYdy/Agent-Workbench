"""Reconstruct tool-result and compression events from diffs between successive SDK requests."""
import json


def _plain(message):
    if isinstance(message, dict):
        return message
    dump = getattr(message, "model_dump", None)
    if callable(dump):
        value = dump()
        if isinstance(value, dict):
            return value
    raise ValueError("SDK 消息必须是字典或 OpenAI 消息对象")


def _key(message):
    return json.dumps(message, sort_keys=True, ensure_ascii=False)


class AutoTrace:
    def __init__(self, ctx):
        self.ctx = ctx
        self.prev = None
        self.prev_step = None
        self.pending = None
        self.calls = {}

    def before(self, messages):
        current = [_plain(message) for message in messages]
        round_no = max(1, sum(1 for message in current if message.get("role") == "user"))
        links = []
        if self.prev is not None:
            prev_tool_ids = {message.get("tool_call_id") for message in self.prev if message.get("role") == "tool"}
            for message in current:
                call_id = message.get("tool_call_id")
                if message.get("role") != "tool" or not call_id or call_id in prev_tool_ids:
                    continue
                call = self.calls.get(call_id, {})
                name = call.get("name") or message.get("name")
                links.append(self.ctx.record(
                    "tool_result", name or "工具结果回传", round=round_no,
                    output={"callId": call_id, "name": name, "content": message.get("content")},
                    detail={"origin": "sdk-auto"},
                    links=[call["step"]] if call.get("step") else []))
            remaining = [_key(message) for message in current]
            removed = []
            for message in self.prev:
                key = _key(message)
                if key in remaining:
                    remaining.remove(key)
                else:
                    removed.append(message)
            if removed:
                links.append(self.ctx.record(
                    "compression", "请求间上下文变化（自动检测）", round=round_no,
                    input={"messages": self.prev}, output={"messages": current},
                    links=[self.prev_step] if self.prev_step else [],
                    detail={
                        "strategy": "相邻请求消息差分（自动检测）",
                        "beforeMessages": len(self.prev), "afterMessages": len(current),
                        "beforeTokens": self.ctx.tokens(self.prev), "afterTokens": self.ctx.tokens(current),
                        "droppedToolResults": sum(1 for message in removed if message.get("role") == "tool"),
                    }))
            if self.prev_step:
                links.append(self.prev_step)
        self.pending = current
        return links, round_no

    def after(self, message, step):
        self.prev = self.pending
        self.prev_step = step
        for call in (message or {}).get("tool_calls") or []:
            function = call.get("function") or {}
            if call.get("id"):
                self.calls[call["id"]] = {"name": function.get("name"), "step": step}