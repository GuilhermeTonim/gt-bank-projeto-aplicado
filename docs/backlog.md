# Backlog e rastreabilidade

| Requisito | Sprint | Situação incremental | Critério central | Trello |
|---|---|---|---|---|
| R01 | 1 | Concluído | DAS e contratos | https://trello.com/c/SR7OiKrq |
| R02 | 1 | Concluído | API, armazenamento e simuladores executáveis | https://trello.com/c/6tHS9YZQ |
| R03 | 1 | Concluído | Reenvio sem novo efeito e conflito para outro conteúdo | https://trello.com/c/oPDiLl15 |
| R04 | 2 | Integrado à main pelo PR nº 2 | Registrar e recuperar pedidos incertos | https://trello.com/c/dFEQVsBO |
| R05 | 2 | Integrado à main pelo PR nº 2 | Limitar espera e tentativas seguras | https://trello.com/c/c0bkgAAI |
| R06 | 2 | Integrado à main pelo PR nº 2 | Correlacionar registros sem expor endereço | https://trello.com/c/uKe54cCj |
| R07 | 2 | Integrado à main pelo PR nº 2 | Isolar a integração e verificar duas versões do legado | https://trello.com/c/WCjHir0w |
| R08 | 3 | Implementado; validação e integração registradas no PR da Sprint 3 | Automatizar cinco cenários | https://trello.com/c/gF8TPuo9 |
| R09 | 3 | Implementado; validação e integração registradas no PR da Sprint 3 | Executar e analisar a campanha de 50 execuções | https://trello.com/c/9qhrp8VJ |
| R10 | 3 | Implementado; validação e integração registradas no PR da Sprint 3 | Consolidar o DAS e a demonstração | https://trello.com/c/wDzkUKBD |

A sequência planejada da Sprint 2 é R04, R06, R07 e R05. Os dez casos da Sprint 1 validam seu recorte e não substituem a campanha H1–H5 da Sprint 3.

Sprint 2: test_sprint2.py contém 20 testes de integração. demo_sprint2.py registra as chamadas HTTP e eventos de cada requisito em uma coleta isolada. Evidências históricas da Sprint 1 permanecem intactas.

Sprint 3: campaign_sprint3.py executa dez repetições de H1–H5 em ambientes novos; docs/cenarios-sprint3.md define os critérios; docs/DAS-final.md e demo_sprint3.py consolidam a entrega. As saídas ficam em artifacts/ci.
