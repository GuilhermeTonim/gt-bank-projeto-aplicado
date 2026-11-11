# Documento de Arquitetura de Software da Sprint 2

GT Bank • R04, R06, R07 e R05 • evolução da base Sprint 1 v16

## Contexto e resultado

A Sprint 2 trata o caso em que o legado grava o endereço, mas a confirmação não chega à API. A operação permanece pendente até que a recuperação consulte o legado. Se a alteração já foi registrada, a API confirma o mesmo pedido sem repetir a escrita. Se a consulta falha ou apresenta resposta inesperada, a pendência é mantida. A demonstração utiliza HTTP real, SQLite e dados sintéticos em ambiente local.

O DAS inicial permanece como registro da Sprint 1. Este documento descreve as alterações implementadas na branch da Sprint 2; a integração à main depende da revisão e do merge do PR.

## Componentes e fluxo

```mermaid
flowchart LR
 C[Consumidor sintético] -->|Contrato público v1| A[API cadastral]
 A --> D[(Pedidos e concessões SQLite)]
 A --> P[Política de integração]
 P --> F[Fornecedor simulado]
 P --> V[Adaptador legado v1 ou v2]
 V --> L[Legado simulado]
 L --> E[(Alterações por operation_id)]
 A -. Eventos sem endereço .-> J[Logs JSONL]
 F -. Mesmo identificador .-> J
 L -. Mesmo identificador .-> J
```

1. O POST original persiste também o payload sintético antes das chamadas externas. O identificador continua sendo estável e delimitado pelo cliente.
2. A execução obtém uma concessão no SQLite, em transação BEGIN IMMEDIATE. Outra instância devolve o estado atual enquanto essa concessão estiver ativa.
3. A recuperação é solicitada por POST `/v1/customers/{customer_id}/address-requests/{request_id}/recover`, com corpo `{}`. É uma operação explícita da PoC; não existe worker automático nesta entrega.
4. A API consulta a operação no legado. Só HTTP 200 com o identificador esperado e estado confirmado encerra o pedido como CONFIRMED. Uma resposta 404 com `operation_not_found` permite validar o endereço e reaplicar o mesmo identificador. Outros retornos mantêm PENDING, sem escrita.
5. O legado mantém uma chave primária por operação e uma transação antes da gravação. A reaplicação com o mesmo conteúdo conserva um efeito. Não se afirma exactly-once entre sistemas distribuídos.
6. A atualização final verifica o proprietário da concessão. Uma execução antiga não sobrescreve o resultado de outra que tenha assumido a recuperação.

## R04 Persistência e recuperação

O armazenamento acrescenta payload, owner e lease_until sem remover as colunas existentes. Pedidos confirmados da versão anterior continuam consultáveis. Registros antigos interrompidos, sem payload persistido, não podem ter seu endereço reconstruído; permanecem pendentes para tratamento manual. Os dados usados nesta PoC são sintéticos e ficam nos arquivos locais; guardar dados bancários reais exigiria política própria de proteção e retenção.

Uma queda durante a execução deixa a concessão ativa até seu vencimento. Depois disso, uma nova recuperação pode assumir o pedido e consultar o legado. A duração da concessão considera duas operações seguras, uma escrita e margem de cinco segundos. Não há fila, agendamento periódico ou interface operacional nesta versão.

## R06 Correlação e registros

O request_id, gerado pela API, segue como X-Correlation-ID nas chamadas ao fornecedor e ao legado. A recuperação reutiliza esse identificador. Cada evento contém somente service, event, correlation_id, attempt e outcome. O logger não recebe corpo, endereço, cliente ou chave de idempotência. Os registros da demonstração HTTP são arquivos de evidência com dados sintéticos; não devem ser confundidos com o log operacional de esquema fechado.

## R07 Adaptador do legado

| Contrato interno canônico | Legado v1 | Legado v2 |
|---|---|---|
| Aplicar alteração | POST /changes | POST /v2/address-changes |
| Consultar operação | GET /operations/{id} | GET /v2/address-changes/{id} |
| Identificador | operation_id | id |
| Cliente e endereço | customer_id e address | client e location |
| Confirmação | state: CONFIRMED | status: applied |

A tradução fica em LegacyAdapter, em resilience.py. A escolha é feita por configuração; não há detecção automática de versão. O consumidor mantém o POST, o GET, o payload address e a resposta request_id/state da Sprint 1. A recuperação é uma rota pública adicional, igual para os dois adaptadores.

## R05 Limites e tentativas

| Configuração | Padrão | Faixa aceita |
|---|---|---|
| Timeout de rede por tentativa | 0,5 segundo | 0,01 a 10 segundos |
| Máximo de tentativas seguras | 3 | 1 a 5 |
| Intervalo entre tentativas | 0,05 segundo | 0 a 1 segundo |

Só a validação sem efeito e a consulta ao legado recebem tentativas adicionais, diante de falhas de transporte, resposta inválida ou HTTP 502/503/504. Outros códigos encerram aquela chamada. A escrita tem uma tentativa por execução; resposta perdida deixa o pedido pendente. Uma recuperação posterior sempre consulta o legado antes de decidir por uma reaplicação.

O timeout de urllib limita operações de rede e não constitui um prazo absoluto contra qualquer servidor que envie dados lentamente. Os testes medem o comportamento com atrasos controlados na fixture local. Esta entrega não estabelece SLA de produção.

## Executar e reproduzir

Validação completa e isolada: `python3 scripts/check.py`. O comando preserva as evidências históricas e gera contexto, saídas dos testes, demonstrações e logs em artifacts/ci/<execução>.

Para usar três processos locais, execute separadamente:

```sh
python3 gtbank.py provider --log data/provider.jsonl
python3 gtbank.py legacy --legacy-version 2 --log data/legacy.jsonl
python3 gtbank.py api --legacy-version 2 --timeout 0.5 --max-attempts 3 --backoff 0.05 --log data/api.jsonl
```

O `--legacy-version` deve coincidir na API e no simulador. Os três processos escutam apenas em 127.0.0.1. Use os comandos do README para criar um pedido e, quando houver uma pendência, envie `{}` à rota recover do mesmo cliente e request_id. O reenvio ao POST original continua devolvendo o estado armazenado, sem disparar a recuperação.

## Critérios e evidências

| Requisito | Verificação | Registro reproduzível |
|---|---|---|
| R04 | Perda da confirmação, reinício da API e recuperação com uma gravação; consulta indisponível não provoca reenvio | test_R04_* e R04-resultado.log |
| R06 | Mesmo identificador nos três serviços; ausência de endereço, cliente e chave no log operacional | test_R06_* e R06-eventos.jsonl |
| R07 | POST público confirma com legado v1 e v2; recuperação também funciona em v2 | test_R07_* e R07-resultado.log |
| R05 | Validação segura limitada a três tentativas; atraso controlado retorna pendência; escrita incerta tem uma tentativa | test_R05_* e R05-resultado.log |

São 20 testes novos e dez regressões da Sprint 1. As demonstrações preservam as respostas completas em demonstracao-sprint2.json. Esses testes sustentam os critérios de R04–R07 no recorte local; não substituem a campanha de 50 execuções de H1–H5 nem a consolidação final do DAS, previstas em R08–R10 na Sprint 3.
