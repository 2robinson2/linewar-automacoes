import contextlib
import io
import unittest

import avisos


def msg(id_, conteudo="oi", autor="u1", reacoes=None):
    m = {"id": id_, "content": conteudo, "author": {"id": autor}}
    if reacoes is not None:
        m["reactions"] = reacoes
    return m


def reacao(emoji, eu):
    return {"emoji": {"name": emoji}, "me": eu}


class TestDividir(unittest.TestCase):
    def test_dividir_texto_curto_devolve_um_pedaco(self):
        self.assertEqual(avisos.dividir("ola mundo"), ["ola mundo"])

    def test_dividir_respeita_limite_e_nao_corta_palavra(self):
        texto = " ".join(["palavra"] * 20)  # 159 caracteres
        pedacos = avisos.dividir(texto, limite=50)
        self.assertGreater(len(pedacos), 1)
        for p in pedacos:
            self.assertLessEqual(len(p), 50)
        self.assertEqual(" ".join(pedacos).split(), texto.split())


class TestEhStaff(unittest.TestCase):
    def test_eh_staff_com_cargo_gm(self):
        self.assertTrue(avisos.eh_staff(["10", "20"], {"20"}))

    def test_eh_staff_sem_cargo(self):
        self.assertFalse(avisos.eh_staff(["10"], {"20"}))


class TestPendentes(unittest.TestCase):
    def test_pendentes_ignora_vazio_proprio_bot_e_ja_marcadas(self):
        msgs = [
            msg("1", conteudo="   "),
            msg("2", autor="bot"),
            msg("3", reacoes=[reacao("✅", True)]),
            msg("4", reacoes=[reacao("❌", True)]),
            msg("5", reacoes=[reacao("✅", False)]),  # reação de outra pessoa
            msg("6"),
        ]
        ids = [m["id"] for m in avisos.pendentes(msgs, "bot")]
        self.assertEqual(ids, ["6", "5"])  # 5 e 6 ficam; 6 é a mais antiga

    def test_pendentes_ordem_antiga_para_nova(self):
        # a API devolve da mais nova para a mais antiga
        msgs = [msg("30"), msg("20"), msg("10")]
        ids = [m["id"] for m in avisos.pendentes(msgs, "bot")]
        self.assertEqual(ids, ["10", "20", "30"])


class TestProteger(unittest.TestCase):
    TEXTO = ("**Evento** <:gm:123> fala com <@&456> em "
             "https://www.linewar.com.br/?a=1&b=2 & mais < 3 @everyone")

    def test_proteger_restaurar_ida_e_volta(self):
        xml, itens = avisos.proteger(self.TEXTO)
        self.assertEqual(avisos.restaurar(xml, itens), self.TEXTO)

    def test_proteger_troca_tokens_por_tags_x_e_escapa_o_resto(self):
        xml, itens = avisos.proteger(self.TEXTO)
        self.assertIn('<x id="0"/>', xml)
        self.assertNotIn("<:gm:123>", xml)
        self.assertNotIn("<@&456>", xml)
        self.assertNotIn("@everyone", xml)
        self.assertIn("&amp; mais &lt; 3", xml)
        self.assertEqual(itens[0], "<:gm:123>")


class FalsoPost:
    def __init__(self, status=200, corpo=None):
        self.status = status
        self.corpo = corpo
        self.chamadas = []

    def __call__(self, url, campos, cabecalhos):
        self.chamadas.append((url, dict(campos), cabecalhos))
        return self.status, self.corpo


def resposta(texto):
    import json
    return json.dumps({"translations": [{"text": texto}]})


class TestTraduzir(unittest.TestCase):
    def test_traduzir_envia_parametros_deepl(self):
        post = FalsoPost(corpo=resposta("Hi"))
        avisos.traduzir("Oi", "EN-US", "chave123", post=post)
        url, campos, cab = post.chamadas[0]
        self.assertEqual(url, "https://api-free.deepl.com/v2/translate")
        self.assertEqual(campos["target_lang"], "EN-US")
        self.assertEqual(campos["source_lang"], "PT")
        self.assertEqual(campos["tag_handling"], "xml")
        self.assertEqual(campos["ignore_tags"], "x")
        self.assertEqual(campos["preserve_formatting"], "1")
        self.assertNotIn("glossary_id", campos)
        self.assertEqual(cab["Authorization"], "DeepL-Auth-Key chave123")

    def test_traduzir_inclui_glossario_quando_informado(self):
        post = FalsoPost(corpo=resposta("Hi"))
        avisos.traduzir("Oi", "ES", "k", glossario="g-1", post=post)
        self.assertEqual(post.chamadas[0][1]["glossary_id"], "g-1")

    def test_traduzir_456_levanta_erro_traducao(self):
        post = FalsoPost(status=456, corpo="quota exceeded")
        with self.assertRaises(avisos.ErroTraducao):
            avisos.traduzir("Oi", "ES", "k", post=post)

    def test_traduzir_devolve_texto_com_itens_restaurados(self):
        post = FalsoPost(corpo=resposta('Hi <x id="0"/> & bye'))
        out = avisos.traduzir("Oi <:gm:1> &", "EN-US", "k", post=post)
        self.assertEqual(out, "Hi <:gm:1> & bye")


