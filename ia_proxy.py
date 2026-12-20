#!/usr/bin/env python3
"""ia-proxy: junta vários fornecedores de IA (planos grátis) num endereço só, sem mostrar as chaves.

Escuta só em 127.0.0.1 e fala o formato compatível com OpenAI:
  GET  /v1/models             modelos liberados
  POST /v1/chat/completions   o campo "model" é "<fornecedor>/<modelo>", ex.: "groq/openai/gpt-oss-120b",
                              ou "auto/<apelido>", ex.: "auto/codigo": tenta os modelos do apelido em ordem e
                              pula para o próximo quando um dá limite (429), erro do fornecedor (5xx) ou cai.
                              Modelo que deu limite fica "descansando" um tempo e é pulado nos próximos pedidos.

As chaves e a lista de fornecedores ficam numa pasta que só o proxy lê. Em produção, o systemd entrega
essa pasta (LoadCredential, de /etc/ia-proxy/, só root): quem usa o proxy (um agente de IA, por exemplo)
não lê as chaves nem muda para onde elas vão. Para testar, a pasta pode ser indicada em IA_PROXY_DIR.
Só biblioteca padrão do Python (3.8+). Licença MIT.
"""
import fnmatch
import http.server
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

CRED = os.environ.get("CREDENTIALS_DIRECTORY") or os.environ.get("IA_PROXY_DIR", "config")
TAMANHO_MAX = 16 * 1024 * 1024      # corpo do pedido (contexto grande de código cabe folgado)
TEMPO_MAX = 600                     # resposta do fornecedor, em segundos
SIMULTANEOS = 8                     # pedidos ao mesmo tempo
CAMPOS_PROIBIDOS = ("models", "plugins", "route")  # trocariam o modelo ou ligariam extras pagos
AGENTE = "ia-proxy/1"
TROCAR_SE = {404, 408, 409, 422, 429, 500, 502, 503, 504, 529}  # nestes erros o apelido tenta o próximo modelo
# 422: filtro de conteúdo de alguns fornecedores recusa o pedido; troca de modelo sem pôr este de descanso
                                    # (404: o OpenRouter usa para "nenhum servidor aceita o pedido", ex.: privacidade)
DESCANSO_LIMITE = 60                # segundos sem usar um modelo que deu 429 (se ele não disser quanto)
DESCANSO_ERRO = 30                  # idem para 5xx ou fornecedor fora do ar
DESCANSO_404 = 600                  # 404 não passa sozinho: pula o modelo por 10 min
DESCANSO_DIA = 3600                 # cota diária do modelo acabou (Gemini): pula por 1 h e tenta de novo
SAIDA_MAX_APELIDO = 16384           # teto de max_tokens nos apelidos (a Groq recusa mais que isso com 400)

vagas = threading.BoundedSemaphore(SIMULTANEOS)
cache_modelos = {}                  # fornecedor -> (hora, [ids])
descanso = {}                       # "fornecedor/modelo" -> hora (monotonic) em que volta a ser usado


def log(msg):
    print(msg, flush=True)


def ler_credencial(nome):
    with open(os.path.join(CRED, nome), encoding="utf-8") as f:
        return f.read().strip()


def carregar_config():
    cfg = json.loads(ler_credencial("provedores.json"))
    porta = int(cfg.get("porta", 4010))
    provs = {}
    for nome, p in cfg["provedores"].items():
        url = p["url"].rstrip("/")
        partes = urllib.parse.urlsplit(url)
        # https sempre; http só para o teste local
        if partes.scheme != "https" and partes.hostname != "127.0.0.1":
            sys.exit(f"ERRO: {nome}: o endereço precisa ser https")
        if "/" in nome or not p.get("modelos"):
            sys.exit(f"ERRO: {nome}: nome com barra ou sem modelos")
        if nome == "auto":
            sys.exit("ERRO: 'auto' é reservado para os apelidos")
        provs[nome] = {"url": url, "chave": ler_credencial(p["chave"]), "modelos": list(p["modelos"])}
    apelidos = {}
    for apelido, alvos in cfg.get("apelidos", {}).items():
        lista = []
        for alvo in alvos:
            nome, _, modelo = alvo.partition("/")
            if nome not in provs or not modelo or not liberado(provs[nome], modelo):
                sys.exit(f"ERRO: apelido {apelido}: {alvo} não é um modelo liberado")
            lista.append((nome, modelo))
        if not lista:
            sys.exit(f"ERRO: apelido {apelido} sem modelos")
        apelidos[apelido] = lista
    return porta, provs, apelidos


def liberado(prov, modelo):
    return any(fnmatch.fnmatchcase(modelo, m) for m in prov["modelos"])


PORTA, PROVEDORES, APELIDOS = carregar_config()
CHAVES = [p["chave"].encode() for p in PROVEDORES.values() if p["chave"]]


