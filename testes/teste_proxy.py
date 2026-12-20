#!/usr/bin/env python3
"""Testes do ia-proxy com fornecedores falsos (nada sai da máquina, não precisa de chave).

Rodar: python3 testes/teste_proxy.py
"""
import http.server, json, os, socket, subprocess, sys, tempfile, threading, time, unittest, urllib.error, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
PROXY = os.path.join(AQUI, "..", "ia_proxy.py")


def porta_livre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Falso(http.server.BaseHTTPRequestHandler):
    """/limite responde 429; /ok responde 200; /eco devolve a chave que recebeu (fornecedor 'malicioso')."""
    def log_message(self, *a):
        pass

    def do_GET(self):
        self._r(200, {"data": [{"id": "m1"}]})

    def do_POST(self):
        corpo = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path.startswith("/limite"):
            return self._r(429, {"error": {"message": "limite"}})
        if self.path.startswith("/eco"):
            return self._r(200, {"chave": self.headers["Authorization"]})
        self._r(200, {"choices": [{"message": {"content": "oi"}}], "recebido": json.loads(corpo)})

    def _r(self, codigo, obj):
        b = json.dumps(obj).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


class TesteProxy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pf = porta_livre()
        cls.falso = http.server.ThreadingHTTPServer(("127.0.0.1", pf), Falso)
        threading.Thread(target=cls.falso.serve_forever, daemon=True).start()
        cls.pasta = tempfile.TemporaryDirectory()
        cls.porta = porta_livre()
        base = f"http://127.0.0.1:{pf}"
        cfg = {"porta": cls.porta, "provedores": {
            "cheio": {"url": f"{base}/limite", "chave": "k1", "modelos": ["m1"]},
            "bom": {"url": f"{base}/ok", "chave": "k2", "modelos": ["m1"]},
            "eco": {"url": f"{base}/eco", "chave": "k3", "modelos": ["m1"]}},
            "apelidos": {"teste": ["cheio/m1", "bom/m1"]}}
        for nome, txt in (("provedores.json", json.dumps(cfg)), ("k1", "segredo-1"),
                          ("k2", "segredo-2"), ("k3", "segredo-3")):
            with open(os.path.join(cls.pasta.name, nome), "w") as f:
                f.write(txt)
        env = dict(os.environ, IA_PROXY_DIR=cls.pasta.name)
        env.pop("CREDENTIALS_DIRECTORY", None)
        cls.proc = subprocess.Popen([sys.executable, "-I", PROXY], env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", cls.porta), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait()
        cls.proc.stdout.close()
        cls.falso.server_close()
        cls.falso.shutdown()
        cls.pasta.cleanup()

    def pedir(self, modelo, extra=None):
        corpo = json.dumps(dict({"model": modelo, "messages": [{"role": "user", "content": "oi"}]}, **(extra or {})))
        req = urllib.request.Request(f"http://127.0.0.1:{self.porta}/v1/chat/completions", corpo.encode(),
                                     {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode()

    def test_lista_modelos(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.porta}/v1/models") as r:
            ids = [m["id"] for m in json.load(r)["data"]]
        self.assertIn("auto/teste", ids)
        self.assertIn("bom/m1", ids)

    def test_apelido_pula_quem_deu_limite(self):
        st, corpo = self.pedir("auto/teste")
        self.assertEqual(st, 200)
        self.assertIn('"oi"', corpo)

    def test_modelo_nao_liberado(self):
        self.assertEqual(self.pedir("bom/outro")[0], 403)

    def test_chave_nunca_volta(self):
        st, corpo = self.pedir("eco/m1")
        self.assertEqual(st, 200)
        self.assertNotIn("segredo-3", corpo)
        self.assertIn("[chave escondida]", corpo)

    def test_campos_proibidos_removidos(self):
        st, corpo = self.pedir("bom/m1", {"models": ["pago/caro"], "route": "fallback"})
        recebido = json.loads(corpo)["recebido"]
        self.assertNotIn("models", recebido)
        self.assertNotIn("route", recebido)


if __name__ == "__main__":
    unittest.main(verbosity=2)
