"""
CRUD de estoque (Fase 3 - Bloco 5; caminho único de venda no P2; Registro no S4c).

Regra do P2: nenhuma função deste arquivo coloca um carro como 'vendido'.
A venda só acontece por app/vendas.py:registrar_venda. Um carro já vendido
também não volta para a oferta por aqui.

S4c: adicionar_carro e atualizar_carro exigem ator e vão para o Registro na
MESMA transação (cadastrar_carro e alterar_carro; alvo "carro:{id}").
atualizar_carro aceita 'esperado' (os valores que a tela mostrou): se o carro
mudou desde então, CarroMudou e nada é gravado. Salvar sem mudar nada não grava.
marcar_status não mudou (fora do S4c).

ES2 (Maratona 8): cada mudança de preço vai para precos_estoque (antes, depois, quando, quem) na MESMA
transação; a ficha completa (campos opcionais do ramo, segmentos/<ramo>/ficha.py) fica em estoque.ficha;
"vendido na loja" (balcão, sem conversa) põe o carro como indisponível com o motivo: NÃO é venda (a venda
com cliente continua só em registrar_venda, que grava 'vendido').
"""
import json
from banco import conectar

OPCOES_CAMBIO = ["Automático", "Manual"]
# 'vendido' não entra aqui de propósito: só registrar_venda grava 'vendido'.
OPCOES_STATUS = ["disponivel", "reservado", "indisponivel"]
VENDIDO = "vendido"
CAMPOS_DO_CARRO = ("marca", "modelo", "ano", "km", "cor", "cambio", "preco", "status", "fotos")

MENSAGEM_USE_VENDA = ("Para vender um carro, use \"Registrar venda\" na conversa do cliente. "
                      "Assim a venda, o resultado e o pós-venda ficam registrados juntos.")
MENSAGEM_JA_VENDIDO = "Este carro já foi vendido. A situação dele não muda por aqui."
MENSAGEM_STATUS_INVALIDO = "Situação inválida. Escolha Disponível, Reservado ou Indisponível."


class StatusInvalido(ValueError):
    """Situação que o estoque não aceita (ex.: 'vendido' fora do Registrar venda)."""


class CarroMudou(ValueError):
    """Outra pessoa mudou este carro enquanto a tela estava aberta (S4c)."""


class FotosInvalidas(ValueError):
    """Maratona Fotos: alguma foto não passou no preparo (o texto vem pronto para a loja)."""


def _preparar_fotos(loja_id, fotos) -> tuple[str, list]:
    """Maratona Fotos: TODA entrada de foto do estoque passa aqui (API, telas, importação).
    Endereço de foto desta loja vira a referência do depósito; link https é baixado e preparado.
    Devolve (texto para o banco, referências novas guardadas agora)."""
    from app import fotos as _fotos
    try:
        refs, novas = _fotos.normalizar(loja_id, _fotos.separar(fotos))
    except _fotos.FotoRecusada as erro:
        raise FotosInvalidas(str(erro)) from None
    return _fotos.juntar(refs), novas


def _apagar_fotos(loja_id, refs) -> None:
    from app import fotos as _fotos
    for ref in refs:
        try:
            _fotos.apagar(loja_id, ref)
        except Exception:                  # depósito fora do ar: a foto fica, nada mais quebra
            pass


def _validar_status(status):
    if status == VENDIDO:
        raise StatusInvalido(MENSAGEM_USE_VENDA)
    if status not in OPCOES_STATUS:
        raise StatusInvalido(MENSAGEM_STATUS_INVALIDO)


def _status_atual(cursor, carro_id, loja_id):
    cursor.execute("SELECT status FROM estoque WHERE id = ? AND loja_id = ?", (carro_id, loja_id))
    linha = cursor.fetchone()
    return linha["status"] if linha else None


def valores_do_carro(carro) -> dict:
    """Os campos editáveis do carro (fotos vazias viram "")."""
    return {c: ((carro[c] or "") if c == "fotos" else carro[c]) for c in CAMPOS_DO_CARRO}