CFG = {"guild": "G", "canal_avisos": "AV", "canal_pt": "PT", "canal_en": "EN",
       "canal_es": "ES", "staff_cargos": {"GM"}, "staff_usuarios": {"dono"},
       "meu_id": "bot"}


class FalsoDiscord:
    def __init__(self, msgs, cargos=None, falha_envio_em=None):
        self.msgs = msgs
        self.cargos = cargos or {}
        self.falha_envio_em = falha_envio_em
        self.enviados = []
        self.reacoes = []

    def listar(self, canal, limite=50):
        return self.msgs

    def cargos_do_membro(self, guild, user):
        return self.cargos.get(user, [])

    def enviar(self, canal, texto):
        if canal == self.falha_envio_em:
            raise avisos.ErroDiscord("falhou")
        self.enviados.append((canal, texto))

    def reagir(self, canal, msg, emoji):
        self.reacoes.append((canal, msg, emoji))


def traduz_fake(texto, destino):
    return destino + ":" + texto


class TestProcessar(unittest.TestCase):
    def test_publica_nos_tres_canais_e_marca_check(self):
        api = FalsoDiscord([msg("1", "Aviso", autor="gm1")], {"gm1": ["GM"]})
        r = avisos.processar(CFG, api, traduz_fake)
        self.assertEqual(api.enviados, [("PT", "Aviso"), ("EN", "EN-US:Aviso"),
                                        ("ES", "ES:Aviso")])
        self.assertEqual(api.reacoes, [("AV", "1", "✅")])
        self.assertEqual(r, {"publicados": 1, "falhas": 0, "ignorados": 0})

    def test_dono_do_servidor_sem_cargo_conta_como_staff(self):
        api = FalsoDiscord([msg("1", "Aviso", autor="dono")])
        r = avisos.processar(CFG, api, traduz_fake)
        self.assertEqual(r["publicados"], 1)

    def test_autor_sem_cargo_staff_e_ignorado_sem_reacao(self):
        api = FalsoDiscord([msg("1", "Aviso", autor="x")], {"x": ["outro"]})
        r = avisos.processar(CFG, api, traduz_fake)
        self.assertEqual((api.enviados, api.reacoes), ([], []))
        self.assertEqual(r, {"publicados": 0, "falhas": 0, "ignorados": 1})

    def test_falha_de_traducao_nao_publica_e_marca_x(self):
        def traduz_quebra(texto, destino):
            if destino == "ES":
                raise avisos.ErroTraducao("sem cota")
            return texto
        api = FalsoDiscord([msg("1", "Aviso", autor="dono")])
        r = avisos.processar(CFG, api, traduz_quebra)
        self.assertEqual(api.enviados, [])
        self.assertEqual(api.reacoes, [("AV", "1", "❌")])
        self.assertEqual(r, {"publicados": 0, "falhas": 1, "ignorados": 0})

    def test_falha_ao_publicar_en_marca_x_e_nao_repete_pt(self):
        api = FalsoDiscord([msg("1", "Aviso", autor="dono")], falha_envio_em="EN")
        r = avisos.processar(CFG, api, traduz_fake)
        self.assertEqual(api.enviados, [("PT", "Aviso")])
        self.assertEqual(api.reacoes, [("AV", "1", "❌")])
        self.assertEqual(r["falhas"], 1)

    def test_texto_longo_vira_varias_mensagens_por_canal(self):
        longo = " ".join(["palavra"] * 600)  # ~4800 caracteres
        api = FalsoDiscord([msg("1", longo, autor="dono")])
        avisos.processar(CFG, api, traduz_fake)
        por_canal = {}
        for canal, texto in api.enviados:
            self.assertLessEqual(len(texto), 2000)
            por_canal.setdefault(canal, []).append(texto)
        for canal in ("PT", "EN", "ES"):
            self.assertGreaterEqual(len(por_canal[canal]), 3)

    def test_mensagem_ja_marcada_nao_e_processada_de_novo(self):
        api = FalsoDiscord([msg("1", "Aviso", autor="dono",
                                reacoes=[reacao("✅", True)])])
        r = avisos.processar(CFG, api, traduz_fake)
        self.assertEqual((api.enviados, api.reacoes), ([], []))
        self.assertEqual(r, {"publicados": 0, "falhas": 0, "ignorados": 0})


