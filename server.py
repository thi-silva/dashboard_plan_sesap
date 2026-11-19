"""
Servidor local do Painel de Demandas Judiciais – SESAP/RN.

Lê a planilha privada com a SUA conta Google (OAuth, somente leitura) e
entrega os dados ao dashboard em http://127.0.0.1:8765

Uso:
    python server.py               # modo normal (lê a planilha no Google)
    python server.py --csv data/geral.csv   # modo offline / demonstração
    python server.py --porta 9000 --sem-navegador
"""
import argparse
import csv
import io
import json
import mimetypes
import sys
import threading
import time
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlparse

BASE = Path(__file__).resolve().parent
WEB_DIR = BASE / "web"
CRED_DIR = BASE / "credenciais"
CONFIG_FILE = BASE / "config.json"

CONFIG_PADRAO = {
    "spreadsheet_id": "195Fy7iX79yqFIp1gGdLBQQmJv-s6Q-govg1o2Kp6Ysw",
    "aba": "Geral",
    "aba_municipios": "Demandas_Municipios",  # opcional: Município | Quantidade
    "porta": 8765,
}
SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
API = "https://sheets.googleapis.com/v4/spreadsheets"


def carregar_config():
    cfg = dict(CONFIG_PADRAO)
    if CONFIG_FILE.exists():
        cfg.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
    return cfg


# ---------------------------------------------------------------- autenticação
class GoogleSheets:
    """Acesso à API do Google Sheets com a conta do usuário (OAuth) ou conta de serviço."""

    def __init__(self):
        self._creds = None
        self._lock = threading.Lock()

    def _obter_credenciais(self):
        from google.auth.transport.requests import Request

        sa_file = CRED_DIR / "service_account.json"
        client_file = CRED_DIR / "client_secret.json"
        token_file = CRED_DIR / "token.json"

        if sa_file.exists():
            from google.oauth2 import service_account
            return service_account.Credentials.from_service_account_file(str(sa_file), scopes=SCOPES)

        from google.oauth2.credentials import Credentials
        creds = None
        if token_file.exists():
            creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)
        if creds and creds.valid:
            return creds
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                token_file.write_text(creds.to_json(), encoding="utf-8")
                return creds
            except Exception as e:  # token revogado: refaz o login
                print(f"[auth] Não foi possível renovar o token ({e}); refazendo login…")

        if not client_file.exists():
            raise RuntimeError(
                "Credencial não encontrada. Coloque o arquivo 'client_secret.json' "
                f"(OAuth – App para computador) em: {CRED_DIR}  — veja o README."
            )
        from google_auth_oauthlib.flow import InstalledAppFlow
        print("[auth] Abrindo o navegador para você entrar com sua conta Google…")
        flow = InstalledAppFlow.from_client_secrets_file(str(client_file), SCOPES)
        creds = flow.run_local_server(port=0, prompt="consent",
                                      authorization_prompt_message="",
                                      success_message="Login concluído! Pode fechar esta aba e voltar ao painel.")
        token_file.write_text(creds.to_json(), encoding="utf-8")
        print("[auth] Login concluído; token salvo em credenciais/token.json")
        return creds

    def sessao(self):
        from google.auth.transport.requests import AuthorizedSession, Request
        with self._lock:
            if self._creds is None:
                self._creds = self._obter_credenciais()
            elif not self._creds.valid:
                self._creds.refresh(Request())
            return AuthorizedSession(self._creds)

    def ler_aba(self, sid, aba):
        s = self.sessao()
        r = s.get(f"{API}/{sid}/values/{quote(aba)}",
                  params={"valueRenderOption": "FORMATTED_VALUE", "majorDimension": "ROWS"}, timeout=60)
        if r.status_code == 400 and "Unable to parse range" in r.text:
            return None  # aba não existe
        r.raise_for_status()
        return r.json().get("values", [])

    def titulo(self, sid):
        r = self.sessao().get(f"{API}/{sid}", params={"fields": "properties.title"}, timeout=30)
        r.raise_for_status()
        return r.json()["properties"]["title"]


# ---------------------------------------------------------------- dados
def montar_payload(header, linhas, planilha, aba, municipios=None):
    n = len(header)
    rows = [(l + [""] * n)[:n] for l in linhas if any(str(c).strip() for c in l)]
    return {
        "planilha": planilha, "aba": aba, "header": header, "rows": rows,
        "municipios": municipios,
        "atualizadoEm": datetime.now(timezone.utc).isoformat(),
    }


