# Ágora

Discussão multiagente 100% local. N agentes de IA (via **ollama**) debatem um
assunto de forma event-driven; cada um com voz própria (**Piper** TTS). Você
participa ativamente pela TUI.

## Requisitos

- Python 3.11+
- [ollama](https://ollama.com) rodando local com os modelos do YAML (ex.: `ollama pull llama3.1`)
- (Opcional, para áudio) [Piper](https://github.com/OHF-Voice/piper1-gpl) no PATH + vozes `.onnx` em `./voices/`

## Instalar

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"
```

## Rodar

```bash
.venv/Scripts/python -m agora run discussion.example.yaml
```

Controles: digite e Enter para participar · `Ctrl+M` mute · `Ctrl+S` skip · `Ctrl+C` encerrar.

Sem Piper/vozes, a discussão roda em modo silencioso (só texto).
