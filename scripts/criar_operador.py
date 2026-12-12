"""Cria o login de um OPERADOR para o painel novo (React) — Maratona 9, OP1, decisão D4.

Na raiz do projeto (ou dentro do Docker: docker compose exec api-operador python scripts/criar_operador.py ...):
  python scripts/criar_operador.py criar "Samuel" samuel@exemplo.com
  python scripts/criar_operador.py nova-senha samuel@exemplo.com
  python scripts/criar_operador.py listar           (nome e e-mail escondido; nunca a senha)

- A senha é GERADA aqui (forte, 20 caracteres), mostrada UMA vez na tela e nunca gravada em log nem em arquivo.
  Anote num lugar seguro. Perdeu? Rode "nova-senha" (as sessões abertas dessa pessoa caem na hora).
- Quem age (no Registro) é o OPERADOR_NOME do .env; sem ele, o nome do próprio operador criado.
"""
import os
import secrets
import string
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

TAMANHO_SENHA = 20
_LETRAS = string.ascii_letters + string.digits


def gerar_senha() -> str:
    """Senha aleatória forte (só letras e números, fácil de copiar)."""
    while True:
        senha = "".join(secrets.choice(_LETRAS) for _ in range(TAMANHO_SENHA))
        if any(c.isdigit() for c in senha) and any(c.isupper() for c in senha) and any(c.islower() for c in senha):
            return senha


def _quem_age(padrao: str) -> str:
    from app.identidade import SemNomeOperador, nome_do_operador
    try:
        return nome_do_operador()
    except SemNomeOperador:
        return padrao


def criar(nome: str, email: str, *, senha: str | None = None) -> tuple[int, str]:
    """Cria o operador (sem loja). Devolve (id, senha). A senha só existe na volta desta função."""
    from app.ator import como
    from app.autenticacao import criar_usuario_com_login
    senha = senha or gerar_senha()
    with como(_quem_age(nome), "operador", "painel"):
        novo = criar_usuario_com_login(None, nome, "operador", email, senha)
    return novo, senha


def nova_senha(email: str, *, senha: str | None = None) -> str:
    """Troca a senha de um operador e derruba as sessões dele no painel novo."""
    from banco import conectar
    from app import sessoes_operador
    from app.ator import como
    from app.autenticacao import DadosInvalidos, definir_senha, normalizar_email
    conexao = conectar()
    try:
        u = conexao.execute("SELECT id, nome, papel FROM usuarios WHERE email = ?",
                            (normalizar_email(email),)).fetchone()
    finally:
        conexao.close()
    if u is None or u["papel"] != "operador":
        raise DadosInvalidos("Não há operador com esse e-mail.")
    senha = senha or gerar_senha()
    with como(_quem_age(u["nome"]), "operador", "painel"):
        definir_senha(u["id"], senha)
    sessoes_operador.revogar_todas(u["id"])
    return senha


def email_escondido(email: str) -> str:
    """Correções 1 (B9): "samuel@exemplo.com" vira "s***@exemplo.com"."""
    usuario, _, dominio = (email or "").partition("@")
    return f"{usuario[:1]}***@{dominio}" if dominio else "***"


def listar() -> list[tuple[str, str, bool]]:
    """Os operadores: (nome, e-mail escondido, ativo). Nunca lê nem mostra senha."""
    from banco import conectar
    conexao = conectar()
    try:
        linhas = conexao.execute("SELECT nome, email, ativo FROM usuarios WHERE papel = 'operador' "
                                 "ORDER BY nome, id").fetchall()
    finally:
        conexao.close()
    return [(l["nome"], email_escondido(l["email"]), bool(l["ativo"])) for l in linhas]


def _mostrar(senha: str) -> None:
    print("Senha (aparece só agora; anote num lugar seguro):")
    print("    " + senha)


def main(argv=None) -> int:
    from app.autenticacao import DadosInvalidos
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if len(args) == 3 and args[0] == "criar":
            _, senha = criar(args[1], args[2])
            print(f"Operador criado: {args[1]} ({args[2]}). Entre no painel do operador (porta 8503).")
            _mostrar(senha)
            return 0
        if args == ["listar"]:
            operadores = listar()
            if not operadores:
                print("Nenhum operador cadastrado.")
            for nome, email, ativo in operadores:
                print(f"{nome} · {email}" + ("" if ativo else " · desativado"))
            return 0
        if len(args) == 2 and args[0] == "nova-senha":
            senha = nova_senha(args[1])
            print("Senha trocada. As sessões abertas dessa pessoa foram encerradas.")
            _mostrar(senha)
            return 0
    except DadosInvalidos as erro:
        print(f"Recusado: {erro}")
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    import banco as _banco                  # SE3: o script vê todas as lojas (modo sistema)
    _banco.declarar_sistema("scripts/criar_operador.py")
    raise SystemExit(main())
