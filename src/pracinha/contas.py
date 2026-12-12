"""Contas, sessões e dono dos documentos.

Senha guardada com PBKDF2-HMAC-SHA256 e sal próprio. Sessão é um token
opaco com validade — quem entra sem conta recebe um anônimo, que também é
sessão, só que sem e-mail. Vive em SQLite local (`ui/contas.db`).
"""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

DIAS_SESSAO = 30
DIAS_ANONIMO = 7
ITERACOES = 120_000


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _iso(momento: datetime) -> str:
    return momento.isoformat(timespec="seconds")


def _hash(senha: str, sal: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"),
                               sal.encode("utf-8"), ITERACOES).hex()


class Contas:
    def __init__(self, caminho: str | Path):
        self.caminho = Path(caminho)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.caminho, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._criar()

    def _criar(self) -> None:
        self.conn.executescript("""
        create table if not exists contas (
          id        text primary key,
          email     text unique not null,
          nome      text,
          sal       text not null,
          senha     text not null,
          criado_em text not null,
          orcid     text
        );
        create table if not exists sessoes (
          token     text primary key,
          conta_id  text,
          anon_id   text,
          criado_em text not null,
          visto_em  text not null
        );
        create index if not exists sessoes_conta_idx on sessoes (conta_id);
        create index if not exists sessoes_anon_idx on sessoes (anon_id);
        """)
        colunas = {r["name"] for r in
                   self.conn.execute("pragma table_info(contas)").fetchall()}
        if "orcid" not in colunas:
            self.conn.execute("alter table contas add column orcid text")
        self.conn.commit()

    # ------------------------------------------------------------ conta

    def criar(self, email: str, senha: str, nome: str = "",
              orcid_numero: str = "") -> dict:
        from . import orcid

        email = (email or "").strip().lower()
        if "@" not in email or "." not in email.split("@")[-1]:
            raise ValueError("e-mail inválido")
        if len(senha or "") < 6:
            raise ValueError("senha precisa de 6 caracteres ou mais")
        if not orcid.valido(orcid_numero):
            raise ValueError("ORCID obrigatório para criar conta — são 16 "
                             "dígitos e o último é conferido; veja o '?' ao "
                             "lado do campo se ainda não tem o seu")
        numero = orcid.normalizar(orcid_numero)
        sal = secrets.token_hex(16)
        conta_id = uuid.uuid4().hex[:12]
        try:
            self.conn.execute(
                "insert into contas (id, email, nome, sal, senha, criado_em, "
                "orcid) values (?, ?, ?, ?, ?, ?, ?)",
                (conta_id, email, (nome or "").strip() or email.split("@")[0],
                 sal, _hash(senha, sal), _iso(_agora()), numero))
            self.conn.commit()
        except sqlite3.IntegrityError:
            raise ValueError("este e-mail já tem conta")
        return self.obter(conta_id)

    def autenticar(self, email: str, senha: str) -> Optional[dict]:
        email = (email or "").strip().lower()
        linha = self.conn.execute("select * from contas where email = ?",
                                  (email,)).fetchone()
        if not linha:
            return None
        if not secrets.compare_digest(_hash(senha or "", linha["sal"]), linha["senha"]):
            return None
        return self._conta(linha)

    def obter(self, conta_id: str) -> Optional[dict]:
        linha = self.conn.execute("select * from contas where id = ?",
                                  (conta_id,)).fetchone()
        return self._conta(linha) if linha else None

    @staticmethod
    def _conta(linha) -> dict:
        return {"id": linha["id"], "email": linha["email"],
                "nome": linha["nome"], "criado_em": linha["criado_em"],
                "orcid": linha["orcid"] or ""}

    def definir_orcid(self, conta_id: str, numero: str) -> dict:
        from . import orcid

        if not orcid.valido(numero):
            raise ValueError("ORCID inválido — são 16 dígitos e o último é "
                             "conferido; copie do seu perfil em orcid.org")
        limpo = orcid.normalizar(numero)
        repetido = self.conn.execute(
            "select id from contas where orcid = ? and id != ?",
            (limpo, conta_id)).fetchone()
        if repetido:
            raise ValueError("este ORCID já está em outra conta")
        self.conn.execute("update contas set orcid = ? where id = ?",
                          (limpo, conta_id))
        self.conn.commit()
        return self.obter(conta_id)

    def trocar_senha(self, conta_id: str, atual: str, nova: str) -> bool:
        linha = self.conn.execute("select * from contas where id = ?",
                                  (conta_id,)).fetchone()
        if not linha or not secrets.compare_digest(
                _hash(atual or "", linha["sal"]), linha["senha"]):
            return False
        if len(nova or "") < 6:
            raise ValueError("senha precisa de 6 caracteres ou mais")
        sal = secrets.token_hex(16)
        self.conn.execute("update contas set sal = ?, senha = ? where id = ?",
                          (sal, _hash(nova, sal), conta_id))
        self.conn.commit()
        return True

    # ------------------------------------------------------------ sessão

    def abrir(self, conta_id: Optional[str] = None) -> dict:
        """Abre sessão nova: com conta, ou anônima quando não há conta."""
        token = secrets.token_urlsafe(32)
        anon_id = None if conta_id else uuid.uuid4().hex[:12]
        agora = _iso(_agora())
        self.conn.execute(
            "insert into sessoes (token, conta_id, anon_id, criado_em, visto_em) "
            "values (?, ?, ?, ?, ?)", (token, conta_id, anon_id, agora, agora))
        self.conn.commit()
        return {"token": token, "conta_id": conta_id, "anon_id": anon_id}

    def sessao(self, token: str) -> Optional[dict]:
        if not token:
            return None
        linha = self.conn.execute("select * from sessoes where token = ?",
                                  (token,)).fetchone()
        if not linha:
            return None
        criado = datetime.fromisoformat(linha["criado_em"])
        validade = DIAS_SESSAO if linha["conta_id"] else DIAS_ANONIMO
        if _agora() - criado > timedelta(days=validade):
            self.encerrar(token)
            return None
        self.conn.execute("update sessoes set visto_em = ? where token = ?",
                          (_iso(_agora()), token))
        self.conn.commit()
        return {"token": token, "conta_id": linha["conta_id"],
                "anon_id": linha["anon_id"]}

    def encerrar(self, token: str) -> None:
        self.conn.execute("delete from sessoes where token = ?", (token,))
        self.conn.commit()

    def trocar_sessao(self, token: str, conta_id: str) -> dict:
        """A sessão anônima vira sessão da conta, mantendo o mesmo token."""
        self.conn.execute("update sessoes set conta_id = ?, visto_em = ? "
                          "where token = ?",
                          (conta_id, _iso(_agora()), token))
        self.conn.commit()
        return self.sessao(token)

    # ------------------------------------------------------------ limpeza

    def limpar(self) -> dict:
        """Descarta sessões vencidas. Quem some daqui são os anônimos velhos."""
        limite_conta = _iso(_agora() - timedelta(days=DIAS_SESSAO))
        limite_anon = _iso(_agora() - timedelta(days=DIAS_ANONIMO))
        c = self.conn.execute(
            "delete from sessoes where conta_id is not null and criado_em < ?",
            (limite_conta,))
        a = self.conn.execute(
            "delete from sessoes where conta_id is null and criado_em < ?",
            (limite_anon,))
        self.conn.commit()
        return {"sessoes": c.rowcount, "anonimos": a.rowcount}

    def anonimos_vencidos(self) -> list[str]:
        """Ids anônimos cuja última sessão passou do prazo — para apagar os docs."""
        limite = _iso(_agora() - timedelta(days=DIAS_ANONIMO))
        linhas = self.conn.execute(
            "select distinct anon_id from sessoes where conta_id is null "
            "and anon_id is not null and visto_em < ?", (limite,)).fetchall()
        vivos = {r["anon_id"] for r in self.conn.execute(
            "select distinct anon_id from sessoes where conta_id is null "
            "and visto_em >= ?", (limite,)).fetchall()}
        return [r["anon_id"] for r in linhas if r["anon_id"] not in vivos]