class FalsoHttp:
    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.chamadas = []

    def __call__(self, metodo, url, corpo, cabecalhos):
        self.chamadas.append((metodo, url, corpo, cabecalhos))
        return self.respostas.pop(0)


class TestDiscord(unittest.TestCase):
    def test_enviar_nunca_notifica_ninguem(self):
        http = FalsoHttp([(200, "{}")])
        avisos.Discord("tok", http=http).enviar("PT", "oi @everyone")
        metodo, url, corpo, cab = http.chamadas[0]
        self.assertEqual(metodo, "POST")
        self.assertTrue(url.endswith("/channels/PT/messages"))
        self.assertEqual(corpo["allowed_mentions"], {"parse": []})
        self.assertEqual(corpo["content"], "oi @everyone")
        self.assertEqual(cab["Authorization"], "Bot tok")

    def test_reagir_codifica_o_emoji_na_url(self):
        http = FalsoHttp([(204, "")])
        avisos.Discord("tok", http=http).reagir("AV", "9", "✅")
        metodo, url, _, _ = http.chamadas[0]
        self.assertEqual(metodo, "PUT")
        self.assertTrue(url.endswith("/channels/AV/messages/9/reactions/%E2%9C%85/@me"))

    def test_429_espera_retry_after_e_tenta_uma_vez_de_novo(self):
        http = FalsoHttp([(429, '{"retry_after": 0.5}'), (200, "[]")])
        esperas = []
        api = avisos.Discord("tok", http=http, dormir=esperas.append)
        self.assertEqual(api.listar("AV"), [])
        self.assertEqual(esperas, [0.5])
        self.assertEqual(len(http.chamadas), 2)

    def test_erro_http_levanta_erro_discord(self):
        http = FalsoHttp([(403, "{}")])
        with self.assertRaises(avisos.ErroDiscord):
            avisos.Discord("tok", http=http).enviar("PT", "oi")

    def test_queda_de_conexao_vira_erro_discord(self):
        def http(*a):
            raise OSError("sem rede")
        with self.assertRaises(avisos.ErroDiscord):
            avisos.Discord("tok", http=http).enviar("PT", "oi")

    def test_cargos_do_membro_devolve_ids(self):
        http = FalsoHttp([(200, '{"roles": ["1", "2"]}')])
        self.assertEqual(avisos.Discord("tok", http=http).cargos_do_membro("G", "U"),
                         ["1", "2"])


class TestResolvedores(unittest.TestCase):
    def test_cargos_por_nome_devolve_ids_dos_nomes_pedidos(self):
        http = FalsoHttp([(200, '[{"id": "1", "name": "GM"}, {"id": "2", "name": "Player"}]')])
        ids = avisos.Discord("tok", http=http).cargos_por_nome("G", ["GM"])
        self.assertEqual(ids, {"1"})
        self.assertTrue(http.chamadas[0][1].endswith("/guilds/G/roles"))

    def test_dono_devolve_owner_id(self):
        http = FalsoHttp([(200, '{"owner_id": "77"}')])
        self.assertEqual(avisos.Discord("tok", http=http).dono("G"), "77")

    def test_meu_id_devolve_id_do_bot(self):
        http = FalsoHttp([(200, '{"id": "55"}')])
        self.assertEqual(avisos.Discord("tok", http=http).meu_id(), "55")


ENV = {"DISCORD_BOT_TOKEN": "t", "DEEPL_API_KEY": "k", "GUILD_ID": "G",
       "CANAL_AVISOS": "AV", "CANAL_PT": "PT", "CANAL_EN": "EN", "CANAL_ES": "ES",
       "STAFF_CARGOS": "GM"}


class ApiMain(FalsoDiscord):
    def meu_id(self):
        return "bot"

    def cargos_por_nome(self, guild, nomes):
        self.nomes = (guild, list(nomes))
        return {"GM"}

    def dono(self, guild):
        return "dono"


class TestMain(unittest.TestCase):
    def test_main_sem_variavel_obrigatoria_sai_com_codigo_1(self):
        self.assertEqual(avisos.main({}), 1)
        env = dict(ENV)
        del env["CANAL_ES"]
        self.assertEqual(avisos.main(env), 1)

    def test_main_resolve_staff_publica_e_imprime_so_contagens(self):
        api = ApiMain([msg("1", "Aviso secreto", autor="dono")])
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = avisos.main(ENV, api=api, traduzir_fn=traduz_fake)
        self.assertEqual(codigo, 0)
        self.assertEqual(api.nomes, ("G", ["GM"]))
        self.assertEqual(len(api.enviados), 3)
        self.assertEqual(saida.getvalue().strip(), "publicados=1 falhas=0 ignorados=0")
        self.assertNotIn("secreto", saida.getvalue())


if __name__ == "__main__":
    unittest.main()
