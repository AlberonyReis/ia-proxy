# ia-proxy

[![tests](https://github.com/AlberonyReis/ia-proxy/actions/workflows/testes.yml/badge.svg)](https://github.com/AlberonyReis/ia-proxy/actions/workflows/testes.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25459396.svg)](https://doi.org/10.5281/zenodo.25459396)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

🇧🇷 [Leia em português](README.md)

![How it works diagram](docs/diagrama.en.svg)

A tiny proxy (one file, Python standard library only) that pools several AI providers with a **free tier** —
Groq, Google Gemini, OpenRouter (`:free`), NVIDIA NIM or any OpenAI-compatible API — behind a single local endpoint,
**without handing the API keys** to whoever uses it.

Built to run coding agents (opencode, Aider, Continue, your own scripts) on free models in a home server,
without the agent being able to read or exfiltrate the keys.

## What it does

- **One endpoint, many providers:** `http://127.0.0.1:4010/v1`, OpenAI-compatible
  (`/v1/models` and `/v1/chat/completions`, streaming included). The model is `<provider>/<model>`,
  e.g. `groq/openai/gpt-oss-120b`.
- **Aliases with automatic failover:** `auto/codigo` tries a list of models in order. If one returns a rate limit
  (429), daily quota exhausted, a provider error (5xx) or is unreachable, the proxy moves to the next one and lets
  that model "rest" for a while (whatever the provider asks in `Retry-After`, or a default).
- **Understands daily quotas** of OpenRouter (skips every `:free` model until the daily reset) and Gemini (skips the model for 1 h).
- **Allow-list only:** each provider has a list of allowed models (wildcards supported, e.g. `*:free`).
  Requests for anything else get 403.
- **No accidental spending:** strips request fields that would switch models or enable paid extras
  (`models`, `route`, `plugins`) and caps `max_tokens` on aliases.

## Security: why a proxy

AI agents run commands. If the key lives in an environment variable or a file the agent can read, it can leak into
a log, a commit or a request to another site. Here:

1. Keys and the provider list live in `/etc/ia-proxy/`, **readable by root only**.
2. systemd hands those files to the proxy (`LoadCredential`), which runs as a **throwaway user**
   (`DynamicUser`), with no access to `/home` and many systemd hardening options (see `ia-proxy.service`).
3. Each provider's URL is in that protected file too: the agent **cannot send the key somewhere else**, it can only
   pick among allowed models. Providers must be `https`.
4. If a provider ever echoes the key back, the proxy replaces it with `[chave escondida]` ("key hidden").
5. Listens on **127.0.0.1 only** and never logs request contents — just provider, model, status, size and time.

> The proxy has no password: any program **on the same machine** can use it. Do not expose the port to the network.

## Install (Linux with systemd)

```bash
# 1. program and service
sudo install -o root -g root -m 755 ia_proxy.py /usr/local/sbin/
sudo install -o root -g root -m 644 ia-proxy.service /etc/systemd/system/

# 2. configuration (edit models and aliases first)
sudo install -d -o root -g root -m 700 /etc/ia-proxy
sudo install -o root -g root -m 600 config/provedores.exemplo.json /etc/ia-proxy/provedores.json

# 3. one key per provider, typed without echo and without going to shell history
read -rsp 'Groq key: ' K; echo; printf '%s' "$K" | sudo tee /etc/ia-proxy/groq >/dev/null; unset K
sudo chmod 600 /etc/ia-proxy/groq
# (repeat for gemini, openrouter, nvidia; providers you don't use: remove them from provedores.json and the .service)

# 4. start and test
sudo systemctl daemon-reload
sudo systemctl enable --now ia-proxy
curl -s http://127.0.0.1:4010/v1/models
journalctl -u ia-proxy -n 20 -o cat
```

Quick try without systemd (for experimenting only, keys in a folder of yours):

```bash
mkdir -p config && cp config/provedores.exemplo.json config/provedores.json
# create config/groq etc. containing the key
IA_PROXY_DIR=config python3 ia_proxy.py
```

## Usage

Any tool that accepts a custom "OpenAI-compatible" base URL:

```bash
curl -s http://127.0.0.1:4010/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model": "auto/rapido", "messages": [{"role": "user", "content": "Hello!"}]}'
```

- Base URL: `http://127.0.0.1:4010/v1`
- API key: any text (ignored by the proxy; many tools require something).
- Model: `auto/<alias>` or `<provider>/<model>`.

## Configuration (`provedores.json`)

| Field | Meaning |
|---|---|
| `porta` | Local port (default 4010). |
| `provedores.<name>.url` | OpenAI-compatible base URL (must be `https`). |
| `provedores.<name>.chave` | **File name** of the key, in the same folder. The key itself is never in this JSON. |
| `provedores.<name>.modelos` | Allowed models. Wildcards: `*`, `*:free`, `gemini-*-flash*`. |
| `apelidos.<alias>` | Ordered list of `<provider>/<model>`; used as `auto/<alias>`. |

Free model names change often: check `GET /v1/models` and the providers' sites.

## Tests

```bash
python3 testes/teste_proxy.py
```

Starts fake providers on the local machine and checks: model listing, failover after a 429, blocking of
non-allowed models, key hidden in responses and removal of forbidden fields. No keys or internet needed.
They also run on every push (GitHub Actions, Python 3.10–3.13).

## Notes

- Respect each provider's terms of use. Use **your own** keys, one account per provider.
- Free tiers often use requests for training: **do not send sensitive data**.
- No warranty (see license).

## Contributing

Every contribution is welcome: bug reports, ideas, docs, translations or code. See [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Reporting a vulnerability

Please don't open a public issue: see [`SECURITY.md`](SECURITY.md) (private reporting on GitHub).

## Citing

See [`CITATION.cff`](CITATION.cff) or the "Cite this repository" button on GitHub.

## License

MIT — see [`LICENSE`](LICENSE).
