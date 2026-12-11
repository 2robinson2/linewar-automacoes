"""Ranking e avisos de boss do LineWar (lê o jogo, nunca escreve nele)."""
import json, os, sys, urllib.error, urllib.request
import linewar as L

API = "https://www.linewar.com.br/api/discord.php"
STATE = "state_jogo.json"
CAMPOS = {
    "pvp": {"nome", "clan", "total"},
    "pk": {"nome", "clan", "total"},
    "clans": {"nome", "nivel", "reputacao", "membros", "lider"},
    "castelos": {"nome", "clan"},
    "bosses": {"nome", "vivo"},
}


def ler():
    req = urllib.request.Request(API, headers={
        "X-Api-Key": os.environ["LINEWAR_API_KEY"].strip(),
        "User-Agent": "linewar-automacoes/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8-sig"))


def conferir(dados):
    """Lista o que difere do formato pedido. Lista vazia = tudo certo."""
    if not isinstance(dados, dict):
        return ["a resposta não é um objeto JSON"]
    erros = []
    if "atualizado_em" not in dados:
        erros.append("falta atualizado_em")
    for secao, campos in CAMPOS.items():
        itens = dados.get(secao)
        if not isinstance(itens, list):
            erros.append(f"{secao}: ausente ou não é lista")
            continue
        for item in itens:
            if not isinstance(item, dict) or campos - set(item):
                tem = sorted(item) if isinstance(item, dict) else type(item).__name__
                erros.append(f"{secao}: esperado {sorted(campos)}, veio {tem}")
                break
    return erros


def teste():
    # O log do repositório é público: mostra só nomes de campos e contagens.
    try:
        dados = ler()
    except urllib.error.HTTPError as e:
        sys.exit(f"a API respondeu HTTP {e.code}")
    if isinstance(dados, dict):
        for chave, valor in dados.items():
            if isinstance(valor, list):
                campos = sorted(valor[0]) if valor and isinstance(valor[0], dict) else []
                print(f"{chave}: {len(valor)} itens, campos {campos}")
            else:
                print(f"{chave}: {type(valor).__name__}")
    erros = conferir(dados)
    if erros:
        sys.exit("formato diferente do pedido:\n" + "\n".join(erros))
    print("FORMATO OK")


def limpo(texto):
    """Impede que nomes do jogo virem formatação no Discord."""
    return "".join("\\" + c if c in "\\*_~`|>" else c for c in str(texto or ""))


def lista(itens, linha):
    return "\n".join(f"{i}. {linha(x)}" for i, x in enumerate(itens[:10], 1)) or "Ninguém ainda."


def jogador(x):
    clan = f" [{limpo(x['clan'])}]" if x["clan"] else ""
    return f"**{limpo(x['nome'])}**{clan}: {x['total']}"


def textos_ranking(d):
    rodape = f"\n-# Atualizado <t:{int(d['atualizado_em'])}:R>"
    um = (f"🏆 **Ranking PvP**\n{lista(d['pvp'], jogador)}\n\n"
          f"💀 **Ranking PK**\n{lista(d['pk'], jogador)}")
    clans = lista(d["clans"], lambda c: (
        f"**{limpo(c['nome'])}**: nível {c['nivel']}, reputação {c['reputacao']}, "
        f"{c['membros']} membros, líder {limpo(c['lider'])}"))
    castelos = "\n".join(f"{limpo(c['nome'])}: {limpo(c['clan']) or 'sem dono'}" for c in d["castelos"])
    dois = f"🛡️ **Clãs**\n{clans}\n\n🏰 **Castelos**\n{castelos}"
    return {"jogadores": um[:1900] + rodape, "clans": dois[:1900] + rodape}


def fixar(webhook, estado, chave, texto):
    """Edita sempre a mesma mensagem; cria se ainda não existe."""
    ids = estado.setdefault("mensagens", {})
    if chave in ids:
        try:
            L.enviar(webhook, texto, "PATCH", f"/messages/{ids[chave]}")
            return
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise  # 404 = mensagem apagada: cria outra
    ids[chave] = L.enviar(webhook, texto)["id"]


def ranking(dados, estado):
    webhook = os.environ["WEBHOOK_RANKING"].strip()
    for chave, texto in textos_ranking(dados).items():
        fixar(webhook, estado, chave, texto)


def texto_boss(d):
    linhas = "\n".join(f"{'🟢' if b['vivo'] else '🔴'} **{limpo(b['nome'])}**: {'vivo' if b['vivo'] else 'morto'}"
                       for b in d["bosses"])
    return f"🐉 **Status dos Bosses**\n{linhas}"[:1900] + f"\n-# Atualizado <t:{int(d['atualizado_em'])}:R>"


def boss(dados, estado):
    webhook = os.environ["WEBHOOK_BOSS"].strip()
    atual = {b["nome"]: bool(b["vivo"]) for b in dados["bosses"]}
    anterior = estado.get("bosses")
    if anterior is not None:  # na primeira vez não há o que avisar
        linhas = [f"🐉 **{limpo(nome)}** nasceu!" if vivo else f"⚔️ **{limpo(nome)}** foi derrotado."
                  for nome, vivo in atual.items() if nome in anterior and anterior[nome] != vivo]
        if linhas:
            L.enviar(webhook, "\n".join(linhas)[:1900])
    estado["bosses"] = {**(anterior or {}), **atual}
    fixar(webhook, estado, "boss", texto_boss(dados))


def rodar(tarefa):
    segredo = {"ranking": "WEBHOOK_RANKING", "boss": "WEBHOOK_BOSS"}[tarefa]
    if not os.environ.get(segredo, "").strip():
        print(f"segredo {segredo} ainda não configurado; nada feito")
        return
    try:
        dados = ler()
    except (urllib.error.URLError, ValueError) as e:
        print("API inacessível:", e)  # mantém o que já está publicado
        return
    erros = conferir(dados)
    if erros:
        sys.exit("formato diferente do pedido:\n" + "\n".join(erros))
    try:
        with open(STATE, encoding="utf-8") as f:
            estado = json.load(f)
    except FileNotFoundError:
        estado = {}
    try:
        {"ranking": ranking, "boss": boss}[tarefa](dados, estado)
    finally:
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(estado, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    teste() if sys.argv[1] == "teste" else rodar(sys.argv[1])