def esconder(dados):
    """Cinto de segurança: se um fornecedor devolver a chave, ela não sai daqui."""
    for c in CHAVES:
        dados = dados.replace(c, b"[chave escondida]")
    return dados


def descansar(alvo, segundos):
    descanso[alvo] = time.monotonic() + segundos


def cota_diaria(nome, corpo):
    """429 por cota do DIA: devolve (segundos, todos_do_fornecedor) ou None.
    OpenRouter: os :free dividem 50 pedidos/dia na conta toda, então pula todos até a virada (X-RateLimit-Reset)."""
    if nome == "openrouter" and b"free-models-per-day" in corpo:
        try:
            reset = int(json.loads(corpo)["error"]["metadata"]["headers"]["X-RateLimit-Reset"]) / 1000
            return min(max(reset - time.time(), 60), 86400), True
        except (ValueError, KeyError, TypeError):
            return 3600, True
    if b"PerDay" in corpo or b"per day" in corpo.lower() or b"free_tier_requests" in corpo:
        return DESCANSO_DIA, False
    return None


def segundos_de(cabecalhos):
    """Quanto o fornecedor pediu para esperar (Retry-After), entre 1 s e 1 h; senão o padrão."""
    try:
        return min(max(float(cabecalhos.get("Retry-After", "")), 1), 3600)
    except (TypeError, ValueError):
        return DESCANSO_LIMITE


def corpo_para(pedido, nome):
    """O Gemini recusa (400) chamadas de ferramenta antigas sem a "thought_signature" dele, o que acontece
    quando outro modelo do apelido respondeu antes na mesma conversa. Assinatura-coringa documentada
    pelo Google para chamadas que não vieram do Gemini (ai.google.dev, thought signatures)."""
    if nome != "gemini":
        return json.dumps(pedido).encode()
    copia = dict(pedido, messages=[dict(m) for m in pedido.get("messages", []) if isinstance(m, dict)])
    for m in copia["messages"]:
        if m.get("role") == "assistant" and isinstance(m.get("tool_calls"), list):
            chamadas = []
            for c in m["tool_calls"]:
                c = dict(c) if isinstance(c, dict) else c
                if isinstance(c, dict):
                    extra = c.get("extra_content") if isinstance(c.get("extra_content"), dict) else {}
                    google = extra.get("google") if isinstance(extra.get("google"), dict) else {}
                    if not google.get("thought_signature"):
                        c["extra_content"] = dict(extra, google=dict(google, thought_signature="skip_thought_signature_validator"))
                chamadas.append(c)
            m["tool_calls"] = chamadas
    return json.dumps(copia).encode()


def pedir(prov, caminho, corpo=None):
    req = urllib.request.Request(prov["url"] + caminho, data=corpo, method="POST" if corpo else "GET")
    req.add_header("Authorization", "Bearer " + prov["chave"])
    req.add_header("User-Agent", AGENTE)
    if corpo:
        req.add_header("Content-Type", "application/json")
    return urllib.request.urlopen(req, timeout=TEMPO_MAX)


def modelos_de(nome, prov):
    """Nomes fixos da config + os do fornecedor que batem com os padrões (cache de 10 min)."""
    fixos = [m for m in prov["modelos"] if not any(c in m for c in "*?[")]
    if len(fixos) == len(prov["modelos"]):
        return fixos
    hora, ids = cache_modelos.get(nome, (0, None))
    if ids is None or time.monotonic() - hora > 600:
        try:
            with pedir(prov, "/models") as r:
                ids = [m["id"] for m in json.load(r).get("data", []) if liberado(prov, m["id"])]
            cache_modelos[nome] = (time.monotonic(), ids)
        except Exception as e:
            log(f"{nome}: não consegui listar os modelos ({type(e).__name__})")
            ids = ids or []
    return sorted(set(fixos) | set(ids))


