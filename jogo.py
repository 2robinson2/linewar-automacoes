"""Leitura dos dados do jogo LineWar (somente leitura)."""
import json, os, sys, urllib.error, urllib.request

API = "https://www.linewar.com.br/api/discord.php"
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


if __name__ == "__main__":
    {"teste": teste}[sys.argv[1]]()
