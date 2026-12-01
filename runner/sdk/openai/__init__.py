"""Workbench-provided OpenAI-compatible SDK surface.

`import openai` inside an uploaded agent resolves to this package. Requests route
to the host model gateway instead of the network; tool results and context
compression are reconstructed automatically from message diffs.
"""
from auto_trace import AutoTrace

__version__ = "workbench-shim"

_state = {"ctx": None, "trace": None}


def install(ctx):
    _state["ctx"] = ctx
    _state["trace"] = AutoTrace(ctx)


class OpenAIError(Exception):
    pass


class APIError(OpenAIError):
    pass


class APIConnectionError(APIError):
    pass


class AuthenticationError(APIError):
    pass


class RateLimitError(APIError):
    pass


class BadRequestError(APIError):
    pass


def _wrap(value):
    if isinstance(value, dict):
        return _Record(value)
    if isinstance(value, list):
        return [_wrap(item) for item in value]
    return value


class _Record:
    def __init__(self, data):
        object.__setattr__(self, "_data", data)

    def __getattr__(self, name):
        # Missing fields read as None, matching Optional attributes on SDK models.
        return _wrap(object.__getattribute__(self, "_data").get(name))

    def __getitem__(self, key):
        return _wrap(object.__getattribute__(self, "_data")[key])

    def model_dump(self):
        return object.__getattribute__(self, "_data")

    def to_dict(self):
        return self.model_dump()

    def __repr__(self):
        return "openai" + repr(object.__getattribute__(self, "_data"))


class _Completions:
    def create(self, *, messages, model=None, tools=None, stream=False, **kwargs):
        ctx = _state["ctx"]
        if ctx is None:
            raise OpenAIError("工作台运行时尚未就绪，请在 run(task, ctx) 内调用模型")
        if stream:
            raise OpenAIError("工作台 SDK 当前不支持流式响应，请使用 stream=False")
        if not isinstance(messages, (list, tuple)) or not messages:
            raise BadRequestError("messages 必须是非空列表")
        links, round_no = _state["trace"].before(messages)
        try:
            message, step = ctx.live_model("chat.completions.create", list(messages),
                                           tools=tools, round=round_no, links=links)
        except RuntimeError as error:
            raise APIConnectionError(str(error)) from error
        _state["trace"].after(message, step)
        reply = getattr(ctx, "last_reply", {}) or {}
        usage = reply.get("usage") or {}
        prompt, completion = usage.get("inputTokens"), usage.get("outputTokens")
        return _Record({
            "id": "chatcmpl-workbench-" + str(step),
            "object": "chat.completion",
            "model": reply.get("model") or model or "workbench",
            "choices": [{"index": 0, "message": message,
                         "finish_reason": reply.get("finishReason") or
                         ("tool_calls" if message.get("tool_calls") else "stop")}],
            "usage": {"prompt_tokens": prompt, "completion_tokens": completion,
                      "total_tokens": (prompt or 0) + (completion or 0)},
        })


class _Chat:
    def __init__(self):
        self.completions = _Completions()


class OpenAI:
    def __init__(self, api_key=None, base_url=None, **kwargs):
        self.api_key = api_key
        self.base_url = base_url
        self.chat = _Chat()

    def close(self):
        pass