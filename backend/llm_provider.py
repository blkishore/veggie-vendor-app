"""Pluggable LLM provider (Google Gemini free tier, AWS Bedrock Claude Sonnet,
Ollama, OpenAI-compatible, or deterministic offline fallback)."""
import json
import os
import time
import urllib.request


def get_active_provider() -> str:
    explicit = os.environ.get("LLM_PROVIDER", "").strip().lower()
    if explicit:
        return explicit
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    if os.environ.get("BEDROCK_MODEL_ID") and (
        os.environ.get("AWS_ACCESS_KEY_ID") or os.environ.get("AWS_PROFILE")
    ):
        return "bedrock"
    if os.environ.get("OLLAMA_URL"):
        return "ollama"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    return "deterministic"


def get_active_model() -> str:
    provider = get_active_provider()
    defaults = {
        "gemini": "gemini-2.5-flash",
        "bedrock": "us.anthropic.claude-sonnet-4-5-20250929-v1:0",
        "ollama": "qwen2.5-coder:3b",
        "openai": "gpt-4o-mini",
        "deterministic": "local-rule-composer",
    }
    env_keys = {
        "gemini": "GEMINI_MODEL",
        "bedrock": "BEDROCK_MODEL_ID",
        "ollama": "OLLAMA_MODEL",
        "openai": "OPENAI_MODEL",
    }
    model = os.environ.get(env_keys.get(provider, ""), "").strip()
    return model or defaults.get(provider, provider)


def generate_text(
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 400,
    temperature: float = 0.1,
) -> dict:
    """Generate text using the configured provider, returning answer + token/latency telemetry."""
    t0 = time.perf_counter()
    provider = get_active_provider()

    if provider == "gemini" and os.environ.get("GEMINI_API_KEY"):
        model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = json.dumps({
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": os.environ["GEMINI_API_KEY"].strip(),
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                candidates = payload.get("candidates") or []
                parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
                text = "".join(p.get("text", "") for p in parts).strip()
                usage = payload.get("usageMetadata") or {}
                if text:
                    return {
                        "text": text,
                        "provider": "gemini",
                        "model": model,
                        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                        "input_tokens": usage.get("promptTokenCount", 0),
                        "output_tokens": usage.get("candidatesTokenCount", 0),
                    }
        except Exception:
            pass

    if provider == "bedrock":
        try:
            import boto3

            region = os.environ.get("AWS_REGION", "us-east-1")
            model_id = os.environ.get(
                "BEDROCK_MODEL_ID", "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
            )
            client = boto3.client("bedrock-runtime", region_name=region)
            body = json.dumps({
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": max_tokens,
                "temperature": temperature,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            })
            resp = client.invoke_model(modelId=model_id, body=body)
            payload = json.loads(resp["body"].read().decode("utf-8"))
            text = "".join(
                block.get("text", "")
                for block in payload.get("content", [])
                if block.get("type") == "text"
            ).strip()
            usage = payload.get("usage", {})
            return {
                "text": text,
                "provider": "bedrock",
                "model": model_id,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                "input_tokens": usage.get("input_tokens", 0),
                "output_tokens": usage.get("output_tokens", 0),
            }
        except Exception:
            pass

    if provider == "ollama":
        ollama_url = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
        model = os.environ.get("OLLAMA_MODEL", "qwen2.5-coder:3b")
        req = urllib.request.Request(
            f"{ollama_url}/api/generate",
            data=json.dumps({
                "model": model,
                "system": system_prompt,
                "prompt": user_prompt,
                "stream": False,
                "options": {"temperature": temperature},
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=4) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                text = (payload.get("response") or "").strip()
                if text:
                    return {
                        "text": text,
                        "provider": "ollama",
                        "model": model,
                        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                        "input_tokens": payload.get("prompt_eval_count", 0),
                        "output_tokens": payload.get("eval_count", 0),
                    }
        except Exception:
            pass

    if provider == "openai" and os.environ.get("OPENAI_API_KEY"):
        model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps({
                "model": model,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=6) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                text = payload["choices"][0]["message"]["content"].strip()
                usage = payload.get("usage", {})
                return {
                    "text": text,
                    "provider": "openai",
                    "model": model,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                    "input_tokens": usage.get("prompt_tokens", 0),
                    "output_tokens": usage.get("completion_tokens", 0),
                }
        except Exception:
            pass

    return {
        "text": "",
        "provider": "deterministic",
        "model": "local-rule-composer",
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        "input_tokens": 0,
        "output_tokens": 0,
    }
