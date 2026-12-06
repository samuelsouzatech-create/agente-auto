# Maratona 8 — Operação confiável e Estoque profissional

Começo: 06/12/2026. Pedido do Samuel e do analista, em cadeia: A (merge do raio-x) → OC1 (relógio e travas) → OC2
(backup, erros e monitor) → OC3 (campos, fila e custo) → ES1 (importar estoque) → ES2 (fotos em massa, vendido e
ficha) → bancada. Decisões registradas em `docs/decisoes_e_roteiro.md` (06/12/2026, Maratona 8).

Regras desta maratona: o Docker do Samuel (ensaio de implantação) não foi reconstruído, reiniciado nem parado; nenhuma
migração aplicada no banco de uso; os testes usam o banco `leo_teste` e a gaveta 15 do Redis; o `.env` não foi aberto;
Gemini só nos testes `-m api` do ES1 e na bancada final (teto US$ 0,80, parar em US$ 0,65).

Energia: script `C:\Users\Samuel\rascunhos\manter_acordado.ps1` pelo WMI (tela ligada), PID 21316; suspensão e
hibernação na tomada desligadas. Originais: suspender 15 min (900 s) e hibernar 3 h (10800 s), na tomada e na bateria.
Restaurar no fim.

---

## Parte A — Merge do raio-x

- `git merge --no-ff origin/raio-x-excelencia` na `main` (commit `418576f`): entram `docs/raio_x_excelencia.md`,
  `docs/mapa_do_sistema.md` e as decisões de 02/12 no registro.
