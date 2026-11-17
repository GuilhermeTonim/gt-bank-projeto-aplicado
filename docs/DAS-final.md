# Documento de Arquitetura de Software final

GT Bank — prova de conceito de atualização cadastral resiliente

## Objetivo e recorte

O projeto estuda como manter um resultado confiável quando a atualização de endereço depende de um fornecedor e de um legado. A API registra a intenção antes de chamar as integrações, evita outro efeito por reenvio e mantém PENDING quando não há confirmação suficiente. Uma recuperação explícita consulta o legado antes de decidir sobre a reaplicação. O contrato público continua versionado em v1.

O resultado é uma arquitetura documentada e uma PoC local. Os serviços usam dados sintéticos, HTTP em 127.0.0.1 e SQLite. Não há conexão bancária, interface de aplicativo, autenticação de produção, TLS, implantação em nuvem ou promessa de exactly-once distribuído.

## Visão dos componentes

```mermaid
flowchart LR
 C[Consumidor sintético] -->|POST, GET e recover /v1| A[API cadastral]
 A --> D[(SQLite: intenção, estado e concessão)]
 A --> P[Política de integração]
 P -->|validação segura| F[Fornecedor simulado]
 P --> V[LegacyAdapter v1 ou v2]
 V --> L[Legado simulado]
 L --> E[(SQLite: efeito por operation_id)]
 A -. ID comum, sem endereço .-> J[Eventos JSONL]
 F -. ID comum .-> J
 L -. ID comum .-> J
```

| Elemento | Responsabilidade e implementação |
|---|---|
| API cadastral | gtbank.py: contrato, reserva idempotente, coordenação, consulta e recuperação |
| Pedidos SQLite | Chave única por cliente, hash, payload sintético, resposta, owner e lease_until |
| Política de integração | resilience.py: timeout e tentativas configuráveis somente em operações seguras |
| Adaptador do legado | resilience.py: rotas, nomes de campos e confirmação nas versões 1 e 2 |
| Fornecedor simulado | Validação sem efeito cadastral e falhas controladas nas fixtures |
| Legado simulado | Chave primária por operation_id e transação para manter um efeito por intenção |
| Registro operacional | Esquema fechado service, event, correlation_id, attempt e outcome |
| Automação | campaign_sprint3.py: cinco cenários, dez repetições isoladas, critérios e coleta |

## Fluxo e estados

1. POST `/v1/customers/{customer_id}/address-requests` valida JSON e Idempotency-Key, calcula o hash e reserva PROCESSING em transação SQLite antes das chamadas externas.
2. Mesma chave e conteúdo devolvem o pedido armazenado. Outro conteúdo com a mesma chave retorna 409. Outra chave representa outra intenção.
3. A validação chama o fornecedor. Endereço rejeitado gera 422/REJECTED. Falha ou resultado incerto gera 202/PENDING. Validação aceita permite uma chamada de escrita.
4. Só a confirmação do legado com o mesmo identificador permite 200/CONFIRMED. O GET devolve HTTP 200 para um pedido existente, inclusive pendente; o consumidor deve ler o campo state.
5. POST `/v1/customers/{customer_id}/address-requests/{request_id}/recover`, com `{}`, obtém uma concessão persistida. Outra execução não assume a mesma concessão ativa.
6. A consulta ao legado confirmada encerra a pendência sem escrita. Somente 404/operation_not_found permite validar e reaplicar o mesmo identificador. Consulta indisponível, identificador divergente ou outro 404 preservam PENDING.
7. O vencimento permite retomar uma concessão interrompida; a atualização final compara o proprietário para impedir sobrescrita tardia. Um registro antigo sem payload precisa de tratamento manual.

O contrato OpenAPI completo está em `contrato-api.json`. O comportamento da API não foi alterado na Sprint 3: a entrega acrescenta automação, análise e documentação sobre a implementação integrada na Sprint 2.

## Decisões e consequências

| Decisão | Motivo | Consequência ou limite |
|---|---|---|
| Python padrão e SQLite | Reproduzir a PoC sem dependências de aplicação | Servidor e armazenamento locais não constituem arquitetura operacional de produção |
| Reserva antes do efeito | Evitar nova intenção por reenvio e concorrência | Operações interrompidas precisam de reconciliação |
| Recuperação consulta antes de escrever | Distinguir falta de confirmação de falta de gravação | Dependência da consulta confiável ao legado; não há worker automático |
| Concessão persistida | Coordenar retomadas entre instâncias | Expiração e erros de rede exigem testes; não equivale a transação distribuída |
| Escrita com uma tentativa | Evitar reenvio cego de resultado incerto | Pedido pode permanecer pendente até recuperação explícita |
| Retry limitado em operações seguras | Tratar falhas transitórias sem multiplicar efeitos | Timeout por operação de rede não garante prazo absoluto em qualquer condição |
| Adaptador versionável | Conter a diferença representativa do legado | Testados dois formatos simulados; mudanças reais adicionais exigem nova avaliação |
| Eventos por ID, sem endereço | Localizar integração e estado sem copiar cadastro | PoC sem coletor central, auditoria de produção ou política real de retenção |
| Ambientes novos por repetição | Evitar que um teste herde sucesso de outro | Resultados limitados ao modelo de falha e à amostra acadêmica |

## Rastreabilidade e validação

R01–R03 foram validados na Sprint 1 e R04–R07 na Sprint 2, integrada pelo PR nº 2. R08 define os cinco roteiros em `cenarios-sprint3.md`; R09 executa e consolida a campanha; R10 reúne este DAS e a demonstração final. O backlog contém os links de cada cartão. Os DAS anteriores e as evidências históricas são preservados como registros da evolução.

`python3 scripts/check.py` executa as 10 regressões da Sprint 1, as 20 da Sprint 2, as demonstrações anteriores, os três testes do consolidador, a campanha de 50 execuções e a demonstração final de cinco cenários. Os resultados são registrados em artifacts/ci/<execução>, sem substituir evidencias/. Uma falha encerra o CI com código não zero.

## Execução e demonstração

Requer Python 3.10+ e permissão para abrir portas locais. Na raiz do projeto:

```sh
python3 scripts/check.py
python3 campaign_sprint3.py --output artifacts/campanha-nova
python3 demo_sprint3.py
```

O primeiro comando já inclui os outros em ambiente temporário. Execute os comandos individuais em uma cópia para manter a coleta anterior. A demonstração final usa uma repetição de H1–H5 e fica separada da campanha de cinquenta.

Para executar manualmente os três processos, use os comandos do DAS da Sprint 2. A API e o legado devem usar a mesma opção --legacy-version. Cada nova demonstração isolada deve usar diretório --data novo. Preserve os arquivos SQLite ao demonstrar a recuperação.

## Resultado e próximos passos

Os números observados pertencem aos arquivos campaign.json de cada coleta. O relatório acadêmico apresenta a campanha entregue, suas datas e os limites de interpretação. As hipóteses só são consideradas sustentadas dentro dos critérios do protocolo, sem transformar uma amostra determinística local em garantia de disponibilidade bancária.

Para uma evolução posterior: autenticação e autorização reais, proteção e retenção dos dados, limites operacionais, worker de recuperação com política auditável, armazenamento e observabilidade adequados ao ambiente, testes de carga e caos com contratos reais, revisão de segurança e recuperação de desastre. Essas ações não fazem parte da PoC entregue.
