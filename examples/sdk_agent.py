"""零埋点示例：用 OpenAI SDK 手写循环，无需调用 ctx 埋点。

工作台提供 OpenAI 兼容表面，请求经主机网关发往配置的模型。
工具回传与上下文压缩由相邻请求的消息差分自动重建。
配合「OpenAI SDK · 手写工具循环」需求使用。
"""
import json
from openai import OpenAI

client = OpenAI(api_key="workbench", base_url="http://127.0.0.1:9/v1")

TOOLS = [
    {"type": "function", "function": {
        "name": "get_order", "description": "查询订单，返回 orderId 和 trackingId",
        "parameters": {"type": "object", "properties": {"orderId": {"type": "string"}}, "required": ["orderId"]}}},
    {"type": "function", "function": {
        "name": "get_tracking", "description": "按运单号查询物流，返回 trackingId 和 status",
        "parameters": {"type": "object", "properties": {"trackingId": {"type": "string"}}, "required": ["trackingId"]}}},
]


def get_order(orderId):
    return {"orderId": orderId, "trackingId": "PKG-209"}


def get_tracking(trackingId):
    return {"trackingId": trackingId, "status": "in_transit"}


def execute(call):
    args = json.loads(call.function.arguments)
    if call.function.name == "get_order":
        return get_order(**args)
    return get_tracking(**args)


def run(task, ctx):
    messages = [{"role": "user", "content": task}]
    nudged = False
    for _ in range(6):
        reply = client.chat.completions.create(model="deepseek-chat", messages=messages, tools=TOOLS)
        message = reply.choices[0].message
        messages.append(message.model_dump())
        if not message.tool_calls:
            try:
                return json.loads(message.content)
            except ValueError:
                if nudged:
                    return {"error": "model did not return JSON"}
                nudged = True
                messages.append({"role": "user", "content": "请只输出符合任务要求的 JSON 对象本身，不要输出代码或解释。"})
                continue
        for call in message.tool_calls:
            result = execute(call)
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps(result, ensure_ascii=False)})
    return {"error": "loop exhausted"}