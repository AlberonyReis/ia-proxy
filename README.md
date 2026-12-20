# ia-proxy

[![testes](https://github.com/AlberonyReis/ia-proxy/actions/workflows/testes.yml/badge.svg)](https://github.com/AlberonyReis/ia-proxy/actions/workflows/testes.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25459396.svg)](https://doi.org/10.5281/zenodo.25459396)
[![Licença: MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green.svg)](LICENSE)

🇺🇸 [Read in English](README.en.md)

![Diagrama de funcionamento](docs/diagrama.pt-BR.svg)

Um proxy pequeno (um arquivo, só biblioteca padrão do Python) que junta vários fornecedores de IA com **plano grátis** —
Groq, Google Gemini, OpenRouter (`:free`), NVIDIA NIM ou qualquer API no formato OpenAI — num endereço só,
**sem entregar as chaves** para quem usa.

Feito para rodar agentes de programação (opencode, Aider, Continue, scripts próprios) com modelos grátis em um
servidor caseiro, sem que o agente consiga ler ou desviar as chaves.

> *English summary: a tiny single-file, stdlib-only, OpenAI-compatible proxy that pools free-tier LLM providers
> behind one local endpoint, fails over to the next model on rate limits/errors, and never exposes API keys
> to the agents using it. Docs below are in Portuguese.*

## O que ele faz

- **Um endereço, vários fornecedores:** `http://127.0.0.1:4010/v1`, formato compatível com OpenAI
  (`/v1/models` e `/v1/chat/completions`, com streaming). O modelo vai como `<fornecedor>/<modelo>`,
  por exemplo `groq/openai/gpt-oss-120b`.
- **Apelidos com troca automática:** `auto/codigo` tenta uma lista de modelos em ordem. Se um responde
  limite (429), cota do dia esgotada, erro do fornecedor (5xx) ou cai, o proxy passa para o próximo e deixa
  aquele "descansando" por um tempo (o que o fornecedor pedir no `Retry-After`, ou um padrão).
- **Entende a cota diária** do OpenRouter (pula todos os `:free` até a virada do dia) e do Gemini (pula o modelo por 1 h).
- **Só o que você liberar:** cada fornecedor tem uma lista de modelos permitidos (aceita padrões, como `*:free`).
  Pedido para modelo fora da lista recebe 403.
- **Não gasta crédito por engano:** remove do pedido os campos que trocariam o modelo ou ligariam extras pagos
  (`models`, `route`, `plugins`) e limita `max_tokens` nos apelidos.

## Segurança: por que um proxy

Agentes de IA rodam comandos. Se a chave estiver numa variável de ambiente ou num arquivo que o agente lê,
ela pode vazar num log, num commit ou num pedido para outro site. Aqui:

1. As chaves e a lista de fornecedores ficam em `/etc/ia-proxy/`, **só root lê**.
2. O systemd entrega esses arquivos ao proxy (`LoadCredential`), que roda com um **usuário temporário**
   (`DynamicUser`), sem acesso a `/home`, com várias travas do systemd (ver `ia-proxy.service`).
3. O endereço de cada fornecedor também fica nesse arquivo protegido: o agente **não consegue mandar a chave
   para outro lugar**, só escolher entre os modelos liberados. Fornecedores precisam ser `https`.
4. Se algum fornecedor devolver a chave na resposta, o proxy troca por `[chave escondida]`.
5. Escuta **só em 127.0.0.1** e não registra o conteúdo dos pedidos, só fornecedor, modelo, status, tamanho e tempo.

> O proxy não tem senha: qualquer programa **da mesma máquina** consegue usá-lo. Não exponha a porta na rede.

## Instalação (Linux com systemd)

```bash
# 1. programa e serviço
sudo install -o root -g root -m 755 ia_proxy.py /usr/local/sbin/
sudo install -o root -g root -m 644 ia-proxy.service /etc/systemd/system/

# 2. configuração (edite os modelos e apelidos antes)
sudo install -d -o root -g root -m 700 /etc/ia-proxy
sudo install -o root -g root -m 600 config/provedores.exemplo.json /etc/ia-proxy/provedores.json

# 3. uma chave por fornecedor, digitada sem aparecer na tela nem ficar no histórico
read -rsp 'chave da Groq: ' K; echo; printf '%s' "$K" | sudo tee /etc/ia-proxy/groq >/dev/null; unset K
sudo chmod 600 /etc/ia-proxy/groq
# (repita para gemini, openrouter, nvidia; quem não for usar: tire do provedores.json e do .service)

# 4. ligar e testar
sudo systemctl daemon-reload
sudo systemctl enable --now ia-proxy
curl -s http://127.0.0.1:4010/v1/models
journalctl -u ia-proxy -n 20 -o cat
```

Teste rápido sem systemd (só para experimentar, com as chaves numa pasta sua):

```bash
mkdir -p config && cp config/provedores.exemplo.json config/provedores.json
# crie config/groq etc. com a chave dentro
IA_PROXY_DIR=config python3 ia_proxy.py
```

## Uso

Qualquer ferramenta que aceite "OpenAI compatível" com endereço próprio:

```bash
curl -s http://127.0.0.1:4010/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model": "auto/rapido", "messages": [{"role": "user", "content": "Olá!"}]}'
```

- Endereço base: `http://127.0.0.1:4010/v1`
- Chave: qualquer texto (o proxy ignora; muitas ferramentas exigem preencher).
- Modelo: `auto/<apelido>` ou `<fornecedor>/<modelo>`.

## Configuração (`provedores.json`)

| Campo | O que é |
|---|---|
| `porta` | Porta local (padrão 4010). |
| `provedores.<nome>.url` | Endereço base da API no formato OpenAI (precisa ser `https`). |
| `provedores.<nome>.chave` | **Nome do arquivo** da chave, na mesma pasta. A chave não vai neste JSON. |
| `provedores.<nome>.modelos` | Modelos liberados. Aceita padrões: `*`, `*:free`, `gemini-*-flash*`. |
| `apelidos.<apelido>` | Lista em ordem de `<fornecedor>/<modelo>`; usado como `auto/<apelido>`. |

Os nomes dos modelos grátis mudam com frequência: confira em `GET /v1/models` e nos sites dos fornecedores.

## Testes

```bash
python3 testes/teste_proxy.py
```

Sobe fornecedores falsos na própria máquina e confere: lista de modelos, troca automática depois de um 429,
bloqueio de modelo não liberado, chave escondida na resposta e remoção de campos proibidos. Não precisa de chave nem de internet.
Também rodam a cada envio ao GitHub (GitHub Actions, Python 3.10 a 3.13).

## Avisos

- Respeite os termos de uso de cada fornecedor. Use **as suas** chaves, uma conta por fornecedor.
- Planos grátis costumam usar os pedidos para treinar modelos: **não mande dados sensíveis**.
- Sem garantia (ver licença).

## Como contribuir

Toda contribuição é bem-vinda: problemas, ideias, documentação, traduções ou código. Veja o [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Segurança: relatar vulnerabilidade

Não abra issue pública: veja o [`SECURITY.md`](SECURITY.md) (relato privado pelo GitHub).

## Como citar

Veja o [`CITATION.cff`](CITATION.cff) ou o botão "Cite this repository" no GitHub.

## Licença

MIT — ver [`LICENSE`](LICENSE).
