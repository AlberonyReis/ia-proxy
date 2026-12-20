# Como contribuir

🇺🇸 English below.

Toda contribuição é bem-vinda: relatar um problema, sugerir uma ideia, melhorar a documentação, traduzir ou mandar código.

## Relatar um problema ou sugerir algo

Abra uma [issue](https://github.com/AlberonyReis/ia-proxy/issues/new/choose). Ajuda muito informar: o que você fez, o que esperava, o que aconteceu,
o sistema operacional, a versão do Python e fornecedor e modelo, mensagem de erro do proxy (`journalctl -u ia-proxy`).

> ⚠️ **Nunca coloque em issues ou pull requests:** chaves de API, o seu `provedores.json` real ou logs com endereços internos.
> Tudo aqui é público.

## Mandar código (pull request)

1. Faça um fork e crie um branch a partir do `main`.
2. Mantenha a mudança pequena e focada em um assunto.
3. Rode os testes antes de enviar:
   ```bash
   python3 testes/teste_proxy.py
   ```
   Se mudar o comportamento, acrescente ou ajuste um teste.
4. Só biblioteca padrão do Python, sem dependências novas (a não ser que combinemos antes na issue).
5. Descreva no pull request o que muda e por quê.

Todo pull request é revisado antes de entrar. Os testes automáticos de quem contribui pela primeira vez só rodam
depois da aprovação do mantenedor — é normal o pull request ficar esperando um pouco.

Ao contribuir, você concorda que a sua contribuição fica sob a mesma licença do projeto (MIT).

Comentários, mensagens e documentação podem ser em português ou inglês. Ao participar, siga o [código de conduta](CODE_OF_CONDUCT.md).

---

# Contributing

Every contribution is welcome: bug reports, ideas, documentation, translations or code.

- **Issues:** open one [here](https://github.com/AlberonyReis/ia-proxy/issues/new/choose) with what you did, what you expected, what happened, OS,
  Python version and provider and model, proxy error message (`journalctl -u ia-proxy`).
- ⚠️ **Never post** API keys, your real `provedores.json` or logs with internal addresses. Everything here is public.
- **Pull requests:** fork, branch from `main`, keep it small, run `python3 testes/teste_proxy.py`, add/adjust a test if behavior changes,
  standard library only. Every PR is reviewed; first-time contributors' CI runs after maintainer approval.
- Contributions are licensed under the project's MIT license. Portuguese or English are both fine.
