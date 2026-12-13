"""Avisos da staff: lê #avisos-staff, traduz e publica nos chats PT/EN/ES."""
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

MARCAS = ("✅", "❌")
DEEPL_URL = "https://api-free.deepl.com/v2/translate"
# Trechos que a tradução não pode tocar: emoji customizado, menções, canais, links.
PROTEGIDOS = re.compile(
    r"<a?:\w+:\d+>|<@[!&]?\d+>|<#\d+>|https?://\S+|@everyone|@here")
TAG_X = re.compile(r'<x id="(\d+)"\s*/>|<x id="(\d+)"\s*></x>')


API = "https://discord.com/api/v10"


class ErroTraducao(Exception):
    pass


class ErroDiscord(Exception):
    pass


def dividir(texto, limite=2000):
    """Divide em pedaços de até `limite`, cortando em quebra de linha ou espaço."""
    pedacos = []
    resto = texto
    while len(resto) > limite:
        corte = max(resto.rfind("\n", 0, limite + 1), resto.rfind(" ", 0, limite + 1))
        if corte <= 0:
            corte = limite
        pedacos.append(resto[:corte].rstrip())
        resto = resto[corte:].lstrip()
    pedacos.append(resto)
    return pedacos


def eh_staff(cargos_membro, cargos_staff):
    return bool(set(cargos_membro) & set(cargos_staff))


def _marcada_por_mim(msg):
    return any(r["emoji"].get("name") in MARCAS and r.get("me")
               for r in msg.get("reactions", []))


def pendentes(msgs, meu_id):
    """Mensagens a processar, da mais antiga para a mais nova (a API manda o inverso)."""
    ok = [m for m in msgs
          if m["content"].strip()
          and m["author"]["id"] != meu_id
          and not _marcada_por_mim(m)]
    return list(reversed(ok))


def proteger(texto):
    """Troca trechos protegidos por <x id="N"/> e escapa o resto como XML."""
    itens, partes, pos = [], [], 0
    for m in PROTEGIDOS.finditer(texto):
        partes.append(html.escape(texto[pos:m.start()], quote=False))
        partes.append('<x id="%d"/>' % len(itens))
        itens.append(m.group(0))
        pos = m.end()
    partes.append(html.escape(texto[pos:], quote=False))
    return "".join(partes), itens


def restaurar(xml, itens):
    """Inverso de proteger: devolve os trechos originais e desfaz o escape."""
    partes, pos = [], 0
    for m in TAG_X.finditer(xml):
        partes.append(html.unescape(xml[pos:m.start()]))
        partes.append(itens[int(m.group(1) or m.group(2))])
        pos = m.end()
    partes.append(html.unescape(xml[pos:]))
    return "".join(partes)


def _post_form(url, campos, cabecalhos):
    req = urllib.request.Request(
        url, data=urllib.parse.urlencode(campos).encode(), headers=cabecalhos)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def traduzir(texto, destino, chave, glossario=None, post=None):
    """Traduz PT -> destino ("EN-US" ou "ES") pela DeepL Free."""
    xml, itens = proteger(texto)
    campos = [("text", xml), ("source_lang", "PT"), ("target_lang", destino),
              ("tag_handling", "xml"), ("ignore_tags", "x"),
              ("preserve_formatting", "1")]
    if glossario:
        campos.append(("glossary_id", glossario))
    cabecalhos = {"Authorization": "DeepL-Auth-Key " + chave,
                  "User-Agent": "linewar-automacoes/1.0"}
    status, corpo = (post or _post_form)(DEEPL_URL, campos, cabecalhos)
    if status != 200:
        raise ErroTraducao("DeepL respondeu HTTP %s" % status)
    try:
        traduzido = json.loads(corpo)["translations"][0]["text"]
    except (ValueError, KeyError, IndexError) as e:
        raise ErroTraducao("resposta inesperada da DeepL") from e
    return restaurar(traduzido, itens)


def _http_discord(metodo, url, corpo, cabecalhos):
    req = urllib.request.Request(
        url, method=metodo, headers=cabecalhos,
        data=None if corpo is None else json.dumps(corpo).encode())
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


