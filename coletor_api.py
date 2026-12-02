# -*- coding: utf-8 -*-
"""Coletor da nuvem: busca ofertas direto na API de afiliados da Shopee (productOfferV2) e aplica os filtros do Lovito.
Regras: só mulher adulta (sem infantil, sem 'mãe e filha', sem masculino, sem pet), sem marca/cópia, sem amostra.
Dono do link: cada conta consulta SÓ com as próprias credenciais (Cris = SHOPEE_*_CRIS, Lya/Pérola = SHOPEE_*_CANTINHO).
Nunca troca de conta (sem failover), para o offerLink ser sempre da dona. Segredos só vêm do ambiente; nunca são impressos."""
import hashlib, json, os, re, sys, time, unicodedata, urllib.error, urllib.request

URL = "https://open-api.affiliate.shopee.com.br/graphql"
CAMPOS = ("itemId productName priceMin priceMax sales ratingStar sellerCommissionRate commissionRate "
          "priceDiscountRate shopName shopId imageUrl offerLink productLink productCatIds")


def norm(t):
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).split())


def _cred(sufixo):
    app = os.environ.get("SHOPEE_APPID_" + sufixo, "").strip()
    sec = os.environ.get("SHOPEE_SECRET_" + sufixo, "").strip()
    if not app or not sec:
        raise RuntimeError("faltam SHOPEE_APPID_%s / SHOPEE_SECRET_%s no ambiente do job" % (sufixo, sufixo))
    return app, sec


def consulta(args, sufixo, tentativas=3):
    """productOfferV2 numa conta só. Devolve lista de nós ([] se falhar). Sem failover de conta."""
    app, sec = _cred(sufixo)
    qry = "{productOfferV2(%s){nodes{%s}}}" % (args, CAMPOS)
    ult = ""
    for i in range(tentativas):
        payload = json.dumps({"query": qry}, separators=(",", ":"))
        ts = str(int(time.time()))
        sig = hashlib.sha256((app + ts + payload + sec).encode()).hexdigest()
        req = urllib.request.Request(URL, data=payload.encode(), headers={
            "Content-Type": "application/json",
            "Authorization": "SHA256 Credential=%s, Timestamp=%s, Signature=%s" % (app, ts, sig)})
        try:
            r = json.load(urllib.request.urlopen(req, timeout=25))
            d = (r.get("data") or {}).get("productOfferV2")
            if d and d.get("nodes") is not None:
                return d["nodes"]
            ult = ((r.get("errors") or [{}])[0].get("message") or "sem dados")[:80]
        except urllib.error.HTTPError as e:
            ult = "http %s" % e.code
        except Exception as e:
            ult = type(e).__name__
        time.sleep(2 + 3 * i)
    print("[api] falhou (%s): %s" % (args[:60], ult), file=sys.stderr)
    return []


