export const demoProvider = {
  mode: 'demo',
  async generate({ message, answer }) {
    // Deliberate UI pacing, not a measurement or prediction of live LLM latency.
    await new Promise(resolve => setTimeout(resolve, 200));
    // Scripted output, not measured LLM tokens. Demo has no model usage or charge.
    return { answer, usage: { inputTokens: 0, outputTokens: 0, costUsd: 0 } };
  },
};

export function environmentProvider() {
  if (process.env.PROVIDER !== 'openai') return demoProvider;
  if (!process.env.OPENAI_API_KEY) throw new Error('OPENAI_API_KEY is required for PROVIDER=openai');
  return {
    mode: 'live',
    async generate({ message, answer }) {
      const response = await fetch(`${(process.env.OPENAI_BASE_URL || 'https://api.openai.com/v1').replace(/\/$/, '')}/chat/completions`, {
        method: 'POST',
        signal: AbortSignal.timeout(15000),
        headers: { authorization: `Bearer ${process.env.OPENAI_API_KEY}`, 'content-type': 'application/json' },
        body: JSON.stringify({
          model: process.env.OPENAI_MODEL || 'gpt-4o-mini', max_tokens: 300, temperature: 0,
          messages: [
            { role: 'system', content: `Ты помощник Маяк. Перефразируй фактический ответ кратко по-русски. Не добавляй факты, цены, доступность или утверждения о выполненной брони. Фактический ответ: ${answer}` },
            { role: 'user', content: message },
          ],
        }),
      });
      if (!response.ok) {
        const error = new Error(`Provider HTTP ${response.status}`);
        error.retryable = response.status === 429 || response.status >= 500;
        throw error;
      }
      const result = await response.json();
      if (!result.choices?.[0]?.message?.content) throw new Error('Empty provider response');
      return {
        answer: result.choices[0].message.content,
        // Cost cannot be truthfully inferred for arbitrary compatible endpoints.
        usage: { inputTokens: result.usage?.prompt_tokens || 0, outputTokens: result.usage?.completion_tokens || 0, costUsd: null },
      };
    },
  };
}
