import { agentModel, deepSeek } from './deepseek.mjs';

export const liveModelConfigured = deepSeek.configured;

export async function invokeAgentModel({ messages, tools }, client = deepSeek, benchmark = false, sdk = false) {
  const limits = benchmark ? { messages: 5000, tools: 128, payload: 500_000, timeout: 30_000 }
    : sdk ? { messages: 500, tools: 64, payload: 200_000, timeout: 30_000 }
    : { messages: 120, tools: 30, payload: 32_000, timeout: 12_000 };
  if (!Array.isArray(messages) || messages.length < 1 || messages.length > limits.messages ||
      (tools != null && (!Array.isArray(tools) || tools.length > limits.tools)) ||
      JSON.stringify({ messages, tools }).length > limits.payload) throw new Error('模型请求超出参数限制');
  const data = await client.complete({ model: agentModel, messages, tools, maxTokens: 2048,
    signal: AbortSignal.timeout(limits.timeout) });
  const choice = data.choices?.[0];
  if (!choice?.message) throw new Error('模型未返回消息');
  const usage = data.usage || {};
  return { message: choice.message, finishReason: choice.finish_reason, model: data.model || agentModel,
    usage: { inputTokens: usage.prompt_tokens ?? null, outputTokens: usage.completion_tokens ?? null, estimated: false } };
}