class Filtros:
    def __init__(self, cfg, A):
        self.c = cfg
        self.A = A  # módulo atualizar_vitrine (reaproveita eh_infantil/eh_masculino/eh_amostra)
        self.re_idade = re.compile(cfg["RE_IDADE"])

    def _pad(self, t):
        return " " + re.sub(r"[^a-z0-9/ -]+", " ", norm(t)) + " "

    def _tem_palavra(self, t, lista):
        p = self._pad(t)
        return next((w.strip() for w in lista if (" " + w.strip() + " ") in p), "")

    def infantil(self, titulo, loja=""):
        t = self._pad(titulo + " " + loja)
        for w in self.c["INFANTIL"]:
            if (" " + w.strip() + " ") in t:
                return w.strip()
        m = self.re_idade.search(t)
        if m:
            return "idade: " + m.group(0)
        if self.A.eh_infantil(titulo):
            return "regex infantil"
        return ""

    def marca_ou_copia(self, titulo, acessorio=False):
        if acessorio:
            tipos = set(self.c["TIPOS_MODA"])
            for w in re.findall(r"[\wÀ-ÿ]+", titulo or "")[:4]:
                if norm(w) in tipos:
                    break
                if len(w) >= 2 and w.isupper() and not w.isdigit():
                    return "marca em caixa alta: " + w
        t = " " + re.sub(r"[^a-z0-9:]+", " ", norm(titulo)) + " "
        for w in self.c["MARCAS"] + self.c["TERMOS_COPIA"]:
            if " " + w + " " in t:
                return w
        return ""

    def motivo(self, x, cat):
        """'' se aprovado; senão o motivo da recusa. cat: casa | beleza | moda."""
        nome = x.get("productName") or ""
        nm = norm(nome)
        R = self.c["REGRAS"]
        if not x.get("offerLink") or not self.A.eh_link_afiliado(x.get("offerLink")):
            return "sem_link"
        if not x.get("imageUrl"):
            return "sem_imagem"
        m = self.infantil(nome, x.get("shopName") or "")
        if m:
            return "infantil:" + m
        if self.A.eh_masculino(nome) or "masculin" in nm or " homem" in " " + nm:
            return "masculino"
        if self.A.eh_amostra(nome):
            return "amostra"
        pet = self._tem_palavra(nome, self.c["PET"])
        if pet:
            return "pet:" + pet
        mc = self.marca_ou_copia(nome, acessorio=(cat == "moda"))
        if mc:
            return "marca_copia:" + mc
        if cat == "moda":
            if re.search(self.c["RE_PLUS"], nm):
                return "plus_size"
            if any(p in nm for p in self.c["PROIBIDOS"]):
                return "proibido"
            if any(p in nm for p in self.c["NAO_CHIQUE"]):
                return "nao_chique"
            if not self._tem_palavra(nome, self.c["TIPOS_MODA"]):
                return "nao_e_moda"
        else:
            if any(p in nm for p in self.c["NAO_CASA"]):
                return "nao_casa"
        try:
            preco = float(x.get("priceMin") or 0)
            nota = float(x.get("ratingStar") or 0)
            vendas = int(float(x.get("sales") or 0))
            extra = float(x.get("sellerCommissionRate") or 0)
            com = float(x.get("commissionRate") or 0)
        except (TypeError, ValueError):
            return "numero_invalido"
        reg = R[cat]
        lo, hi = reg["preco"]
        if not (lo <= preco <= hi):
            return "preco_fora"
        if nota < R["nota_min"]:
            return "nota_baixa"
        if vendas < R["vendas_min"]:
            return "poucas_vendas"
        if extra < reg["extra_min"] or com <= 0:
            return "sem_comissao"
        return ""


def coletar(conta_id, cats, cfg, A, pausa=0.4):
    """Devolve (nós aprovados com _categoria, resumo). conta_id: 'cris' | 'lya'."""
    suf = cfg["CONTAS"][conta_id]
    F = Filtros(cfg, A)
    aprovados, vistos = [], set()
    resumo = {"consultas": 0, "brutos": 0, "recusas": {}, "aprovados": {}}
    for cat in cats:
        for kw in cfg["BUSCA"][conta_id].get(cat, []):
            for sort in (2, 5):  # 2 = mais vendidos, 5 = maior comissão
                nos = consulta('keyword:"%s",sortType:%d,page:1,limit:50' % (kw, sort), suf)
                resumo["consultas"] += 1
                resumo["brutos"] += len(nos)
                for x in nos:
                    iid = str(x.get("itemId"))
                    if iid in vistos:
                        continue
                    vistos.add(iid)
                    mot = F.motivo(x, cat)
                    if mot:
                        k = mot.split(":")[0]
                        resumo["recusas"][k] = resumo["recusas"].get(k, 0) + 1
                        continue
                    x["_categoria"] = {"casa": "casa-cozinha", "beleza": "beleza-organizacao", "moda": "moda-feminina"}[cat]
                    x["_conta_dona"] = conta_id
                    x["ts"] = int(time.time())
                    aprovados.append(x)
                    resumo["aprovados"][cat] = resumo["aprovados"].get(cat, 0) + 1
                time.sleep(pausa)
    return aprovados, resumo
