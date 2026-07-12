# Ágora

Discussão multiagente 100% local. N agentes de IA (via **ollama**) debatem um
assunto de forma event-driven; cada um com voz própria (**Piper** TTS). Você
participa ativamente pela TUI.

## Requisitos

- Python 3.11+
- [ollama](https://ollama.com) rodando local com os modelos do YAML (ex.: `ollama pull llama3.2:3b`)
- (Opcional, para áudio) [Piper](https://github.com/OHF-Voice/piper1-gpl) TTS + vozes em `./voices/`

## Instalar

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"
```

### Áudio (opcional)

Instale o Piper e baixe as vozes usadas no YAML para `./voices/`:

```bash
.venv/Scripts/python -m pip install piper-tts
.venv/Scripts/python -m piper.download_voices pt_BR-faber-medium --data-dir voices
.venv/Scripts/python -m piper.download_voices pt_BR-edresson-low --data-dir voices
```

Vozes disponíveis: <https://github.com/OHF-Voice/piper1-gpl/blob/main/VOICES.md>.
A reprodução usa `winsound` (Windows, nativo) — sem necessidade de ffmpeg.

## Rodar

```bash
.venv/Scripts/python -m agora run discussion.example.yaml
```

Controles: digite e Enter para participar · `Ctrl+M` mute · `Ctrl+S` skip · `Ctrl+C` encerrar.

Sem Piper/vozes, a discussão roda em modo silencioso (só texto).
