# R08 Protocolo dos cinco cenários

O comando `python3 campaign_sprint3.py --output artifacts/campanha-nova` executa dez repetições de cada cenário. A pasta de saída deve ser nova. `--repetitions 1` é apenas um piloto e não substitui as 50 execuções. Cada execução inicia bancos SQLite vazios e serviços HTTP novos, usa dados sintéticos e guarda critérios, respostas, tempos e eventos antes de encerrar o ambiente.

| Cenário | Preparação e falha | Verificação esperada |
|---|---|---|
| H1 | Pedido novo, três reenvios sequenciais e quatro concorrentes em duas instâncias | Mesmo request_id e estado confirmado; uma chamada de escrita e uma alteração no legado |
| H2 | Legado grava e encerra conexão sem confirmação; servidor API é encerrado e reiniciado com o mesmo SQLite | 202/PENDING consultável após reinício; recuperação 200/CONFIRMED com mesmo ID, uma escrita e uma alteração |
| H3 | Fornecedor atrasa 150 ms com timeout de 80 ms; depois retorna 503; ao fim, volta a responder | Três tentativas por fase, 202/PENDING consultável, sem gravação durante a falha; no atraso controlado, resposta em menos de 1,5 s; recuperação após restabelecimento |
| H4 | Legado grava e perde a confirmação | Mesmo ID nos três serviços; evento legacy.write/unavailable localiza falha de transporte, request.result/PENDING informa estado; esquema de eventos sem endereço |
| H5 | Pedido no legado v1; reinício dos serviços API e legado com adaptador v2 e mesmos bancos | Mesmo POST, GET, corpo e campos públicos; ambos confirmados; reenvio v2 preserva ID; duas intenções diferentes produzem duas alterações |

Em H2, reinicia-se o servidor HTTP após a API registrar PENDING; não se afirma um desligamento abrupto do sistema operacional. H1 testa concorrência de reenvios depois da primeira confirmação; a disputa da reserva inicial e a recuperação concorrente também permanecem cobertas pelas regressões das Sprints 1 e 2.

A tolerância de 1,5 s em H3 é um critério da fixture local, não um SLA. O timeout limita operações de rede, sem prometer prazo absoluto para todo servidor lento. A duração total registrada inclui preparação dos serviços e as fases do cenário; não deve ser comparada diretamente à latência de um endpoint em produção.

## Registros e interpretação

- `Hx-NN/result.json`: preparação, critérios booleanos, respostas HTTP, resultado e duração da execução.
- `Hx-NN/events.jsonl`: eventos operacionais correlacionados dessa execução.
- `results.csv`: cinquenta linhas para análise por cenário e repetição.
- `campaign.json`: contagem, ambiente e mínimo/mediana/máximo por cenário.
- `summary.log`: resumo legível da mesma coleta.
- `SHA256SUMS.txt`: integridade dos arquivos coletados.

O consolidado rejeita uma repetição ausente ou duplicada. Toda asserção não atendida gera FAIL, preserva o erro e faz o processo terminar com código 1. Os três testes de `test_campaign_sprint3.py` conferem essa contabilização; não são contados como execuções da campanha. Os 30 testes anteriores também permanecem separados.

Dez repetições por cenário fornecem evidência do recorte acadêmico sob falhas controladas. Mesmo 50/50 resultados esperados não demonstram ausência de falhas em produção nem validam produtividade, satisfação de clientes ou redução real de chamados.
