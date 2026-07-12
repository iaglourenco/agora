import httpx
import pytest
from agora.llm.ollama_client import OllamaClient


def client_with_handler(handler):
    transport = httpx.MockTransport(handler)
    ac = httpx.AsyncClient(transport=transport, base_url="http://localhost:11434")
    return OllamaClient(client=ac)


async def test_generate_returns_response_text():
    def handler(request):
        assert request.url.path == "/api/generate"
        return httpx.Response(200, json={"response": "resposta gerada"})
    c = client_with_handler(handler)
    out = await c.generate("llama3.1", "prompt", system="sys")
    assert out == "resposta gerada"


async def test_is_relevant_true_on_sim():
    def handler(request):
        return httpx.Response(200, json={"response": "SIM, tenho interesse."})
    c = client_with_handler(handler)
    assert await c.is_relevant("llama3.1", "pergunta") is True


async def test_is_relevant_false_on_nao():
    def handler(request):
        return httpx.Response(200, json={"response": "Não, isso não me interessa."})
    c = client_with_handler(handler)
    assert await c.is_relevant("llama3.1", "pergunta") is False


async def test_health_true_on_200():
    def handler(request):
        assert request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": []})
    c = client_with_handler(handler)
    assert await c.health() is True
