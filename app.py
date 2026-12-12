"""
Painel de Demandas Judiciais – SESAP/RN (Streamlit)

Pode rodar:
- Online no Streamlit Community Cloud (lendo a planilha privada via st.secrets["gcp_service_account"])
- Localmente (via credenciais/service_account.json, credenciais/token.json ou fallback data/geral.csv)
"""
from __future__ import annotations

import base64
import csv
import json
import re
import time
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

BASE = Path(__file__).resolve().parent
CONFIG_FILE = BASE / "config.json"
CRED_DIR = BASE / "credenciais"
CSV_LOCAL = BASE / "data" / "geral.csv"
CSV_COD_MUNICIPIOS = BASE / "data" / "cod_municipios.csv"
MASCOTE_FILE = BASE / "assets" / "mascote.png"
FAVICON_FILE = BASE / "assets" / "favicon.png"
DEV_FOTO_FILE = BASE / "assets" / "dev_thiago.jpg"
LOGO_CDJ_FILE = BASE / "assets" / "logo_cdj.jpg"
FUSO_RN = timezone(timedelta(hours=-3))  # Horário oficial de Natal/RN (UTC-3)


def agora_rn() -> datetime:
    return datetime.now(FUSO_RN)

CONFIG_PADRAO = {
    "spreadsheet_id": "195Fy7iX79yqFIp1gGdLBQQmJv-s6Q-govg1o2Kp6Ysw",
    "aba": "Geral",
    "aba_cod_municipios": "cod_municipios",
    "aba_municipios": "Demandas_Municipios",
}
SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"

PALETA = [
    "#0b5cad", "#13a77a", "#e8a317", "#7b5cd6", "#d64545",
    "#1aa3b8", "#f07c2a", "#5a8f29", "#c2449f", "#4a6fa5",
]
# Tipos exibidos ao detalhar setores específicos (evita poluição visual com registros residuais)
SETOR_TIPOS_PERMITIDOS = {
    "UNICAT": {"05 – Medicamentos", "22 – Insumos", "19 – Nutrição"},
}

# Competência territorial das 6 Subseções Judiciárias (Jurisdições Federais) da JFRN
REGIOES_FEDERAIS: dict[str, set[str]] = {
    "1ª a 7ª e 14ª Vara - Natal": {
        "AREZ", "BAIA FORMOSA", "BARCELONA", "BOM JESUS", "BREJINHO",
        "CAICARA DO RIO DO VENTO", "CAMPO REDONDO", "CANGUARETAMA",
        "CORONEL EZEQUIEL", "ESPIRITO SANTO", "EXTREMOZ", "GOIANINHA",
        "JACANA", "JANUARIO CICCO", "JAPI", "JUNDIA", "LAGOA D'ANTA",
        "LAGOA DE PEDRAS", "LAGOA DE VELHOS", "LAGOA SALGADA", "LAJES PINTADAS",
        "MACAIBA", "MONTANHAS", "MONTE ALEGRE", "MONTE DAS GAMELEIRAS",
        "NATAL", "NISIA FLORESTA", "NOVA CRUZ", "PARNAMIRIM", "PASSA E FICA",
        "PASSAGEM", "PEDRO VELHO", "SERRA CAIADA", "RIACHUELO", "RUY BARBOSA",
        "SANTA CRUZ", "SANTA MARIA", "SANTO ANTONIO", "SAO BENTO DO TRAIRI",
        "SAO GONCALO DO AMARANTE", "SAO JOSE DE MIPIBU",
        "SAO JOSE DO CAMPESTRE", "SAO PAULO DO POTENGI", "SAO PEDRO",
        "SAO TOME", "SENADOR ELOI DE SOUZA", "SENADOR GEORGINO AVELINO",
        "SERRA DE SAO BENTO", "SERRINHA", "SITIO NOVO", "TANGARA",
        "TIBAU DO SUL", "VARZEA", "VERA CRUZ", "VILA FLOR",
    },
    "8ª, 10ª e 13ª Vara - Mossoró": {
        "APODI", "AREIA BRANCA", "BARAUNA", "CARAUBAS", "FELIPE GUERRA",
        "GOVERNADOR DIX-SEPT ROSADO", "GROSSOS", "JANDUIS", "MOSSORO",
        "PORTO DO MANGUE", "SERRA DO MEL", "TIBAU", "UPANEMA",
    },
    "9ª Vara - Caicó": {
        "ACARI", "CAICO", "CARNAUBA DOS DANTAS", "CERRO CORA", "CRUZETA",
        "CURRAIS NOVOS", "EQUADOR", "FLORANIA", "IPUEIRA",
        "JARDIM DE PIRANHAS", "JARDIM DO SERIDO", "JUCURUTU", "LAGOA NOVA",
        "OURO BRANCO", "PARELHAS", "SANTANA DO SERIDO", "SAO FERNANDO",
        "SAO JOAO DO SABUGI", "SAO JOSE DO SERIDO", "SAO VICENTE",
        "SERRA NEGRA DO NORTE", "TENENTE LAURENTINO CRUZ",
        "TIMBAUBA DOS BATISTAS",
    },
    "11ª Vara - Assú": {
        "ASSU", "AFONSO BEZERRA", "ALTO DO RODRIGUES", "ANGICOS",
        "CAMPO GRANDE", "BODO", "CARNAUBAIS", "FERNANDO PEDROZA", "GALINHOS",
        "GUAMARE", "IPANGUACU", "ITAJA", "LAJES", "MACAU", "PARAU",
        "PEDRO AVELINO", "PENDENCIAS", "SANTANA DO MATOS", "SAO RAFAEL",
        "TRIUNFO POTIGUAR",
    },
    "12ª Vara - Pau dos Ferros": {
        "AGUA NOVA", "ALEXANDRIA", "ALMINO AFONSO", "ANTONIO MARTINS",
        "CORONEL JOAO PESSOA", "DOUTOR SEVERIANO", "ENCANTO",
        "FRANCISCO DANTAS", "FRUTUOSO GOMES", "ITAU", "JOAO DIAS",
        "JOSE DA PENHA", "LUCRECIA", "LUIS GOMES", "MAJOR SALES",
        "MARCELINO VIEIRA", "MARTINS", "MESSIAS TARGINO",
        "OLHO D'AGUA DO BORGES", "PARANA", "PATU", "PAU DOS FERROS",
        "PILOES", "PORTALEGRE", "RAFAEL FERNANDES", "RAFAEL GODEIRO",
        "RIACHO DA CRUZ", "RIACHO DE SANTANA", "RODOLFO FERNANDES",
        "SAO FRANCISCO DO OESTE", "SAO MIGUEL", "SERRINHA DOS PINTOS",
        "SEVERIANO MELO", "TABOLEIRO GRANDE", "TENENTE ANANIAS",
        "UMARIZAL", "VENHA-VER", "VICOSA",
    },
    "15ª Vara - Ceará-Mirim": {
        "BENTO FERNANDES", "CAICARA DO NORTE", "CEARA-MIRIM", "IELMO MARINHO",
        "JANDAIRA", "JARDIM DE ANGICOS", "JOAO CAMARA", "MAXARANGUAPE",
        "PARAZINHO", "PEDRA GRANDE", "PEDRA PRETA", "POCO BRANCO", "PUREZA",
        "RIO DO FOGO", "SAO BENTO DO NORTE", "SAO MIGUEL DO GOSTOSO",
        "TAIPU", "TOUROS",
    },
}

