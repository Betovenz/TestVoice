# Voice Sandbox — Phase 0

Browser-based AI voice roleplay sandbox for tuning conversational persona, tone, and response style before integrating with live telephony systems.

## Features

- **Interactive Browser Voice Demo:** Test AI voice conversations directly in the browser without telephony costs or carrier setup.
- **Configurable Personas:** Iterate on system prompts and conversational behavior via local specs (`UI-SPEC.md`, `DEPLOY.md`).

## Getting Started

1. Obtain a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).
2. Copy `.env.example` to `.env` and add your API key.
3. Install dependencies and run the application:

```bash
pip install -r requirements.txt
python -m app
```
