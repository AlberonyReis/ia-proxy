# Política de segurança

🇺🇸 English below.

## Versões com correção de segurança

| Versão | Recebe correção |
|---|---|
| 1.x (a mais recente) | ✅ |
| anteriores | ❌ |

## Como relatar uma vulnerabilidade

**Não abra uma issue pública.** Use o relato privado do GitHub:
aba **Security** → **Report a vulnerability**
([link direto](https://github.com/AlberonyReis/ia-proxy/security/advisories/new)).
Só o mantenedor vê o relato.

Ajuda informar: o que acontece, como reproduzir, a versão e o impacto.
**Não mande chaves ou senhas reais**: use valores de exemplo.

Prazos (projeto mantido por uma pessoa, em tempo livre):
- resposta inicial em até **7 dias**;
- correção ou plano em até **30 dias** para problemas confirmados.

Depois da correção, publico uma versão nova e, se você quiser, dou o crédito pelo relato.

## O que é considerado vulnerabilidade aqui

- vazamento de chave de API (no log, na resposta, num erro);
- um jeito de o cliente do proxy mandar a chave para um endereço que não está no `provedores.json`;
- usar modelos ou recursos pagos que não foram liberados;
- o proxy aceitar conexões de fora de 127.0.0.1;
- falhas nas proteções do `ia-proxy.service`.

## O que fica de fora

- limites, cotas ou problemas dos próprios fornecedores (Groq, Gemini, OpenRouter, NVIDIA);
- quem já tem acesso de root ou ao usuário do serviço na máquina;
- o proxy não ter senha: ele foi feito para escutar só em 127.0.0.1 (ver README).

---

# Security policy (English)

- **Supported:** latest 1.x release.
- **Report privately**, never in a public issue: **Security** tab → **Report a vulnerability**
  ([direct link](https://github.com/AlberonyReis/ia-proxy/security/advisories/new)). Don't include real keys or passwords.
- First response within **7 days**; fix or plan within **30 days** for confirmed issues. Credit given if you wish.
- **In scope:** key leaks, sending a key to a non-configured URL, using non-allowed or paid models, accepting non-local connections, weaknesses in the systemd hardening.
- **Out of scope:** provider-side limits or issues; attackers who already have root; the proxy having no password (by design, localhost only).
