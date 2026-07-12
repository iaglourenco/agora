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

    async def aclose(self) -> None:
        if self._own_client:
            await self._client.aclose()
