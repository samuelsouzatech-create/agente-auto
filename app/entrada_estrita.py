"""SE6, item 8 (decisão do Samuel e do analista, 10/12/2026): toda entrada das APIs do painel e do operador
recusa campo a mais (extra='forbid'). Campo desconhecido = 422, em vez de ser ignorado em silêncio (um campo
como "loja_id" no corpo nunca passa calado). Catraca: tests/test_se6_entradas.py."""
from pydantic import BaseModel, ConfigDict


class EntradaEstrita(BaseModel):
    model_config = ConfigDict(extra="forbid")