def dados_google(gs, cfg):
    sid = cfg["spreadsheet_id"]
    valores = gs.ler_aba(sid, cfg["aba"])
    if not valores:
        raise RuntimeError(f"A aba '{cfg['aba']}' está vazia ou não existe.")
    municipios = None
    if cfg.get("aba_municipios"):
        mv = gs.ler_aba(sid, cfg["aba_municipios"])
        if mv:
            municipios = []
            for l in mv[1:]:
                if l and str(l[0]).strip():
                    q = str(l[1] if len(l) > 1 else "0").replace(".", "").replace(",", ".")
                    try:
                        q = float(q)
                    except ValueError:
                        q = 0
                    municipios.append({"nome": str(l[0]).strip(), "quantidade": q})
    return montar_payload(valores[0], valores[1:], gs.titulo(sid), cfg["aba"], municipios)


def dados_csv(caminho, cfg):
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        valores = list(csv.reader(f))
    return montar_payload(valores[0], valores[1:], f"Arquivo local ({Path(caminho).name})", cfg["aba"])


# ---------------------------------------------------------------- HTTP
def criar_handler(fonte):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            if "/api/" in self.path:
                sys.stderr.write(f"[{time.strftime('%H:%M:%S')}] {fmt % args}\n")

        def _enviar(self, status, corpo, tipo):
            self.send_response(status)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corpo)

        def do_GET(self):
            caminho = urlparse(self.path).path
            if caminho == "/api/dados":
                inicio = time.time()
                try:
                    payload = fonte()
                    payload["tempoLeituraSeg"] = round(time.time() - inicio, 2)
                    self._enviar(200, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 "application/json; charset=utf-8")
                    print(f"  → {len(payload['rows'])} registros lidos em {payload['tempoLeituraSeg']}s")
                except Exception as e:
                    msg = str(e)
                    if "403" in msg:
                        msg = "Sem permissão (403). Verifique se a API do Google Sheets está ativada e se a conta logada tem acesso à planilha."
                    print(f"  ✗ erro: {e}")
                    self._enviar(500, json.dumps({"erro": msg}, ensure_ascii=False).encode("utf-8"),
                                 "application/json; charset=utf-8")
                return

            arquivo = (WEB_DIR / (caminho.lstrip("/") or "index.html")).resolve()
            if WEB_DIR not in arquivo.parents and arquivo != WEB_DIR or not arquivo.is_file():
                self._enviar(404, b"Nao encontrado", "text/plain; charset=utf-8")
                return
            tipo = mimetypes.guess_type(arquivo.name)[0] or "application/octet-stream"
            if tipo.startswith("text/") or tipo.endswith("javascript"):
                tipo += "; charset=utf-8"
            self._enviar(200, arquivo.read_bytes(), tipo)

    return Handler


def main():
    ap = argparse.ArgumentParser(description="Servidor local do Painel SESAP/RN")
    ap.add_argument("--csv", help="usar um arquivo CSV local em vez da planilha (modo offline)")
    ap.add_argument("--porta", type=int)
    ap.add_argument("--sem-navegador", action="store_true", help="não abrir o navegador automaticamente")
    args = ap.parse_args()

    cfg = carregar_config()
    porta = args.porta or cfg["porta"]
    CRED_DIR.mkdir(exist_ok=True)

    if args.csv:
        fonte = lambda: dados_csv(args.csv, cfg)
        print(f"Modo OFFLINE: lendo {args.csv}")
    else:
        gs = GoogleSheets()
        fonte = lambda: dados_google(gs, cfg)
        print("Verificando acesso à planilha…")
        try:
            gs.sessao()
            print(f"OK – conectado à planilha \"{gs.titulo(cfg['spreadsheet_id'])}\"")
        except Exception as e:
            print(f"\n⚠  {e}\n")
            sys.exit(1)

    srv = ThreadingHTTPServer(("127.0.0.1", porta), criar_handler(fonte))
    url = f"http://127.0.0.1:{porta}/"
    print(f"\nPainel disponível em {url}  (Ctrl+C para encerrar)\n")
    if not args.sem_navegador:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor encerrado.")


if __name__ == "__main__":
    main()