def listar_estoque(loja_id, incluir_vendidos=True):
    """Lista os carros do estoque. Por padrão traz todos; se
    incluir_vendidos=False, traz só os que não estão vendidos."""
    conexao = conectar()
    cursor = conexao.cursor()
    if incluir_vendidos:
        cursor.execute("SELECT * FROM estoque WHERE loja_id = ? ORDER BY id ASC", (loja_id,))
    else:
        cursor.execute(
            "SELECT * FROM estoque WHERE loja_id = ? AND status != 'vendido' ORDER BY id ASC",
            (loja_id,))
    linhas = cursor.fetchall()
    conexao.close()
    return [dict(linha) for linha in linhas]


def buscar_carro(carro_id, loja_id):
    """Retorna um carro pelo id, ou None se não existir."""
    conexao = conectar()
    cursor = conexao.cursor()
    cursor.execute("SELECT * FROM estoque WHERE id = ? AND loja_id = ?", (carro_id, loja_id))
    linha = cursor.fetchone()
    conexao.close()
    return dict(linha) if linha else None


def adicionar_carro(marca, modelo, ano, km, cor, cambio, preco,
                    status="disponivel", fotos="", *, loja_id):
    """Cadastra um carro novo. Retorna o id gerado.
    Carro novo nunca nasce 'vendido' (regra do P2)."""
    _validar_status(status)
    from app.registro import conferir_ator, registrar   # aqui dentro: evita import circular
    conferir_ator(loja_id)
    texto_fotos, novas = _preparar_fotos(loja_id, fotos)
    valores = dict(zip(CAMPOS_DO_CARRO,
                       (marca, modelo, ano, km, cor, cambio, preco, status, texto_fotos)))
    conexao = conectar()
    try:
        novo_id = conexao.execute(
            "INSERT INTO estoque (loja_id, marca, modelo, ano, km, cor, cambio, preco, status, fotos) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (loja_id, *valores.values())).lastrowid
        _anotar_preco(conexao, loja_id, novo_id, None, preco)
        registrar("cadastrar_carro", loja_id, None, valores, conexao=conexao,
                  alvo=f"carro:{novo_id}")
        conexao.commit()
    except BaseException:
        _apagar_fotos(loja_id, novas)
        raise
    finally:
        conexao.close()
    return novo_id


def atualizar_carro(carro_id, marca, modelo, ano, km, cor, cambio, preco,
                    status, fotos="", *, loja_id, esperado=None):
    """Atualiza os campos editáveis de um carro existente.
    Carro já vendido: os dados (preço, fotos...) podem ser corrigidos, mas a
    situação continua 'vendido'. Nenhum carro vira 'vendido' por aqui."""
    from app.registro import conferir_ator, registrar   # aqui dentro: evita import circular
    conferir_ator(loja_id)
    texto_fotos, novas = _preparar_fotos(loja_id, fotos)
    saiu = []
    conexao = conectar()
    try:
        linha = conexao.execute(
            f"SELECT {', '.join(CAMPOS_DO_CARRO)} FROM estoque WHERE id = ? AND loja_id = ?",
            (carro_id, loja_id)).fetchone()
        if linha is None:
            _apagar_fotos(loja_id, novas)
            return "Carro não encontrado nesta loja."
        atual = valores_do_carro(linha)
        if atual["status"] == VENDIDO:
            if status != VENDIDO:
                raise StatusInvalido(MENSAGEM_JA_VENDIDO)
        else:
            _validar_status(status)
        if esperado is not None and any(atual[c] != esperado.get(c) for c in CAMPOS_DO_CARRO):
            raise CarroMudou("Outra pessoa mudou este carro enquanto você editava. "
                             "Nada foi gravado.")
        novos = dict(zip(CAMPOS_DO_CARRO,
                         (marca, modelo, ano, km, cor, cambio, preco, status, texto_fotos)))
        mudou = [c for c in CAMPOS_DO_CARRO if atual[c] != novos[c]]
        if not mudou:
            return "Carro atualizado."
        from app import fotos as _fotos
        ficam = set(_fotos.separar(texto_fotos))
        saiu = [r for r in _fotos.separar(atual["fotos"]) if r not in ficam]
        conexao.execute(
            "UPDATE estoque SET marca = ?, modelo = ?, ano = ?, km = ?, cor = ?, cambio = ?, "
            "preco = ?, status = ?, fotos = ? WHERE id = ? AND loja_id = ?",
            (*novos.values(), carro_id, loja_id))
        if "preco" in mudou:                                  # ES2: histórico de preço
            _anotar_preco(conexao, loja_id, carro_id, atual["preco"], novos["preco"])
        if "status" in mudou and status in ("disponivel", "reservado"):
            _limpar_balcao(conexao, loja_id, carro_id)        # voltou à venda: não é mais "vendido na loja"
        registrar("alterar_carro", loja_id, {c: atual[c] for c in mudou},
                  {**{c: novos[c] for c in mudou}, "carro": f"{marca} {modelo} {ano}"},
                  conexao=conexao, alvo=f"carro:{carro_id}")
        conexao.commit()
    except BaseException:
        _apagar_fotos(loja_id, novas)
        raise
    finally:
        conexao.close()
    _apagar_fotos(loja_id, saiu)          # fotos que saíram do carro saem do depósito
    return "Carro atualizado."


def marcar_status(carro_id, status, loja_id):
    """Muda só a situação: disponivel, reservado ou indisponivel.
    'vendido' é recusado: use registrar_venda (app/vendas.py)."""
    _validar_status(status)
    conexao = conectar()
    try:
        cursor = conexao.cursor()
        atual = _status_atual(cursor, carro_id, loja_id)
        if atual is None:
            return "Carro não encontrado nesta loja."
        if atual == VENDIDO:
            raise StatusInvalido(MENSAGEM_JA_VENDIDO)
        cursor.execute("UPDATE estoque SET status = ? WHERE id = ? AND loja_id = ?",
                       (status, carro_id, loja_id))
        if status in ("disponivel", "reservado"):
            _limpar_balcao(conexao, loja_id, carro_id)        # ES2
        conexao.commit()
    finally:
        conexao.close()
    return f"Status alterado para '{status}'."


# ------------------------------------------------------------ fotos do carro (Maratona Fotos, F2)
# Enviar (arquivo), adicionar por link, apagar e mudar a ordem. Tudo passa por atualizar_carro:
# o preparo, o Registro ("alterar_carro") e a limpeza do depósito ficam num lugar só.

class CarroNaoEncontrado(LookupError):
    """Carro (ou foto) que não existe NESTA loja."""


def _carro_para_fotos(carro_id, loja_id) -> dict:
    carro = buscar_carro(carro_id, loja_id)
    if carro is None:
        raise CarroNaoEncontrado("Não encontramos esse carro.")
    if carro["status"] == VENDIDO:
        raise StatusInvalido(MENSAGEM_JA_VENDIDO)
    return carro


def _regravar_fotos(carro: dict, refs: list, loja_id) -> None:
    from app import fotos as _fotos
    atualizar_carro(carro["id"], carro["marca"], carro["modelo"], carro["ano"], carro["km"], carro["cor"],
                    carro["cambio"], carro["preco"], carro["status"], _fotos.juntar(refs), loja_id=loja_id)


def _resumos_das_fotos(loja_id, refs) -> set:
    """As impressões digitais das fotos que o carro já tem (a que não abre fica de fora, sem quebrar)."""
    from app import deposito as _deposito
    from app import fotos as _fotos
    saida = set()
    for ref in refs:
        try:
            saida.add(_fotos.resumo(_fotos.ler(loja_id, ref)))
        except (_deposito.FotoNaoEncontrada, _deposito.FalhaNoDeposito, _deposito.DepositoMalConfigurado, OSError):
            continue
    return saida


def fotos_do_carro(carro_id, *, loja_id) -> list:
    from app import fotos as _fotos
    carro = buscar_carro(carro_id, loja_id)
    return _fotos.separar(carro["fotos"]) if carro else []


def voltar_fotos(carro_id, esperadas: list, voltar_para: list, *, loja_id) -> None:
    """Correções 1 (B1): o Desfazer do envio de fotos. Só volta se o carro ainda tem exatamente as fotos do envio."""
    from app import fotos as _fotos
    carro = _carro_para_fotos(carro_id, loja_id)
    if _fotos.separar(carro["fotos"]) != list(esperadas):
        raise CarroMudou("As fotos deste carro mudaram depois do envio.")
    _regravar_fotos(carro, list(voltar_para), loja_id)


def adicionar_fotos(carro_id, arquivos, *, loja_id) -> tuple[list, list]:
    """arquivos: [(nome, bytes)]. Cada um passa pelo preparo; os recusados não impedem os outros.
    Devolve (referências do carro na ordem, [(nome, mensagem)] recusados). Nenhum entrou: FotosInvalidas."""
    from app import fotos as _fotos
    carro = _carro_para_fotos(carro_id, loja_id)
    atuais = _fotos.separar(carro["fotos"])
    novas, recusadas = [], []
    vistas = _resumos_das_fotos(loja_id, atuais)       # Correções 1 (B1): a mesma foto não entra duas vezes
    for nome, dados in arquivos:
        if len(atuais) + len(novas) >= _fotos.MAX_FOTOS_POR_CARRO:
            recusadas.append((nome, _fotos.MSG_DEMAIS))
            continue
        try:
            pronta = _fotos.preparar(dados)
            marca = _fotos.resumo(pronta)
            if marca in vistas:
                recusadas.append((nome, _fotos.MSG_REPETIDA))
                continue
            novas.append(_fotos.guardar_preparada(loja_id, pronta))
            vistas.add(marca)
        except _fotos.FotoRecusada as erro:
            recusadas.append((nome, str(erro)))
    if not novas:
        raise FotosInvalidas(recusadas[0][1] if recusadas else _fotos.MSG_NAO_E_IMAGEM)
    try:
        _regravar_fotos(carro, atuais + novas, loja_id)
    except BaseException:
        _apagar_fotos(loja_id, novas)
        raise
    return atuais + novas, recusadas


def adicionar_foto_por_link(carro_id, link, *, loja_id) -> list:
    from app import fotos as _fotos
    carro = _carro_para_fotos(carro_id, loja_id)
    atuais = _fotos.separar(carro["fotos"])
    if len(atuais) >= _fotos.MAX_FOTOS_POR_CARRO:
        raise FotosInvalidas(_fotos.MSG_DEMAIS)
    if not str(link or "").strip().startswith("https://"):
        raise FotosInvalidas(_fotos.MSG_LINK)
    try:
        nova = _fotos.guardar_de_link(loja_id, str(link).strip())
    except _fotos.FotoRecusada as erro:
        raise FotosInvalidas(str(erro)) from None
    try:
        _regravar_fotos(carro, atuais + [nova], loja_id)
    except BaseException:
        _apagar_fotos(loja_id, [nova])
        raise
    return atuais + [nova]


def apagar_foto(carro_id, nome, *, loja_id) -> list:
    """Tira a foto do carro (e do depósito). Foto que não é deste carro: CarroNaoEncontrado."""
    from app import fotos as _fotos
    carro = _carro_para_fotos(carro_id, loja_id)
    atuais = _fotos.separar(carro["fotos"])
    alvo = _fotos.ref_de(loja_id, nome) if _fotos.NOME.match(str(nome or "")) else None
    if alvo not in atuais:
        raise CarroNaoEncontrado("Essa foto não é deste carro.")
    ficam = [r for r in atuais if r != alvo]
    _regravar_fotos(carro, ficam, loja_id)
    return ficam


MENSAGEM_ORDEM = "A lista de fotos não confere com as fotos do carro. Recarregue a página e tente de novo."


def ordenar_fotos(carro_id, enderecos, *, loja_id) -> list:
    """Mesmas fotos do carro, na ordem nova (endereços que o painel mostrou)."""
    from app import fotos as _fotos
    carro = _carro_para_fotos(carro_id, loja_id)
    atuais = _fotos.separar(carro["fotos"])
    nova = [_fotos.ref_do_endereco(loja_id, e) for e in (enderecos or [])]
    if None in nova or sorted(nova) != sorted(atuais) or len(set(nova)) != len(nova):
        raise FotosInvalidas(MENSAGEM_ORDEM)
    _regravar_fotos(carro, nova, loja_id)
    return nova


# ------------------------------------------------------------ ES2 (Maratona 8): preço, ficha e balcão

MOTIVO_MAX = 200
MENSAGEM_SEM_MOTIVO = "Diga o motivo (ex.: vendido no balcão para um cliente que veio direto à loja)."


class FichaInvalida(ValueError):
    """Campo da ficha que não passou na validação do ramo (erros por campo em .campos)."""

    def __init__(self, campos: dict):
        super().__init__("Confira os campos da ficha.")
        self.campos = campos


def _quem() -> str:
    from app.ator import exigir_ator
    try:
        return exigir_ator().pessoa[:80]
    except Exception:
        return "sistema"


def _anotar_preco(conexao, loja_id, carro_id, antes, depois) -> None:
    if depois is None:
        return
    conexao.execute("INSERT INTO precos_estoque (loja_id, veiculo_id, antes, depois, quem) VALUES (?, ?, ?, ?, ?)",
                    (loja_id, carro_id, None if antes is None else float(antes), float(depois), _quem()))


def _limpar_balcao(conexao, loja_id, carro_id) -> None:
    conexao.execute("UPDATE estoque SET vendido_na_loja_em = NULL, vendido_na_loja_motivo = NULL, "
                    "vendido_na_loja_por = NULL WHERE id = ? AND loja_id = ?", (carro_id, loja_id))


def historico_de_preco(carro_id, *, loja_id) -> list[dict]:
    """As mudanças de preço do carro, da mais nova para a mais velha (antes, depois, quando UTC, quem)."""
    conexao = conectar()
    try:
        linhas = conexao.execute(
            "SELECT antes, depois, quando, quem FROM precos_estoque WHERE loja_id = ? AND veiculo_id = ? "
            "ORDER BY id DESC", (loja_id, carro_id)).fetchall()
    finally:
        conexao.close()
    return [dict(l) for l in linhas]


def _modulo_da_ficha(loja_id):
    from app.segmentos import modulo_do_segmento, ramo_da_loja_id
    try:
        return modulo_do_segmento(ramo_da_loja_id(loja_id), "ficha")
    except Exception:
        return None


def ler_ficha(carro: dict, *, loja_id) -> dict:
    """A ficha do carro (todos os campos do ramo; vazio = None)."""
    modulo = _modulo_da_ficha(loja_id)
    if modulo is None:
        return {}
    try:
        guardada = json.loads(carro.get("ficha") or "{}")
    except ValueError:
        guardada = {}
    ficha = {nome: guardada.get(nome) for nome in modulo.NOMES}
    for coluna in getattr(modulo, "COLUNAS_PROPRIAS", ()):
        ficha[coluna] = carro.get(coluna)
    return ficha


def salvar_ficha(carro_id, dados: dict, *, loja_id) -> dict:
    """Grava a ficha (validada pelo ramo). Exige ator; vai para o Registro. Devolve a ficha gravada."""
    from app.registro import conferir_ator, registrar
    conferir_ator(loja_id)
    modulo = _modulo_da_ficha(loja_id)
    if modulo is None:
        raise FichaInvalida({"ficha": "Este ramo não tem ficha."})
    limpa, erros = modulo.validar(dados)
    if erros:
        raise FichaInvalida(erros)
    proprias = {c: limpa.pop(c) for c in getattr(modulo, "COLUNAS_PROPRIAS", ()) if c in limpa}
    conexao = conectar()
    try:
        atual = conexao.execute("SELECT * FROM estoque WHERE id = ? AND loja_id = ?", (carro_id, loja_id)).fetchone()
        if atual is None:
            raise CarroNaoEncontrado("Carro não encontrado nesta loja.")
        antes = ler_ficha(dict(atual), loja_id=loja_id)
        texto = json.dumps({k: v for k, v in limpa.items() if v is not None}, ensure_ascii=False)
        sets = ", ".join(["ficha = ?"] + [f"{c} = ?" for c in proprias])
        conexao.execute(f"UPDATE estoque SET {sets} WHERE id = ? AND loja_id = ?",
                        (texto if texto != "{}" else None, *proprias.values(), carro_id, loja_id))
        depois = {**limpa, **proprias}
        mudou = {k: v for k, v in depois.items() if antes.get(k) != v}
        if mudou:
            registrar("alterar_ficha", loja_id, {k: antes.get(k) for k in mudou}, mudou, conexao=conexao,
                      alvo=f"carro:{carro_id}")
        conexao.commit()
    finally:
        conexao.close()
    return depois


def vender_no_balcao(carro_id, motivo: str, *, loja_id) -> str:
    """"Vendido na loja" (balcão, sem conversa): o carro fica indisponível NA HORA (o assistente para de
    oferecer e as retomadas o tratam como vendido) e guarda motivo, quando e quem. NÃO é venda registrada:
    não entra em vendas nem no resultado (para isso: Registrar venda, na conversa do cliente)."""
    from app.registro import conferir_ator, registrar
    conferir_ator(loja_id)
    motivo = " ".join(str(motivo or "").split())
    if not motivo:
        raise StatusInvalido(MENSAGEM_SEM_MOTIVO)
    if len(motivo) > MOTIVO_MAX:
        raise StatusInvalido(f"Motivo: no máximo {MOTIVO_MAX} caracteres.")
    conexao = conectar()
    try:
        atual = conexao.execute("SELECT status, marca, modelo, ano FROM estoque WHERE id = ? AND loja_id = ?",
                                (carro_id, loja_id)).fetchone()
        if atual is None:
            raise CarroNaoEncontrado("Carro não encontrado nesta loja.")
        if atual["status"] == VENDIDO:
            raise StatusInvalido(MENSAGEM_JA_VENDIDO)
        conexao.execute("UPDATE estoque SET status = 'indisponivel', vendido_na_loja_em = agora_texto(), "
                        "vendido_na_loja_motivo = ?, vendido_na_loja_por = ? WHERE id = ? AND loja_id = ?",
                        (motivo, _quem(), carro_id, loja_id))
        registrar("vendido_na_loja", loja_id, {"status": atual["status"]},
                  {"status": "indisponivel", "motivo": motivo,
                   "carro": f"{atual['marca']} {atual['modelo']} {atual['ano']}"},
                  conexao=conexao, alvo=f"carro:{carro_id}")
        conexao.commit()
    finally:
        conexao.close()
    return "Marcado como vendido na loja."



def campos_da_ficha(*, loja_id) -> list[dict]:
    """Os campos da ficha do ramo da loja, para as telas: [{campo, rotulo, tipo, opcoes}] (vazio = sem ficha)."""
    modulo = _modulo_da_ficha(loja_id)
    if modulo is None:
        return []
    opcoes = getattr(modulo, "OPCOES", {})
    return [{"campo": c, "rotulo": r, "tipo": t, "opcoes": list(opcoes.get(c, ())) or None}
            for c, r, t in modulo.CAMPOS]


def vendido_na_loja(carro: dict) -> dict | None:
    """{motivo, quando (UTC), quem} se o carro saiu numa venda de balcão; senão None."""
    if not carro.get("vendido_na_loja_em"):
        return None
    return {"motivo": carro.get("vendido_na_loja_motivo") or "", "quando": carro["vendido_na_loja_em"],
            "quem": carro.get("vendido_na_loja_por") or ""}


def tem_ficha(carro: dict, *, loja_id) -> bool:
    """M10 OB5 (item 5): a loja preencheu ALGUM campo da ficha deste item? Sem ficha, o assistente não oferece
    "ficha técnica" (a ferramenta avisa; o prompt principal não muda)."""
    try:
        ficha = ler_ficha(dict(carro or {}), loja_id=loja_id)
    except Exception:
        return False
    return any(v not in (None, "") for v in (ficha or {}).values())
