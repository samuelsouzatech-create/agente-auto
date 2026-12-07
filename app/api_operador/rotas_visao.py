"""Visão geral e lista de lojas do operador (OP1). Só leitura."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app import visao_operador
from app.api_operador.dependencias import operador_logado

router = APIRouter(tags=["Visão geral"])


@router.get("/visao-geral")
def visao_geral(sessao: dict = Depends(operador_logado)):
    return visao_operador.visao_geral()


@router.get("/lojas")
def lojas(sessao: dict = Depends(operador_logado)):
    return {"lojas": visao_operador.lojas_para_escolher()}
