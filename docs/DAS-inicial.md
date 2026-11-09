# Documento de Arquitetura de Software inicial

GT Bank • Sprint 1 • revisão de 08/11/2026

## Propósito e contexto

A solução recebe a atualização de endereço por uma API cadastral, valida o endereço em um fornecedor e solicita a gravação no legado, responsável pelo cadastro oficial. Nesta sprint, o foco é impedir que o reenvio de uma mesma solicitação cause outra alteração. Cliente, fornecedor e legado são representados por chamadas e serviços locais com dados sintéticos.

## Componentes e responsabilidades

| Componente | Responsabilidade | Execução |
|---|---|---|
| Consumidor sintético | Enviar pedido com chave e consultar resultado | curl ou testes |
| API cadastral | Validar contrato, reservar chave, coordenar chamadas e devolver estado | Python HTTP 8100 |
| Repositório de pedidos | Guardar chave por cliente, hash, identificador, estado e resposta | api.sqlite3 |
| Fornecedor simulado | Validar formato e rejeitar CEP sintético 00000000 | Python HTTP 8101 |
| Legado simulado | Registrar efeito por operation_id e expor contador de gravações | Python HTTP 8102, legacy.sqlite3 |

```mermaid
flowchart LR
 C[Consumidor sintético] -->|HTTP JSON e Idempotency-Key| A[API cadastral]
 A --> D[(SQLite de pedidos)]
 A -->|POST validate| F[Fornecedor simulado]
 A -->|POST changes| L[Legado simulado]
 L --> E[(SQLite de alterações)]
```

Há três processos independentes; os testes usam threads e servidores HTTP reais em portas efêmeras. Não existe infraestrutura externa. Os clientes HTTP são funções simples nesta sprint; o adaptador versionável será validado em R07.

## Fluxo e concorrência

1. API verifica o identificador sintético do cliente, a chave e o corpo.
2. Calcula SHA-256 do conteúdo normalizado por espaços nas extremidades e ordenação dos campos.
3. Abre uma transação BEGIN IMMEDIATE no SQLite. A restrição UNIQUE(customer,key) impede duas reservas para o mesmo cliente e chave, inclusive entre instâncias.
4. Reserva a solicitação como PROCESSING e confirma a transação antes de qualquer chamada externa.
5. Se já houver reserva, conteúdo diferente retorna 409. Conteúdo igual devolve o identificador e o estado atual, sem chamar fornecedor ou legado novamente.
6. Para uma nova reserva, consulta o fornecedor. Endereço rejeitado gera REJECTED e 422. Fornecedor indisponível mantém PENDING e 202.
7. Endereço válido segue para o legado com operation_id igual ao request_id. O legado também rejeita reutilização do identificador com outro conteúdo.
8. Só uma resposta válida do legado com o mesmo identificador e CONFIRMED permite confirmar ao consumidor. Falha ou resposta inesperada mantém PENDING.

## Estados

| Estado | Significado | Resposta ao POST |
|---|---|---|
| PROCESSING | Reserva persistida; chamada ainda em processamento ou interrompida | 202 |
| CONFIRMED | Legado confirmou o identificador da alteração | 200 |
| REJECTED | Fornecedor rejeitou o endereço sintético | 422 |
| PENDING | Resultado ainda não confirmado; requer reconciliação | 202 |

PROCESSING pode evoluir para CONFIRMED, REJECTED ou PENDING. Nesta versão, o reenvio de PENDING/PROCESSING devolve o estado sem novas chamadas. A recuperação desses estados será R04. GET existente retorna 200 com o estado no corpo; não se deve interpretar o status de transporte do GET como confirmação da alteração.

## Contratos

Contrato completo em `contrato-api.json`. POST `/v1/customers/{customer_id}/address-requests` exige Idempotency-Key e objeto address. GET `/v1/customers/{customer_id}/address-requests/{request_id}` permite consultar estado. Os campos são street, number, city, state e postal_code, todos strings; CEP tem oito dígitos e UF duas letras maiúsculas. Retornos 400 contrato inválido, 409 conflito de chave e 404 consulta inexistente. A chave tem de 1 a 128 caracteres alfanuméricos, sublinhado ou hífen; cliente, de 1 a 64. A resposta não expõe o endereço.

## Decisões e consequências

- ADR01: Python e SQLite reduzem a preparação e dispensam instalação de pacotes. A escolha favorece o experimento local; não representa decisão de tecnologia de produção.
- ADR02: reservar antes do efeito externo evita duplicação por reenvio, concorrência e reinício após resultado confirmado. A consequência é precisar reconciliar reservas interrompidas, em R04.
- ADR03: a chave é delimitada por cliente e associada a um hash. Mesmo conteúdo com chave nova representa outra intenção. O registro não expira no recorte atual.
- ADR04: não repetir automaticamente uma escrita incerta. Preserva o resultado oficial, mas mantém pendências até a recuperação da Sprint 2. Não se afirma garantia distribuída de exactly-once.
- ADR05: HTTP JSON e processos separados permitem observar falhas de transporte. Timeout fixo de 3 segundos é uma proteção inicial; política de limites/retries configuráveis será R05.
- ADR06: usar apenas dados sintéticos e não imprimir corpos HTTP. Correlação entre serviços sem expor endereço ainda será demonstrada em R06.

## Evidências e evolução

R01 é atendido por este DAS, o contrato e os diagramas. R02 pelos comandos de execução, três serviços, armazenamento e teste 01. R03 pelos testes 02 a 05: dez reenvios, conflito de conteúdo, dez chamadas concorrentes entre duas instâncias e reenvio após reinício. Testes 06 a 10 verificam entradas inválidas, rejeição, isolamento por cliente e pendência por indisponibilidade. Resultado em `../evidencias/testes-sprint1.json`.

Próxima sprint: R04 reconciliação/recuperação; R06 correlação; R07 adaptador e duas versões do legado; R05 limites e tentativas seguras. A Sprint 3 mantém R08–R10 e a campanha de 50 execuções. Os testes desta entrega não comprovam H2–H5.