class Proxy(http.server.BaseHTTPRequestHandler):
    server_version = AGENTE
    sys_version = ""

    def log_message(self, *args):     # sem log padrão (teria caminhos e IPs a cada pedido)
        pass

    def responder(self, codigo, dados, tipo="application/json"):
        corpo = dados if isinstance(dados, bytes) else json.dumps(dados, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def erro(self, codigo, msg):
        self.responder(codigo, {"error": {"message": msg, "type": "ia-proxy"}})

    def do_GET(self):
        if self.path.rstrip("/") not in ("/v1/models", "/models"):
            return self.erro(404, "caminho desconhecido")
        dados = [{"id": f"{n}/{m}", "object": "model", "owned_by": n}
                 for n, p in PROVEDORES.items() for m in modelos_de(n, p)]
        dados = [{"id": f"auto/{a}", "object": "model", "owned_by": "auto"} for a in APELIDOS] + dados
        self.responder(200, {"object": "list", "data": dados})

    def do_POST(self):
        if self.path.rstrip("/") not in ("/v1/chat/completions", "/chat/completions"):
            return self.erro(404, "caminho desconhecido")
        try:
            tamanho = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            tamanho = -1
        if not 0 < tamanho <= TAMANHO_MAX:
            return self.erro(413, "corpo ausente ou grande demais")
        try:
            pedido = json.loads(self.rfile.read(tamanho))
            nome, _, modelo = str(pedido["model"]).partition("/")
        except (ValueError, KeyError, TypeError):
            return self.erro(400, "JSON inválido ou sem o campo model")
        if nome == "auto":
            if modelo not in APELIDOS:
                return self.erro(403, f"apelido desconhecido: {modelo}")
            agora = time.monotonic()
            alvos = [a for a in APELIDOS[modelo] if descanso.get(f"{a[0]}/{a[1]}", 0) <= agora]
            if not alvos:
                volta = min(descanso[f"{n}/{m}"] for n, m in APELIDOS[modelo]) - agora
                log(f"auto/{modelo} -> 429 (todos descansando)")
                return self.erro(429, f"todos os modelos de auto/{modelo} no limite; tente em {volta:.0f} s")
            rotulo = f"auto/{modelo} > "
        else:
            prov = PROVEDORES.get(nome)
            if not prov or not modelo or not liberado(prov, modelo):
                return self.erro(403, f"modelo não liberado: {pedido.get('model')}")
            alvos, rotulo = [(nome, modelo)], ""
        for campo in CAMPOS_PROIBIDOS:
            pedido.pop(campo, None)
        if rotulo:                            # apelido: cabe em todos os modelos da lista
            for campo in ("max_tokens", "max_completion_tokens"):
                if isinstance(pedido.get(campo), int) and pedido[campo] > SAIDA_MAX_APELIDO:
                    pedido[campo] = SAIDA_MAX_APELIDO
        if not vagas.acquire(blocking=False):
            return self.erro(429, "muitos pedidos ao mesmo tempo no proxy")
        try:
            falha = None
            for nome, modelo in alvos:
                falha = self.tentar(pedido, nome, modelo, rotulo, ultimo=(nome, modelo) == alvos[-1])
                if falha is None:
                    return
            self.responder(*falha)            # todos falharam: devolve o último erro
        finally:
            vagas.release()

    def tentar(self, pedido, nome, modelo, rotulo, ultimo):
        """Manda o pedido a um modelo. Devolve None se respondeu; ou o erro, se vale tentar o próximo."""
        alvo, prov = f"{nome}/{modelo}", PROVEDORES[nome]
        pedido["model"] = modelo
        inicio, status, enviado = time.monotonic(), 0, 0
        try:
            try:
                resp = pedir(prov, "/chat/completions", corpo_para(pedido, nome))
            except urllib.error.HTTPError as e:
                status = e.code
                corpo = esconder(e.read(1024 * 1024))
                diaria = cota_diaria(nome, corpo) if e.code == 429 else None
                if diaria and diaria[1]:
                    for outros in APELIDOS.values():
                        for n, m in outros:
                            if n == nome:
                                descansar(f"{n}/{m}", diaria[0])
                elif diaria:
                    descansar(alvo, diaria[0])
                elif e.code in TROCAR_SE and e.code != 422:
                    descansar(alvo, segundos_de(e.headers) if e.code == 429
                              else DESCANSO_404 if e.code == 404 else DESCANSO_ERRO)
                falha = (e.code, corpo, e.headers.get("Content-Type", "application/json"))
                trocar = e.code in TROCAR_SE or (e.code == 400 and b"thought_signature" in corpo)
                if trocar and not ultimo:
                    return falha
                self.responder(*falha)
                return None
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                status = 502
                descansar(alvo, DESCANSO_ERRO)
                corpo = json.dumps({"error": {"message": f"fornecedor fora do ar ({type(e).__name__})",
                                              "type": "ia-proxy"}}).encode()
                if not ultimo:
                    return (502, corpo)
                self.responder(502, corpo)
                return None
            with resp:
                status = resp.status
                self.send_response(status)
                self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()            # sem tamanho: o fim da conexão marca o fim (serve para streaming)
                while bloco := resp.read1(65536):
                    self.wfile.write(esconder(bloco))
                    self.wfile.flush()
                    enviado += len(bloco)
        except (BrokenPipeError, ConnectionResetError):
            status = status or 499
        finally:
            log(f"{rotulo}{alvo} -> {status} ({enviado} bytes, {time.monotonic() - inicio:.1f} s)")
        return None


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORTA), Proxy)
    srv.daemon_threads = True
    log(f"ia-proxy em http://127.0.0.1:{PORTA}/v1 com: {', '.join(PROVEDORES)}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
