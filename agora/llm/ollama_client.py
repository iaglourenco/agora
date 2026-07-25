import json
import httpx


class OllamaClient:
    def __init__(self, base_url: str = "http://localhost:11434",
                 client: httpx.AsyncClient | None = None) -> None:
        self._own_client = client is None
        self._client = client or httpx.AsyncClient(base_url=base_url, timeout=120)

    async def generate(self, model: str, prompt: str,
                       system: str | None = None,
                       stop: list[str] | None = None) -> str:
        payload = {"model": model, "prompt": prompt, "stream": False}
        if system:
            payload["system"] = system
        if stop:
            payload["options"] = {"stop": stop}
        r = await self._client.post("/api/generate", json=payload)
        r.raise_for_status()
        return r.json().get("response", "")

    async def generate_json(self, model: str, prompt: str,
                            system: str | None = None) -> dict:
        payload = {"model": model, "prompt": prompt, "stream": False, "format": "json"}
        if system:
            payload["system"] = system
        r = await self._client.post("/api/generate", json=payload)
        r.raise_for_status()
        text = r.json().get("response", "")
        return json.loads(text)

    async def health(self) -> bool:
        try:
            r = await self._client.get("/api/tags")
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def list_models(self) -> set[str]:
        r = await self._client.get("/api/tags")
        r.raise_for_status()
        return {m["name"] for m in r.json().get("models", [])}

    async def pull(self, model: str, on_progress=None) -> None:
        """Baixa um modelo, streamando o progresso (pull pode levar minutos).
        `on_progress(status: str)` é chamado a cada linha, se fornecido."""
        async with self._client.stream(
            "POST", "/api/pull", json={"model": model, "stream": True}, timeout=None,
        ) as r:
            r.raise_for_status()
            async for line in r.aiter_lines():
                if not line:
                    continue
                data = json.loads(line)
                if data.get("error"):
                    raise RuntimeError(data["error"])
                if on_progress:
                    on_progress(data.get("status", ""))

    async def aclose(self) -> None:
        if self._own_client:
            await self._client.aclose()
