## Sprint 3

- R08: cinco cenários HTTP reproduzíveis, com critérios e ambiente novo por execução.
- R09: campanha H1–H5 × 10, respostas e eventos por repetição, CSV, análise de tempos e manifesto.
- R10: DAS final e demonstração separada de cinco cenários.
- CI: mantém 30 regressões, acrescenta testes do consolidador, campanha e demonstração final.
- Nenhuma alteração no contrato público ou no código funcional da API da Sprint 2.

# Sprint 2 — R04, R06, R07 e R05

- Pedidos preservam o payload sintético e podem ser reconciliados após reinício; consulta ao legado precede qualquer reaplicação.
- Concessão persistida limita recuperações simultâneas; eventos usam o identificador do pedido nos três serviços, sem endereço.
- Adaptadores traduzem duas versões do legado sem mudar o POST e o GET públicos existentes.
- Timeout, tentativas e intervalo configuráveis; escrita incerta não recebe retry automático.
- 20 testes novos, 10 regressões e demonstração reproduzível no CI. A campanha de 50 execuções segue na Sprint 3.

# Histórico

## Não lançado

- Configuração de CI com validação HTTP, artefatos por execução e fluxo de branches e PRs.
- Preservação das evidências acadêmicas durante a validação de desenvolvimento.

## 0.1.2 — 08/11/2026

Entrega v16: nova validação com três processos CLI, dez testes aprovados, capturas diretas no editor, matriz de aceite por requisito, retrospectiva revisada e procedimento único de reprodução. Código funcional de R01–R03 preservado.

## 0.1.1 — 08/11/2026

Entrega v15: evidências por tarefa, legendas e separação de execução e resultados.

## 0.1.0 — 08/11/2026

Implementação de R01–R03, testes HTTP e demonstração isolada.
