#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Roda no Northflank (job cron 'vitrines'). Atualiza as vitrines Cris (raiz) e Lya (/lya/) no GitHub Pages.
MODO=dry (padrão): só mostra a seleção, não grava nem publica. MODO=publicar: publica e guarda histórico no branch 'nuvem'.
Reaproveita atualizar_vitrine.py (cópia do PC) trocando só a COLETA: em vez de ler arquivos do PC, busca na API da Shopee.
Segredos (só ambiente, nunca impressos): SHOPEE_APPID/SECRET_CRIS e _CANTINHO; VITRINE_DEPLOY_KEY_B64 (modo publicar)."""
import base64, importlib, json, os, shutil, subprocess, sys, time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BRT = ZoneInfo("America/Sao_Paulo")
CODE = Path(__file__).resolve().parent
WORK = Path(os.environ.get("WORK", "/work"))
VIT = WORK / "vitrine"
REPO = "cristianeblassioli-ux/achadinhos-dicas-da-cris"
MODO = os.environ.get("MODO", "dry").strip().lower()
HOME = Path(os.environ.get("HOME", "/root"))
KEY = HOME / ".ssh" / "vitrine_achadinhos_deploy"
SSH_CMD = "ssh -i %s -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=%s" % (KEY, HOME / ".ssh" / "known_hosts")


def log(m):
    print(m, flush=True)


def run(*cmd, cwd=None, env=None, check=True):
    e = dict(os.environ)
    if env:
        e.update(env)
    return subprocess.run(list(cmd), cwd=str(cwd) if cwd else None, check=check, text=True, capture_output=True, env=e)


def preparar():
    if VIT.exists():
        shutil.rmtree(VIT)
    WORK.mkdir(parents=True, exist_ok=True)
    run("git", "clone", "-q", "--depth", "1", "--branch", "main", "https://github.com/%s.git" % REPO, str(VIT))
    shutil.rmtree(VIT / ".git")
    shutil.copy2(CODE / "atualizar_vitrine.py", VIT / "atualizar_vitrine.py")
    if (CODE / "seo_links.py").is_file():
        shutil.copy2(CODE / "seo_links.py", VIT / "seo_links.py")
    for nome in ("historico_pool.json", "historico_pool_lya.json"):
        src = CODE / "dados" / nome
        if src.is_file():
            shutil.copy2(src, VIT / nome)
        else:
            log("aviso: sem %s no branch nuvem (primeira execução?)" % nome)
    if MODO == "publicar":
        b64 = os.environ.get("VITRINE_DEPLOY_KEY_B64", "").strip()
        if not b64:
            raise SystemExit("MODO=publicar sem VITRINE_DEPLOY_KEY_B64 no ambiente do job")
        KEY.parent.mkdir(parents=True, exist_ok=True)
        KEY.write_text(base64.b64decode(b64).decode().strip() + "\n")
        KEY.chmod(0o600)
        run("git", "config", "--global", "--add", "safe.directory", "*", check=False)


def main():
    t0 = time.time()
    log("== vitrines nuvem (%s) %s ==" % (MODO.upper(), datetime.now(BRT).strftime("%Y-%m-%d %H:%M:%S %Z")))
    preparar()
    sys.path.insert(0, str(CODE))
    sys.path.insert(0, str(VIT))  # atualizar_vitrine tem de ser importado DAQUI (PROJECT_ROOT = pasta da vitrine)
    A = importlib.import_module("atualizar_vitrine")
    C = importlib.import_module("coletor_api")
    cfg = json.load(open(CODE / "filtros.json", encoding="utf-8"))
    resumos = {}

    def git_env_nuvem():
        e = os.environ.copy()
        e["GIT_SSH_COMMAND"] = SSH_CMD
        return e
    A.git_env = git_env_nuvem
    _git_orig = A.git

    def git_com_retry(*args, cwd):
        """push rejeitado (outro worker, ex.: Comparador, publicou em main no mesmo instante): fetch + rebase e tenta de novo."""
        if not args or args[0] != "push":
            return _git_orig(*args, cwd=cwd)
        import time as _t
        for tent in range(5):
            try:
                return _git_orig(*args, cwd=cwd)
            except subprocess.CalledProcessError as e:
                if tent == 4 or "rejected" not in ((e.stderr or "") + (e.stdout or "")):
                    raise
                log("push rejeitado (main mudou); fetch+rebase e nova tentativa %d" % (tent + 2))
                _t.sleep(2 + tent * 3)
                _git_orig("fetch", "origin", "main", cwd=cwd)
                _git_orig("rebase", "origin/main", cwd=cwd)
    A.git = git_com_retry
    A.repo_remote = lambda: "git@github.com:%s.git" % REPO
    A.ids_cris_do_pacote_recente = lambda: set()  # o PC (pacote do dia) não existe aqui; a exclusão usa o produtos.json da Cris

    def montar(conta, cats, rotulo):
        def _f():
            pool, stats, rel = {}, defaultdict(int), []
            rel.append(("vitrine atual (produtos.json)", A.coletar_vitrine_atual(pool, stats)))
            rel.append(("histórico (branch nuvem)", A.coletar_historico(pool, stats)))
            nos, res = C.coletar(conta, cats, cfg, A)
            resumos[conta] = res
            n = 0
            for raw in nos:
                A.registrar(pool, A.item_de_oferta(raw, "api-shopee:" + rotulo), stats, "api")
                n += 1
            rel.append(("API Shopee (%s): %d consultas, %d brutos, aprovados %s, recusas %s" % (
                rotulo, res["consultas"], res["brutos"], res["aprovados"], res["recusas"]), n))
            return pool, rel, dict(stats)
        return _f
    A.fontes_e_coleta = montar("cris", ["casa", "beleza", "moda"], "Cris/dicasdacris")
    A.fontes_e_coleta_lya = montar("lya", ["moda"], "Lya/cantinho")

    sys.argv = ["atualizar_vitrine.py", "--publicar" if MODO == "publicar" else "--dry-run"]
    rc = A.main()
    log("atualizar_vitrine rc=%s em %.0fs" % (rc, time.time() - t0))

    if MODO == "publicar":
        guardar(rc, resumos, A)
    return rc


def guardar(rc, resumos, A):
    """Guarda histórico + marcador do último run no branch nuvem (o CHEFE lê ultimo_run.json)."""
    dados = CODE / "dados"
    dados.mkdir(exist_ok=True)
    for nome in ("historico_pool.json", "historico_pool_lya.json"):
        if (VIT / nome).is_file():
            shutil.copy2(VIT / nome, dados / nome)
    prod = {}
    for k, p in (("cris", VIT / "produtos.json"), ("lya", VIT / "lya" / "produtos.json")):
        try:
            d = json.load(open(p, encoding="utf-8"))
            prod[k] = {"atualizado_em": d.get("atualizado_em"), "itens": len(d.get("produtos") or [])}
        except Exception as e:
            prod[k] = {"erro": type(e).__name__}
    (dados / "ultimo_run.json").write_text(json.dumps({
        "quando": datetime.now(BRT).isoformat(timespec="seconds"), "rc": rc, "modo": MODO,
        "vitrines": prod, "api": {k: {"consultas": v["consultas"], "brutos": v["brutos"], "aprovados": v["aprovados"]} for k, v in resumos.items()}},
        ensure_ascii=False, indent=1) + "\n")
    env = {"GIT_SSH_COMMAND": SSH_CMD}
    try:
        run("git", "remote", "set-url", "origin", "git@github.com:%s.git" % REPO, cwd=CODE, env=env)
        run("git", "config", "user.name", A.GIT_NAME, cwd=CODE)
        run("git", "config", "user.email", A.GIT_EMAIL, cwd=CODE)
        run("git", "add", "dados", cwd=CODE)
        st = run("git", "status", "--porcelain", cwd=CODE).stdout.strip()
        if st:
            run("git", "commit", "-q", "-m", "nuvem: dados do run %s" % datetime.now(BRT).strftime("%Y-%m-%d %H:%M"), cwd=CODE, env=env)
            run("git", "push", "-q", "origin", "nuvem", cwd=CODE, env=env)
            log("dados gravados no branch nuvem")
    except subprocess.CalledProcessError as e:
        log("AVISO: não consegui gravar dados no branch nuvem: " + (e.stderr or str(e))[-300:])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as e:
        log("ERRO comando: %s\n%s" % (" ".join(e.cmd[:4]), (e.stderr or "")[-500:]))
        sys.exit(2)
