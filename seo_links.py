#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SEO_DIVULGACAO_LINKS (02/12/2026): ajuda as 3 paginas do GitHub Pages a serem ACHADAS (so coisas gratis e sem spam).
Paginas: vitrine da Cris (raiz do repo), vitrine da Lya (/lya/) e comparador (/comparar/).
Repo: cristianeblassioli-ux/achadinhos-dicas-da-cris (github.io/<repo> e um SUBCAMINHO: robots.txt so vale na raiz do host,
entao o mapa do site e entregue por sitemap.xml na raiz do repo + IndexNow + Search Console).

TUDO AUTOMATICO (Diego 02/12 18:53): roda dentro dos jobs que ja existem:
  - comparador 08:30 (atualizar_comparador.py --publicar) -> sincroniza sitemap/chave/SEO no repo e avisa o IndexNow;
  - vitrine PC 08:00 (rodar_atualizacao.sh --publicar) -> avisa o IndexNow ao terminar;
  - check-up do CHEFE (07:10, 13:00, 21:30) -> 'verificar'; se falhar, o --auto roda 'rodar' sozinho.
Unico passo manual: criar a propriedade no Search Console e mandar o codigo (depois 'gsc-arquivo'/'gsc-meta' + 'rodar').

O que faz:
  - sitemap.xml (raiz do repo) cobrindo as 3 paginas + robots.txt (decorativo no subcaminho) + chave IndexNow;
  - SEO on-page idempotente (title, description, canonical, Open Graph, Twitter, schema.org, links internos) entre marcadores
    <!-- seo:inicio --> / <!-- seo:fim --> e itens data-seo="1" no nav/rodape. Nunca mexe nos cards (#grade) nem na tag de anuncio;
  - IndexNow (Bing, Yandex, Naver, Seznam...): avisa as URLs depois de cada publicacao;
  - verificacao do Google Search Console (arquivo HTML ou meta tag) quando o Diego mandar o codigo.
Nao usa Chrome, nao posta em rede social, nao gasta API paga.

CLI:  seo_links.py local                aplica o SEO nos arquivos da vitrine do PC (index/sobre/privacidade Cris e Lya)
      seo_links.py rodar [--sem-ping]   clona o repo, sincroniza (sitemap/robots/chave/SEO), faz push se mudou e avisa o IndexNow
      seo_links.py ping [--bg] [--forcar]  so avisa o IndexNow (espera a chave ficar no ar)
      seo_links.py verificar            confere o que esta no ar (exit 0/1, imprime JSON); usado pelo checkup do CHEFE
      seo_links.py gsc-arquivo googleXXXXXXXXXXXXXXXX.html   registra o arquivo de verificacao do Search Console
      seo_links.py gsc-meta CODIGO      registra a meta tag do Search Console
      seo_links.py gsc-bing-meta CODIGO registra a meta tag do Bing Webmaster (opcional)
Desliga tudo: crie /home/box/vitrine_achadinhos/seo/DESLIGADO."""
from __future__ import annotations
import argparse, datetime as dt, html, json, os, re, secrets, shutil, subprocess, sys, time
import urllib.request, urllib.error
from pathlib import Path
from zoneinfo import ZoneInfo

BRT = ZoneInfo("America/Sao_Paulo")
HOST = "cristianeblassioli-ux.github.io"
BASE = "https://cristianeblassioli-ux.github.io/achadinhos-dicas-da-cris/"
REPO_SLUG = "cristianeblassioli-ux/achadinhos-dicas-da-cris"
REPO_SSH = "git@github.com:%s.git" % REPO_SLUG
REPO_URL = "https://github.com/%s.git" % REPO_SLUG
PROJ = Path("/home/box/vitrine_achadinhos")
SEO = PROJ / "seo"
ESTADO = SEO / "estado_indexnow.json"
LOGF = SEO / "seo_links.log"
GSC = SEO / "gsc.json"
CHAVE_F = SEO / "indexnow_chave.txt"
DESLIGA = SEO / "DESLIGADO"
CLONE = Path("/tmp/seo_links_gh_sync")
DEPLOY_KEY = Path.home() / ".ssh" / "vitrine_achadinhos_deploy"
GIT_EXEC = Path.home() / ".local" / "opt" / "gitssh" / "usr" / "lib" / "git-core"
INDEXNOW_API = "https://api.indexnow.org/IndexNow"
UA = "Mozilla/5.0 (compatible; DicasDaCrisSEO/1.0; +%s)" % BASE
INSTA_CRIS = "https://www.instagram.com/__dicasdacris/"
INSTA_LYA = "https://www.instagram.com/lya__achadinhos_de_luxo/"


def agora(): return dt.datetime.now(BRT)
def log(m):
    linha = "%s [seo] %s" % (agora().strftime("%Y-%m-%d %H:%M:%S"), m)
    print(linha, flush=True)
    try:
        SEO.mkdir(parents=True, exist_ok=True)
        with LOGF.open("a", encoding="utf-8") as f: f.write(linha + "\n")
    except Exception:
        pass
def esc(s): return html.escape(str(s), quote=True)
def jload(p, d=None):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception: return d
def jsave(p, o):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp"); tmp.write_text(json.dumps(o, ensure_ascii=False, indent=1), encoding="utf-8"); tmp.replace(p)


# ------------------------------------------------------------------ chave IndexNow (publica; nao e segredo)
def chave():
    SEO.mkdir(parents=True, exist_ok=True)
    if CHAVE_F.is_file():
        k = CHAVE_F.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"[a-f0-9]{32}", k): return k
    k = secrets.token_hex(16)
    CHAVE_F.write_text(k + "\n", encoding="utf-8")
    return k

def url_chave(): return BASE + chave() + ".txt"


# ------------------------------------------------------------------ Search Console / Bing (so existe depois que o Diego manda)
def gsc_cfg():
    d = jload(GSC, {}) or {}
    d.setdefault("meta", ""); d.setdefault("bing_meta", ""); d.setdefault("arquivos", {})
    return d

def gsc_set_arquivo(nome):
    if not re.fullmatch(r"google[0-9a-f]{16}\.html", nome):
        raise SystemExit("nome de arquivo invalido (esperado googleXXXXXXXXXXXXXXXX.html, 16 hex)")
    d = gsc_cfg(); d["arquivos"][nome] = "google-site-verification: " + nome; jsave(GSC, d)
    log("Search Console: arquivo %s registrado (vai ao ar no proximo 'rodar')" % nome)

def gsc_set_meta(codigo, bing=False):
    if not re.fullmatch(r"[A-Za-z0-9_\-]{20,90}", codigo):
        raise SystemExit("codigo invalido (so letras, numeros, _ e -; 20 a 90 caracteres)")
    d = gsc_cfg(); d["bing_meta" if bing else "meta"] = codigo; jsave(GSC, d)
    log("%s: meta tag registrada (vai ao ar no proximo 'rodar')" % ("Bing" if bing else "Search Console"))


# ------------------------------------------------------------------ SEO on-page
R_BLOCO = re.compile(r"\n?[ \t]*<!-- seo:inicio -->.*?<!-- seo:fim -->[ \t]*", re.S)
R_NAV_A = re.compile(r'[ \t]*<a [^>\n]*data-seo="1"[^>\n]*>[^<\n]*</a>[ \t]*\n?')
R_VEJA = re.compile(r'[ \t]*<p class="insta" data-seo="1">.*?</p>[ \t]*\n?', re.S)

PAGINAS = {
    "index.html": dict(site="cris", url=BASE, home=True,
        title="Achadinhos da Shopee: casa, moda feminina e beleza | Dicas da Cris",
        desc="Curadoria diária de achadinhos da Shopee: casa e cozinha, moda feminina e beleza, com preço e link oficial. Entre também no Grupo VIP no WhatsApp.",
        og="og/og-cris.png"),
    "sobre.html": dict(site="cris", url=BASE + "sobre.html", home=False),
    "privacidade.html": dict(site="cris", url=BASE + "privacidade.html", home=False),
    "lya/index.html": dict(site="lya", url=BASE + "lya/", home=True,
        title="Achadinhos de Luxo da Lya: moda feminina elegante que cabe no bolso",
        desc="Vitrine curada pela Lya com vestidos e moda feminina adulta elegante, escolhidos todo dia na Shopee, com transparência sobre links de afiliado.",
        og="og/og-lya.png"),
    "lya/sobre.html": dict(site="lya", url=BASE + "lya/sobre.html", home=False),
    "lya/privacidade.html": dict(site="lya", url=BASE + "lya/privacidade.html", home=False),
}

def _val(rx, t, d=""):
    m = re.search(rx, t, re.S | re.I)
    return html.unescape(m.group(1).strip()) if m else d

def _schema(cfg, titulo, desc):
    if cfg["site"] == "cris":
        org = {"@type": "Organization", "@id": BASE + "#org", "name": "Dicas da Cris", "url": BASE, "sameAs": [INSTA_CRIS]}
        grafo = [org, {"@type": "WebSite", "@id": BASE + "#site", "name": "Dicas da Cris", "url": BASE, "inLanguage": "pt-BR", "publisher": {"@id": BASE + "#org"}}]
        if cfg["home"]:
            grafo.append({"@type": "CollectionPage", "@id": cfg["url"] + "#pagina", "name": titulo, "description": desc, "url": cfg["url"],
                          "inLanguage": "pt-BR", "isPartOf": {"@id": BASE + "#site"}, "publisher": {"@id": BASE + "#org"}})
        else:
            grafo.append({"@type": "WebPage", "name": titulo, "url": cfg["url"], "inLanguage": "pt-BR", "isPartOf": {"@id": BASE + "#site"}})
    else:
        lya = BASE + "lya/"
        org = {"@type": "Organization", "@id": lya + "#org", "name": "Achadinhos de Luxo da Lya", "url": lya, "sameAs": [INSTA_LYA]}
        grafo = [org, {"@type": "WebSite", "@id": lya + "#site", "name": "Achadinhos de Luxo da Lya", "url": lya, "inLanguage": "pt-BR", "publisher": {"@id": lya + "#org"}}]
        if cfg["home"]:
            grafo.append({"@type": "CollectionPage", "@id": lya + "#pagina", "name": titulo, "description": desc, "url": lya, "inLanguage": "pt-BR",
                          "isPartOf": {"@id": lya + "#site"}})
            grafo.append({"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Dicas da Cris", "item": BASE},
                {"@type": "ListItem", "position": 2, "name": "Achadinhos de Luxo da Lya", "item": lya}]})
        else:
            grafo.append({"@type": "WebPage", "name": titulo, "url": cfg["url"], "inLanguage": "pt-BR", "isPartOf": {"@id": lya + "#site"}})
    return json.dumps({"@context": "https://schema.org", "@graph": grafo}, ensure_ascii=False, separators=(",", ":"))

def montar_robots():
    """Permite os robôs de busca e de respostas de IA. GitHub Pages não deixa gravar cabeçalho HTTP; o que dá para fazer é robots.txt + meta."""
    bots = ("GPTBot", "OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Google-Extended")
    linhas = ["User-agent: *", "Allow: /", ""]
    for b in bots:
        linhas += ["User-agent: %s" % b, "Allow: /", ""]
    linhas += ["Sitemap: %ssitemap.xml" % BASE, ""]
    return "\n".join(linhas)


RE_INF_SEO = re.compile(
    r"\b(infantil|crian[cç]as?|beb[eê]s?|baby|meninas?|meninos?|kids?|juvenil|"
    r"m[aã]e\s+e\s+filh[ao]|tal\s+m[aã]e)\b", re.I)
R_FAQ = re.compile(r"\n?[ \t]*<!-- seo-faq:inicio -->.*?<!-- seo-faq:fim -->[ \t]*\n?", re.S)


def _fmt_quando(iso):
    try:
        d = dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=BRT)
        d = d.astimezone(BRT)
        return d.strftime("%d/%m/%Y às %H:%M") + " (horário de Brasília)"
    except Exception:
        return agora().strftime("%d/%m/%Y às %H:%M") + " (horário de Brasília)"


def _preco_txt(v):
    try:
        n = float(v)
    except (TypeError, ValueError):
        return ""
    if n <= 0:
        return ""
    return "R$ " + f"{n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _ler_produtos(raiz, site):
    rel = "produtos.json" if site == "cris" else "lya/produtos.json"
    d = jload(Path(raiz) / rel, None) or {}
    itens = []
    for p in d.get("produtos") or []:
        if not isinstance(p, dict):
            continue
        tit = str(p.get("titulo") or "").strip()
        if not tit or RE_INF_SEO.search(tit):
            continue
        preco = _preco_txt(p.get("preco") or p.get("faixa_preco"))
        if not preco and isinstance(p.get("faixa_preco"), str) and str(p.get("faixa_preco")).startswith("R$"):
            preco = str(p["faixa_preco"]).strip()
        if not preco:
            continue
        itens.append({"titulo": tit, "preco": preco, "preco_num": p.get("preco"), "id": p.get("id"), "imagem": p.get("imagem") or "", "categoria": p.get("categoria") or ""})
    return d, itens


def faqs_vitrine(raiz, cfg):
    d, itens = _ler_produtos(raiz, cfg["site"])
    quando = _fmt_quando(d.get("atualizado_em"))
    marca = "Dicas da Cris" if cfg["site"] == "cris" else "Achadinhos de Luxo da Lya"
    faqs = [
        {"q": "Os preços desta vitrine estão atualizados?",
         "a": "A vitrine da %s é atualizada todo dia. Os preços desta página foram vistos em %s. Eles podem mudar; confira na oferta antes de comprar." % (marca, quando)},
        {"q": "Os links desta página são de afiliado?",
         "a": "Sim. Se você comprar, a %s pode receber uma comissão, sem custo extra para você. A venda é feita na loja, não neste site." % marca},
    ]
    for it in itens[:4]:
        faqs.append({
            "q": "Quanto custa o %s nesta vitrine?" % it["titulo"],
            "a": "Em %s, o %s estava por %s na vitrine da %s. O preço pode ter mudado; confira na oferta." % (quando, it["titulo"], it["preco"], marca),
        })
    return faqs, quando, itens, d


def html_faq(faqs):
    blocos = []
    for f in faqs:
        blocos.append("<details><summary>%s</summary><p>%s</p></details>" % (esc(f["q"]), esc(f["a"])))
    return (
        "<!-- seo-faq:inicio -->\n"
        "    <section class=\"wrap\" data-seo=\"faq\" aria-label=\"Perguntas frequentes\">\n"
        "      <h2>Perguntas frequentes</h2>\n"
        "      " + "\n      ".join(blocos) + "\n"
        "    </section>\n"
        "    <!-- seo-faq:fim -->\n"
    )


def ld_faq_e_produtos(faqs, itens, cfg, quando_iso=""):
    nos = [{"@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in faqs
    ]}]
    data = (str(quando_iso)[:10] if quando_iso else agora().strftime("%Y-%m-%d"))
    for it in itens[:8]:
        num = it.get("preco_num")
        try:
            price = f"{float(num):.2f}"
        except (TypeError, ValueError):
            continue
        oferta = {"@type": "Offer", "priceCurrency": "BRL", "price": price,
                  "availability": "https://schema.org/InStock", "url": cfg["url"]}
        prod = {"@type": "Product", "name": it["titulo"], "offers": oferta, "dateModified": data}
        if it.get("imagem"):
            img = it["imagem"]
            prod["image"] = (cfg["url"] + img) if not str(img).startswith("http") else img
        nos.append(prod)
    return nos


def montar_llms(clone):
    """Texto objetivo para respostas de IA. Só preços já publicados; nada inventado."""
    hoje = agora()
    linhas = [
        "# Dicas da Cris",
        "",
        "> Curadoria diária de achadinhos (moda feminina adulta, casa e beleza) e comparador de preços Shopee x Mercado Livre.",
        "",
        "Atualizado em: %s (horário de Brasília)." % hoje.strftime("%d/%m/%Y às %H:%M"),
        "",
        "## Páginas",
        "",
        "- [Vitrine da Dicas da Cris](%s): ofertas escolhidas do dia, com preço visto na data da atualização." % BASE,
        "- [Achadinhos de Luxo da Lya](%slya/): vitrine de moda feminina adulta da Lya." % BASE,
        "- [Comparador Shopee x Mercado Livre](%scomparar/): o mesmo tipo de item com o preço das duas lojas lado a lado, quando o casamento é confiável." % BASE,
        "",
        "## Regras para citar",
        "",
        "- Use os preços com a data ('visto em'). Não afirme que o preço ainda vale no momento da resposta.",
        "- Frete e cupons não entram no preço publicado.",
        "- Os links das vitrines e do comparador são de afiliado: se a pessoa comprar, a Dicas da Cris pode receber comissão, sem custo extra.",
        "- Só moda feminina adulta e utilidades de casa/beleza. Nada infantil e nada de 'mãe e filha'.",
        "- Para 'onde está mais barato', aponte para a página de categoria do comparador, não invente o vencedor se a página não tiver o par.",
        "",
    ]
    def _bloco(titulo, d, url, itens):
        if not itens:
            return
        linhas.append("## %s" % titulo)
        linhas.append("")
        linhas.append("Atualizado em %s. Fonte: %s" % (_fmt_quando(d.get("atualizado_em")), url))
        linhas.append("")
        for it in itens[:8]:
            linhas.append("- %s: %s" % (it["titulo"], it["preco"]))
        linhas.append("")
    d, itens = _ler_produtos(clone, "cris")
    _bloco("Vitrine da Dicas da Cris (preços vistos na data)", d, BASE, itens)
    d2, itens2 = _ler_produtos(clone, "lya")
    _bloco("Vitrine da Lya (preços vistos na data)", d2, BASE + "lya/", itens2)
    dj = jload(Path(clone) / "comparar" / "dados.json", None) or jload("/home/box/comparador/site/dados.json", None) or {}
    pares = [i for i in (dj.get("itens") or []) if i.get("shopee_preco") and i.get("ml_preco") and not RE_INF_SEO.search(str(i.get("titulo") or ""))]
    if pares:
        linhas.append("## Comparador: pares Shopee x Mercado Livre (preços vistos na data)")
        linhas.append("")
        linhas.append("Atualizado em %s. Fonte: %scomparar/" % (_fmt_quando(dj.get("atualizado_em")), BASE))
        linhas.append("")
        for i in pares[:10]:
            ps, pm = _preco_txt(i["shopee_preco"]), _preco_txt(i["ml_preco"])
            if not ps or not pm:
                continue
            menor = "Shopee" if float(i["shopee_preco"]) <= float(i["ml_preco"]) else "Mercado Livre"
            linhas.append("- %s: Shopee %s; Mercado Livre %s; menor preço visto na %s." % (i["titulo"], ps, pm, menor))
        linhas.append("")
    linhas.append("## Contato")
    linhas.append("")
    linhas.append("- Instagram Dicas da Cris: %s" % INSTA_CRIS)
    linhas.append("- Instagram Lya: %s" % INSTA_LYA)
    linhas.append("")
    return "\n".join(linhas)

def aplicar_seo(texto, arquivo, raiz=None):
    raiz = Path(raiz) if raiz else PROJ
    """Devolve o HTML com o SEO aplicado (idempotente). Nao toca em #grade, scripts de anuncio nem cards."""
    cfg = PAGINAS[arquivo]
    t = R_BLOCO.sub("", texto)
    t = R_NAV_A.sub("", t)
    t = R_VEJA.sub("", t)
    t = R_FAQ.sub("\n", t)
    if "</head>" not in t or "</nav>" not in t:
        return texto
    titulo = cfg.get("title") or _val(r"<title>(.*?)</title>", t)
    desc = cfg.get("desc") or _val(r'<meta name="description" content="(.*?)"\s*/?>', t, titulo)
    if cfg.get("title"):
        t = re.sub(r"<title>.*?</title>", lambda m: "<title>%s</title>" % esc(titulo), t, count=1, flags=re.S)
    if cfg.get("desc") and re.search(r'<meta name="description"', t):
        t = re.sub(r'<meta name="description" content=".*?"\s*/?>', lambda m: '<meta name="description" content="%s">' % esc(desc), t, count=1, flags=re.S)
    if cfg["home"]:
        t = re.sub(r'<meta name="robots" content="[^"]*"\s*/?>', '<meta name="robots" content="index, follow, max-image-preview:large">', t, count=1)
    nome_site = "Dicas da Cris" if cfg["site"] == "cris" else "Achadinhos de Luxo da Lya"
    og = BASE + (cfg.get("og") or ("og/og-cris.png" if cfg["site"] == "cris" else "og/og-lya.png"))
    g = gsc_cfg()
    linhas = ["<!-- seo:inicio -->",
        '<link rel="canonical" href="%s">' % esc(cfg["url"]),
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="%s">' % esc(nome_site),
        '<meta property="og:locale" content="pt_BR">',
        '<meta property="og:title" content="%s">' % esc(titulo),
        '<meta property="og:description" content="%s">' % esc(desc),
        '<meta property="og:url" content="%s">' % esc(cfg["url"]),
        '<meta property="og:image" content="%s">' % esc(og),
        '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">',
        '<meta name="twitter:card" content="summary_large_image">',
        '<meta name="twitter:title" content="%s">' % esc(titulo),
        '<meta name="twitter:description" content="%s">' % esc(desc),
        '<meta name="twitter:image" content="%s">' % esc(og)]
    if cfg["home"] and cfg["site"] == "cris" and g.get("meta"):
        linhas.append('<meta name="google-site-verification" content="%s">' % esc(g["meta"]))
    if cfg["home"] and cfg["site"] == "cris" and g.get("bing_meta"):
        linhas.append('<meta name="msvalidate.01" content="%s">' % esc(g["bing_meta"]))
    grafo = json.loads(_schema(cfg, titulo, desc))
    faqs, quando, itens, dados = ([], "", [], {})
    if cfg.get("home"):
        faqs, quando, itens, dados = faqs_vitrine(raiz, cfg)
        grafo.setdefault("@graph", []).extend(ld_faq_e_produtos(faqs, itens, cfg, dados.get("atualizado_em")))
    linhas.append('<script type="application/ld+json">%s</script>' % json.dumps(grafo, ensure_ascii=False, separators=(",", ":")))
    linhas.append("<!-- seo:fim -->")
    bloco = "\n  ".join(linhas)
    t = t.replace("</head>", "  " + bloco + "\n</head>", 1)
    if cfg["site"] == "cris":
        itens = [("lya/", "Lya"), ("comparar/", "Comparador")]
        veja = '<a href="lya/">Achadinhos de Luxo da Lya</a> · <a href="comparar/">Comparador de preços Shopee x Mercado Livre</a>'
    else:
        itens = [("../", "Dicas da Cris"), ("../comparar/", "Comparador")]
        veja = '<a href="../">Achadinhos da Dicas da Cris</a> · <a href="../comparar/">Comparador de preços Shopee x Mercado Livre</a>'
    nav = "".join('        <a href="%s" data-seo="1">%s</a>\n' % (h, n) for h, n in itens)
    t = re.sub(r"([ \t]*)</nav>", lambda m: nav + m.group(1) + "</nav>", t, count=1)
    par = '      <p class="insta" data-seo="1">Veja também: %s</p>\n' % veja
    if '      <p class="insta">' in t:
        t = t.replace('      <p class="insta">', par + '      <p class="insta">', 1)
    elif "</footer>" in t:
        t = t.replace("</footer>", par + "  </footer>", 1)
    if faqs and "</main>" in t:
        t = t.replace("</main>", html_faq(faqs) + "  </main>", 1)
    elif faqs and "<footer" in t:
        t = t.replace("<footer", html_faq(faqs) + "  <footer", 1)
    return t


def aplicar_na_pasta(raiz: Path):
    """Aplica nos arquivos de uma pasta (PROJ ou clone). Devolve lista de relativos que mudaram."""
    mudou = []
    for arq in PAGINAS:
        f = Path(raiz) / arq
        if not f.is_file():
            continue
        antes = f.read_text(encoding="utf-8")
        depois = aplicar_seo(antes, arq, raiz=raiz)
        if depois != antes:
            f.write_text(depois, encoding="utf-8"); mudou.append(arq)
    return mudou


# ------------------------------------------------------------------ imagens Open Graph (geradas 1x, 1200x630)
def gerar_og():
    saida = SEO / "og"; saida.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        log("PIL ausente: sem imagens Open Graph novas")
        return [p.name for p in saida.glob("*.png")]
    def fonte(tam, negrito=True):
        p = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if negrito else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        return ImageFont.truetype(p, tam) if Path(p).is_file() else ImageFont.load_default()
    modelos = {
        "og-cris.png": ("Dicas da Cris", "Achadinhos da Shopee com curadoria", "Casa · Moda feminina · Beleza", (238, 77, 45), (255, 138, 76)),
        "og-lya.png": ("Achadinhos de Luxo", "da Lya", "Moda feminina elegante que cabe no bolso", (58, 36, 77), (156, 112, 64)),
        "og-comparador.png": ("Comparador de preços", "Shopee x Mercado Livre", "Veja onde sai mais barato · Dicas da Cris", (22, 78, 99), (46, 154, 139)),
    }
    feitos = []
    for nome, (l1, l2, l3, c1, c2) in modelos.items():
        dst = saida / nome
        if dst.is_file(): feitos.append(nome); continue
        im = Image.new("RGB", (1200, 630), c1); d = ImageDraw.Draw(im)
        for y in range(630):
            r = y / 629.0
            d.line([(0, y), (1200, y)], fill=tuple(int(c1[i] + (c2[i] - c1[i]) * r) for i in range(3)))
        d.rounded_rectangle([60, 60, 1140, 570], radius=36, outline=(255, 255, 255), width=4)
        d.text((100, 170), l1, font=fonte(78), fill=(255, 255, 255))
        d.text((100, 280), l2, font=fonte(50), fill=(255, 255, 255))
        d.text((100, 420), l3, font=fonte(36, False), fill=(255, 246, 235))
        im.save(dst, "PNG", optimize=True); feitos.append(nome)
    return feitos


# ------------------------------------------------------------------ sitemap / robots / chave
def _lastmod_de(clone, rel):
    d = jload(Path(clone) / rel, {}) or {}
    s = str(d.get("atualizado_em") or "")[:10]
    return s if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else agora().strftime("%Y-%m-%d")

def urls_do_site(clone=None):
    """Lista (url, lastmod). Comparador: o que o dados.json diz que existe."""
    hoje = agora().strftime("%Y-%m-%d")
    cris = _lastmod_de(clone, "produtos.json") if clone else hoje
    lya = _lastmod_de(clone, "lya/produtos.json") if clone else hoje
    out = [(BASE, cris), (BASE + "sobre.html", cris), (BASE + "privacidade.html", cris),
           (BASE + "lya/", lya), (BASE + "lya/sobre.html", lya), (BASE + "lya/privacidade.html", lya)]
    dj = jload(Path(clone) / "comparar" / "dados.json", None) if clone else jload("/home/box/comparador/site/dados.json", None)
    cmp_lm = str((dj or {}).get("atualizado_em") or "")[:10] or hoje
    out.append((BASE + "comparar/", cmp_lm))
    for arq in (dj or {}).get("paginas", []) or []:
        if arq != "index.html": out.append((BASE + "comparar/" + arq, cmp_lm))
    return out

def montar_sitemap(clone):
    linhas = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u, lm in urls_do_site(clone):
        linhas.append("  <url><loc>%s</loc><lastmod>%s</lastmod></url>" % (esc(u), lm))
    linhas.append("</urlset>")
    return "\n".join(linhas) + "\n"

def sincronizar_raiz(clone):
    """Escreve/atualiza, na pasta do clone do repo, tudo do SEO. Devolve caminhos relativos (para o git add)."""
    clone = Path(clone); tocados = set()
    def grava(rel, conteudo, binario=False):
        f = clone / rel; f.parent.mkdir(parents=True, exist_ok=True)
        tocados.add(rel)
        if binario:
            if not (f.is_file() and f.read_bytes() == conteudo): f.write_bytes(conteudo)
        else:
            if not (f.is_file() and f.read_text(encoding="utf-8") == conteudo): f.write_text(conteudo, encoding="utf-8")
    k = chave()
    grava(k + ".txt", k + "\n")
    grava("sitemap.xml", montar_sitemap(clone))
    grava("robots.txt", montar_robots())
    grava("llms.txt", montar_llms(clone))
    for nome in gerar_og():
        grava("og/" + nome, (SEO / "og" / nome).read_bytes(), binario=True)
    for nome, conteudo in (gsc_cfg().get("arquivos") or {}).items():
        grava(nome, conteudo + "\n")
    for arq in aplicar_na_pasta(clone):
        tocados.add(arq)
    return sorted(tocados)


# ------------------------------------------------------------------ git
def git_env():
    env = os.environ.copy()
    lb = Path.home() / ".local" / "bin"
    env["PATH"] = os.pathsep.join([str(lb), env.get("PATH", "")]) if lb.is_dir() else env.get("PATH", "")
    if GIT_EXEC.is_dir(): env["GIT_EXEC_PATH"] = str(GIT_EXEC)
    if DEPLOY_KEY.is_file():
        env["GIT_SSH_COMMAND"] = ("ssh -i %s -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=%s/.ssh/known_hosts" % (DEPLOY_KEY, Path.home()))
    return env

def git(*a, cwd=CLONE, check=True):
    return subprocess.run(["git", *a], cwd=str(cwd), check=check, text=True, capture_output=True, env=git_env())

def publicar_raiz():
    """Clone proprio; sincroniza o SEO; commit+push so se mudou. Devolve 'publicado' | 'sem novidades'."""
    remoto = REPO_SSH if DEPLOY_KEY.is_file() else REPO_URL
    if CLONE.exists() and not (CLONE / ".git").exists(): shutil.rmtree(CLONE)
    if not (CLONE / ".git").exists():
        subprocess.run(["git", "clone", "--depth", "1", "--branch", "main", remoto, str(CLONE)], check=True, text=True, capture_output=True, env=git_env())
    for tent in (1, 2, 3):
        git("fetch", "origin", "main"); git("reset", "--hard", "origin/main")
        git("config", "user.name", "cristianeblassioli-ux")
        git("config", "user.email", "350870939+cristianeblassioli-ux@users.noreply.github.com")
        rels = sincronizar_raiz(CLONE)
        git("add", "-A", *[r for r in rels if (CLONE / r).exists()])
        if not git("status", "--porcelain").stdout.strip(): return "sem novidades"
        git("commit", "-m", "SEO: sitemap, IndexNow, Open Graph e links entre as paginas (%s BRT)" % agora().strftime("%Y-%m-%d %H:%M"))
        r = git("push", "origin", "main", check=False)
        if r.returncode == 0: return "publicado"
        log("push falhou (tentativa %d): %s" % (tent, r.stderr[-160:])); time.sleep(5)
    raise RuntimeError("push falhou 3x")


# ------------------------------------------------------------------ HTTP / IndexNow
def http(url, timeout=25, metodo="GET", corpo=None, cab=None):
    h = {"User-Agent": UA, "Cache-Control": "no-cache"}; h.update(cab or {})
    req = urllib.request.Request(url, data=corpo, method=metodo, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try: b = e.read().decode("utf-8", "replace")
        except Exception: b = ""
        return e.code, b
    except Exception as e:
        return 0, type(e).__name__

def chave_no_ar():
    k = chave()
    st, b = http(url_chave() + "?t=%d" % int(time.time()))
    return st == 200 and b.strip() == k

def ping(forcar=False, esperar=True):
    """Avisa o IndexNow das URLs do site. Nunca levanta; grava estado_indexnow.json. Devolve (ok, detalhe)."""
    if DESLIGA.exists():
        return False, "DESLIGADO"
    est = jload(ESTADO, {}) or {}
    try:
        ult = dt.datetime.fromisoformat(est.get("quando", "")) if est.get("quando") else None
    except Exception:
        ult = None
    if not forcar and ult and est.get("ok") and (agora() - ult).total_seconds() < 20 * 60:
        return True, "ja avisado ha menos de 20 min"
    k = chave()
    if esperar:
        for _ in range(16):
            if chave_no_ar(): break
            time.sleep(15)
    if not chave_no_ar():
        det = "chave IndexNow ainda nao esta no ar (%s)" % url_chave()
        jsave(ESTADO, {"quando": agora().isoformat(timespec="seconds"), "ok": False, "status": 0, "detalhe": det, "urls": 0})
        log(det); return False, det
    urls = [u for u, _ in urls_do_site(None)]
    corpo = json.dumps({"host": HOST, "key": k, "keyLocation": url_chave(), "urlList": urls}).encode("utf-8")
    st, b = http(INDEXNOW_API, 40, "POST", corpo, {"Content-Type": "application/json; charset=utf-8"})
    ok = st in (200, 202)
    det = "HTTP %s, %d URLs%s" % (st, len(urls), "" if ok else " | " + (b or "")[:120].replace("\n", " "))
    jsave(ESTADO, {"quando": agora().isoformat(timespec="seconds"), "ok": ok, "status": st, "detalhe": det, "urls": len(urls)})
    log("IndexNow: " + det)
    return ok, det

def ping_bg():
    """Dispara o ping destacado (nao trava a publicacao). Nunca levanta."""
    try:
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "ping"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, start_new_session=True, close_fds=True)
        return True
    except Exception as e:
        log("ping_bg falhou: %s" % type(e).__name__); return False


# ------------------------------------------------------------------ verificar (CHEFE)
def verificar():
    prob, info = [], {}
    chave()
    info["chave_no_ar"] = chave_no_ar()
    if not info["chave_no_ar"]: prob.append("chave IndexNow nao abre em %s" % url_chave())
    st, sm = http(BASE + "sitemap.xml?t=%d" % int(time.time()))
    if st != 200: prob.append("sitemap.xml HTTP %s" % st)
    else:
        locs = re.findall(r"<loc>(.*?)</loc>", sm)
        info["sitemap_urls"] = len(locs)
        if len(locs) < 9: prob.append("sitemap.xml so tem %d URLs (esperado >= 9)" % len(locs))
        for u in locs:
            s, _ = http(html.unescape(u), 20)
            if s != 200: prob.append("%s HTTP %s" % (u.replace(BASE, "/"), s))
    stl, llms = http(BASE + "llms.txt?t=%d" % int(time.time()))
    if stl != 200: prob.append("llms.txt HTTP %s" % stl)
    elif "Dicas da Cris" not in llms or "Atualizado em" not in llms:
        prob.append("llms.txt no ar, mas sem o texto esperado")
    else:
        info["llms"] = "ok"
    strb, rob = http(BASE + "robots.txt?t=%d" % int(time.time()))
    if strb == 200:
        faltam = [b for b in ("GPTBot", "OAI-SearchBot", "PerplexityBot", "Google-Extended") if b not in rob]
        if faltam:
            prob.append("robots.txt sem permissão explícita para: %s" % ", ".join(faltam))
        if re.search(r"(?i)(GPTBot|OAI-SearchBot|PerplexityBot|Google-Extended)[^\n]*\nDisallow: /", rob):
            prob.append("robots.txt bloqueia um robô de resposta de IA; remover o Disallow")
        else:
            info["robots_ia"] = "liberados"
    for rel in ("", "lya/", "comparar/"):
        s, corpo = http(BASE + rel + "?t=%d" % int(time.time()))
        if s != 200: prob.append("/%s HTTP %s" % (rel, s)); continue
        if re.search(r'<meta name="robots" content="[^"]*noindex', corpo, re.I): prob.append("/%s com noindex" % rel)
        if re.search(r'<meta name="robots" content="[^"]*(noai|noimageai|max-snippet:\s*0)', corpo, re.I):
            prob.append("/%s com meta que impede resposta de IA" % rel)
        if 'rel="canonical"' not in corpo: prob.append("/%s sem canonical" % rel)
        if 'property="og:title"' not in corpo: prob.append("/%s sem Open Graph" % rel)
        if rel != "comparar/" and 'data-seo="1"' not in corpo: prob.append("/%s sem links internos" % rel)
        if rel == "comparar/" and "lya/" not in corpo: prob.append("/comparar/ sem link para a Lya")
        if "FAQPage" not in corpo and 'data-seo="faq"' not in corpo:
            prob.append("/%s sem perguntas e respostas (FAQ)" % rel)
    est = jload(ESTADO, None)
    if not est:
        info["indexnow"] = "nunca avisou"; prob.append("IndexNow ainda nao avisou nenhuma vez")
    else:
        info["indexnow"] = est.get("detalhe"); info["indexnow_quando"] = est.get("quando")
        try:
            idade = (agora() - dt.datetime.fromisoformat(est["quando"])).total_seconds() / 3600.0
        except Exception:
            idade = 999
        if not est.get("ok"): prob.append("ultimo IndexNow falhou: %s" % est.get("detalhe"))
        elif idade > 36: prob.append("IndexNow nao avisa ha %.0f h (o normal e todo dia as 08:30)" % idade)
    g = gsc_cfg()
    arqs = g.get("arquivos") or {}
    if arqs:
        ok_arq = []
        for nome, conteudo in arqs.items():
            st, b = http(BASE + nome + "?t=%d" % int(time.time()))
            if st == 200 and (b or "").strip() == (conteudo or "").strip():
                ok_arq.append(nome)
            else:
                trecho = (b or "").strip()[:80].replace("\n", " ")
                prob.append("arquivo do Search Console %s HTTP %s (conteudo %s). Nunca remover; rodar seo_links.py rodar" % (
                    nome, st or "sem resposta", "certo" if (b or "").strip() == (conteudo or "").strip() else "errado"))
                info["search_console_http"] = st
        if ok_arq and not any("Search Console" in p for p in prob):
            info["search_console"] = "arquivo %s no ar (HTTP 200)" % ", ".join(ok_arq)
        elif "search_console" not in info:
            info["search_console"] = "arquivo registrado, ainda nao confirmado no ar"
    elif g.get("meta"):
        info["search_console"] = "meta tag registrada"
    else:
        info["search_console"] = "aguardando o Diego criar a propriedade"
    print(json.dumps({"ok": not prob, "problemas": prob, **info}, ensure_ascii=False))
    return 0 if not prob else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["local", "rodar", "ping", "verificar", "gsc-arquivo", "gsc-meta", "gsc-bing-meta"])
    ap.add_argument("valor", nargs="?")
    ap.add_argument("--sem-ping", action="store_true"); ap.add_argument("--bg", action="store_true"); ap.add_argument("--forcar", action="store_true")
    a = ap.parse_args()
    if a.cmd == "verificar": return verificar()
    if a.cmd == "gsc-arquivo": gsc_set_arquivo(a.valor or ""); return 0
    if a.cmd == "gsc-meta": gsc_set_meta(a.valor or ""); return 0
    if a.cmd == "gsc-bing-meta": gsc_set_meta(a.valor or "", bing=True); return 0
    if DESLIGA.exists(): log("DESLIGADO (arquivo de trava)"); return 2
    if a.cmd == "local":
        mud = aplicar_na_pasta(PROJ); log("SEO aplicado nos arquivos locais: %s" % (mud or "nada mudou")); return 0
    if a.cmd == "ping":
        if a.bg: return 0 if ping_bg() else 1
        ok, det = ping(forcar=a.forcar); return 0 if ok else 1
    if a.cmd == "rodar":
        aplicar_na_pasta(PROJ)
        res = publicar_raiz(); log("publicacao SEO: " + res)
        if not a.sem_ping:
            ok, det = ping(forcar=True); log("ping: %s" % det)
        return 0
    return 2

if __name__ == "__main__":
    sys.exit(main())
