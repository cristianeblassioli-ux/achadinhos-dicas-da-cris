#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Atualiza as vitrines de achadinhos no GitHub Pages (Cris na raiz e Lya em /lya/).

Uso:
  python3 atualizar_vitrine.py --dry-run                 # mostra a seleção e valida, sem gravar nem publicar
  python3 atualizar_vitrine.py --publicar                # grava as duas vitrines e faz um único push se houver mudança
  python3 atualizar_vitrine.py --publicar --vitrine lya  # só a Lya
  python3 atualizar_vitrine.py --publicar --vitrine cris # só a Cris

Regras:
  - Nunca inventa link de afiliado: só entra produto com link real
    s.shopee.com.br ou shope.ee já convertido e imagem válida.
  - Não altera arquivos de produção do Lovito nem do @__escolhasinteligentes.
  - Sem roupa infantil. Sem repetir o mesmo item/link.
"""

from __future__ import annotations

import argparse
import os
import html
import json
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import unicodedata
import urllib.request
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parent
ROOT = PROJECT_ROOT
PRODUTOS_PATH = ROOT / "produtos.json"
INDEX_PATH = ROOT / "index.html"
APPJS_PATH = ROOT / "app.js"
IMAGENS_DIR = ROOT / "imagens"
HISTORICO_PATH = ROOT / "historico_pool.json"
BRT = ZoneInfo("America/Sao_Paulo")

# Lya (02/12/2026): publicada em /lya/ no mesmo repositório, porque a chave de deploy
# é só deste repo. Sem grupo VIP próprio: usa o mesmo da Cris até a Lya ter o dela.
GRUPO_VIP_PADRAO = "https://chat.whatsapp.com/C3e1MXDbZg7CptbeU1oMq3"
PECAS_DIR = Path("/workspace/lovito_pecas")
CONTA_PEROLA = "cantinho"
LYA_DIR = PROJECT_ROOT / "lya"
LYA_HISTORICO = PROJECT_ROOT / "historico_pool_lya.json"
LYA_SITE = "https://cristianeblassioli-ux.github.io/achadinhos-dicas-da-cris/lya/"
VITRINE_ID = "cris"
VITRINE_ADS = True
VITRINE_GRUPO = GRUPO_VIP_PADRAO

REPO_SLUG = "cristianeblassioli-ux/achadinhos-dicas-da-cris"
REPO_URL = f"https://github.com/{REPO_SLUG}.git"
GIT_NAME = "cristianeblassioli-ux"
GIT_EMAIL = "350870939+cristianeblassioli-ux@users.noreply.github.com"
CLONE_DIR = Path("/tmp/vitrine_gh_pages_sync")
REPO_SSH = f"git@github.com:{REPO_SLUG}.git"
DEPLOY_KEY = Path.home() / ".ssh" / "vitrine_achadinhos_deploy"
LOCAL_BIN = Path.home() / ".local" / "bin"
GIT_EXEC_PATH = Path.home() / ".local" / "opt" / "gitssh" / "usr" / "lib" / "git-core"
REELS_ESTADO = Path("/home/box/disparo_nuvem/reels_foto/estado")
OFERTAS_DIR = Path("/workspace/ofertas")

PUBLIC_FILES = [
    "index.html",
    "estilos.css",
    "app.js",
    "sobre.html",
    "privacidade.html",
    "produtos.json",
    "favicon.svg",
]

MIN_ITENS = 8
MAX_ITENS = 12
ALVO_ITENS = 10
COTAS = {
    "casa-cozinha": (2, 3),
    "beleza-organizacao": (2, 3),
    "moda-feminina": (4, 8),
}
CAT_ROTULO = {
    "casa-cozinha": "Casa & Cozinha",
    "moda-feminina": "Moda Feminina",
    "beleza-organizacao": "Beleza & Organização",
}
ORDEM_CAT = ["casa-cozinha", "beleza-organizacao", "moda-feminina"]

AFF_HOSTS = {"s.shopee.com.br", "shope.ee"}
IMG_HOSTS_OK = ("cf.shopee.com.br", "down-br.img.susercontent.com", "susercontent.com")
UA = "Mozilla/5.0 (compatible; VitrineAchadinhos/1.0; +https://cristianeblassioli-ux.github.io/achadinhos-dicas-da-cris/)"
SSL_CTX = ssl.create_default_context()

ADS_TAG_ID = "AW-11485038760"
ADS_CONVERSION_SEND_TO = "AW-11485038760/1lk0CKmCmcEdEKiRv-Qq"
ADS_CONVERSION_NAME = "Clique na oferta"


def bloco_gtag_head() -> str:
    """Bloco canonico da tag no <head> da vitrine (usado na rotacao diaria)."""
    return (
        f"  <!-- Google Ads: tag {ADS_TAG_ID} e conversao \"{ADS_CONVERSION_NAME}\" "
        f"({ADS_CONVERSION_SEND_TO}). ID e rotulo ficam neste gerador "
        "para a rotacao diaria nao apagar. -->\n"
        f'  <script async src="https://www.googletagmanager.com/gtag/js?id={ADS_TAG_ID}"></script>\n'
        "  <script>\n"
        "    window.dataLayer = window.dataLayer || [];\n"
        "    function gtag(){dataLayer.push(arguments);}\n"
        "    gtag('js', new Date());\n"
        f"    gtag('config', '{ADS_TAG_ID}');\n"
        "  </script>\n"
    )


def garantir_tag_ads(texto: str) -> str:
    """Garante a tag real no index.html, mesmo se o arquivo base voltar ao placeholder."""
    texto = re.sub(
        r"[ \t]*<!--(?:(?!-->).)*?(?:Google Ads|AW-XXXXXXXXX|AW-\d+|googletagmanager\.com/gtag)(?:(?!-->).)*?-->\s*",
        "",
        texto,
        flags=re.DOTALL | re.I,
    )
    texto = re.sub(
        r"[ \t]*<script async src=\"https://www\.googletagmanager\.com/gtag/js\?id=AW-[^\"]+\"></script>\s*"
        r"<script>\s*window\.dataLayer[\s\S]*?gtag\('config', 'AW-[^']+'\);\s*</script>\s*",
        "",
        texto,
        flags=re.I,
    )
    if not re.search(r"</head>", texto, flags=re.I):
        raise RuntimeError("index.html sem </head>; nao consegui gravar a tag do Google Ads")
    texto = re.sub(r"</head>", bloco_gtag_head() + "</head>", texto, count=1, flags=re.I)
    if f"gtag/js?id={ADS_TAG_ID}" not in texto or f"gtag('config', '{ADS_TAG_ID}')" not in texto:
        raise RuntimeError("falha ao gravar a tag do Google Ads no index.html")
    if "AW-XXXXXXXXX" in texto:
        raise RuntimeError("placeholder AW-XXXXXXXXX ainda presente no index.html")
    return texto


def bloco_conversao_js() -> str:
    return (
        "    if (typeof gtag === \"function\") {\n"
        "      gtag(\"event\", \"conversion\", {\n"
        f"        send_to: \"{ADS_CONVERSION_SEND_TO}\",\n"
        "        value: 0,\n"
        "        transport: \"beacon\"\n"
        "      });\n"
        "    }\n"
    )


def garantir_conversao_ads_js() -> None:
    """Garante o evento 'Clique na oferta' em app.js antes de cada publicacao."""
    if not APPJS_PATH.is_file():
        raise RuntimeError(f"nao achei {APPJS_PATH}")
    texto = APPJS_PATH.read_text(encoding="utf-8")
    ja_ok = (
        f'send_to: "{ADS_CONVERSION_SEND_TO}"' in texto
        and "value: 0" in texto
        and 'transport: "beacon"' in texto
        and "AW-XXXXXXXXX" not in texto
        and "typeof gtag" in texto
    )
    if ja_ok:
        return
    i = texto.find("function registrarCliqueShopee")
    if i < 0:
        raise RuntimeError("nao achei registrarCliqueShopee em app.js")
    m = re.search(r"(    \} catch \(e\) \{\})[\s\S]*?\n  \}\n", texto[i:])
    if not m:
        raise RuntimeError("nao achei o fim de registrarCliqueShopee em app.js")
    start = i + m.start()
    end = i + m.end()
    texto = texto[:start] + "    } catch (e) {}\n\n" + bloco_conversao_js() + "  }\n" + texto[end:]
    if f'send_to: "{ADS_CONVERSION_SEND_TO}"' not in texto or 'transport: "beacon"' not in texto:
        raise RuntimeError("falha ao gravar a conversao do Google Ads em app.js")
    if "AW-XXXXXXXXX" in texto:
        raise RuntimeError("placeholder AW-XXXXXXXXX ainda presente em app.js")
    APPJS_PATH.write_text(texto, encoding="utf-8")
    log("app.js: conversao 'Clique na oferta' conferida/gravada (send_to no gerador).")

RE_AFF = re.compile(
    r"https?://(?:s\.shopee\.com\.br|shope\.ee)/[A-Za-z0-9][A-Za-z0-9_-]*",
    re.I,
)
RE_INFANTIL = re.compile(
    r"\b(infantil|crian[cç]as?|beb[eê]s?|baby|newborn|meninas?|meninos?|"
    r"kids?|juvenil|toddler|rec[eé]m[-\s]?nascid[oa]s?|mamadeira|chupeta|"
    r"body\s+beb[eê]|macac[aã]o\s+beb[eê]|"
    r"m[aã]e\s+e\s+filh[ao]|tal\s+m[aã]e|mother\s+and\s+daughter)\b",
    re.I,
)
RE_MASC = re.compile(r"\b(masculin[oa]s?|para\s+homens?|homem)\b", re.I)
RE_CASA = re.compile(
    r"\b(organizador|dispenser|mixer|batedor|geladeira|cozinha|utens[ií]lio|"
    r"garrafa|pote|panela|air[\s-]?fryer|talher|copo|caneca|forma\b|escorredor|"
    r"suporte\s+de\s+ovos|ovos?\s+para\s+geladeira)\b",
    re.I,
)
RE_BELEZA = re.compile(
    r"\b(shampoo|condicionador|s[eé]rum|skincare|protetor\s+solar|hidrabene|"
    r"elseve|maquiagem|batom|r[ií]mel|ampoule|clareador|hidratante|perfume|"
    r"col[oô]nia|escova\s+secadora|creme\s+facial|kit\s+hidrabene|gloss)\b",
    re.I,
)
RE_MODA = re.compile(
    r"\b(vestido|blusa|saia|cal[cç]a|bolsa|colar|brinco|anel|cinto|sapato|"
    r"sand[aá]lia|t[eê]nis|oculos|óculos|[oó]culos|acess[oó]rio|cropped|"
    r"macac[aã]o|short|jaqueta|casaco|body|regata|camisa|conjunto|pijama|"
    r"top\b|saia|cinto|len[cç]o|semijoia|brincos?)\b",
    re.I,
)

FAMILIAS = [
    ("mixer", re.compile(r"\b(mixer|batedor\s+misturador)\b", re.I)),
    ("ovos", re.compile(r"\bovos?\b", re.I)),
    ("hidrabene-kit", re.compile(r"kit\s+hidrabene", re.I)),
    ("hidrabene-protetor", re.compile(r"hidrabene\s+protetor", re.I)),
    ("elseve", re.compile(r"elseve", re.I)),
    ("vestido", re.compile(r"\bvestido\b", re.I)),
    ("bolsa", re.compile(r"\bbolsa\b", re.I)),
    ("colar", re.compile(r"\bcolar\b", re.I)),
    ("oculos", re.compile(r"[oó]culos", re.I)),
    ("blusa", re.compile(r"\b(blusa|regata|camisa|top|cropped)\b", re.I)),
    ("calca", re.compile(r"\bcal[cç]a\b", re.I)),
    ("pijama", re.compile(r"\bpijama\b", re.I)),
]



def normalizar_ts(v: Any) -> int:
    """Converte addEm/ts (s ou ms) para segundos Unix."""
    try:
        n = float(v)
    except (TypeError, ValueError):
        return 0
    if n <= 0:
        return 0
    if n > 1e12:  # milissegundos
        n = n / 1000.0
    if n > 1e11:  # ainda em ms?
        n = n / 1000.0
    return int(n)


def agora_brt() -> datetime:
    return datetime.now(BRT)


def agora_iso() -> str:
    return agora_brt().strftime("%Y-%m-%dT%H:%M:%S-03:00")


def log(msg: str) -> None:
    print(msg, flush=True)


def carregar_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        log(f"  aviso: não consegui ler {path}: {exc}")
        return None


def eh_link_afiliado(url: Any) -> bool:
    if not url or not isinstance(url, str):
        return False
    url = url.strip()
    if " " in url or "\n" in url:
        return False
    try:
        p = urlparse(url)
    except ValueError:
        return False
    if p.scheme not in ("http", "https"):
        return False
    host = (p.netloc or "").lower()
    if host not in AFF_HOSTS:
        return False
    path = (p.path or "").strip("/")
    if not path or path.lower() in {"product", "item"}:
        return False
    if "shopee.com.br/product" in url.lower():
        return False
    return bool(RE_AFF.match(url.split("?")[0].rstrip("/")) or path)


def eh_infantil(texto: str) -> bool:
    return bool(RE_INFANTIL.search(texto or ""))


def eh_masculino(texto: str) -> bool:
    t = texto or ""
    if re.search(r"\bfeminin[oa]s?\b", t, re.I):
        return False
    return bool(RE_MASC.search(t))


def para_float(v: Any) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    s = re.sub(r"[R$\s]", "", s)
    if re.match(r"^\d{1,3}(\.\d{3})+,\d{2}$", s):
        s = s.replace(".", "").replace(",", ".")
    elif "," in s and "." not in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def formatar_reais(v: float) -> str:
    inteiro, frac = f"{v:.2f}".split(".")
    inteiro = f"{int(inteiro):,}".replace(",", ".")
    return f"R$ {inteiro},{frac}"


def faixa_preco(preco: float | None, preco_de: float | None) -> str:
    if preco is None:
        return ""
    if preco_de is not None and abs(preco_de - preco) >= 0.01 and preco_de > preco:
        # preco_de aqui também pode ser preço máximo de variação
        return f"{formatar_reais(preco)} a {formatar_reais(preco_de)}" if False else formatar_reais(preco)
    return formatar_reais(preco)


def faixa_variacao(preco: float | None, preco_max: float | None) -> str:
    if preco is None:
        return ""
    if preco_max is not None and preco_max - preco >= 0.5:
        return f"{formatar_reais(preco)} a {formatar_reais(preco_max)}"
    return formatar_reais(preco)


def slugify(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto or "")
    limpo = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    limpo = re.sub(r"[^a-zA-Z0-9]+", "-", limpo.lower()).strip("-")
    return limpo or "produto"


def limpar_titulo_bruto(titulo: str) -> str:
    t = re.sub(r"\s+", " ", (titulo or "").strip())
    t = re.sub(r"^(Lovito\s+)+", "Lovito ", t, flags=re.I)
    t = re.sub(
        r"\b(ORIGINAL|PREMIUM|LUXO|SUPER\s+PROMO[CÇ][AÃ]O|FRETE\s+GR[AÁ]TIS|"
        r"OFERTA\s+IMPERD[IÍ]VEL|LAN[CÇ]AMENTO|MODA\s+MULHER|MODA\s+FEMININA)\b",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(r"\s+", " ", t).strip(" -–,")
    return t


def titulo_curto(titulo: str, nome_curto: str = "") -> str:
    if nome_curto and 8 <= len(nome_curto) <= 72:
        t = limpar_titulo_bruto(nome_curto)
        if t:
            return t[0].upper() + t[1:]
    t = limpar_titulo_bruto(titulo)
    preps = {"de", "da", "do", "das", "dos", "com", "para", "em", "e", "ou", "a", "o", "no", "na", "por"}
    if len(t) > 64:
        corte = t[:64]
        if " " in corte:
            corte = corte.rsplit(" ", 1)[0]
        t = corte.strip(" -–,")
    partes = t.split()
    while partes and partes[-1].lower().strip(",.-") in preps:
        partes.pop()
    t = " ".join(partes).strip(" -–,")
    return (t[0].upper() + t[1:]) if t else t


TIPOS_ITEM = [
    ("vestido", re.compile(r"\bvestidos?\b", re.I)),
    ("macacão", re.compile(r"\bmacac[aã]o\b", re.I)),
    ("macaquinho", re.compile(r"\bmacaquinho\b", re.I)),
    ("conjunto", re.compile(r"\bconjunto\b", re.I)),
    ("blusa", re.compile(r"\b(blusa|camisa|regata|cropped)\b", re.I)),
    ("top", re.compile(r"\btop\b", re.I)),
    ("saia", re.compile(r"\bsaia\b", re.I)),
    ("calça", re.compile(r"\bcal[cç]a\b", re.I)),
    ("shorts", re.compile(r"\bshorts?\b", re.I)),
    ("body", re.compile(r"\bbody\b", re.I)),
    ("jaqueta", re.compile(r"\bjaqueta\b", re.I)),
    ("casaco", re.compile(r"\bcasaco\b", re.I)),
    ("pijama", re.compile(r"\bpijama\b", re.I)),
    ("bolsa", re.compile(r"\bbolsas?\b", re.I)),
    ("clutch", re.compile(r"\bclutch\b", re.I)),
    ("colar", re.compile(r"\bcolar(?:es)?\b", re.I)),
    ("brinco", re.compile(r"\bbrincos?\b", re.I)),
    ("anel", re.compile(r"\ban[eé]is\b|\banel\b", re.I)),
    ("pulseira", re.compile(r"\b(pulseira|bracelete)s?\b", re.I)),
    ("cinto", re.compile(r"\bcintos?\b", re.I)),
    ("sandália", re.compile(r"\bsand[aá]lias?\b", re.I)),
    ("sapato", re.compile(r"\bsapatos?\b", re.I)),
    ("tênis", re.compile(r"\bt[eê]nis\b", re.I)),
    ("óculos", re.compile(r"[oó]culos", re.I)),
    ("shampoo", re.compile(r"\bshampoo\b", re.I)),
    ("kit", re.compile(r"\bkit\b", re.I)),
    ("organizador", re.compile(r"\borganizador\b", re.I)),
    ("mixer", re.compile(r"\b(mixer|batedor)\b", re.I)),
]


def tipo_de_item(titulo: str, categoria: str = "") -> str:
    """Nome do tipo (vestido, bolsa, kit...). Nunca devolve a palavra genérica 'peça'."""
    t = titulo or ""
    for nome, rx in TIPOS_ITEM:
        if rx.search(t):
            return nome
    if categoria == "casa-cozinha":
        return "item de casa"
    if categoria == "beleza-organizacao":
        return "item de beleza"
    return "modelo"


def sanitizar_resumo(resumo: str, titulo: str, categoria: str = "") -> str:
    """Troca 'peça' genérica pelo tipo da roupa ('Vestido para o dia a dia', nunca 'Peça para...')."""
    if not resumo:
        return ""
    if not re.search(r"\bpeça\b", resumo, flags=re.I):
        return resumo
    tipo = tipo_de_item(titulo, categoria)
    def _troca(m: re.Match) -> str:
        palavra = m.group(0)
        if palavra[0].isupper():
            return tipo[:1].upper() + tipo[1:]
        return tipo
    return re.sub(r"\b[Pp]eça\b", _troca, resumo)


def fazer_resumo(titulo: str, categoria: str, existente: str = "") -> str:
    existente = sanitizar_resumo(existente or "", titulo, categoria)
    if existente and 20 <= len(existente) <= 180:
        return existente
    t = (titulo or "").lower()
    tipo = tipo_de_item(titulo, categoria)
    tipo_cap = tipo[:1].upper() + tipo[1:]
    if "organizador" in t and "ovo" in t:
        return "Encaixa na prateleira e segura os ovos no lugar, sem aquele deslize no fundo da gaveta."
    if "mixer" in t or "batedor" in t:
        return "Cabe na gaveta e resolve um café com leite ou uma clara sem ocupar a bancada."
    if "elseve" in t:
        return "Shampoo da linha Elseve para incluir na rotina com o tamanho e o acabamento da foto da loja."
    if "hidrabene" in t and "kit" in t:
        return "Kit com as etapas juntas, para montar a rotina sem caçar cada produto separado."
    if "hidrabene" in t:
        return "Protetor da linha Hidrabene, no fator e no tamanho que aparecem no anúncio da loja."
    if "vestido" in t or tipo == "vestido":
        return "Vestido para o dia a dia ou uma ocasião, no caimento que aparece na foto oficial da loja."
    if "bolsa" in t or tipo == "bolsa":
        return "Acompanha o dia a dia com alça prática e o tamanho que você vê na foto da loja."
    if "colar" in t or tipo == "colar":
        return "Um detalhe delicado para fechar o look, no acabamento que aparece na foto da loja."
    if categoria == "casa-cozinha":
        return f"{tipo_cap} de casa e cozinha para facilitar a rotina, do jeito que aparece na foto da loja."
    if categoria == "beleza-organizacao":
        return f"{tipo_cap} de beleza para incluir na rotina, com o tamanho e o acabamento da foto da loja."
    return f"{tipo_cap} de moda feminina, no modelo e no caimento que aparecem na foto oficial da loja."


def categorizar(titulo: str, dica: str = "") -> str:
    dica = (dica or "").strip().lower()
    mapa = {
        "casa-cozinha": "casa-cozinha",
        "beleza-organizacao": "beleza-organizacao",
        "moda-feminina": "moda-feminina",
        "vestido": "moda-feminina",
        "acessorio": "moda-feminina",
        "acessório": "moda-feminina",
    }
    if dica in mapa:
        return mapa[dica]
    t = f"{dica} {titulo}"
    # ordem: casa e beleza mais específicas, moda por último
    casa = bool(RE_CASA.search(t))
    beleza = bool(RE_BELEZA.search(t))
    moda = bool(RE_MODA.search(t))
    if casa and not beleza:
        return "casa-cozinha"
    if beleza and not casa:
        return "beleza-organizacao"
    if moda:
        return "moda-feminina"
    if casa:
        return "casa-cozinha"
    if beleza:
        return "beleza-organizacao"
    return "moda-feminina"


def familia_de(titulo: str, categoria: str) -> str:
    for nome, rx in FAMILIAS:
        if rx.search(titulo or ""):
            return nome
    return f"{categoria}:outros"


def arquivo_imagem_valido(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        if path.stat().st_size < 1500:
            return False
        head = path.read_bytes()[:16]
    except OSError:
        return False
    return eh_bytes_de_imagem(head)


def eh_bytes_de_imagem(data: bytes) -> bool:
    if len(data) < 8:
        return False
    if data[:3] == b"\xff\xd8\xff":
        return True
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return True
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    return False


def extensao_de_bytes(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return "jpg"


def url_imagem_ok(url: Any) -> bool:
    if not url or not isinstance(url, str):
        return False
    try:
        p = urlparse(url.strip())
    except ValueError:
        return False
    if p.scheme not in ("http", "https"):
        return False
    host = (p.netloc or "").lower()
    return any(host == h or host.endswith("." + h) for h in IMG_HOSTS_OK) or host.endswith("shopee.com.br")


def baixar(url: str, dest: Path | None = None, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "image/*,*/*;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
        data = resp.read()
    if dest is not None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    return data


def novo_item() -> dict[str, Any]:
    return {
        "id": "",
        "titulo": "",
        "titulo_completo": "",
        "categoria": "",
        "resumo": "",
        "preco": None,
        "preco_de": None,
        "preco_max": None,
        "faixa_preco": "",
        "link_afiliado": "",
        "link_produto": "",
        "imagem_remota": "",
        "imagem_origem_local": "",
        "imagem": "",
        "fontes": [],
        "ts": 0,
        "vendas": 0,
        "visto_em": "",
    }


def chave_item(it: dict[str, Any]) -> str:
    if it.get("id"):
        return str(it["id"])
    return it.get("link_afiliado") or ""


def mesclar(dest: dict[str, Any], src: dict[str, Any]) -> dict[str, Any]:
    for campo in ("id", "titulo", "titulo_completo", "categoria", "resumo",
                  "link_afiliado", "link_produto", "imagem_remota",
                  "imagem_origem_local", "imagem", "faixa_preco"):
        if src.get(campo) and not dest.get(campo):
            dest[campo] = src[campo]
    if src.get("titulo") and (not dest.get("titulo") or len(src["titulo"]) < len(dest.get("titulo") or "")):
        # prefere título já enxuto da vitrine
        if len(src["titulo"]) <= 72:
            dest["titulo"] = src["titulo"]
    if src.get("resumo") and (not dest.get("resumo") or len(src["resumo"]) > len(dest.get("resumo") or "")):
        if 20 <= len(src["resumo"]) <= 180:
            dest["resumo"] = src["resumo"]
    for num in ("preco", "preco_de", "preco_max"):
        if dest.get(num) is None and src.get(num) is not None:
            dest[num] = src[num]
    if src.get("ts", 0) > dest.get("ts", 0):
        dest["ts"] = src["ts"]
    if src.get("vendas", 0) > dest.get("vendas", 0):
        dest["vendas"] = src["vendas"]
    if src.get("imagem_origem_local") and arquivo_imagem_valido(Path(src["imagem_origem_local"])):
        dest["imagem_origem_local"] = src["imagem_origem_local"]
    for f in src.get("fontes") or []:
        if f not in dest["fontes"]:
            dest["fontes"].append(f)
    return dest


RE_AMOSTRA = re.compile(r"\b(1\s*ea|amostra\s+gr[aá]tis|amostra\s+gratis)\b", re.I)
RE_AMOSTRA_PESO = re.compile(r"\b1\s*g\b", re.I)


def eh_amostra(titulo: str) -> bool:
    t = titulo or ""
    if RE_AMOSTRA.search(t):
        return True
    # "1g 1ea" / sachê de 1 g, comum em sérum de vitrine duvidosa
    if RE_AMOSTRA_PESO.search(t) and re.search(r"\b(serum|sérum|ampoule|shot|sample)\b", t, re.I):
        return True
    return False


def registrar(pool: dict[str, dict[str, Any]], it: dict[str, Any], stats: dict[str, int], origem: str) -> None:
    link = (it.get("link_afiliado") or "").strip()
    titulo = it.get("titulo_completo") or it.get("titulo") or ""
    if not eh_link_afiliado(link):
        stats["sem_link"] += 1
        return
    if eh_infantil(titulo):
        stats["infantil"] += 1
        return
    if eh_masculino(titulo):
        stats["masculino"] += 1
        return
    if eh_amostra(titulo):
        stats["amostra"] += 1
        return
    if str(it.get("status") or "").strip().lower() == "pausado":
        stats["pausado"] += 1
        return
    if not it.get("imagem_remota") and not (
        it.get("imagem_origem_local") and arquivo_imagem_valido(Path(it["imagem_origem_local"]))
    ) and not (it.get("imagem") and arquivo_imagem_valido(ROOT / it["imagem"])):
        # ainda pode ter imagem remota vazia e local relativa; se nada, descarta
        stats["sem_imagem"] += 1
        return
    it["link_afiliado"] = link
    if not it.get("categoria"):
        it["categoria"] = categorizar(titulo, it.get("categoria") or "")
    if not it.get("titulo"):
        it["titulo"] = titulo_curto(titulo)
    if not it.get("visto_em"):
        it["visto_em"] = agora_iso()
    # índices: por id e por link
    chaves = []
    if it.get("id"):
        chaves.append(str(it["id"]))
    chaves.append("link:" + link)
    existente = None
    for ch in chaves:
        if ch in pool:
            existente = pool[ch]
            break
    if existente is None:
        # procura por link em todos (id diferente, mesmo afiliado)
        for outro in list(pool.values()):
            if outro.get("link_afiliado") == link:
                existente = outro
                break
    if existente is None:
        pool[chaves[0]] = it
        stats["novos"] += 1
    else:
        mesclar(existente, it)
        if it.get("id") and str(it["id"]) not in pool:
            pool[str(it["id"])] = existente
        stats["duplicados"] += 1


def item_de_oferta(raw: dict[str, Any], fonte: str) -> dict[str, Any]:
    it = novo_item()
    it["id"] = str(raw.get("itemId") or raw.get("pid") or raw.get("id") or "")
    it["titulo_completo"] = raw.get("titulo") or raw.get("productName") or raw.get("nome") or ""
    it["titulo"] = titulo_curto(it["titulo_completo"], raw.get("nome_curto") or "")
    it["link_afiliado"] = raw.get("link") or raw.get("offerLink") or raw.get("link_afiliado") or ""
    it["link_produto"] = raw.get("linkProduto") or raw.get("productLink") or raw.get("link_produto") or ""
    it["imagem_remota"] = raw.get("imagem") or raw.get("imageUrl") or raw.get("img") or ""
    if it["imagem_remota"] and not str(it["imagem_remota"]).startswith("http"):
        local = Path(it["imagem_remota"])
        if arquivo_imagem_valido(local):
            it["imagem_origem_local"] = str(local)
        it["imagem_remota"] = ""
    it["preco"] = para_float(raw.get("preco") or raw.get("priceMin") or raw.get("price"))
    it["preco_de"] = para_float(raw.get("precoAntigo") or raw.get("preco_de"))
    it["preco_max"] = para_float(raw.get("priceMax") or raw.get("preco_max"))
    it["vendas"] = int(raw.get("vendas") or raw.get("sales") or 0 or 0)
    try:
        it["vendas"] = int(float(raw.get("vendas") or raw.get("sales") or 0))
    except (TypeError, ValueError):
        it["vendas"] = 0
    it["ts"] = normalizar_ts(raw.get("addEm") or raw.get("quando") or raw.get("ts") or 0)
    it["categoria"] = categorizar(it["titulo_completo"], str(raw.get("fonte") or raw.get("_categoria") or raw.get("categoria") or raw.get("perfil") or ""))
    it["fontes"] = [fonte]
    it["status"] = str(raw.get("status") or "")
    return it


def coletar_lista_ofertas(path: Path, pool: dict, stats: dict, rotulo: str) -> int:
    data = carregar_json(path)
    if not isinstance(data, list):
        return 0
    n = 0
    for raw in data:
        if not isinstance(raw, dict):
            continue
        registrar(pool, item_de_oferta(raw, rotulo), stats, rotulo)
        n += 1
    return n


def coletar_cache_busca(path: Path, pool: dict, stats: dict, rotulo: str) -> int:
    data = carregar_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("itens"), list):
        return 0
    ts = normalizar_ts(data.get("ts") or 0)
    n = 0
    for raw in data["itens"]:
        if not isinstance(raw, dict):
            continue
        it = item_de_oferta(raw, rotulo)
        it["ts"] = it["ts"] or ts
        registrar(pool, it, stats, rotulo)
        n += 1
    return n


def coletar_usados(path: Path, pool: dict, stats: dict, rotulo: str) -> int:
    data = carregar_json(path)
    if not isinstance(data, dict):
        return 0
    n = 0
    for key, raw in data.items():
        if not isinstance(raw, dict):
            continue
        it = item_de_oferta(raw, rotulo)
        if not it["id"]:
            it["id"] = str(raw.get("itemId") or key)
        foto = raw.get("foto") or ""
        if foto and arquivo_imagem_valido(Path(foto)):
            it["imagem_origem_local"] = foto
        # data do slot: 2026-11-21
        if raw.get("data"):
            try:
                dt = datetime.strptime(str(raw["data"])[:10], "%Y-%m-%d").replace(tzinfo=BRT)
                it["ts"] = max(it["ts"], normalizar_ts(dt.timestamp()))
            except ValueError:
                pass
        registrar(pool, it, stats, rotulo)
        n += 1
    return n


def coletar_slots(pasta: Path, pool: dict, stats: dict) -> int:
    if not pasta.is_dir():
        return 0
    n = 0
    for path in sorted(pasta.glob("*.json")):
        raw = carregar_json(path)
        if not isinstance(raw, dict):
            continue
        rotulo = f"slots/{path.name}"
        it = item_de_oferta(raw, rotulo)
        foto = raw.get("foto") or ""
        if foto and arquivo_imagem_valido(Path(foto)):
            it["imagem_origem_local"] = foto
        if raw.get("at"):
            try:
                dt = datetime.fromisoformat(str(raw["at"]))
                it["ts"] = max(it["ts"], normalizar_ts(dt.timestamp()))
            except ValueError:
                pass
        registrar(pool, it, stats, rotulo)
        n += 1
    return n


def coletar_vitrine_atual(pool: dict, stats: dict) -> int:
    data = carregar_json(PRODUTOS_PATH)
    if not isinstance(data, dict) or not isinstance(data.get("produtos"), list):
        return 0
    n = 0
    for raw in data["produtos"]:
        if not isinstance(raw, dict):
            continue
        it = novo_item()
        it["id"] = str(raw.get("id") or "")
        it["titulo"] = raw.get("titulo") or ""
        it["titulo_completo"] = raw.get("titulo") or ""
        it["categoria"] = raw.get("categoria") or categorizar(it["titulo"])
        it["resumo"] = raw.get("resumo") or ""
        it["preco"] = para_float(raw.get("preco"))
        it["preco_de"] = para_float(raw.get("preco_de"))
        it["faixa_preco"] = raw.get("faixa_preco") or ""
        it["link_afiliado"] = raw.get("link_afiliado") or ""
        it["link_produto"] = raw.get("link_produto") or ""
        it["imagem"] = raw.get("imagem") or ""
        img_local = ROOT / it["imagem"] if it["imagem"] else None
        if img_local and arquivo_imagem_valido(img_local):
            it["imagem_origem_local"] = str(img_local)
        it["fontes"] = [raw.get("fonte") or "vitrine/produtos.json"]
        atual = carregar_json(PRODUTOS_PATH) or {}
        if atual.get("atualizado_em"):
            try:
                dt = datetime.fromisoformat(str(atual["atualizado_em"]))
                it["ts"] = it["ts"] or normalizar_ts(dt.timestamp())
            except ValueError:
                it["ts"] = it["ts"] or normalizar_ts(agora_brt().timestamp())
        else:
            it["ts"] = it["ts"] or normalizar_ts(agora_brt().timestamp())
        registrar(pool, it, stats, "vitrine/produtos.json")
        n += 1
    return n


def coletar_historico(pool: dict, stats: dict) -> int:
    data = carregar_json(HISTORICO_PATH)
    if not isinstance(data, dict):
        return 0
    itens = data.get("itens") or []
    if isinstance(itens, dict):
        itens = list(itens.values())
    n = 0
    for raw in itens:
        if not isinstance(raw, dict):
            continue
        it = novo_item()
        it.update({k: raw[k] for k in it.keys() if k in raw})
        if not it.get("fontes"):
            it["fontes"] = ["historico_pool.json"]
        elif "historico_pool.json" not in it["fontes"]:
            it["fontes"] = list(it["fontes"]) + ["historico_pool.json"]
        registrar(pool, it, stats, "historico_pool.json")
        n += 1
    return n


def coletar_whatsapp_avulso(path: Path, pool: dict, stats: dict) -> int:
    """Só aproveita se o arquivo tiver um título + um único link de afiliado real."""
    if not path.is_file():
        return 0
    try:
        texto = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return 0
    links = RE_AFF.findall(texto)
    unicos = []
    for u in links:
        if eh_link_afiliado(u) and u not in unicos:
            unicos.append(u)
    if len(unicos) != 1:
        return 0
    primeira = ""
    for linha in texto.splitlines():
        linha = linha.strip()
        if linha and not linha.startswith("http") and not linha.startswith("#"):
            primeira = re.sub(r"[✨🔥❤👉]+", "", linha).strip()
            break
    if not primeira:
        return 0
    it = novo_item()
    it["id"] = slugify(primeira)[:40]
    it["titulo_completo"] = primeira
    it["titulo"] = titulo_curto(primeira)
    it["link_afiliado"] = unicos[0]
    it["categoria"] = categorizar(primeira)
    it["fontes"] = [str(path)]
    # imagem ao lado, se houver
    for cand in (path.parent / "produto.jpg", path.parent / "produto.png", path.parent / "produto"):
        if cand.is_file() and arquivo_imagem_valido(cand):
            it["imagem_origem_local"] = str(cand)
            break
        if cand.is_dir():
            for sub in sorted(cand.glob("*")):
                if arquivo_imagem_valido(sub):
                    it["imagem_origem_local"] = str(sub)
                    break
    registrar(pool, it, stats, str(path))
    return 1


def fontes_e_coleta() -> tuple[dict[str, dict[str, Any]], list[tuple[str, int]], dict[str, int]]:
    pool: dict[str, dict[str, Any]] = {}
    stats = defaultdict(int)
    relatorio: list[tuple[str, int]] = []

    pares: list[tuple[str, Any]] = [
        ("vitrine atual (produtos.json)", lambda: coletar_vitrine_atual(pool, stats)),
        ("historico_pool.json", lambda: coletar_historico(pool, stats)),
        ("workspace/ofertas/p_fila_ofertas.json", lambda: coletar_lista_ofertas(Path("/workspace/ofertas/p_fila_ofertas.json"), pool, stats, "ofertas/p_fila_ofertas.json")),
        ("workspace/ofertas/prod_filaof.json", lambda: coletar_lista_ofertas(Path("/workspace/ofertas/prod_filaof.json"), pool, stats, "ofertas/prod_filaof.json")),
        ("workspace/ofertas/p_fila.json", lambda: coletar_lista_ofertas(Path("/workspace/ofertas/p_fila.json"), pool, stats, "ofertas/p_fila.json")),
        ("workspace/ofertas/fila.json", lambda: coletar_lista_ofertas(Path("/workspace/ofertas/fila.json"), pool, stats, "ofertas/fila.json")),
        ("workspace/ofertas/hist.json", lambda: coletar_lista_ofertas(Path("/workspace/ofertas/hist.json"), pool, stats, "ofertas/hist.json")),
        ("workspace/ofertas/p_hist.json", lambda: coletar_lista_ofertas(Path("/workspace/ofertas/p_hist.json"), pool, stats, "ofertas/p_hist.json")),
        ("reels_foto/cache_busca_acessorio.json", lambda: coletar_cache_busca(Path("/home/box/disparo_nuvem/reels_foto/estado/cache_busca_acessorio.json"), pool, stats, "cache_busca_acessorio.json")),
        ("reels_foto/cache_busca_vestido.json", lambda: coletar_cache_busca(Path("/home/box/disparo_nuvem/reels_foto/estado/cache_busca_vestido.json"), pool, stats, "cache_busca_vestido.json")),
        ("reels_foto/cache_busca_vestido_ampliado.json", lambda: coletar_cache_busca(Path("/home/box/disparo_nuvem/reels_foto/estado/cache_busca_vestido_ampliado.json"), pool, stats, "cache_busca_vestido_ampliado.json")),
        ("reels_foto/usados.json", lambda: coletar_usados(Path("/home/box/disparo_nuvem/reels_foto/estado/usados.json"), pool, stats, "usados.json")),
        ("reels_foto/estado/slots/*.json", lambda: coletar_slots(Path("/home/box/disparo_nuvem/reels_foto/estado/slots"), pool, stats)),
        ("workspace/achadinho/whatsapp.txt", lambda: coletar_whatsapp_avulso(Path("/workspace/achadinho/whatsapp.txt"), pool, stats)),
    ]

    # Descobre caches extras do motor (ex.: cache_busca_*.json novos) sem repetir os já listados.
    ja_cache = {
        "cache_busca_acessorio.json",
        "cache_busca_vestido.json",
        "cache_busca_vestido_ampliado.json",
    }
    if REELS_ESTADO.is_dir():
        for path in sorted(REELS_ESTADO.glob("cache_busca_*.json")):
            if path.name in ja_cache:
                continue
            if any(s in path.name for s in (".bak", ".old", ".tmp")):
                continue
            rotulo = path.name
            pares.append((f"reels_foto/{rotulo}", lambda path=path, rotulo=rotulo: coletar_cache_busca(path, pool, stats, rotulo)))

    # Se /workspace/ofertas ganhar arquivos novos no motor, lê listas JSON ainda não listadas.
    ja_ofertas = {
        "p_fila_ofertas.json",
        "prod_filaof.json",
        "p_fila.json",
        "fila.json",
        "hist.json",
        "p_hist.json",
        "cupons.json",
        "estado.json",
    }
    if OFERTAS_DIR.is_dir():
        for path in sorted(OFERTAS_DIR.glob("*.json")):
            if path.name in ja_ofertas:
                continue
            if any(s in path.name for s in (".bak", ".old", ".tmp")):
                continue
            rotulo = f"ofertas/{path.name}"
            pares.append((rotulo, lambda path=path, rotulo=rotulo: coletar_lista_ofertas(path, pool, stats, rotulo)))

    for nome, fn in pares:
        lidos = fn()
        relatorio.append((nome, lidos))
    return pool, relatorio, dict(stats)


def _ts_do_pacote(dia: str, it: dict[str, Any]) -> int:
    brutos = [it.get("addEm"), it.get("quando"), it.get("ts"), it.get("coleta")]
    for v in brutos:
        n = normalizar_ts(v)
        if n:
            return n
    try:
        dt = datetime.strptime(str(dia)[:10], "%Y-%m-%d").replace(tzinfo=BRT)
        return normalizar_ts(dt.timestamp())
    except ValueError:
        return 0


def coletar_pacotes_perola(pool: dict, stats: dict) -> int:
    """Peças da seção perola dos pacotes, só com link da conta Cantinho da Pérola (dona da Lya)."""
    if not PECAS_DIR.is_dir():
        return 0
    n = 0
    for path in sorted(PECAS_DIR.glob("pacote_*/pacote.json")):
        dia = path.parent.name.replace("pacote_", "")
        data = carregar_json(path)
        if not isinstance(data, dict):
            continue
        itens = data.get("perola") or []
        if not isinstance(itens, list):
            continue
        rotulo = f"pacote_{dia}/perola"
        for raw in itens:
            if not isinstance(raw, dict):
                continue
            conta_link = str(raw.get("conta_link") or "").strip().lower()
            if conta_link != CONTA_PEROLA:
                stats["outra_conta"] = stats.get("outra_conta", 0) + 1
                continue
            it = item_de_oferta(raw, rotulo)
            it["ts"] = it["ts"] or _ts_do_pacote(dia, raw)
            if not it.get("categoria"):
                it["categoria"] = categorizar(it.get("titulo_completo") or it.get("titulo") or "")
            registrar(pool, it, stats, rotulo)
            n += 1
    return n


def ids_links_vitrine_path(path: Path) -> tuple[set[str], set[str]]:
    data = carregar_json(path) or {}
    ids, links = set(), set()
    for p in data.get("produtos") or []:
        if not isinstance(p, dict):
            continue
        if p.get("id"):
            ids.add(str(p["id"]))
        if p.get("link_afiliado"):
            links.add(str(p["link_afiliado"]).strip())
    return ids, links


def ids_cris_do_pacote_recente() -> set[str]:
    ids: set[str] = set()
    if not PECAS_DIR.is_dir():
        return ids
    pacotes = sorted(PECAS_DIR.glob("pacote_*/pacote.json"))
    if not pacotes:
        return ids
    data = carregar_json(pacotes[-1]) or {}
    for raw in data.get("cris") or []:
        if isinstance(raw, dict) and (raw.get("itemId") or raw.get("codigo") or raw.get("id")):
            ids.add(str(raw.get("itemId") or raw.get("codigo") or raw.get("id")))
    return ids


def fontes_e_coleta_lya() -> tuple[dict[str, dict[str, Any]], list[tuple[str, int]], dict[str, int]]:
    """Fontes só da Lya/Pérola: nunca mistura fila/usados da Cris (link tem que ser da Pérola)."""
    pool: dict[str, dict[str, Any]] = {}
    stats = defaultdict(int)
    relatorio: list[tuple[str, int]] = []
    pares: list[tuple[str, Any]] = [
        ("lya atual (lya/produtos.json)", lambda: coletar_vitrine_atual(pool, stats)),
        ("historico_pool_lya.json", lambda: coletar_historico(pool, stats)),
        ("pacotes perola (conta cantinho)", lambda: coletar_pacotes_perola(pool, stats)),
    ]
    for nome, fn in pares:
        lidos = fn()
        relatorio.append((nome, lidos))
    return pool, relatorio, dict(stats)


@contextmanager
def vitrine_ativa(marca: str):
    """Troca os caminhos globais da vitrine ativa (Cris na raiz, Lya em /lya/)."""
    global ROOT, PRODUTOS_PATH, INDEX_PATH, APPJS_PATH, IMAGENS_DIR, HISTORICO_PATH
    global COTAS, CAT_ROTULO, ORDEM_CAT, MIN_ITENS, MAX_ITENS, ALVO_ITENS
    global VITRINE_ID, VITRINE_ADS, VITRINE_GRUPO, UA
    antes = {
        "ROOT": ROOT,
        "PRODUTOS_PATH": PRODUTOS_PATH,
        "INDEX_PATH": INDEX_PATH,
        "APPJS_PATH": APPJS_PATH,
        "IMAGENS_DIR": IMAGENS_DIR,
        "HISTORICO_PATH": HISTORICO_PATH,
        "COTAS": COTAS,
        "CAT_ROTULO": CAT_ROTULO,
        "ORDEM_CAT": ORDEM_CAT,
        "MIN_ITENS": MIN_ITENS,
        "MAX_ITENS": MAX_ITENS,
        "ALVO_ITENS": ALVO_ITENS,
        "VITRINE_ID": VITRINE_ID,
        "VITRINE_ADS": VITRINE_ADS,
        "VITRINE_GRUPO": VITRINE_GRUPO,
        "UA": UA,
    }
    try:
        if marca == "lya":
            ROOT = LYA_DIR
            PRODUTOS_PATH = LYA_DIR / "produtos.json"
            INDEX_PATH = LYA_DIR / "index.html"
            APPJS_PATH = LYA_DIR / "app.js"
            IMAGENS_DIR = LYA_DIR / "imagens"
            HISTORICO_PATH = LYA_HISTORICO
            COTAS = {"moda-feminina": (8, 12)}
            CAT_ROTULO = {"moda-feminina": "Moda Feminina"}
            ORDEM_CAT = ["moda-feminina"]
            MIN_ITENS, MAX_ITENS, ALVO_ITENS = 8, 12, 10
            VITRINE_ID = "lya"
            VITRINE_ADS = False
            VITRINE_GRUPO = GRUPO_VIP_PADRAO
            UA = "Mozilla/5.0 (compatible; VitrineAchadinhosLya/1.0; +" + LYA_SITE + ")"
        else:
            ROOT = PROJECT_ROOT
            PRODUTOS_PATH = PROJECT_ROOT / "produtos.json"
            INDEX_PATH = PROJECT_ROOT / "index.html"
            APPJS_PATH = PROJECT_ROOT / "app.js"
            IMAGENS_DIR = PROJECT_ROOT / "imagens"
            HISTORICO_PATH = PROJECT_ROOT / "historico_pool.json"
            VITRINE_ID = "cris"
            VITRINE_ADS = True
            VITRINE_GRUPO = GRUPO_VIP_PADRAO
        LYA_DIR.mkdir(parents=True, exist_ok=True)
        (LYA_DIR / "imagens").mkdir(parents=True, exist_ok=True)
        yield
    finally:
        ROOT = antes["ROOT"]
        PRODUTOS_PATH = antes["PRODUTOS_PATH"]
        INDEX_PATH = antes["INDEX_PATH"]
        APPJS_PATH = antes["APPJS_PATH"]
        IMAGENS_DIR = antes["IMAGENS_DIR"]
        HISTORICO_PATH = antes["HISTORICO_PATH"]
        COTAS = antes["COTAS"]
        CAT_ROTULO = antes["CAT_ROTULO"]
        ORDEM_CAT = antes["ORDEM_CAT"]
        MIN_ITENS = antes["MIN_ITENS"]
        MAX_ITENS = antes["MAX_ITENS"]
        ALVO_ITENS = antes["ALVO_ITENS"]
        VITRINE_ID = antes["VITRINE_ID"]
        VITRINE_ADS = antes["VITRINE_ADS"]
        VITRINE_GRUPO = antes["VITRINE_GRUPO"]
        UA = antes["UA"]


def unicos(pool: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    vistos = set()
    saida = []
    for it in pool.values():
        marker = id(it)
        if marker in vistos:
            continue
        vistos.add(marker)
        if not eh_link_afiliado(it.get("link_afiliado")):
            continue
        if it.get("categoria") not in CAT_ROTULO:
            it["categoria"] = categorizar(it.get("titulo_completo") or it.get("titulo") or "", it.get("categoria") or "")
        if not it.get("faixa_preco"):
            it["faixa_preco"] = faixa_variacao(it.get("preco"), it.get("preco_max"))
            if it.get("preco") is not None and it.get("preco_de") and it["preco_de"] > it["preco"] and not it.get("preco_max"):
                # preço de vs atual: faixa_preco fica o atual; preco_de vai no campo próprio
                it["faixa_preco"] = formatar_reais(it["preco"])
        if not it.get("resumo"):
            it["resumo"] = fazer_resumo(it.get("titulo_completo") or it.get("titulo") or "", it["categoria"], it.get("resumo") or "")
        saida.append(it)
    return saida


def ids_publicados_atual() -> list[str]:
    data = carregar_json(PRODUTOS_PATH)
    if not isinstance(data, dict):
        return []
    return [str(p.get("id")) for p in data.get("produtos") or [] if p.get("id")]


def ids_ultimo_historico() -> list[str]:
    data = carregar_json(HISTORICO_PATH)
    if not isinstance(data, dict):
        return []
    return [str(x) for x in (data.get("ultimos_publicados") or [])]


def tem_imagem_candidato(it: dict[str, Any]) -> bool:
    if it.get("imagem") and arquivo_imagem_valido(ROOT / it["imagem"]):
        return True
    if it.get("imagem_origem_local") and arquivo_imagem_valido(Path(it["imagem_origem_local"])):
        return True
    if url_imagem_ok(it.get("imagem_remota") or ""):
        return True
    return False


def pontuar(it: dict[str, Any], publicados: set[str], pool_por_cat: dict[str, int] | None = None) -> float:
    score = 0.0
    ts = normalizar_ts(it.get("ts") or 0)
    if ts:
        idade_dias = max(0.0, (agora_brt().timestamp() - ts) / 86400.0)
        score += max(0.0, 90.0 - idade_dias)
    score += min(it.get("vendas") or 0, 20000) / 1000.0
    if it.get("imagem") and arquivo_imagem_valido(ROOT / it["imagem"]):
        score += 80
    elif it.get("imagem_origem_local") and arquivo_imagem_valido(Path(it["imagem_origem_local"])):
        score += 60
    if it.get("resumo"):
        score += 10
    # título já enxuto da vitrine vale mais do que o nome longo da loja
    if it.get("titulo") and len(it["titulo"]) <= 55:
        score += 15
    publicado = it.get("id") in publicados or it.get("link_afiliado") in publicados
    if publicado:
        n_cat = (pool_por_cat or {}).get(it.get("categoria") or "", 99)
        # em categoria curta (casa/beleza), não tira o bom item só para girar
        score -= 30 if n_cat < 8 else 400
    return score


def selecionar(itens: list[dict[str, Any]], publicados: list[str]) -> list[dict[str, Any]]:
    pub = set(publicados)
    pool_por_cat = defaultdict(int)
    for it in itens:
        pool_por_cat[it.get("categoria") or ""] += 1

    def pts(it: dict[str, Any]) -> float:
        return pontuar(it, pub, pool_por_cat)

    candidatos = [it for it in itens if tem_imagem_candidato(it)]
    candidatos.sort(key=lambda it: pts(it), reverse=True)

    escolhidos: list[dict[str, Any]] = []
    familias_usadas: set[str] = set()
    links_usados: set[str] = set()
    ids_usados: set[str] = set()
    por_cat: dict[str, int] = defaultdict(int)

    def cabe(it: dict[str, Any], relaxar_familia: bool = False) -> bool:
        if it.get("link_afiliado") in links_usados:
            return False
        if it.get("id") and it["id"] in ids_usados:
            return False
        fam = familia_de(it.get("titulo_completo") or it.get("titulo") or "", it["categoria"])
        # na moda, várias famílias (vestido, bolsa...) podem repetir tipo com limite
        if not relaxar_familia:
            limite_fam = 2 if it["categoria"] == "moda-feminina" and fam in {"vestido", "blusa", "calca", "bolsa"} else 1
            ja = sum(1 for e in escolhidos if familia_de(e.get("titulo_completo") or e.get("titulo") or "", e["categoria"]) == fam)
            if ja >= limite_fam:
                return False
        _, max_c = COTAS.get(it["categoria"], (0, MAX_ITENS))
        if por_cat[it["categoria"]] >= max_c and len(escolhidos) < ALVO_ITENS:
            # ainda pode entrar depois no preenchimento
            return False
        return True

    def aceitar(it: dict[str, Any]) -> None:
        escolhidos.append(it)
        familias_usadas.add(familia_de(it.get("titulo_completo") or it.get("titulo") or "", it["categoria"]))
        links_usados.add(it["link_afiliado"])
        if it.get("id"):
            ids_usados.add(it["id"])
        por_cat[it["categoria"]] += 1

    # 1) preenche o mínimo de cada categoria, preferindo quem não está no ar agora
    for cat, (minimo, _maximo) in COTAS.items():
        do_cat = [it for it in candidatos if it["categoria"] == cat]
        # em categoria curta, vale a qualidade; em moda, gira priorizando quem ainda não está no ar
        if pool_por_cat.get(cat, 0) < 8:
            ordenado = sorted(do_cat, key=lambda it: (-pts(it), 0 if (it.get('imagem') and arquivo_imagem_valido(ROOT / it['imagem'])) else 1))
        else:
            ordenado = sorted(do_cat, key=lambda it: (it.get("id") in pub, -pts(it)))
        for it in ordenado:
            if por_cat[cat] >= minimo:
                break
            if cabe(it):
                aceitar(it)

    # 2) completa até o alvo, respeitando teto por categoria
    for it in candidatos:
        if len(escolhidos) >= ALVO_ITENS:
            break
        _, max_c = COTAS.get(it["categoria"], (0, 0))
        if por_cat[it["categoria"]] >= max_c:
            continue
        if cabe(it):
            aceitar(it)

    # 3) se ainda faltar o mínimo de 8, relaxa família e teto (sem repetir link)
    if len(escolhidos) < MIN_ITENS:
        for it in candidatos:
            if len(escolhidos) >= MIN_ITENS:
                break
            if it.get("link_afiliado") in links_usados:
                continue
            if it.get("id") and it["id"] in ids_usados:
                continue
            aceitar(it)

    # 4) se passar de MAX, corta; se ficar entre 8 e 12, ok
    if len(escolhidos) > MAX_ITENS:
        escolhidos = escolhidos[:MAX_ITENS]

    # ordem estável: casa, beleza, moda (e dentro, por pontuação)
    escolhidos.sort(key=lambda it: (ORDEM_CAT.index(it["categoria"]) if it["categoria"] in ORDEM_CAT else 9, -pts(it)))
    return escolhidos


def garantir_imagem(it: dict[str, Any], baixar_arquivo: bool) -> tuple[bool, str]:
    """Garante imagem local. Em dry-run, valida (baixa só em temp). Em publicar, grava em imagens/."""
    # já está na pasta da vitrine
    if it.get("imagem"):
        local = ROOT / it["imagem"]
        if arquivo_imagem_valido(local) and not str(it["imagem"]).startswith("/"):
            return True, it["imagem"]

    origem = it.get("imagem_origem_local") or ""
    if origem and arquivo_imagem_valido(Path(origem)):
        data = Path(origem).read_bytes()
        ext = extensao_de_bytes(data)
        rel = _nome_relativo(it, ext)
        if baixar_arquivo:
            dest = ROOT / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not arquivo_imagem_valido(dest):
                dest.write_bytes(data)
            it["imagem"] = rel
        else:
            it["imagem"] = rel
        return True, rel

    url = it.get("imagem_remota") or ""
    if not url_imagem_ok(url):
        return False, "sem origem de imagem válida"

    try:
        data = baixar(url)
    except Exception as exc:  # noqa: BLE001 — rede, timeout, http
        return False, f"falha ao baixar imagem: {exc}"
    if not eh_bytes_de_imagem(data) or len(data) < 1500:
        return False, "arquivo baixado não é uma imagem válida"
    ext = extensao_de_bytes(data)
    # converte webp para jpg na publicação, para ficar igual ao restante da vitrine
    if ext == "webp":
        try:
            from io import BytesIO
            from PIL import Image

            im = Image.open(BytesIO(data))
            if im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            buf = BytesIO()
            im.save(buf, format="JPEG", quality=90, optimize=True)
            data = buf.getvalue()
            ext = "jpg"
        except Exception:
            pass
    rel = _nome_relativo(it, ext)
    if baixar_arquivo:
        dest = ROOT / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    it["imagem"] = rel
    return True, rel


def _nome_relativo(it: dict[str, Any], ext: str) -> str:
    if it.get("imagem") and it["imagem"].startswith("imagens/") and not it["imagem"].startswith("/"):
        # mantém nome já usado, ajusta extensão se preciso
        atual = Path(it["imagem"])
        if atual.suffix.lower().lstrip(".") == ext:
            return it["imagem"]
    slug = slugify(it.get("titulo") or it.get("id") or "produto")[:48]
    ident = slugify(str(it.get("id") or ""))[:24]
    if ident and ident not in slug:
        nome = f"{slug}-{ident}.{ext}" if slug else f"{ident}.{ext}"
    else:
        nome = f"{slug}.{ext}"
    return f"imagens/{nome}"


def montar_produto_publico(it: dict[str, Any], fonte_preferida: str = "") -> dict[str, Any]:
    preco = it.get("preco")
    preco_de = it.get("preco_de")
    preco_max = it.get("preco_max")
    faixa = it.get("faixa_preco") or faixa_variacao(preco, preco_max)
    if not faixa and preco is not None:
        faixa = formatar_reais(preco)
    fonte = fonte_preferida or (it.get("fontes") or ["pool"])[0]
    return {
        "id": str(it.get("id") or slugify(it.get("link_afiliado") or it.get("titulo") or "item")),
        "titulo": it.get("titulo") or titulo_curto(it.get("titulo_completo") or ""),
        "categoria": it["categoria"],
        "resumo": fazer_resumo(it.get("titulo_completo") or it.get("titulo") or "", it["categoria"], it.get("resumo") or ""),
        "preco": preco,
        "preco_de": preco_de if preco_de and preco and preco_de > preco else None,
        "faixa_preco": faixa,
        "imagem": it["imagem"],
        "link_afiliado": it["link_afiliado"],
        "link_produto": it.get("link_produto") or "",
        "exemplo": False,
        "fonte": fonte,
    }


def card_html(p: dict[str, Any]) -> str:
    rotulo = CAT_ROTULO[p["categoria"]]
    preco_html = f'<span class="preco-atual">{html.escape(p["faixa_preco"])}</span>'
    if p.get("preco_de") and p.get("preco") and p["preco_de"] > p["preco"] and " a " not in (p.get("faixa_preco") or ""):
        preco_html = (
            f'<span class="preco-atual">{html.escape(formatar_reais(p["preco"]))}</span>'
            f'<span class="preco-de">{html.escape(formatar_reais(p["preco_de"]))}</span>'
        )
    return (
        f'        <article class="card" data-categoria="{html.escape(p["categoria"])}" data-id="{html.escape(p["id"])}">\n'
        f'          <div class="card-foto"><img src="{html.escape(p["imagem"])}" alt="{html.escape(p["titulo"])}" width="800" height="800" loading="lazy"></div>\n'
        f'          <div class="card-corpo">\n'
        f'            <span class="cat-tag">{html.escape(rotulo)}</span>\n'
        f'            <h3>{html.escape(p["titulo"])}</h3>\n'
        f'            <p class="resumo">{html.escape(p["resumo"])}</p>\n'
        f'            <div class="preco">{preco_html}</div>\n'
        f'            <a class="btn-shopee" href="{html.escape(p["link_afiliado"])}" target="_blank" rel="sponsored nofollow noopener" data-cta="shopee" data-produto="{html.escape(p["id"])}">Ver oferta na Shopee</a>\n'
        f'          </div>\n'
        f'        </article>'
    )


def atualizar_fallback_index(produtos: list[dict[str, Any]]) -> str:
    texto = INDEX_PATH.read_text(encoding="utf-8")
    cards = "\n".join(card_html(p) for p in produtos)
    novo, n = re.subn(
        r'(<section class="grade" id="grade">)(.*?)(</section>)',
        r"\1\n" + cards + "\n      " + r"\3",
        texto,
        count=1,
        flags=re.DOTALL,
    )
    if n != 1:
        raise RuntimeError(f"não achei a seção #grade no index.html (matches={n})")
    # caminhos relativos: nenhum src/href de asset local com barra inicial
    if re.search(r'\ssrc="/imagens/|\shref="/(estilos|app|produtos)', novo):
        raise RuntimeError("index.html ficaria com caminho absoluto, o que quebra o GitHub Pages")
    if VITRINE_ADS:
        return garantir_tag_ads(novo)
    # Lya não usa a tag de anúncio da Cris
    if "googletagmanager.com/gtag" in novo or "AW-XXXXXXXXX" in novo:
        raise RuntimeError("a vitrine da Lya não deve levar a tag de anúncio da Cris")
    return novo


def payload_publico(produtos: list[dict[str, Any]]) -> dict[str, Any]:
    atual = carregar_json(PRODUTOS_PATH) or {}
    grupo = atual.get("grupo_vip_whatsapp") or VITRINE_GRUPO or GRUPO_VIP_PADRAO
    categorias = atual.get("categorias") or [
        {"id": "todos", "rotulo": "Todos"},
        {"id": "casa-cozinha", "rotulo": "Casa & Cozinha"},
        {"id": "moda-feminina", "rotulo": "Moda Feminina"},
        {"id": "beleza-organizacao", "rotulo": "Beleza & Organização"},
    ]
    payload = {
        "atualizado_em": agora_iso(),
        "grupo_vip_whatsapp": grupo,
        "categorias": categorias,
        "produtos": produtos,
    }
    if VITRINE_ID:
        payload["marca"] = VITRINE_ID
    return payload


def assinatura(produtos: list[dict[str, Any]]) -> list[tuple]:
    return [
        (
            p.get("id"),
            p.get("link_afiliado"),
            p.get("titulo"),
            p.get("categoria"),
            p.get("faixa_preco"),
            p.get("imagem"),
            p.get("resumo"),
        )
        for p in produtos
    ]


def gravar_historico(itens: list[dict[str, Any]], publicados: list[str]) -> None:
    # desduplicar por identidade
    vistos = []
    ja = set()
    for it in itens:
        mid = id(it)
        if mid in ja:
            continue
        ja.add(mid)
        rec = {
            "id": it.get("id"),
            "titulo": it.get("titulo"),
            "titulo_completo": it.get("titulo_completo"),
            "categoria": it.get("categoria"),
            "resumo": it.get("resumo"),
            "preco": it.get("preco"),
            "preco_de": it.get("preco_de"),
            "preco_max": it.get("preco_max"),
            "faixa_preco": it.get("faixa_preco"),
            "link_afiliado": it.get("link_afiliado"),
            "link_produto": it.get("link_produto"),
            "imagem_remota": it.get("imagem_remota"),
            "imagem_origem_local": it.get("imagem_origem_local"),
            "imagem": it.get("imagem"),
            "fontes": it.get("fontes") or [],
            "ts": it.get("ts") or 0,
            "vendas": it.get("vendas") or 0,
            "visto_em": it.get("visto_em") or agora_iso(),
        }
        vistos.append(rec)
    payload = {
        "atualizado_em": agora_iso(),
        "itens": vistos,
        "ultimos_publicados": publicados,
    }
    HISTORICO_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def git_env() -> dict[str, str]:
    """PATH e, se houver, chave de deploy — nunca inclui o conteúdo da chave."""
    env = os.environ.copy()
    path_parts = []
    if LOCAL_BIN.is_dir():
        path_parts.append(str(LOCAL_BIN))
    path_parts.append(env.get("PATH", ""))
    env["PATH"] = os.pathsep.join(path_parts)
    if GIT_EXEC_PATH.is_dir():
        env["GIT_EXEC_PATH"] = str(GIT_EXEC_PATH)
    if DEPLOY_KEY.is_file():
        env["GIT_SSH_COMMAND"] = (
            f"ssh -i {DEPLOY_KEY} -o IdentitiesOnly=yes "
            "-o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/home/box/.ssh/known_hosts"
        )
    return env


def repo_remote() -> str:
    return REPO_SSH if DEPLOY_KEY.is_file() else REPO_URL


def git(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        check=True,
        text=True,
        capture_output=True,
        env=git_env(),
    )


def _copiar_publicos(origem: Path, destino: Path) -> None:
    destino.mkdir(parents=True, exist_ok=True)
    for nome in PUBLIC_FILES:
        src = origem / nome
        if src.is_file():
            shutil.copy2(src, destino / nome)
    dest_img = destino / "imagens"
    src_img = origem / "imagens"
    if dest_img.exists():
        shutil.rmtree(dest_img)
    if src_img.is_dir():
        shutil.copytree(src_img, dest_img)
    else:
        dest_img.mkdir(parents=True, exist_ok=True)
    (destino / ".nojekyll").write_text("", encoding="utf-8")


ARQUIVOS_SEARCH_CONSOLE = {
    # 02/12: arquivo de verificação do prefixo de URL. Nunca remover. A nuvem (08:15) não tem seo/gsc.json, então o nome fica aqui.
    "google89390765c9361e2d.html": "google-site-verification: google89390765c9361e2d.html",
}


def _preservar_arquivo_search_console(destino: Path) -> None:
    """Mantém o arquivo HTML do Google Search Console na raiz do repo. Nunca apaga e regrava se souber o conteúdo."""
    padrao = re.compile(r"^google[0-9a-f]{16}\.html$")
    arquivos: dict[str, str] = dict(ARQUIVOS_SEARCH_CONSOLE)
    gsc_path = PROJECT_ROOT / "seo" / "gsc.json"
    if gsc_path.is_file():
        try:
            arquivos = (json.loads(gsc_path.read_text(encoding="utf-8")) or {}).get("arquivos") or {}
        except Exception:
            arquivos = {}
    if destino.resolve() != PROJECT_ROOT.resolve():
        for src in PROJECT_ROOT.glob("google*.html"):
            if padrao.match(src.name) and src.is_file() and src.name not in arquivos:
                try:
                    arquivos[src.name] = src.read_text(encoding="utf-8").strip()
                except Exception:
                    pass
    for nome, conteudo in arquivos.items():
        if not padrao.match(nome) or not isinstance(conteudo, str) or not conteudo.strip():
            continue
        (destino / nome).write_text(conteudo.strip() + "\n", encoding="utf-8")
    # o que já estava no destino (veio do git, caso da nuvem sem gsc.json) permanece; nada é removido


def publicar_github() -> str:
    """Sincroniza os arquivos públicos (raiz da Cris + /lya/) e faz push se houver mudança real."""
    if CLONE_DIR.exists() and not (CLONE_DIR / ".git").exists():
        shutil.rmtree(CLONE_DIR)
    if not (CLONE_DIR / ".git").exists():
        subprocess.run(
            ["git", "clone", "--depth", "1", "--branch", "main", repo_remote(), str(CLONE_DIR)],
            check=True,
            text=True,
            capture_output=True,
            env=git_env(),
        )
    else:
        git("fetch", "origin", "main", cwd=CLONE_DIR)
        git("reset", "--hard", "origin/main", cwd=CLONE_DIR)

    git("config", "user.name", GIT_NAME, cwd=CLONE_DIR)
    git("config", "user.email", GIT_EMAIL, cwd=CLONE_DIR)

    # raiz da Cris: não apaga a pasta lya/
    _copiar_publicos(PROJECT_ROOT, CLONE_DIR)
    if (LYA_DIR / "index.html").is_file() and (LYA_DIR / "produtos.json").is_file():
        _copiar_publicos(LYA_DIR, CLONE_DIR / "lya")
    _preservar_arquivo_search_console(CLONE_DIR)

    git("add", "-A", cwd=CLONE_DIR)
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=str(CLONE_DIR),
        check=True,
        text=True,
        capture_output=True,
        env=git_env(),
    )
    if not status.stdout.strip():
        return "sem novidades"
    mensagem = f"Atualiza achadinhos da vitrine ({agora_brt().strftime('%Y-%m-%d %H:%M')} BRT)"
    git("commit", "-m", mensagem, cwd=CLONE_DIR)
    git("push", "origin", "main", cwd=CLONE_DIR)
    return "publicado"


def imprimir_selecao(produtos: list[dict[str, Any]]) -> None:
    log(f"\nSeleção proposta ({len(produtos)} achadinhos):")
    for i, p in enumerate(produtos, 1):
        log(
            f"  {i:02d}. [{p['categoria']}] {p['titulo']} — {p['faixa_preco'] or 's/ preço'} "
            f"— {p['link_afiliado']} — {p['imagem']}"
        )


def preparar_imagens_e_produtos(itens: list[dict[str, Any]], publicados: list[str], publicar: bool) -> list[dict[str, Any]] | None:
    escolhidos = selecionar(itens, publicados)
    finais_raw: list[dict[str, Any]] = []
    rejeitados = {id(it) for it in escolhidos}
    reserva = [it for it in itens if id(it) not in rejeitados]
    for it in list(escolhidos):
        ok, detalhe = garantir_imagem(it, baixar_arquivo=publicar)
        if ok:
            finais_raw.append(it)
            continue
        log(f"  imagem inválida, pulando {it.get('id')} ({detalhe})")
        trocou = False
        for alt in reserva:
            if alt["categoria"] != it["categoria"]:
                continue
            if alt.get("link_afiliado") in {x.get("link_afiliado") for x in finais_raw}:
                continue
            ok2, det2 = garantir_imagem(alt, baixar_arquivo=publicar)
            if ok2:
                finais_raw.append(alt)
                trocou = True
                break
            log(f"  alternativa {alt.get('id')} também falhou ({det2})")
        if not trocou:
            log(f"  sem alternativa de imagem para categoria {it.get('categoria')}")

    if len(finais_raw) < MIN_ITENS:
        log(f"ERRO: após validar imagens restaram {len(finais_raw)} itens (mínimo {MIN_ITENS}). Nada foi publicado nesta vitrine.")
        return None
    if len(finais_raw) > MAX_ITENS:
        finais_raw = finais_raw[:MAX_ITENS]

    finais_raw.sort(key=lambda it: ORDEM_CAT.index(it["categoria"]) if it["categoria"] in ORDEM_CAT else 9)
    produtos = [montar_produto_publico(it) for it in finais_raw]
    for p in produtos:
        p["resumo"] = sanitizar_resumo(p.get("resumo") or "", p.get("titulo") or "", p.get("categoria") or "")
        if not eh_link_afiliado(p["link_afiliado"]):
            log(f"ERRO interno: produto {p['id']} ficou sem link de afiliado válido.")
            return None
        if str(p["imagem"]).startswith("/"):
            log(f"ERRO: imagem com caminho absoluto em {p['id']}")
            return None
        if publicar and not arquivo_imagem_valido(ROOT / p["imagem"]):
            log(f"ERRO: imagem local ausente para {p['id']}: {p['imagem']}")
            return None
    return produtos


def atualizar_uma(marca: str, publicar: bool) -> tuple[int, bool]:
    """Atualiza uma vitrine. Devolve (rc, precisa_push)."""
    with vitrine_ativa(marca):
        log(f"\n-- Vitrine {marca} ({'PUBLICAR' if publicar else 'DRY-RUN'}) --")
        if marca == "lya":
            if not (INDEX_PATH.is_file() and APPJS_PATH.is_file()):
                log(f"ERRO: faltam os arquivos estáticos da Lya em {LYA_DIR}. Nada foi alterado.")
                return 1, False
            pool, relatorio, stats = fontes_e_coleta_lya()
        else:
            pool, relatorio, stats = fontes_e_coleta()
        itens = unicos(pool)
        if marca == "lya":
            # só moda feminina adulta; tira o que já está na vitrine da Cris
            ids_cris, links_cris = ids_links_vitrine_path(PROJECT_ROOT / "produtos.json")
            ids_cris |= ids_cris_do_pacote_recente()
            antes = len(itens)
            itens = [
                it for it in itens
                if it.get("categoria") == "moda-feminina"
                and str(it.get("id") or "") not in ids_cris
                and str(it.get("link_afiliado") or "") not in links_cris
            ]
            log(f"Lya: {antes} candidatos, {len(itens)} depois de filtrar moda feminina e itens da Cris.")
        log("Fontes lidas (registros brutos encontrados em cada arquivo):")
        for nome, n in relatorio:
            log(f"  - {nome}: {n}")
        log(
            f"Descartes durante a união: sem_link={stats.get('sem_link', 0)}, "
            f"infantil={stats.get('infantil', 0)}, masculino={stats.get('masculino', 0)}, "
            f"sem_imagem={stats.get('sem_imagem', 0)}, amostra={stats.get('amostra', 0)}, pausado={stats.get('pausado', 0)}, "
            f"outra_conta={stats.get('outra_conta', 0)}, novos={stats.get('novos', 0)}, "
            f"mesclados={stats.get('duplicados', 0)}"
        )
        por_cat = defaultdict(int)
        for it in itens:
            por_cat[it["categoria"]] += 1
        log(f"Produtos reais únicos com link de afiliado Shopee: {len(itens)} {dict(por_cat)}")

        if len(itens) < MIN_ITENS:
            log(f"ERRO: só há {len(itens)} produtos válidos, mínimo é {MIN_ITENS}. Nada foi alterado nesta vitrine.")
            return 1, False

        publicados = ids_ultimo_historico() or ids_publicados_atual()
        produtos = preparar_imagens_e_produtos(itens, publicados, publicar)
        if produtos is None:
            return 1, False

        payload = payload_publico(produtos)
        json.dumps(payload, ensure_ascii=False)
        if VITRINE_ADS:
            garantir_conversao_ads_js()
        index_novo = atualizar_fallback_index(produtos)

        imprimir_selecao(produtos)

        atual = carregar_json(PRODUTOS_PATH) or {}
        iguais = assinatura(produtos) == assinatura(atual.get("produtos") or [])
        if iguais:
            log(f"Sem novidades: a seleção da {marca} é a mesma que já está em produtos.json.")
            if publicar:
                gravar_historico(itens, [p["id"] for p in produtos])
                log("histórico local atualizado. Esta vitrine não exige push por produtos.")
            else:
                log("Dry-run ok. Nenhum arquivo foi alterado.")
            # se o HTML estático da Lya ainda não está no ar, o push ainda pode ser necessário
            return 0, False

        if not publicar:
            log("Dry-run ok: JSON, imagens e fallback do index.html validados.")
            log("Nenhum arquivo foi gravado e nenhum push foi feito.")
            return 0, False

        PRODUTOS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        INDEX_PATH.write_text(index_novo, encoding="utf-8")
        try:
            sys.path.insert(0, str(PROJECT_ROOT))
            import seo_links as _S
            rel = "lya/index.html" if marca == "lya" else "index.html"
            INDEX_PATH.write_text(_S.aplicar_seo(INDEX_PATH.read_text(encoding="utf-8"), rel, raiz=PROJECT_ROOT), encoding="utf-8")
        except Exception as exc:
            log("SEO/FAQ da vitrine nao reaplicado (%s); o job das 08:30 cobre." % type(exc).__name__)
        gravar_historico(itens, [p["id"] for p in produtos])
        log(f"Arquivos locais da {marca} atualizados: produtos.json, index.html, histórico e imagens/.")
        return 0, True


def main() -> int:
    parser = argparse.ArgumentParser(description="Atualiza as vitrines de achadinhos (só produtos reais).")
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--dry-run", action="store_true", help="Valida e mostra a seleção, sem gravar nem publicar")
    modo.add_argument("--publicar", action="store_true", help="Grava e faz push no GitHub Pages se houver mudança")
    parser.add_argument(
        "--vitrine",
        choices=("todas", "cris", "lya"),
        default="todas",
        help="Qual vitrine atualizar (padrão: as duas, no mesmo job das 08h)",
    )
    args = parser.parse_args()
    publicar = bool(args.publicar)
    if not args.dry_run and not args.publicar:
        log("Nenhuma flag informada; rodando em --dry-run (use --publicar para ir ao ar).")
        publicar = False

    log(f"== Atualização das vitrines ({'PUBLICAR' if publicar else 'DRY-RUN'}) {agora_iso()} ==")

    marcas = ["cris", "lya"] if args.vitrine == "todas" else [args.vitrine]
    rcs = []
    precisa_push = False
    for marca in marcas:
        rc, push = atualizar_uma(marca, publicar)
        rcs.append(rc)
        precisa_push = precisa_push or push

    if not publicar:
        log("\nDry-run ok no conjunto. Para publicar de verdade: /home/box/vitrine_achadinhos/rodar_atualizacao.sh --publicar")
        return 1 if any(rcs) and all(r != 0 for r in rcs) else (0 if 0 in rcs else 1)

    if not precisa_push:
        log("\nNenhuma vitrine teve mudança de seleção. Nenhum push foi feito.")
        # se a pasta lya ainda não existe no GitHub, o próximo --publicar com itens novos sobe
        return 0 if 0 in rcs else 1

    try:
        resultado = publicar_github()
    except subprocess.CalledProcessError as exc:
        log("ERRO no git/push:")
        log((exc.stderr or exc.stdout or str(exc))[-2000:])
        return 1

    if resultado == "sem novidades":
        log("Sem novidades no repositório remoto (já estava igual). Nenhum commit novo.")
        return 0 if 0 in rcs else 1
    log("Push feito em cristianeblassioli-ux/achadinhos-dicas-da-cris (branch main).")
    log("Cris: https://cristianeblassioli-ux.github.io/achadinhos-dicas-da-cris/")
    log("Lya:  " + LYA_SITE)
    return 0 if 0 in rcs else 1



if __name__ == "__main__":
    sys.exit(main())