st.set_page_config(
    page_title="Painel de Demandas Judiciais – SESAP/RN",
    page_icon=str(FAVICON_FILE) if FAVICON_FILE.exists() else "📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      .block-container {padding-top: 1.4rem; padding-bottom: 2rem;}
      .sesap-header {
        background: linear-gradient(120deg, #08396b, #0b5cad 60%, #0f7bd8);
        color: #fff; padding: 14px 22px; border-radius: 12px; margin-bottom: 16px;
        display: flex; align-items: center; gap: 16px;
      }
      .sesap-header img.mascote {
        height: 56px; width: auto; flex-shrink: 0;
        filter: drop-shadow(0 2px 6px rgba(0,0,0,0.28));
      }
      .sesap-header h1 {margin: 0; font-size: 1.5rem; font-weight: 700;}
      .sesap-header p {margin: 4px 0 0; opacity: 0.88; font-size: 0.88rem;}
      .dev-card {
        background: #ffffff; border: 1px solid #e3e9f0; border-radius: 10px;
        padding: 10px 18px; margin-bottom: 16px;
        display: flex; align-items: center; justify-content: space-between; gap: 16px;
        flex-wrap: wrap; box-shadow: 0 1px 3px rgba(16,40,70,.04);
      }
      .dev-left { display: flex; align-items: center; gap: 14px; }
      .dev-avatar {
        width: 48px; height: 48px; border-radius: 50%; object-fit: cover;
        border: 2px solid #0b5cad; flex-shrink: 0; background: #fff;
      }
      .dev-info { font-size: 0.84rem; color: #334155; line-height: 1.45; }
      .dev-info b { color: #0f172a; }
      .dev-label { font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.4px; color: #64748b; font-weight: 600; }
      div[data-testid="stMetric"] {
        background: #fff; border: 1px solid #e3e9f0; border-left: 4px solid #0b5cad;
        border-radius: 10px; padding: 12px 14px; box-shadow: 0 1px 3px rgba(16,40,70,.05);
      }
      .empty-box {
        border: 1.5px dashed #cfd9e4; border-radius: 10px; background: #fafcfe;
        padding: 36px 24px; text-align: center; color: #5b6b7d; margin-top: 8px;
      }
    </style>
    """,
    unsafe_allow_html=True,
)


# ------------------------------------------------------------------ utilitários
def carregar_config() -> dict:
    cfg = dict(CONFIG_PADRAO)
    if CONFIG_FILE.exists():
        cfg.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
    return cfg


def norm(s: object) -> str:
    txt = unicodedata.normalize("NFD", str(s or ""))
    txt = "".join(c for c in txt if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", txt).upper().strip()


def fmt(n: float | int) -> str:
    return f"{int(round(n)):,}".replace(",", ".")


def parse_data(s: str) -> pd.Timestamp | None:
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})", str(s or "").strip())
    if not m:
        return None
    try:
        dt = pd.Timestamp(year=int(m[3]), month=int(m[2]), day=int(m[1]))
    except ValueError:
        return None
    hoje = pd.Timestamp(agora_rn().date()) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
    return dt if (dt.year >= 2010 and dt <= hoje) else None


def split_objeto(s: str) -> list[str]:
    s = re.sub(r"\s+", " ", str(s or "").replace('"', "").replace("“", "").replace("”", "")).strip()
    if not s:
        return []
    partes = re.split(r",\s*(?=\d{1,2}\s*[–-])", s)
    out = []
    for p in partes:
        p = p.strip()
        if not p:
            continue
        p = re.sub(r"^(\d{1,2})\s*[–-]\s*", lambda m: f"{m.group(1).zfill(2)} – ", p)
        out.append(p)
    return out


def grupo_objeto(o: str) -> str:
    return "03 – Cirurgias (todas)" if o.startswith("03 –") else o


def split_reu(s: str) -> str:
    ordem = ["Estado", "Município", "União"]
    partes = [p.strip() for p in str(s or "").split(",") if p.strip()]
    if not partes:
        return "Não informado"
    partes.sort(key=lambda x: ordem.index(x) if x in ordem else 99)
    return " + ".join(partes)


def extrair_cod_processo(proc: str) -> str:
    """Extrai os 4 dígitos finais do primeiro número de processo CNJ."""
    primeiro = str(proc or "").split(";")[0].strip()
    m = re.search(r"(\d{4})\s*$", primeiro)
    return m.group(1) if m else ""


def resolver_forum_federal(nome: str) -> str | None:
    """Mapeia o texto da aba cod_municipios (ex.: 'Natal', 'Fórum de Natal' ou '11ª Vara - Assú') para uma das 6 jurisdições."""
    n = norm(nome)
    for prefix in ("FORUM DE ", "FORUM ", "SUBSECAO DE ", "SUBSECAO JUDICIARIA DE "):
        if n.startswith(prefix):
            n = n[len(prefix):].strip()
    if n in ("ACU", "ASSU") or "ASSU" in n:
        return "11ª Vara - Assú"
    for forum in REGIOES_FEDERAIS:
        sede = norm(forum.split(" - ", 1)[-1])
        if n == norm(forum) or n == sede or sede in n:
            return forum
    return None


# ------------------------------------------------------------------ leitura de dados
def _sessao_google():
    """Obtém sessão autenticada via Secrets (Streamlit Cloud), service_account.json ou token.json."""
    from google.auth.transport.requests import AuthorizedSession, Request

    # 1. Streamlit Cloud Secrets (service account)
    try:
        if "gcp_service_account" in st.secrets:
            from google.oauth2 import service_account
            info = dict(st.secrets["gcp_service_account"])
            creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
            return AuthorizedSession(creds), "Google Sheets (ao vivo · Service Account)"
    except Exception:
        pass

    # 2. Arquivo local service_account.json
    sa_file = CRED_DIR / "service_account.json"
    if sa_file.exists():
        from google.oauth2 import service_account
        creds = service_account.Credentials.from_service_account_file(str(sa_file), scopes=SCOPES)
        return AuthorizedSession(creds), "Google Sheets (ao vivo · Service Account)"

    # 3. Token OAuth local (gerado pelo server.py)
    token_file = CRED_DIR / "token.json"
    if token_file.exists():
        from google.oauth2.credentials import Credentials
        creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            token_file.write_text(creds.to_json(), encoding="utf-8")
        if creds and creds.valid:
            return AuthorizedSession(creds), "Google Sheets (ao vivo · OAuth)"

    return None, None


def _ler_aba_google(sessao, sid: str, aba: str) -> list[list[str]] | None:
    r = sessao.get(
        f"{SHEETS_API}/{sid}/values/{quote(aba)}",
        params={"valueRenderOption": "FORMATTED_VALUE", "majorDimension": "ROWS"},
        timeout=60,
    )
    if r.status_code == 400 and "Unable to parse range" in r.text:
        return None
    r.raise_for_status()
    return r.json().get("values", [])


@st.cache_data(ttl=1800, show_spinner=False)
def carregar_dados_brutos() -> dict:
    cfg = carregar_config()
    inicio = time.time()
    sessao, origem_fonte = _sessao_google()

    if sessao is not None:
        sid = cfg["spreadsheet_id"]
        valores = _ler_aba_google(sessao, sid, cfg["aba"])
        if not valores:
            raise RuntimeError(f"A aba '{cfg['aba']}' está vazia ou não foi encontrada.")
        meta_resp = sessao.get(f"{SHEETS_API}/{sid}", params={"fields": "properties.title"}, timeout=30)
        meta_resp.raise_for_status()
        planilha = meta_resp.json()["properties"]["title"]

        municipios = None
        if cfg.get("aba_municipios"):
            mv = _ler_aba_google(sessao, sid, cfg["aba_municipios"])
            if mv:
                municipios = []
                for l in mv[1:]:
                    if l and str(l[0]).strip():
                        q = str(l[1] if len(l) > 1 else "0").replace(".", "").replace(",", ".")
                        try:
                            qf = float(q)
                        except ValueError:
                            qf = 0.0
                        municipios.append({"nome": str(l[0]).strip(), "quantidade": qf})

        cod_municipios: dict[str, str] = {}
        if cfg.get("aba_cod_municipios"):
            cv = _ler_aba_google(sessao, sid, cfg["aba_cod_municipios"])
            if cv:
                for l in cv[1:]:
                    if len(l) >= 2 and str(l[0]).strip() and str(l[1]).strip():
                        cod = re.sub(r"\D", "", str(l[0]).strip()).zfill(4)[-4:]
                        cod_municipios[cod] = str(l[1]).strip()

        header, linhas = valores[0], valores[1:]
    elif CSV_LOCAL.exists():
        with open(CSV_LOCAL, encoding="utf-8-sig", newline="") as f:
            valores = list(csv.reader(f))
        header, linhas = valores[0], valores[1:]
        planilha = f"SESAP – Planilha Principal (cópia local {CSV_LOCAL.name})"
        origem_fonte = "Arquivo local (data/geral.csv)"
        municipios = None
        cod_municipios = {}
        if CSV_COD_MUNICIPIOS.exists():
            with open(CSV_COD_MUNICIPIOS, encoding="utf-8-sig", newline="") as f:
                for l in list(csv.reader(f))[1:]:
                    if len(l) >= 2 and str(l[0]).strip() and str(l[1]).strip():
                        cod = re.sub(r"\D", "", str(l[0]).strip()).zfill(4)[-4:]
                        cod_municipios[cod] = str(l[1]).strip()
    else:
        raise RuntimeError(
            "Nenhuma fonte de dados configurada. Configure `gcp_service_account` nos Secrets "
            "do Streamlit ou exporte `data/geral.csv`."
        )

    n = len(header)
    rows = [(r + [""] * n)[:n] for r in linhas if any(str(c).strip() for c in r)]
    return {
        "planilha": planilha,
        "aba": cfg["aba"],
        "header": header,
        "rows": rows,
        "municipios": municipios,
        "cod_municipios": cod_municipios,
        "origem_fonte": origem_fonte,
        "atualizado_em": agora_rn().strftime("%d/%m/%Y, %H:%M:%S (Natal/RN)"),
        "tempo_seg": round(time.time() - inicio, 2),
    }


@st.cache_data(ttl=1800, show_spinner=False)
def montar_dataframe(payload_key: str, header: list[str], rows: list[list[str]]) -> tuple[pd.DataFrame, bool]:
    H = [norm(h) for h in header]

    def col(*nomes: str) -> int:
        for n in nomes:
            nn = norm(n)
            for i, h in enumerate(H):
                if h == nn or h.startswith(nn):
                    return i
        return -1

    C = {
        "data": col("Data"),
        "proc": col("N° DO PROCESSO", "Nº DO PROCESSO", "N DO PROCESSO"),
        "reu": col("Réu"),
        "sei": col("N° SEI", "Nº SEI"),
        "obj": col("Objeto"),
        "dest": col("Destinatário"),
        "resp": col("Atribuído"),
        "obs": col("Observações"),
        "aut": col("Autuação na CDJ", "Autuação"),
        "origem": col("Origem"),
        "mun": col("Município", "Municipio"),
    }

    def g(r: list[str], i: int) -> str:
        return str(r[i]).strip() if 0 <= i < len(r) and r[i] is not None else ""

    registros = []
    for r in rows:
        objetos = split_objeto(g(r, C["obj"])) or ["Não informado"]
        grupos = list(dict.fromkeys(grupo_objeto(o) for o in objetos))
        setores = [s.strip() for s in g(r, C["dest"]).split(",") if s.strip()] or ["Não informado"]
        aut_raw = g(r, C["aut"])
        data_raw = g(r, C["data"])
        aut_dt = parse_data(aut_raw) or parse_data(data_raw)
        reu_raw = g(r, C["reu"])
        mun = g(r, C["mun"])
        proc = g(r, C["proc"])
        sei = g(r, C["sei"])
        obs = g(r, C["obs"])
        obj_raw = g(r, C["obj"])
        dest_raw = g(r, C["dest"])
        resp = g(r, C["resp"]) or "Não atribuído"
        origem = g(r, C["origem"]) or "Não informado"
        registros.append({
            "aut_raw": aut_raw or data_raw,
            "data": data_raw,
            "aut": aut_dt,
            "proc": proc,
            "reu_raw": reu_raw,
            "reu": split_reu(reu_raw),
            "sei": sei,
            "obj_raw": obj_raw,
            "objetos": objetos,
            "grupos": grupos,
            "dest_raw": dest_raw,
            "setores": setores,
            "resp": resp,
            "origem": origem,
            "obs": obs,
            "mun": mun,
            "cod_comarca": extrair_cod_processo(proc),
            "eh_federal": ".4.05." in proc,
            "busca": norm(" ".join([proc, sei, obs, obj_raw, dest_raw, reu_raw, mun])),
        })
    return pd.DataFrame(registros), C["mun"] >= 0


def _signed_area(ring: list[list[float]]) -> float:
    return 0.5 * sum(
        ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1]
        for i in range(len(ring) - 1)
    )


def _fix_geojson_winding(geo: dict) -> dict:
    """Ajusta a orientação dos anéis do GeoJSON do IBGE para o padrão D3/Plotly."""
    for feat in geo.get("features", []):
        geom = feat.get("geometry", {})
        gtype = geom.get("type")
        if gtype == "Polygon":
            polys = [geom["coordinates"]]
        elif gtype == "MultiPolygon":
            polys = geom["coordinates"]
        else:
            continue
        for poly in polys:
            if poly and _signed_area(poly[0]) > 0:
                poly[0] = list(reversed(poly[0]))
            for hole in poly[1:]:
                if _signed_area(hole) < 0:
                    hole[:] = list(reversed(hole))
    return geo


@st.cache_data(ttl=86400, show_spinner=False)
def carregar_malha_rn() -> tuple[dict, dict[str, str]]:
    geo = _fix_geojson_winding(
        requests.get(
            "https://servicodados.ibge.gov.br/api/v3/malhas/estados/24"
            "?formato=application/vnd.geo+json&intrarregiao=municipio&qualidade=intermediaria",
            timeout=30,
        ).json()
    )
    muns = requests.get(
        "https://servicodados.ibge.gov.br/api/v1/localidades/estados/24/municipios",
        timeout=30,
    ).json()
    nomes = {str(m["id"]): m["nome"] for m in muns}
    return geo, nomes


CORES_FORUM: dict[str, tuple[str, str, str]] = {
    "1ª a 7ª e 14ª Vara - Natal": ("#3b8c66", "#165b3c", "#ffffff"),
    "8ª, 10ª e 13ª Vara - Mossoró": ("#4672b4", "#1d4685", "#ffffff"),
    "9ª Vara - Caicó": ("#b25943", "#732818", "#ffffff"),
    "11ª Vara - Assú": ("#dfa045", "#9a6210", "#0f172a"),
    "12ª Vara - Pau dos Ferros": ("#a855f7", "#6b21a8", "#ffffff"),
    "15ª Vara - Ceará-Mirim": ("#b4c84d", "#6e7e16", "#0f172a"),
}


@st.cache_data(ttl=86400, show_spinner=False)
def preparar_geometria_foruns() -> dict[str, dict]:
    """Pré-calcula IDs, borda externa e centroide de cada uma das 6 jurisdições federais."""
    geo, mun_nomes = carregar_malha_rn()
    feats_por_forum: dict[str, list[dict]] = {f: [] for f in REGIOES_FEDERAIS}
    for feat in geo.get("features", []):
        mid = feat["properties"]["codarea"]
        nn = norm(mun_nomes.get(mid, ""))
        f = next((k for k, mset in REGIOES_FEDERAIS.items() if nn in mset), "1ª a 7ª e 14ª Vara - Natal")
        feats_por_forum[f].append(feat)

    out: dict[str, dict] = {}
    for forum, feats in feats_por_forum.items():
        edge_cnt: Counter[tuple] = Counter()
        edge_coords: dict[tuple, tuple] = {}
        xs_all, ys_all = [], []
        for ft in feats:
            g = ft["geometry"]
            polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
            for poly in polys:
                for ring in poly:
                    for i in range(len(ring) - 1):
                        p1, p2 = ring[i], ring[i + 1]
                        xs_all.append(p1[0])
                        ys_all.append(p1[1])
                        k1 = (round(p1[0], 4), round(p1[1], 4))
                        k2 = (round(p2[0], 4), round(p2[1], 4))
                        ek = (k1, k2) if k1 <= k2 else (k2, k1)
                        edge_cnt[ek] += 1
                        edge_coords[ek] = (p1, p2)
        blon, blat = [], []
        for ek, c in edge_cnt.items():
            if c == 1:
                p1, p2 = edge_coords[ek]
                blon.extend([p1[0], p2[0], None])
                blat.extend([p1[1], p2[1], None])
        out[forum] = {
            "ids": [ft["properties"]["codarea"] for ft in feats],
            "blon": blon,
            "blat": blat,
            "cx": sum(xs_all) / len(xs_all) if xs_all else -36.6,
            "cy": sum(ys_all) / len(ys_all) if ys_all else -5.8,
        }
    return out


def contar_lista(df: pd.DataFrame, col_name: str) -> list[tuple[str, int]]:
    c: Counter[str] = Counter()
    for vals in df[col_name]:
        if isinstance(vals, list):
            for v in vals:
                c[v] += 1
        else:
            c[vals] += 1
    return c.most_common()


# ------------------------------------------------------------------ estado & carga
if "drill_grupo" not in st.session_state:
    st.session_state.drill_grupo = ""
if "ver_todos_tipos" not in st.session_state:
    st.session_state.ver_todos_tipos = False
if "modo_tipo" not in st.session_state:
    st.session_state.modo_tipo = "Agrupado"
if "filtro_cod_nao_mapeado" not in st.session_state:
    st.session_state.filtro_cod_nao_mapeado = ""
if "filtro_cod_escopo" not in st.session_state:
    st.session_state.filtro_cod_escopo = ""
if "nm_df_ver" not in st.session_state:
    st.session_state.nm_df_ver = 0
if "mun_sel" not in st.session_state:
    st.session_state.mun_sel = ""
if "forum_sel" not in st.session_state:
    st.session_state.forum_sel = ""
if "mapa_sel_ver" not in st.session_state:
    st.session_state.mapa_sel_ver = 0
if "det_drill_grupo" not in st.session_state:
    st.session_state.det_drill_grupo = ""
if "det_drill_ver" not in st.session_state:
    st.session_state.det_drill_ver = 0
for _k in ("f_setor", "f_tipo"):
    _pk = f"_pending_{_k}"
    if _pk in st.session_state:
        st.session_state[_k] = st.session_state.pop(_pk)

try:
    payload = carregar_dados_brutos()
except Exception as exc:
    st.error(f"Erro ao carregar dados: {exc}")
    st.stop()

df, tem_municipio = montar_dataframe(
    f"{payload['atualizado_em']}_{len(payload['rows'])}",
    payload["header"],
    payload["rows"],
)

# ------------------------------------------------------------------ cabeçalho
c_head, c_btn = st.columns([5, 1.3], vertical_alignment="center")
with c_head:
    mascote_html = ""
    if MASCOTE_FILE.exists():
        b64 = base64.b64encode(MASCOTE_FILE.read_bytes()).decode("ascii")
        mascote_html = f'<img class="mascote" src="data:image/png;base64,{b64}" alt="Mascote CDJ SESAP/RN">'
    st.markdown(
        f"""
        <div class="sesap-header">
          {mascote_html}
          <div>
            <h1>Painel de Demandas Judiciais – SESAP/RN</h1>
            <p>Fonte: {payload['planilha']} · aba {payload['aba']} · {payload['origem_fonte']} ·
            leitura em {str(payload['tempo_seg']).replace('.', ',')} s · atualizado em <b>{payload['atualizado_em']}</b></p>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
with c_btn:
    if st.button("⟳ Atualizar dados", type="primary", width='stretch'):
        st.cache_data.clear()
        st.rerun()

foto_html = ""
if DEV_FOTO_FILE.exists():
    b64_f = base64.b64encode(DEV_FOTO_FILE.read_bytes()).decode("ascii")
    foto_html = f'<img class="dev-avatar" src="data:image/jpeg;base64,{b64_f}" alt="Thiago Augusto Pereira da Silva">'
logo_html = ""
if LOGO_CDJ_FILE.exists():
    b64_l = base64.b64encode(LOGO_CDJ_FILE.read_bytes()).decode("ascii")
    logo_html = f'<img class="dev-avatar" src="data:image/jpeg;base64,{b64_l}" alt="Central de Demandas Judiciais - SESAP/RN">'
st.markdown(
    f"""
    <div class="dev-card">
      <div class="dev-left">
        {foto_html}
        <div class="dev-info">
          <div class="dev-label">Plataforma desenvolvida por</div>
          <div><b>Servidor:</b> Thiago Augusto Pereira da Silva &nbsp;·&nbsp; <b>Matrícula:</b> 229.392-7 &nbsp;·&nbsp; <b>Setor:</b> Central de Demandas Judiciais</div>
        </div>
      </div>
      {logo_html}
    </div>
    """,
    unsafe_allow_html=True,
)

# ------------------------------------------------------------------ filtros (sidebar)
with st.sidebar:
    st.header("Filtros")
    setores_opts = ["Todos"] + [k for k, _ in contar_lista(df, "setores")]
    tipos_opts = ["Todos"] + [k for k, _ in contar_lista(df, "grupos" if st.session_state.modo_tipo == "Agrupado" else "objetos")]
    reus_opts = ["Todos"] + [k for k, _ in contar_lista(df, "reu")]
    origens_opts = ["Todos"] + [k for k, _ in contar_lista(df, "origem")]

    f_setor = st.selectbox("Setor (Destinatário)", setores_opts, key="f_setor")
    if f_setor == "Todos":
        f_setor = ""
    f_tipo = st.selectbox("Tipo de processo (Objeto)", tipos_opts, key="f_tipo")
    if f_tipo == "Todos":
        f_tipo = ""
    f_reu = st.selectbox("Réu", reus_opts, key="f_reu")
    if f_reu == "Todos":
        f_reu = ""
    f_origem = st.selectbox("Origem", origens_opts, key="f_origem")
    if f_origem == "Todos":
        f_origem = ""

    periodo = st.radio("Período rápido", ["Tudo", "30 dias", "90 dias", "Quadrimestre", "Ano atual", "Personalizado"], horizontal=True, key="f_periodo")
    hoje = agora_rn().date()
    f_ini, f_fim = None, None
    if periodo == "30 dias":
        f_ini, f_fim = hoje - timedelta(days=30), hoje
    elif periodo == "90 dias":
        f_ini, f_fim = hoje - timedelta(days=90), hoje
    elif periodo == "Quadrimestre":
        anos_disp = sorted({int(y) for y in df["aut"].dropna().dt.year.unique()} | {hoje.year}, reverse=True)
        quad_opts = [
            "1º Quadrimestre (Jan–Abr)",
            "2º Quadrimestre (Mai–Ago)",
            "3º Quadrimestre (Set–Dez)",
        ]
        quad_atual_idx = (hoje.month - 1) // 4
        c1, c2 = st.columns(2)
        quad_sel = c1.selectbox("Quadrimestre", quad_opts, index=quad_atual_idx, key="f_quad_num")
        ano_sel = c2.selectbox("Ano", anos_disp, index=anos_disp.index(hoje.year), key="f_quad_ano")
        if quad_sel.startswith("1º"):
            f_ini, f_fim = hoje.replace(year=ano_sel, month=1, day=1), hoje.replace(year=ano_sel, month=4, day=30)
        elif quad_sel.startswith("2º"):
            f_ini, f_fim = hoje.replace(year=ano_sel, month=5, day=1), hoje.replace(year=ano_sel, month=8, day=31)
        else:
            f_ini, f_fim = hoje.replace(year=ano_sel, month=9, day=1), hoje.replace(year=ano_sel, month=12, day=31)
    elif periodo == "Ano atual":
        f_ini, f_fim = hoje.replace(month=1, day=1), hoje
    elif periodo == "Personalizado":
        c1, c2 = st.columns(2)
        f_ini = c1.date_input("De", value=None, format="DD/MM/YYYY")
        f_fim = c2.date_input("Até", value=None, format="DD/MM/YYYY")

    f_busca = st.text_input("Buscar (nº processo, SEI, observações…)", key="f_busca")

    if st.button("Limpar filtros", width='stretch'):
        for k in ["f_setor", "f_tipo", "f_reu", "f_origem", "f_busca", "f_periodo", "f_quad_num", "f_quad_ano"]:
            if k in st.session_state:
                del st.session_state[k]
        st.session_state.drill_grupo = ""
        st.session_state.ver_todos_tipos = False
        st.session_state.filtro_cod_nao_mapeado = ""
        st.session_state.filtro_cod_escopo = ""
        st.session_state.mun_sel = ""
        st.session_state.forum_sel = ""
        st.session_state.det_drill_grupo = ""
        st.session_state.nm_df_ver += 1
        st.session_state.mapa_sel_ver += 1
        st.rerun()

# Aplica filtros
mask = pd.Series(True, index=df.index)
if f_setor:
    mask &= df["setores"].apply(lambda xs: f_setor in xs)
if f_tipo:
    mask &= df.apply(lambda r: f_tipo in r["objetos"] or f_tipo in r["grupos"], axis=1)
if f_reu:
    mask &= df["reu"] == f_reu
if f_origem:
    mask &= df["origem"] == f_origem
if f_ini is not None:
    ini_ts = pd.Timestamp(f_ini)
    mask &= df["aut"].notna() & (df["aut"] >= ini_ts)
if f_fim is not None:
    fim_ts = pd.Timestamp(f_fim) + pd.Timedelta(hours=23, minutes=59, seconds=59)
    mask &= df["aut"].notna() & (df["aut"] <= fim_ts)
if f_busca.strip():
    nb = norm(f_busca)
    mask &= df["busca"].str.contains(re.escape(nb), regex=True)

dff = df[mask].copy()

# ------------------------------------------------------------------ KPIs
total_geral = len(df)
total_filt = len(dff)
setores_cnt = contar_lista(dff, "setores")
tipos_cnt = contar_lista(dff, "objetos")

agora = pd.Timestamp(agora_rn().replace(tzinfo=None))
d30 = agora - pd.Timedelta(days=30)
d60 = agora - pd.Timedelta(days=60)
u30 = int((dff["aut"].notna() & (dff["aut"] >= d30) & (dff["aut"] <= agora)).sum())
p30 = int((dff["aut"].notna() & (dff["aut"] >= d60) & (dff["aut"] < d30)).sum())
var_pct = ((u30 - p30) / p30 * 100) if p30 else None

com_data = dff[dff["aut"].notna()]
meses_unicos = com_data["aut"].dt.to_period("M").nunique() if len(com_data) else 0
media_mensal = round(len(com_data) / meses_unicos) if meses_unicos else 0

k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric("Registros exibidos", fmt(total_filt), f"{(total_filt / total_geral * 100):.1f}% do total".replace(".", ",") if total_geral else "")
k2.metric("Total na planilha", fmt(total_geral), "aba Geral")
k3.metric("Setores demandados", fmt(len(setores_cnt)), f"Top: {setores_cnt[0][0]}" if setores_cnt else None)
k4.metric("Tipos de processo", fmt(len(tipos_cnt)), tipos_cnt[0][0].split("–", 1)[-1].strip()[:22] if tipos_cnt else None)
k5.metric("Últimos 30 dias", fmt(u30), f"{var_pct:+.0f}% vs. 30d ant." if var_pct is not None else "sem base", delta_color="inverse")
k6.metric("Média mensal", fmt(media_mensal), "autuações/mês")

# ------------------------------------------------------------------ Evolução mensal
st.subheader("Evolução mensal de autuações na CDJ")
if len(com_data):
    ym = com_data["aut"].dt.year * 12 + (com_data["aut"].dt.month - 1)
    cont_m = ym.value_counts().sort_index()
    pico = int(cont_m.max())
    limiar = max(2, pico * 0.05)
    validos = cont_m[cont_m >= limiar].index
    k_min = int(validos.min()) if len(validos) else int(cont_m.index.min())
    k_max = int(cont_m.index.max())
    omitidos = int((ym < k_min).sum())

    meses_pt = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
    labels, vals = [], []
    for k in range(k_min, k_max + 1):
        labels.append(f"{meses_pt[k % 12]}/{str(k // 12)[2:]}")
        vals.append(int(cont_m.get(k, 0)))

    tend = [None if i < 2 else round((vals[i] + vals[i - 1] + vals[i - 2]) / 3) for i in range(len(vals))]
    if omitidos:
        st.caption(f"{fmt(omitidos)} registros anteriores a {meses_pt[k_min % 12]}/{k_min // 12} não exibidos no gráfico para preservar a escala.")

    fig_m = go.Figure()
    fig_m.add_trace(go.Bar(x=labels, y=vals, name="Autuações", marker_color="#0b5cad"))
    fig_m.add_trace(go.Scatter(x=labels, y=tend, name="Tendência (média 3 meses)", mode="lines", line=dict(color="#e8a317", width=2.5)))
    fig_m.update_layout(height=300, margin=dict(l=10, r=10, t=20, b=10), legend=dict(orientation="h", y=1.12, x=1, xanchor="right"), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    fig_m.update_yaxes(gridcolor="#eef2f6")
    st.plotly_chart(fig_m, width='stretch')
else:
    st.info("Sem datas de autuação válidas para os filtros atuais.")

# ------------------------------------------------------------------ Setores & Tipos
col_setor, col_tipo = st.columns(2)

with col_setor:
    st.subheader("Processos por setor")
    st.caption("Clique em um setor para ver os tipos de processo movimentados para lá · processos com vários setores contam para cada um")
    top_setores = setores_cnt[:15]
    if top_setores:
        s_labels = [p[0] for p in reversed(top_setores)]
        s_vals = [p[1] for p in reversed(top_setores)]
        cores_s = ["#0b5cad" if (not f_setor or lbl == f_setor) else "#a9c5e3" for lbl in s_labels]
        fig_s = go.Figure(go.Bar(x=s_vals, y=s_labels, orientation="h", marker_color=cores_s, text=s_vals, textposition="outside"))
        fig_s.update_layout(height=430, margin=dict(l=10, r=30, t=10, b=10), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
        fig_s.update_xaxes(gridcolor="#eef2f6")
        ev_s = st.plotly_chart(fig_s, width='stretch', on_select="rerun", selection_mode="points", key="chart_setor")
        if ev_s and ev_s.selection and ev_s.selection.get("points"):
            clicado = ev_s.selection["points"][0]["y"]
            if clicado != f_setor:
                st.session_state["_pending_f_setor"] = clicado
                st.session_state.drill_grupo = ""
                st.rerun()
    else:
        st.info("Nenhum setor encontrado.")

with col_tipo:
    mostrar_tipos = bool(f_setor or st.session_state.ver_todos_tipos)
    c_t_head, c_t_ctrl = st.columns([3, 2], vertical_alignment="center")
    with c_t_ctrl:
        st.radio("Modo", ["Agrupado", "Detalhado"], horizontal=True, label_visibility="collapsed", key="modo_tipo")

    if not mostrar_tipos:
        with c_t_head:
            st.subheader("Tipos de processo mais demandados")
        st.caption("Selecione um setor ao lado para detalhar as demandas")
        st.markdown(
            '<div class="empty-box">Clique em uma barra de <b>Processos por setor</b> ao lado '
            "para visualizar quais tipos de demanda chegam àquele setor.</div>",
            unsafe_allow_html=True,
        )
        if setores_cnt:
            st.write("")
            atalhos = st.columns(min(5, len(setores_cnt)))
            for idx, (s_nome, s_qtd) in enumerate(setores_cnt[:5]):
                if atalhos[idx].button(f"{s_nome} ({fmt(s_qtd)})", width='stretch', key=f"atl_{s_nome}"):
                    st.session_state["_pending_f_setor"] = s_nome
                    st.session_state.drill_grupo = ""
                    st.rerun()
        if st.button("Ver visão geral de todos os setores", width='stretch'):
            st.session_state.ver_todos_tipos = True
            st.rerun()
    else:
        escopo = f"em {f_setor}" if f_setor else "(todos os setores)"
        if st.session_state.drill_grupo:
            with c_t_head:
                st.subheader(f"{st.session_state.drill_grupo} {escopo}")
            if st.button("‹ Voltar às categorias"):
                st.session_state.drill_grupo = ""
                if str(f_tipo).startswith("03 –"):
                    st.session_state["_pending_f_tipo"] = "Todos"
                st.rerun()
            pares_t = contar_lista(
                pd.DataFrame({"objetos": dff["objetos"].apply(lambda xs: [o for o in xs if grupo_objeto(o) == st.session_state.drill_grupo])}),
                "objetos",
            )
            pares_t = [(k, v) for k, v in pares_t if k]
        else:
            with c_t_head:
                st.subheader(f"Tipos de processo {escopo}")
            permitidos = SETOR_TIPOS_PERMITIDOS.get(f_setor)
            col_t = "grupos" if st.session_state.modo_tipo == "Agrupado" else "objetos"
            pares_t = contar_lista(dff, col_t)
            if permitidos:
                pares_t = [(k, v) for k, v in pares_t if k in permitidos]
                st.caption("Principais demandas do setor · clique em uma barra para filtrar")
            elif st.session_state.modo_tipo == "Agrupado":
                st.caption('Clique em "03 – Cirurgias (todas)" para abrir as especialidades ou em outro tipo para filtrar')
            else:
                st.caption("Clique em uma barra para filtrar")

        top_t = pares_t[:15]
        if top_t:
            t_labels = [p[0] for p in reversed(top_t)]
            t_vals = [p[1] for p in reversed(top_t)]
            cores_t = ["#13a77a" if (not f_tipo or lbl == f_tipo) else "#9edbc7" for lbl in t_labels]
            fig_t = go.Figure(go.Bar(x=t_vals, y=t_labels, orientation="h", marker_color=cores_t, text=t_vals, textposition="outside"))
            fig_t.update_layout(height=400, margin=dict(l=10, r=30, t=10, b=10), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
            fig_t.update_xaxes(gridcolor="#eef2f6")
            ev_t = st.plotly_chart(fig_t, width='stretch', on_select="rerun", selection_mode="points", key="chart_tipo")
            if ev_t and ev_t.selection and ev_t.selection.get("points"):
                clicado_t = ev_t.selection["points"][0]["y"]
                if st.session_state.modo_tipo == "Agrupado" and not st.session_state.drill_grupo and clicado_t == "03 – Cirurgias (todas)":
                    st.session_state.drill_grupo = clicado_t
                    st.session_state["_pending_f_tipo"] = clicado_t
                    st.rerun()
                elif clicado_t != f_tipo:
                    st.session_state["_pending_f_tipo"] = clicado_t
                    st.rerun()
        else:
            st.info("Nenhum tipo de processo encontrado para este recorte.")

# ------------------------------------------------------------------ Origem & Réu
col_orig, col_reu = st.columns(2)
with col_orig:
    st.subheader("Origem da demanda")
    orig_cnt = contar_lista(dff, "origem")
    top_o = orig_cnt[:7]
    if len(orig_cnt) > 7:
        top_o.append(("Outros", sum(v for _, v in orig_cnt[7:])))
    fig_o = go.Figure(go.Pie(labels=[k for k, _ in top_o], values=[v for _, v in top_o], hole=0.58, marker=dict(colors=PALETA)))
    fig_o.update_layout(height=320, margin=dict(l=10, r=10, t=10, b=10), paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig_o, width='stretch')

with col_reu:
    st.subheader("Polo passivo (Réu)")
    reu_cnt = contar_lista(dff, "reu")
    top_r = reu_cnt[:7]
    if len(reu_cnt) > 7:
        top_r.append(("Outros", sum(v for _, v in reu_cnt[7:])))
    fig_r = go.Figure(go.Pie(labels=[k for k, _ in top_r], values=[v for _, v in top_r], hole=0.58, marker=dict(colors=PALETA)))
    fig_r.update_layout(height=320, margin=dict(l=10, r=10, t=10, b=10), paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig_r, width='stretch')

def _render_detalhe_territorio(titulo: str, dff_sub: pd.DataFrame, key_prefix: str) -> None:
    """Exibe os tipos de demanda e setores mais frequentes para o município/região selecionado."""
    c_tit, c_back, c_btn = st.columns([3.8, 1.3, 1.2], vertical_alignment="center")
    drill_g = st.session_state.det_drill_grupo
    sub_tit = f"{titulo} › {drill_g}" if drill_g else titulo
    c_tit.markdown(f"#### {sub_tit} · `{fmt(len(dff_sub))}` processos")
    if drill_g and c_back.button("‹ Voltar às categorias", key=f"{key_prefix}_voltar", width="stretch"):
        st.session_state.det_drill_grupo = ""
        st.session_state.det_drill_ver += 1
        st.rerun()
    if c_btn.button("✕ Fechar detalhe", key=f"{key_prefix}_fechar", width="stretch"):
        st.session_state.mun_sel = ""
        st.session_state.forum_sel = ""
        st.session_state.det_drill_grupo = ""
        st.session_state.mapa_sel_ver += 1
        st.rerun()

    if dff_sub.empty:
        st.info("Nenhum processo encontrado para esta localidade nos filtros atuais.")
        return

    if drill_g:
        pares_sub = contar_lista(
            pd.DataFrame({"objetos": dff_sub["objetos"].apply(lambda xs: [o for o in xs if grupo_objeto(o) == drill_g])}),
            "objetos",
        )
        pares_sub = [(k, v) for k, v in pares_sub if k]
        st.caption(f"Subcategorias de **{drill_g}** nesta localidade")
    else:
        col_t_lbl = "grupos" if st.session_state.modo_tipo == "Agrupado" else "objetos"
        pares_sub = contar_lista(dff_sub, col_t_lbl)
        if st.session_state.modo_tipo == "Agrupado" and any(k == "03 – Cirurgias (todas)" for k, _ in pares_sub):
            st.caption('Clique na barra **"03 – Cirurgias (todas)"** (ou no botão abaixo) para destrinchar as especialidades cirúrgicas')

    c_g, c_tab = st.columns([1.4, 1])
    with c_g:
        top_sub = pares_sub[:12]
        if top_sub:
            yl = [p[0] for p in reversed(top_sub)]
            xv = [p[1] for p in reversed(top_sub)]
            fig_sub = go.Figure(go.Bar(x=xv, y=yl, orientation="h", marker_color="#13a77a", text=xv, textposition="outside"))
            fig_sub.update_layout(height=340, margin=dict(l=10, r=30, t=10, b=10), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
            fig_sub.update_xaxes(gridcolor="#eef2f6")
            ev_sub = st.plotly_chart(
                fig_sub,
                width="stretch",
                on_select="rerun",
                selection_mode="points",
                key=f"{key_prefix}_bar_{st.session_state.det_drill_ver}",
            )
            if (
                not drill_g
                and st.session_state.modo_tipo == "Agrupado"
                and ev_sub
                and ev_sub.selection
                and ev_sub.selection.get("points")
            ):
                clicado_sub = ev_sub.selection["points"][0].get("y", "")
                if clicado_sub == "03 – Cirurgias (todas)":
                    st.session_state.det_drill_grupo = clicado_sub
                    st.session_state.det_drill_ver += 1
                    st.rerun()
    with c_tab:
        tot = sum(v for _, v in pares_sub) or 1
        df_sub_t = pd.DataFrame(
            [(k, v, f"{v / tot * 100:.1f}%".replace(".", ",")) for k, v in pares_sub],
            columns=["Tipo de demanda" if not drill_g else "Subcategoria", "Processos", "%"],
        )
        st.dataframe(df_sub_t, width="stretch", hide_index=True, height=220)
        if not drill_g and st.session_state.modo_tipo == "Agrupado" and any(k == "03 – Cirurgias (todas)" for k, _ in pares_sub):
            if st.button("🔍 Detalhar subcategorias de Cirurgias", key=f"{key_prefix}_btn_cir", width="stretch"):
                st.session_state.det_drill_grupo = "03 – Cirurgias (todas)"
                st.session_state.det_drill_ver += 1
                st.rerun()
        set_sub = contar_lista(dff_sub, "setores")[:5]
        if set_sub:
            st.caption("Principais setores: " + " · ".join(f"**{k}** ({fmt(v)})" for k, v in set_sub))


def _render_nao_mapeados(nao_mapeados: Counter[str], titulo: str, key: str, escopo: str) -> None:
    if not nao_mapeados:
        return
    total_nm = sum(nao_mapeados.values())
    with st.expander(f"{titulo} ({fmt(total_nm)})"):
        st.caption("Clique em um código ou linha para filtrar os registros abaixo:")
        df_nm = pd.DataFrame(nao_mapeados.most_common(20), columns=["Código (4 dígitos)", "Processos"])
        ev_nm = st.dataframe(
            df_nm,
            width="stretch",
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            key=f"{key}_{st.session_state.nm_df_ver}",
        )
        if ev_nm and ev_nm.selection and ev_nm.selection.get("rows"):
            cod_clicado = str(df_nm.iloc[ev_nm.selection["rows"][0]]["Código (4 dígitos)"])
            if cod_clicado != st.session_state.filtro_cod_nao_mapeado or escopo != st.session_state.filtro_cod_escopo:
                st.session_state.filtro_cod_nao_mapeado = cod_clicado
                st.session_state.filtro_cod_escopo = escopo
                st.rerun()


# ------------------------------------------------------------------ Mapa do RN
st.subheader("🗺️ Demandas no Rio Grande do Norte")
ambito_mapa = st.radio(
    "Âmbito do mapa",
    ["Estadual (por Município)", "Federal (por Região / Fórum)"],
    horizontal=True,
    label_visibility="collapsed",
    key="ambito_mapa",
)
try:
    geo_rn, mun_nomes = carregar_malha_rn()
    por_nome = {norm(nome): mid for mid, nome in mun_nomes.items()}
    mun_vals: dict[str, int] = {mid: 0 for mid in mun_nomes}
    cod_map: dict[str, str] = payload.get("cod_municipios") or {}
    nao_mapeados: Counter[str] = Counter()

    if ambito_mapa.startswith("Federal"):
        dff_fed = dff[dff["eh_federal"]]
        forum_vals: dict[str, int] = {f: 0 for f in REGIOES_FEDERAIS}
        outros_fed: Counter[str] = Counter()
        for cod in dff_fed["cod_comarca"]:
            nome_cod = cod_map.get(cod)
            if not nome_cod:
                nao_mapeados[cod or "Sem número"] += 1
                continue
            forum = resolver_forum_federal(nome_cod)
            if forum:
                forum_vals[forum] += 1
            else:
                outros_fed[f"{nome_cod} ({cod})"] += 1

        mun_para_forum: dict[str, str] = {}
        for mid, nome in mun_nomes.items():
            nn = norm(nome)
            forum_achado = next((f for f, mset in REGIOES_FEDERAIS.items() if nn in mset), "1ª a 7ª e 14ª Vara - Natal")
            mun_para_forum[mid] = forum_achado
            mun_vals[mid] = forum_vals[forum_achado]

        total_fed_mapa = sum(forum_vals.values())
        if total_fed_mapa > 0:
            st.success(
                f"Dados federais: {fmt(total_fed_mapa)} processos mapeados em regiões pela aba **`cod_municipios`**, respeitando os filtros."
            )
        else:
            st.info(
                f"Existem **{fmt(len(dff_fed))}** processos federais (`.4.05.`) neste recorte. "
                "Adicione os códigos federais (ex.: `8400`, `8401`, `8402`, `8403`, `8404`, `8405`) na aba **`cod_municipios`** e clique em **⟳ Atualizar dados**."
            )

        col_mapa, col_rank = st.columns([2.2, 1])
        with col_mapa:
            geom_foruns = preparar_geometria_foruns()
            fig_map = go.Figure()
            for forum, gdata in geom_foruns.items():
                fill_c, line_c, txt_c = CORES_FORUM[forum]
                ids_f = gdata["ids"]
                qtd_f = forum_vals[forum]
                fig_map.add_trace(
                    go.Choropleth(
                        geojson=geo_rn,
                        locations=ids_f,
                        z=[qtd_f] * len(ids_f),
                        featureidkey="properties.codarea",
                        colorscale=[[0, fill_c], [1, fill_c]],
                        showscale=False,
                        name=forum,
                        text=[f"{mun_nomes[i]}<br>{forum}" for i in ids_f],
                        hovertemplate="<b>%{text}</b><br>%{z:,} processos federais<extra></extra>",
                        marker_line_color="rgba(255,255,255,0.45)",
                        marker_line_width=0.5,
                    )
                )
                fig_map.add_trace(
                    go.Scattergeo(
                        lon=gdata["blon"],
                        lat=gdata["blat"],
                        mode="lines",
                        showlegend=False,
                        hoverinfo="skip",
                        line=dict(width=2.6, color=line_c),
                    )
                )
                sede = forum.split(" - ", 1)[-1]
                rotulo = f"<b>{sede}</b><br>{fmt(qtd_f)} proc." if total_fed_mapa > 0 else f"<b>{sede}</b>"
                fig_map.add_trace(
                    go.Scattergeo(
                        lon=[gdata["cx"]],
                        lat=[gdata["cy"]],
                        mode="text",
                        showlegend=False,
                        hoverinfo="skip",
                        text=[rotulo],
                        textfont=dict(size=11, color=txt_c),
                    )
                )
            fig_map.update_geos(fitbounds="locations", visible=False)
            fig_map.update_layout(
                height=500,
                margin=dict(l=0, r=0, t=0, b=0),
                paper_bgcolor="rgba(0,0,0,0)",
                legend=dict(orientation="h", y=-0.04, font=dict(size=11)),
            )
            ev_fed = st.plotly_chart(
                fig_map,
                width='stretch',
                on_select="rerun",
                selection_mode="points",
                key=f"chart_mapa_fed_{st.session_state.mapa_sel_ver}",
            )
            if ev_fed and ev_fed.selection and ev_fed.selection.get("points"):
                loc = str(ev_fed.selection["points"][0].get("location", ""))
                if loc in mun_nomes:
                    nn_loc = norm(mun_nomes[loc])
                    f_clic = next((f for f, mset in REGIOES_FEDERAIS.items() if nn_loc in mset), "")
                    if f_clic and f_clic != st.session_state.forum_sel:
                        st.session_state.forum_sel = f_clic
                        st.session_state.det_drill_grupo = ""
                        st.rerun()

        with col_rank:
            st.metric("⚖️ Processos Federais", fmt(len(dff_fed)), f"{(len(dff_fed) / len(dff) * 100):.1f}% dos exibidos".replace(".", ",") if len(dff) else None)
            st.markdown("**Demandas por Jurisdição Federal**")
            rank_f = sorted(forum_vals.items(), key=lambda x: x[1], reverse=True)
            for extra_nome, extra_qtd in outros_fed.most_common():
                rank_f.append((extra_nome, extra_qtd))
            df_rank = pd.DataFrame(rank_f, columns=["Região / Fórum", "Processos"])
            st.dataframe(df_rank, width='stretch', hide_index=True)
            _render_nao_mapeados(nao_mapeados, "Códigos federais não mapeados", "nm_fed", "federal")

        if st.session_state.forum_sel:
            fsel = st.session_state.forum_sel
            dff_f_sub = dff_fed[dff_fed["cod_comarca"].apply(lambda c: resolver_forum_federal(cod_map.get(c, "")) == fsel)]
            _render_detalhe_territorio(f"⚖️ Tipos de demanda em {fsel}", dff_f_sub, "det_fed")
    else:
        qtd_plantao = 0
        dff_est = dff[~dff["eh_federal"]]
        if tem_municipio:
            for m in dff_est["mun"]:
                mid = por_nome.get(norm(m))
                if mid:
                    mun_vals[mid] += 1
            st.success('Dados reais: contagem de processos por município (coluna "Município"), respeitando os filtros.')
        elif cod_map:
            for cod in dff_est["cod_comarca"]:
                nome_mun = cod_map.get(cod)
                if not nome_mun:
                    nao_mapeados[cod or "Sem número"] += 1
                    continue
                if norm(nome_mun).startswith("PLANTAO"):
                    qtd_plantao += 1
                else:
                    mid = por_nome.get(norm(nome_mun))
                    if mid:
                        mun_vals[mid] += 1
                    else:
                        nao_mapeados[f"{cod} ({nome_mun})"] += 1
            st.success(
                f'Dados reais (Estaduais): mapeamento dos 4 dígitos finais pela aba **`cod_municipios`** '
                f'({len(cod_map)} códigos configurados), respeitando os filtros.'
            )
        elif payload.get("municipios"):
            for item in payload["municipios"]:
                mid = por_nome.get(norm(item["nome"]))
                if mid:
                    mun_vals[mid] += int(round(item["quantidade"]))
            st.success('Dados reais da aba "Demandas_Municipios".')
        else:
            peso = {"2408102": 60, "2408003": 25, "2403251": 22, "2412005": 10, "2402006": 9, "2407104": 7, "2405801": 6, "2410009": 5, "2411205": 5, "2414407": 4}
            for mid in mun_nomes:
                h = ((int(mid) * 9301 + 49297) % 233280) / 233280
                mun_vals[mid] = round(h * 40 + peso.get(mid, 0) * 12)
            st.warning('**Esboço:** os valores do mapa são **ilustrativos**. Quando a planilha tiver a aba **`cod_municipios`** ou uma coluna **"Município"**, o mapa passa a usar os dados reais automaticamente.')

        col_mapa, col_rank = st.columns([2.2, 1])
        with col_mapa:
            ids = list(mun_nomes.keys())
            fig_map = go.Figure(
                go.Choropleth(
                    geojson=geo_rn,
                    locations=ids,
                    z=[mun_vals[i] for i in ids],
                    featureidkey="properties.codarea",
                    text=[mun_nomes[i] for i in ids],
                    hovertemplate="<b>%{text}</b><br>%{z:,} demandas<extra></extra>",
                    colorscale=[[0.0, "#eef5fc"], [0.02, "#c9e0f5"], [0.15, "#66a3da"], [0.45, "#1c5ea6"], [1.0, "#0b3f7a"]],
                    colorbar_title="Demandas",
                    marker_line_color="#ffffff",
                    marker_line_width=0.7,
                )
            )
            fig_map.update_geos(fitbounds="locations", visible=False)
            fig_map.update_layout(height=480, margin=dict(l=0, r=0, t=0, b=0), paper_bgcolor="rgba(0,0,0,0)")
            ev_est = st.plotly_chart(
                fig_map,
                width='stretch',
                on_select="rerun",
                selection_mode="points",
                key=f"chart_mapa_est_{st.session_state.mapa_sel_ver}",
            )
            if ev_est and ev_est.selection and ev_est.selection.get("points"):
                loc = str(ev_est.selection["points"][0].get("location", ""))
                nome_clic = mun_nomes.get(loc, "")
                if nome_clic and nome_clic != st.session_state.mun_sel:
                    st.session_state.mun_sel = nome_clic
                    st.session_state.det_drill_grupo = ""
                    st.session_state.mapa_sel_ver += 1
                    st.rerun()

        with col_rank:
            if cod_map:
                pct_pl = f"{(qtd_plantao / len(dff) * 100):.1f}% dos exibidos".replace(".", ",") if len(dff) else None
                st.metric("⚖️ Plantão Judiciário", fmt(qtd_plantao), pct_pl)
            rank = sorted(((mun_nomes[i], v) for i, v in mun_vals.items() if v > 0), key=lambda x: x[1], reverse=True)
            opts_mun = ["Clique no mapa ou selecione…"] + [m for m, _ in rank]
            idx_mun = opts_mun.index(st.session_state.mun_sel) if st.session_state.mun_sel in opts_mun else 0
            esc_mun = st.selectbox("Detalhar município", opts_mun, index=idx_mun, key=f"sel_mun_{st.session_state.mapa_sel_ver}")
            if esc_mun != "Clique no mapa ou selecione…" and esc_mun != st.session_state.mun_sel:
                st.session_state.mun_sel = esc_mun
                st.session_state.det_drill_grupo = ""
                st.rerun()
            elif esc_mun == "Clique no mapa ou selecione…" and st.session_state.mun_sel and st.session_state.mun_sel in opts_mun:
                st.session_state.mun_sel = ""
                st.session_state.det_drill_grupo = ""
                st.rerun()
            st.markdown("**Top 10 municípios**")
            df_rank = pd.DataFrame(rank[:10], columns=["Município", "Demandas"])
            st.dataframe(df_rank, width='stretch', hide_index=True)
            total_mapa = sum(v for _, v in rank)
            st.caption(f"{len(rank)} de {len(mun_nomes)} municípios com demandas · {fmt(total_mapa)} no mapa")
            _render_nao_mapeados(nao_mapeados, "Códigos estaduais não mapeados", "nm_est", "estadual")

        if st.session_state.mun_sel:
            msel_norm = norm(st.session_state.mun_sel)
            if tem_municipio:
                dff_m_sub = dff_est[dff_est["mun"].apply(lambda m: norm(m) == msel_norm)]
            elif cod_map:
                dff_m_sub = dff_est[dff_est["cod_comarca"].apply(lambda c: norm(cod_map.get(c, "")) == msel_norm)]
            else:
                dff_m_sub = dff_est.iloc[0:0]
            _render_detalhe_territorio(f"📍 Tipos de demanda em {st.session_state.mun_sel}", dff_m_sub, "det_est")
except Exception as e:
    st.info(f"Não foi possível carregar a malha municipal do IBGE ({e}).")

# ------------------------------------------------------------------ Tabela de registros
st.subheader("📋 Registros")
dff_reg = dff
cod_sel = st.session_state.filtro_cod_nao_mapeado
if cod_sel:
    if st.session_state.filtro_cod_escopo == "federal":
        dff_reg = dff_reg[dff_reg["eh_federal"]]
    elif st.session_state.filtro_cod_escopo == "estadual":
        dff_reg = dff_reg[~dff_reg["eh_federal"]]
    if cod_sel == "Sem número":
        dff_reg = dff_reg[dff_reg["cod_comarca"] == ""]
    else:
        dff_reg = dff_reg[dff_reg["cod_comarca"] == cod_sel.split(" ")[0]]
    c_msg, c_clr = st.columns([4.5, 1.3], vertical_alignment="center")
    c_msg.info(f"🔎 Exibindo apenas os **{fmt(len(dff_reg))}** registros do código não mapeado **`{cod_sel}`**.")
    if c_clr.button("✕ Limpar filtro de código", width="stretch"):
        st.session_state.filtro_cod_nao_mapeado = ""
        st.session_state.filtro_cod_escopo = ""
        st.session_state.mun_sel = ""
        st.session_state.forum_sel = ""
        st.session_state.det_drill_grupo = ""
        st.session_state.nm_df_ver += 1
        st.session_state.mapa_sel_ver += 1
        st.rerun()

dff_ord = dff_reg.sort_values(by="aut", ascending=False, na_position="last")
tabela = pd.DataFrame({
    "Autuação": dff_ord["aut_raw"],
    "Nº do processo": dff_ord["proc"],
    "Réu": dff_ord["reu"],
    "Objeto": dff_ord["obj_raw"],
    "Setor": dff_ord["dest_raw"],
    "Responsável": dff_ord["resp"],
    "Origem": dff_ord["origem"],
    "Observações": dff_ord["obs"],
})
st.caption(f"{fmt(len(tabela))} registros · ordenados pela data de autuação (mais recentes primeiro)")
st.dataframe(tabela, width='stretch', hide_index=True, height=440)

csv_bytes = tabela.to_csv(index=False, sep=";").encode("utf-8-sig")
st.download_button("⬇ Exportar CSV (filtrado)", data=csv_bytes, file_name="demandas_filtradas.csv", mime="text/csv")
