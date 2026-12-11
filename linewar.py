"""Automações do Discord LineWar: status do servidor, voto e eventos."""
import json, os, re, sys, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone

SITE = "https://www.linewar.com.br/"
VOTAR = "https://www.linewar.com.br/votar.php"
BRT = timezone(timedelta(hours=-3))
STATE = "state.json"
CARGO_EVENTOS = "1580533749366525982"  # cargo "Aviso de Eventos"

# Horários de Brasília = abertura das inscrições (fonte: site, seção Eventos).
# (dia da semana: 5=sábado, 6=domingo; hora; nome; prêmio)
EVENTOS = [
    (5, 15, "Capture the Flag", "100.000 adena por jogador da equipe vencedora"),
    (5, 20, "TvT", "100.000 adena por jogador da equipe vencedora"),
    (6, 15, "Deathmatch", "1.000.000 adena para o vencedor"),
    (6, 20, "TvT", "100.000 adena por jogador da equipe vencedora"),
]


def http(url, data=None, method=None):
    req = urllib.request.Request(
        url, method=method,
        data=None if data is None else json.dumps(data).encode(),
        headers={"User-Agent": "linewar-automacoes/1.0", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode()


def enviar(webhook, texto, method="POST", sufixo="?wait=true", cargos=()):
    mencoes = {"parse": [], "roles": list(cargos)}  # só os cargos listados são notificados
    corpo = http(webhook + sufixo, {"content": texto, "allowed_mentions": mencoes}, method)
    return json.loads(corpo) if corpo else {}


def ler_status(html):
    bloco = re.search(r'<ul class="status".*?</ul>', html, re.S)
    if not bloco:
        raise ValueError("bloco de status não encontrado no site")
    itens = re.findall(r"<li>(.*?)</li>", bloco.group(0), re.S)
    res = {}
    for item in itens:
        texto = re.sub(r"<[^>]+>", "", item).strip().lower()
        for chave in ("login", "servidor"):
            if texto.startswith(chave):
                res[chave] = "offline" not in texto and "online" in texto
    if set(res) != {"login", "servidor"}:
        raise ValueError(f"status incompleto: {res}")
    return res


def bolinha(on):
    return "🟢 online" if on else "🔴 offline"


def texto_fixo(s):
    return (f"📡 **Status do LineWar**\nLogin: {bolinha(s['login'])}\n"
            f"Servidor: {bolinha(s['servidor'])}\n"
            f"-# Última mudança: <t:{int(time.time())}:f>")


def carregar():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def salvar(estado):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(estado, f, indent=2)


def status():
    webhook = os.environ["WEBHOOK_GERAL"]
    try:
        atual = ler_status(http(SITE))
    except urllib.error.URLError as e:
        # Site fora do ar não significa jogo fora do ar: não avisa nada.
        print("site inacessível:", e)
        return
    estado = carregar()
    anterior = estado.get("status")
    if anterior and anterior != atual:
        time.sleep(60)  # confirma antes de avisar, para evitar alarme falso
        if ler_status(http(SITE)) != atual:
            return
        linhas = [f"{n.capitalize()}: {bolinha(atual[n])}" for n in ("login", "servidor") if anterior[n] != atual[n]]
        enviar(webhook, "⚠️ **Mudança no LineWar**\n" + "\n".join(linhas))
    if anterior != atual or "message_id" not in estado:
        mid = estado.get("message_id")
        if mid:
            try:
                enviar(webhook, texto_fixo(atual), "PATCH", f"/messages/{mid}")
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                mid = None  # mensagem apagada: cria outra
        if not mid:
            mid = enviar(webhook, texto_fixo(atual))["id"]
        estado.update(status=atual, message_id=mid)
    # Um commit por mês mantém o agendamento do GitHub ativo (limite de 60 dias).
    estado["mes"] = datetime.now(BRT).strftime("%Y-%m")
    salvar(estado)


def voto():
    enviar(os.environ["WEBHOOK_VOTE"],
           f"🗳️ **Já votou no LineWar hoje?**\nSeu voto ajuda o servidor a crescer: {VOTAR}")


def proximo_evento(agora):
    opcoes = []
    for dia, hora, nome, premio in EVENTOS:
        d = (agora + timedelta(days=(dia - agora.weekday()) % 7)).replace(hour=hora, minute=0, second=0, microsecond=0)
        # tolera até 45 min de atraso do agendador
        if d < agora - timedelta(minutes=45):
            d += timedelta(days=7)
        opcoes.append((d, nome, premio))
    return min(opcoes)


def evento():
    agora = datetime.now(BRT)
    quando, nome, premio = proximo_evento(agora)
    if quando - agora > timedelta(hours=2):
        print("nenhum evento próximo; nada enviado")
        return
    ts = int(quando.timestamp())
    enviar(os.environ["WEBHOOK_GERAL"],
           f"<@&{CARGO_EVENTOS}> ⚔️ **{nome}**: inscrições <t:{ts}:R> (<t:{ts}:t>)\n"
           f"Fale com o gerente do evento em Giran. A luta começa 1 hora depois. Nível mínimo 40.\n"
           f"🏆 Prêmio: {premio}.",
           cargos=[CARGO_EVENTOS])


if __name__ == "__main__":
    {"status": status, "voto": voto, "evento": evento}[sys.argv[1]]()
