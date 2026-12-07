"""Mercado Livre: scraping da página de ofertas + link de afiliado via Linkbuilder.

O ML não tem API pública para afiliados, mas o Linkbuilder do painel usa uma API
interna simples (createLink), autenticada só pelos cookies da sessão. O bot chama
essa API de dentro de uma página logada (perfil persistente do Chrome em
data/ml_profile). Faça login uma única vez com:

    uv run python -m ofertas ml-login
"""
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from bs4 import BeautifulSoup

from ..config import DATA_DIR, config
from ..models import Oferta
from ..utils import USER_AGENT, parse_preco_br, sessao

log = logging.getLogger("ofertas.ml")

URL_OFERTAS = "https://www.mercadolivre.com.br/ofertas"
URL_LINKBUILDER = "https://www.mercadolivre.com.br/afiliados/linkbuilder"
API_CREATELINK = "https://www.mercadolivre.com.br/affiliate-program/api/v2/affiliates/createLink"
PERFIL_DIR = DATA_DIR / "ml_profile"

_RE_ID = re.compile(r"(MLB-?\d{6,})")


def e_link(url: str) -> bool:
    return any(d in url for d in ("mercadolivre.com", "mercadolibre.com", "meli.la/"))


COOKIES_FILE = DATA_DIR / "ml_cookies.json"

