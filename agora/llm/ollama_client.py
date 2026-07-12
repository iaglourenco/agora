import httpx


class OllamaClient:
    def __init__(self, base_url: str = "http://localhost:11434",
                 client: httpx.AsyncClient | None = None) -> None:
        self._own_client = client is None
        self._client = client or httpx.AsyncClient(base_url=base_url, timeout=120)

    async def generate(self, model: str, prompt: str,
                       system: str | None = None) -> str:
        payload = {"model": model, "prompt": prompt, "stream": False}
        if system:
            payload["system"] = system
        r = await self._client.post("/api/generate", json=payload)
        r.raise_for_status()
        return r.json().get("response", "")

    async def is_relevant(self, model: str, question: str) -> bool:
        prompt = (
            f"{question}\n\n"
            "Responda APENAS com SIM ou NÃO: você tem algo relevante a acrescentar?"
        )
        out = (await self.generate(model, prompt)).strip().lower()
        return out.startswith("s")

    async def health(self) -> bool:
        try:
            r = await self._client.get("/api/tags")
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def aclose(self) -> None:
        if self._own_client:
            await self._client.aclose()
