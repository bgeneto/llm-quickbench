"""Streaming OpenAI-compatible client that records timing and token metrics per request."""
import json
import time

import httpx

from .common import Response


class Client:
    def __init__(self, url, key, model, temperature=0.0, seed=1234, max_tokens=16384,
                 reasoning_effort=None, effort_mode="field", extra_body=None, timeout=1800, cache_bust=True, top_p=None):
        self.url = url.rstrip("/")
        self.h = {"Authorization": f"Bearer {key}"} if key else {}
        self.model = model
        self.temperature, self.seed, self.max_tokens = temperature, seed, max_tokens
        self.top_p = top_p  # None: omit it and let the server/model default apply
        self.effort, self.effort_mode = reasoning_effort, effort_mode
        self.extra_body = extra_body or {}
        # A per-run tag at the very start of every prompt defeats prefix/prompt caches (server or proxy),
        # so prefill and TTFT are measured cold even when the same seed is run twice.
        import uuid
        self.tag = f"[run {uuid.uuid4().hex[:12]}]\n" if cache_bust else ""
        self.c = httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=30))

    async def close(self):
        await self.c.aclose()

    def body(self, item):
        msgs = [dict(m) for m in item.messages]
        if self.tag and msgs:
            m0 = msgs[0]
            if isinstance(m0["content"], str):
                m0["content"] = self.tag + m0["content"]
            else:
                m0["content"] = [{"type": "text", "text": self.tag}] + list(m0["content"])
        b = {"model": self.model, "messages": msgs, "stream": True,
             "stream_options": {"include_usage": True},
             "temperature": self.temperature, "seed": self.seed,
             "max_tokens": item.max_tokens or self.max_tokens}
        if self.top_p is not None:
            b["top_p"] = self.top_p
        if self.effort:
            if self.effort_mode in ("field", "both"):
                b["reasoning_effort"] = self.effort
            if self.effort_mode in ("kwargs", "both"):
                b["chat_template_kwargs"] = {"reasoning_effort": self.effort}
        b.update(item.extra.get("tools") and {"tools": item.extra["tools"]} or {})
        if "response_format" in item.extra:
            b["response_format"] = item.extra["response_format"]
        b.update(self.extra_body)
        return b

    async def run(self, item):
        b = self.body(item)
        t0 = time.perf_counter()
        t_first = t_first_content = None
        content, reasoning, usage, finish, timings = [], [], None, None, None
        tool_calls = {}
        n_chunks = 0
        async with self.c.stream("POST", f"{self.url}/chat/completions", headers=self.h, json=b) as r:
            if r.status_code != 200:
                txt = (await r.aread()).decode(errors="replace")[:500]
                raise RuntimeError(f"HTTP {r.status_code}: {txt}")
            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                j = json.loads(data)
                if j.get("usage"):
                    usage = j["usage"]
                if j.get("timings"):
                    timings = j["timings"]
                for ch in j.get("choices", []):
                    d = ch.get("delta") or {}
                    got = False
                    if d.get("content"):
                        content.append(d["content"]); got = True
                        t_first_content = t_first_content or time.perf_counter()
                    rc = d.get("reasoning_content") or d.get("reasoning")
                    if rc:
                        reasoning.append(rc); got = True
                    for tc in d.get("tool_calls") or []:
                        got = True
                        slot = tool_calls.setdefault(tc.get("index", 0), {"id": None, "function": {"name": "", "arguments": ""}})
                        if tc.get("id"):
                            slot["id"] = tc["id"]
                        f = tc.get("function") or {}
                        if f.get("name"):
                            slot["function"]["name"] += f["name"]
                        if f.get("arguments"):
                            slot["function"]["arguments"] += f["arguments"]
                    if got:
                        n_chunks += 1
                        t_first = t_first or time.perf_counter()
                    if ch.get("finish_reason"):
                        finish = ch["finish_reason"]
        t_end = time.perf_counter()
        usage = usage or {}
        comp = usage.get("completion_tokens") or n_chunks
        prompt = usage.get("prompt_tokens")
        rtxt, ctxt = "".join(reasoning), "".join(content)
        det = usage.get("completion_tokens_details") or {}
        if det.get("reasoning_tokens") is not None:
            r_tok, r_est = det["reasoning_tokens"], False
        else:   # estimate from the character split between reasoning and visible output
            tot = len(rtxt) + len(ctxt) + sum(len(t["function"]["arguments"]) for t in tool_calls.values())
            r_tok, r_est = (round(comp * len(rtxt) / tot) if tot else 0), True
        ttft = (t_first or t_end) - t0
        resp = Response(ctxt, rtxt, [tool_calls[k] for k in sorted(tool_calls)], finish)
        metrics = {
            "ttft_s": round(ttft, 3),
            "ttfa_s": round((t_first_content or t_end) - t0, 3),   # time to first visible answer token
            "total_s": round(t_end - t0, 3),
            "prompt_tokens": prompt,
            "completion_tokens": comp,
            "reasoning_tokens": r_tok,
            "reasoning_tokens_estimated": r_est,
            "decode_tps": round(comp / (t_end - t_first), 1) if t_first and t_end > t_first and comp > 1 else None,
            "prefill_tps": round(prompt / ttft, 1) if prompt and ttft > 0 else None,
            "finish_reason": finish,
            "server_timings": timings,
        }
        return resp, metrics