def _sessao_ml():
    import json
    from curl_cffi import requests as cffi_requests
    s = cffi_requests.Session(impersonate="chrome")
    s.headers.update({
        "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
        "Referer": URL_LINKBUILDER,
        "Origin": "https://mercadolivre.com.br",
    })
    if COOKIES_FILE.exists():
        raw = json.loads(COOKIES_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            for c in raw:
                if c.get("name") and c.get("value"):
                    s.cookies.set(c["name"], c["value"], domain=c.get("domain", ".mercadolivre.com.br"))
        elif isinstance(raw, dict):
            for k, v in raw.items():
                s.cookies.set(k, str(v), domain=".mercadolivre.com.br")
    return s

def tem_sessao() -> bool:
    return COOKIES_FILE.exists() or (PERFIL_DIR.exists() and any(PERFIL_DIR.iterdir()))



# ── Busca de ofertas (scraping, sem login) ───────────────────────────

def _categorias() -> dict[str, str]:
    """{id: nome} das categorias do config (aceita dict ou lista de ids); vazio = todas."""
    cats = config.fonte_ml.get("categorias") or {}
    return dict(cats) if isinstance(cats, dict) else {str(c): str(c) for c in cats}


def buscar_ofertas() -> list[Oferta]:
    from urllib.parse import urlencode
    paginas = max(1, int(config.fonte_ml.get("paginas", 1)))
    categorias = _categorias() or {"": "todas"}
    ofertas: dict[str, Oferta] = {}
    with _sessao_ml() as s:
        for cat_id, nome in categorias.items():
            for pagina in range(1, paginas + 1):
                params = {}
                if cat_id: params["category"] = cat_id
                if pagina > 1: params["page"] = pagina
                url = URL_OFERTAS + (("?" + urlencode(params)) if params else "")
                try:
                    resp = s.get(url, timeout=30)
                    if resp.status_code != 200 or "poly-card" not in resp.text:
                        log.warning("Mercado Livre %s: HTTP %s", nome, resp.status_code)
                        continue
                except Exception as e:
                    log.warning("Mercado Livre %s: erro (%s)", nome, e)
                    continue
                achadas = _parse_pagina(resp.text)
                for o in achadas:
                    ofertas.setdefault(o.id_produto, o)
                log.info("Mercado Livre %s: %d ofertas", nome, len(achadas))
                time.sleep(1.0)
    log.info("Mercado Livre: %d ofertas coletadas", len(ofertas))
    return list(ofertas.values())


def _preco_de(card, seletor_base: str) -> float | None:
    fracao = card.select_one(f"{seletor_base} .andes-money-amount__fraction")
    if not fracao:
        return None
    centavos = card.select_one(f"{seletor_base} .andes-money-amount__cents")
    texto = fracao.get_text(strip=True) + ("," + centavos.get_text(strip=True) if centavos else "")
    return parse_preco_br(texto)


def _parse_card(card) -> Oferta | None:
    a = card.select_one("a.poly-component__title")
    if not (a and a.get("href")):
        return None
    titulo = a.get_text(strip=True)
    url = a["href"].split("#")[0].split("?")[0]

    m = _RE_ID.search(a["href"])
    id_produto = m.group(1).replace("-", "") if m else url.rstrip("/").rsplit("/", 1)[-1][:40]

    preco = _preco_de(card, ".poly-price__current")
    preco_original = _preco_de(card, "s.andes-money-amount--previous")

    desconto = None
    selo = card.select_one(".poly-price__discount-polylabel, .andes-money-amount__discount")
    if selo:
        m = re.search(r"(\d+)\s*%", selo.get_text())
        desconto = int(m.group(1)) if m else None

    img = card.select_one("img.poly-component__picture")
    imagem = (img.get("data-src") or img.get("src")) if img else None
    if imagem and imagem.startswith("data:"):
        imagem = None  # placeholder de lazy-load

    partes = []
    review = card.select_one(".poly-component__review-compacted")
    if review:
        partes.append("⭐ " + re.sub(r"\s*\|\s*", " · ", review.get_text(" ", strip=True)))
    if "Frete grátis" in card.get_text():
        partes.append("🚚 Frete grátis")
    pix = card.select_one(".poly-price__unit-description")
    if pix and "pix" in pix.get_text().lower():
        partes.append("💠 preço no Pix")

    return Oferta(
        plataforma="mercadolivre",
        id_produto=id_produto,
        titulo=titulo,
        url_afiliado="",  # preenchido depois pelo Linkbuilder
        url_produto=url,
        preco=preco,
        preco_original=preco_original,
        desconto_pct=desconto,
        imagem=imagem,
        extra=" · ".join(partes) or None,
    )


def _parse_pagina(html: str) -> list[Oferta]:
    soup = BeautifulSoup(html, "lxml")
    cards = soup.select("div.poly-card")
    ofertas = [o for o in (_parse_card(c) for c in cards) if o]
    if cards and not ofertas:
        log.warning("Página de ofertas do ML mudou de layout? %d cards, 0 parseados", len(cards))
    return ofertas


# ── Link de afiliado via Linkbuilder (Playwright + sessão logada) ────

def _abrir_contexto(pw, headless: bool):
    """Google Chrome instalado (build de produção) + perfil persistente do projeto.

    O ML recusa login no "Chrome for Testing" do Playwright, então usamos o
    Chrome real via channel="chrome" e removemos as marcas de automação.

    Desde out/2026 o ML também barra o Chrome headless (captcha/verificação de conta).
    Por isso o modo "invisível" é um Chrome COM janela, posicionada fora da tela:
    para o site é um navegador comum, e o usuário não vê nada.
    """
    args = ["--disable-blink-features=AutomationControlled"]
    if headless:
        args += ["--window-position=-32000,-32000", "--window-size=1280,900"]
    kwargs = dict(
        channel="chrome",
        headless=False,
        locale="pt-BR",
        args=args,
        ignore_default_args=["--enable-automation"],
        no_viewport=True,
    )
    try:
        return pw.chromium.launch_persistent_context(str(PERFIL_DIR), **kwargs)
    except Exception as e:
        if "chrome" not in str(e).lower():
            raise
        log.warning("Google Chrome não encontrado (%s); usando Chromium do projeto — "
                    "o login no ML pode ser recusado", type(e).__name__)
        kwargs.pop("channel")
        return pw.chromium.launch_persistent_context(str(PERFIL_DIR), **kwargs)


def _achar_chrome() -> str:
    """Caminho do Google Chrome instalado (Windows, macOS ou Linux)."""
    import shutil
    candidatos: list[str] = []

    if sys.platform == "win32":
        try:
            import winreg
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    chave = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"
                    with winreg.OpenKey(hive, chave) as k:
                        candidatos.append(winreg.QueryValueEx(k, None)[0])
                except OSError:
                    continue
        except ImportError:
            pass
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     os.environ.get("LOCALAPPDATA", "")):
            if base:
                candidatos.append(str(Path(base) / "Google/Chrome/Application/chrome.exe"))
    elif sys.platform == "darwin":
        candidatos += [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            str(Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
    else:  # Linux e afins
        for nome in ("google-chrome", "google-chrome-stable", "/data/data/com.termux/files/usr/bin/chromium-browser", "chromium-browser",
                     "brave-browser", "microsoft-edge"):
            achado = shutil.which(nome)
            if achado:
                candidatos.append(achado)
        candidatos += ["/usr/bin/google-chrome", "/usr/bin/chromium",
                       "/snap/bin/chromium", "/usr/bin/chromium-browser"]

    for c in candidatos:
        if c and Path(c).exists():
            return c
    raise RuntimeError("Google Chrome não encontrado — instale o Google Chrome e tente de novo.")


def ml_login() -> None:
    """Abre um Chrome comum (SEM automação — indetectável porque não há o que
    detectar) no perfil do bot, para você logar no ML uma única vez."""
    chrome = _achar_chrome()
    PERFIL_DIR.mkdir(parents=True, exist_ok=True)
    print("\n➡️  Vai abrir um Chrome normal com o perfil do bot (separado do seu).")
    print("    1. Faça login no Mercado Livre (senha, 2FA etc.)")
    print("    2. Confira que o Linkbuilder carrega logado")
    print("    3. FECHE o navegador para terminar\n")
    proc = subprocess.Popen([chrome, f"--user-data-dir={PERFIL_DIR}", "--no-first-run",
                             "--no-default-browser-check", URL_LINKBUILDER])
    proc.wait()
    print(f"✅ Perfil salvo em {PERFIL_DIR} — o bot usa essa sessão sozinho daqui pra frente.")
    print('   Teste com: uv run python -m ofertas converter "<link de produto do ML>"')


def _criar_links_api(page, urls: list[str], etiqueta: str) -> list[str]:
    """Chama a API interna do Linkbuilder de dentro da página logada; retorna os short links.

    Payload/resposta observados em 2026-08-21:
    POST createLink {"urls": [...], "tag": "<etiqueta>"} ->
    {"status": 200, "urls": [{"id", "created", "short_url": "https://meli.la/...", ...}]}
    """
    r = page.evaluate(
        """async ({api, urls, tag}) => {
            const resp = await fetch(api, {
                method: 'POST',
                headers: {'content-type': 'application/json'},
                body: JSON.stringify({urls, tag}),
            });
            const corpo = await resp.text();
            try { return {http: resp.status, dados: JSON.parse(corpo)}; }
            catch (e) { return {http: resp.status, texto: corpo.slice(0, 300)}; }
        }""",
        {"api": API_CREATELINK, "urls": urls, "tag": etiqueta},
    )
    if r.get("http") != 200 or not r.get("dados"):
        raise RuntimeError(f"createLink respondeu HTTP {r.get('http')}: {r.get('texto', '')}")
    itens = (r["dados"].get("urls")) or []
    links = [i.get("short_url") or "" for i in itens]
    if len(links) != len(urls) or not all(links):
        raise RuntimeError(f"createLink devolveu {sum(1 for l in links if l)} links "
                           f"para {len(urls)} URLs: {r['dados']}")
    return links


def gerar_links_afiliado(ofertas: list[Oferta]) -> None:
    """Gera links meli.la/ abrindo o Chromium nativo do Termux com os cookies do ML."""
    import json, urllib.request, websocket

    if not tem_sessao():
        raise RuntimeError("Cookies do ML não encontrados — salve em data/ml_cookies.json")
    if not config.ml_etiqueta:
        raise RuntimeError("ML_ETIQUETA não configurada no .env")
    pendentes = [o for o in ofertas if not o.url_afiliado and o.url_produto]
    if not pendentes:
        return

    port = 9222
    proc = subprocess.Popen([
        "/data/data/com.termux/files/usr/bin/headless_shell", "--no-sandbox", "--disable-gpu",
        "--disable-dev-shm-usage", "--disable-extensions", f"--remote-debugging-port={port}",
        "about:blank"
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    try:
        targets = None
        for _ in range(30):
            try:
                raw = urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=1).read()
                targets = [t for t in json.loads(raw) if t.get("type") == "page"]
                if targets:
                    break
            except Exception:
                time.sleep(0.5)
        if not targets:
            raise RuntimeError("Chromium headless não iniciou na porta 9222")

        ws = websocket.create_connection(targets[0]["webSocketDebuggerUrl"], timeout=30)
        msg_id = 0

        def cdp(method, params=None):
            nonlocal msg_id
            msg_id += 1
            ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
            while True:
                res = json.loads(ws.recv())
                if res.get("id") == msg_id:
                    return res.get("result", {})

        cdp("Network.enable")
        cdp("Page.enable")
        cdp("Network.setUserAgentOverride", {
            "userAgent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        })

        if COOKIES_FILE.exists():
            raw_c = json.loads(COOKIES_FILE.read_text(encoding="utf-8"))
            lista_c = raw_c if isinstance(raw_c, list) else [{"name": k, "value": str(v), "domain": ".mercadolivre.com.br", "path": "/"} for k, v in raw_c.items()]
            cookies_validos = [{
                "url": "https://www.mercadolivre.com.br",
                "name": c["name"],
                "value": str(c["value"]),
                "domain": c.get("domain", ".mercadolivre.com.br"),
                "path": c.get("path", "/"),
                "secure": bool(c.get("secure", True)),
                "httpOnly": bool(c.get("httpOnly", False)),
            } for c in lista_c if c.get("name") and c.get("value")]
            cdp("Network.setCookies", {"cookies": cookies_validos})

        cdp("Page.navigate", {"url": URL_LINKBUILDER})
        time.sleep(5.0)
        loc = cdp("Runtime.evaluate", {"expression": "window.location.href", "returnByValue": True})
        curr_url = loc.get("result", {}).get("value", "")
        if "login" in curr_url or "registration" in curr_url or "account-verification" in curr_url:
            raise RuntimeError(f"Sessão ML não autenticou no headless (redirecionou para {curr_url})")

        for i in range(0, len(pendentes), 10):
            lote = pendentes[i:i + 10]
            urls_json = json.dumps([o.url_produto for o in lote])
            tag_json = json.dumps(config.ml_etiqueta)
            expr = f"""(async () => {{
                const csrf = document.querySelector('meta[name="csrf-token"]')?.content || window.__CSRF_TOKEN__ || '';
                const hdrs = {{'content-type': 'application/json', 'accept': 'application/json, text/plain, */*'}};
                if (csrf) hdrs['x-csrf-token'] = csrf;
                const r = await fetch('{API_CREATELINK}', {{
                    method: 'POST',
                    credentials: 'include',
                    headers: hdrs,
                    body: JSON.stringify({{urls: {urls_json}, tag: {tag_json}}})
                }});
                const t = await r.text();
                return JSON.stringify({{status: r.status, body: t}});
            }})()"""
            ev = cdp("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True})
            val = json.loads(ev.get("result", {}).get("value", "{}"))
            if val.get("status") != 200:
                raise RuntimeError(f"createLink HTTP {val.get('status')}: {str(val.get('body'))[:250]}")
            dados = json.loads(val["body"])
            links = [it.get("short_url") or "" for it in (dados.get("urls") or [])]
            if len(links) != len(lote) or not all(links):
                raise RuntimeError(f"createLink incompleto: {dados}")
            for o, link in zip(lote, links):
                o.url_afiliado = link

        ws.close()
        log.info("Mercado Livre: %d links de afiliado gerados via Chromium", len(pendentes))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def _titulo_da_url(url: str) -> str | None:
    """'.../roteador-huawei-wifi-ax2s/p/MLB28197347' -> 'Roteador Huawei Wifi Ax2s'."""
    from urllib.parse import urlparse
    partes = [p for p in urlparse(url).path.split("/") if p and p != "p"]
    for p in partes:
        if "-" in p and not re.fullmatch(r"MLB-?\d+.*", p, re.I):
            slug = re.sub(r"-?MLB-?\d+.*$", "", p, flags=re.I).replace("-", " ").strip()
            if len(slug) > 5:
                return slug[:1].upper() + slug[1:]
    return None


def converter(url: str) -> Oferta:
    """Link de produto -> Oferta com dados da página + link de afiliado."""
    url = url.split("#")[0]
    if "meli.la/" in url:
        raise RuntimeError("Esse já é um link de afiliado (meli.la). Cole o link do produto.")
    titulo = preco = preco_original = imagem = None
    try:
        with _sessao_ml() as s:
            resp = s.get(url, timeout=30)
            bloqueada = any(x in str(resp.url) for x in ("/captcha/", "account-verification"))
            if not bloqueada and resp.status_code == 200:
                url = str(resp.url).split("#")[0]
                html = resp.text
            else:
                html = ""
        if not html:
            log.warning("Página do produto bloqueada — post sai sem preço/foto")
        soup = BeautifulSoup(html, "lxml")
        el = soup.select_one("h1.ui-pdp-title")
        titulo = el.get_text(strip=True) if el else None
        el = soup.select_one('meta[property="og:image"]')
        imagem = el.get("content") if el else None
        el = soup.select_one('meta[itemprop="price"]')
        if el and el.get("content"):
            preco = float(el["content"])
        else:
            el = soup.select_one(".ui-pdp-price__second-line .andes-money-amount__fraction")
            preco = parse_preco_br(el.get_text()) if el else None
        el = soup.select_one("s.andes-money-amount--previous .andes-money-amount__fraction")
        preco_original = parse_preco_br(el.get_text()) if el else None
    except Exception as e:
        log.warning("Não consegui ler a página do produto: %s", e)

    m = _RE_ID.search(url)
    oferta = Oferta(
        plataforma="mercadolivre",
        id_produto=m.group(1).replace("-", "") if m else url.rstrip("/").rsplit("/", 1)[-1][:40],
        titulo=titulo or _titulo_da_url(url) or "Oferta Mercado Livre",
        url_afiliado="",
        url_produto=url.split("?")[0],
        preco=preco,
        preco_original=preco_original,
        imagem=imagem,
    )
    gerar_links_afiliado([oferta])
    if not oferta.url_afiliado:
        raise RuntimeError("Linkbuilder não devolveu o link de afiliado")
    return oferta