class Discord:
    """Cliente mínimo da API REST do Discord, autenticado como o bot."""

    def __init__(self, token, http=None, dormir=time.sleep):
        self.http = http or _http_discord
        self.dormir = dormir
        self.cabecalhos = {"Authorization": "Bot " + token,
                           "Content-Type": "application/json",
                           "User-Agent": "DiscordBot (linewar-automacoes, 1.0)"}

    def _req(self, metodo, caminho, corpo=None):
        for tentativa in range(2):
            try:
                status, texto = self.http(metodo, API + caminho, corpo, self.cabecalhos)
            except OSError as e:
                raise ErroDiscord("falha de rede") from e
            if status == 429 and tentativa == 0:
                self.dormir(json.loads(texto).get("retry_after", 1))
                continue
            if status >= 400:
                raise ErroDiscord("Discord respondeu HTTP %s" % status)
            return json.loads(texto) if texto else None

    def listar(self, canal, limite=50):
        return self._req("GET", "/channels/%s/messages?limit=%d" % (canal, limite))

    def cargos_do_membro(self, guild, user):
        return self._req("GET", "/guilds/%s/members/%s" % (guild, user))["roles"]

    def enviar(self, canal, texto):
        self._req("POST", "/channels/%s/messages" % canal,
                  {"content": texto, "allowed_mentions": {"parse": []}})

    def cargos_por_nome(self, guild, nomes):
        return {c["id"] for c in self._req("GET", "/guilds/%s/roles" % guild)
                if c["name"] in nomes}

    def dono(self, guild):
        return self._req("GET", "/guilds/%s" % guild)["owner_id"]

    def meu_id(self):
        return self._req("GET", "/users/@me")["id"]

    def reagir(self, canal, msg, emoji):
        self._req("PUT", "/channels/%s/messages/%s/reactions/%s/@me"
                  % (canal, msg, urllib.parse.quote(emoji)))


def processar(cfg, api, traduzir_fn):
    """Publica os avisos pendentes da staff; devolve só contagens."""
    r = {"publicados": 0, "falhas": 0, "ignorados": 0}
    for m in pendentes(api.listar(cfg["canal_avisos"]), cfg["meu_id"]):
        autor = m["author"]["id"]
        if autor not in cfg["staff_usuarios"] and not eh_staff(
                api.cargos_do_membro(cfg["guild"], autor), cfg["staff_cargos"]):
            r["ignorados"] += 1
            continue
        texto = m["content"]
        try:
            en = traduzir_fn(texto, "EN-US")
            es = traduzir_fn(texto, "ES")
            for canal, t in ((cfg["canal_pt"], texto), (cfg["canal_en"], en),
                             (cfg["canal_es"], es)):
                for parte in dividir(t):
                    api.enviar(canal, parte)
        except (ErroTraducao, ErroDiscord):
            api.reagir(cfg["canal_avisos"], m["id"], "❌")
            r["falhas"] += 1
            continue
        api.reagir(cfg["canal_avisos"], m["id"], "✅")
        r["publicados"] += 1
    return r


OBRIGATORIAS = ("DISCORD_BOT_TOKEN", "DEEPL_API_KEY", "GUILD_ID", "CANAL_AVISOS",
                "CANAL_PT", "CANAL_EN", "CANAL_ES", "STAFF_CARGOS")


def main(env, api=None, traduzir_fn=None):
    faltam = [v for v in OBRIGATORIAS if not env.get(v)]
    if faltam:
        print("faltam variáveis: " + ", ".join(faltam))
        return 1
    api = api or Discord(env["DISCORD_BOT_TOKEN"])
    if traduzir_fn is None:
        def traduzir_fn(texto, destino):
            glossario = env.get("GLOSSARIO_EN" if destino.startswith("EN")
                                else "GLOSSARIO_ES") or None
            return traduzir(texto, destino, env["DEEPL_API_KEY"], glossario)
    guild = env["GUILD_ID"]
    nomes = [n.strip() for n in env["STAFF_CARGOS"].split(",") if n.strip()]
    cfg = {"guild": guild, "canal_avisos": env["CANAL_AVISOS"],
           "canal_pt": env["CANAL_PT"], "canal_en": env["CANAL_EN"],
           "canal_es": env["CANAL_ES"], "meu_id": api.meu_id(),
           "staff_cargos": api.cargos_por_nome(guild, nomes),
           "staff_usuarios": {api.dono(guild)}}
    r = processar(cfg, api, traduzir_fn)
    print("publicados=%(publicados)d falhas=%(falhas)d ignorados=%(ignorados)d" % r)
    return 0


if __name__ == "__main__":
    sys.exit(main(os.environ))
