# GT Bank

Projeto aplicado de Arquitetura de Software e Soluções. A base importada é a entrega Sprint 1 v16, com R01–R03 implementados. Consulte [o fluxo de desenvolvimento](docs/desenvolvimento.md), [o backlog](docs/backlog.md) e [o DAS](docs/DAS-inicial.md).

## Validação para desenvolvimento e PR

```sh
python3 scripts/check.py
```

O comando executa as demonstrações e os 30 testes HTTP (10 da Sprint 1 e 20 da Sprint 2), os três testes do consolidador, a campanha de 50 execuções e a demonstração final em uma cópia temporária. Os registros ficam em artifacts/ci, sem substituir as evidências acadêmicas da entrega importada. O GitHub Actions executa a mesma validação nos PRs e em main.

## Sprint 2

R04–R07 acrescentam recuperação explícita de pedidos persistidos, eventos correlacionados sem endereço, adaptadores para duas versões do legado e uma política configurável de espera e tentativas seguras. Consulte [o DAS da Sprint 2](docs/DAS-sprint2.md) para uso, critérios, decisões e limites. Os resultados novos são guardados em artifacts/ci/<execução>/sprint-2. R08–R10 são desenvolvidos na Sprint 3, com protocolo, campanha e DAS final.

## Sprint 3

Consulte [o DAS final](docs/DAS-final.md) e [o protocolo dos cenários](docs/cenarios-sprint3.md). Os resultados novos ficam em artifacts/ci/<execução>/sprint-3. A demonstração de cinco execuções fica em demonstracao-final e não é somada à campanha de cinquenta. A implementação preserva o comportamento público da Sprint 2.

## Base acadêmica preservada

As instruções abaixo descrevem a entrega original. Para o trabalho contínuo, prefira o comando scripts/check.py acima. Os comandos antigos de coleta escrevem em evidencias/ e devem ser usados em uma cópia, quando for necessário reproduzir aquela entrega.

# GT Bank Sprint 1

Prova de conceito de atualização de endereço. R01 arquitetura e contratos, R02 ambiente local e simuladores, R03 idempotência. Execução verificada em 08/11/2026 com Python 3.12.14. Requer Python 3.10 ou superior e apenas a biblioteca padrão.

## Executar

Abra três terminais nesta pasta e execute, um comando em cada terminal:

```sh
python3 gtbank.py provider
python3 gtbank.py legacy
python3 gtbank.py api
```

Os processos escutam somente em 127.0.0.1, nas portas 8101, 8102 e 8100. O diretório `data/` é criado automaticamente. Encerre com Ctrl+C. Reiniciar mantém os arquivos SQLite. Use `--data caminho-novo` nos três processos para uma demonstração isolada. Não apague bancos de uma execução em andamento.

## Demonstrar

```sh
curl -i http://127.0.0.1:8100/v1/customers/cliente-sintetico/address-requests \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: demonstracao-01' \
  -d '{"address":{"street":"Rua Sintetica","number":"100","city":"Cidade Teste","state":"MG","postal_code":"38400001"}}'
curl http://127.0.0.1:8102/metrics
```

Repita o POST com a mesma chave e conteúdo: o `request_id` permanece e `writes` continua 1 em um banco novo. Troque `number` por `200`, mantendo a chave: HTTP 409. Consulte o pedido com GET `/v1/customers/cliente-sintetico/address-requests/REQUEST_ID`.

## Validar

```sh
python3 test_sprint1.py
```

Os testes abrem suas próprias portas efêmeras e bancos temporários; não dependem dos três terminais e não modificam `data/`. Os resultados são gravados em `evidencias/testes-sprint1.json` e `.txt`. São 10 casos de teste, incluindo dez reenvios e dez chamadas concorrentes em duas instâncias. Não são as 50 execuções de H1–H5 da Sprint 3.

A demonstração isolada dos três processos também pode ser reproduzida com `python3 demo.py`. As respostas ficam em `evidencias/demonstracao-http.json`.

## Estrutura e rastreabilidade

- `gtbank.py`: API, simulador de fornecedor, simulador de legado e persistência.
- `test_sprint1.py`: testes HTTP integrados.
- `docs/DAS-inicial.md`: componentes, fluxos, estados, decisões e evolução planejada.
- `docs/contrato-api.json`: contrato OpenAPI 3.0.3.
- `evidencias/`: resultados reais e referência dos cartões do Trello.

## Limites desta entrega

A demonstração usa dados sintéticos. Não há autenticação/autorização de produção, TLS ou conexão com banco real. O identificador de cliente delimita a chave e a consulta, mas não autentica o chamador. O servidor da biblioteca padrão é usado apenas na PoC local.

Reserva PROCESSING e resultados ficam persistidos. Após queda durante uma operação, o pedido pode permanecer PROCESSING; indisponibilidade pode deixá-lo PENDING. O reenvio devolve esse estado sem repetir o efeito. Reconciliação com o legado e recuperação automática são R04 da Sprint 2. O timeout fixo de três segundos limita o experimento; política configurável de timeout/retry é R05 e não foi concluída. H4 e H5 também dependem da Sprint 2.

O banco de chaves não tem expiração nesta PoC. Cada nova alteração intencional exige chave nova. Conteúdo é comparado após remover espaços nas extremidades e ordenar os campos JSON. Não há normalização semântica de logradouro.


## Conferir a entrega v16

O relatório identifica o planejamento em P1, a execução em E1, E1b, E2 e E3 e os resultados em R1, R2 e R3. As capturas foram feitas diretamente no Visual Studio Code, com os arquivos e os registros reais abertos. Não há interface bancária nesta prova de conceito.

### Reprodução completa

1. Extraia o pacote e preserve os arquivos originais. Faça uma cópia da pasta `projeto` para reproduzir os experimentos, pois os registros locais serão substituídos.
2. Abra um terminal nessa cópia. Requer Python 3.10+ com biblioteca padrão e permissão para abrir portas HTTP locais. Em Linux sem base de fusos, instale a base de fusos do sistema; o registro usa America/Sao_Paulo.
3. Execute `python3 validar_entrega.py`. O procedimento inicia três processos de gtbank.py em portas temporárias, consulta a saúde, envia primeiro pedido/reenvio/conflito, consulta o contador do legado, encerra os processos e executa os dez testes.
4. O processo deve terminar com código 0. Confira `ambiente-v16.json` (três respostas 200), `idempotencia-v16.json` (200, 200, 409, uma gravação), `testes-sprint1.json` (10 aprovados, zero falhas/erros) e `validacao-v16.json` (identificação dos arquivos conferidos).

A coleta desta entrega ocorreu em 08/11/2026, às 23h29, horário de Brasília. Identificadores, PIDs, portas e durações variam em uma nova execução. As imagens são capturas da coleta entregue e não são atualizadas automaticamente.

### Arquivos para avaliação

- `docs/DAS-inicial.md` e `docs/contrato-api.json`: arquitetura e contrato completos.
- `docs/arquitetura-sprint1.png`: diagrama final.
- `evidencias/R01-editor.png` e `R01-contrato-editor.png`: conferência dos arquivos no editor.
- `evidencias/R02-editor.png` e `R02-resultado-editor.png`: inicialização e disponibilidade.
- `evidencias/R03-editor.png` e `R03-testes-editor.png`: chamadas HTTP e saída dos testes.
- `evidencias/*.log`, `console-testes-v16.txt` e arquivos JSON: registros originais para conferência.
- `evidencias/trello-sprint1.png`: quadro com três cartões concluídos e sete no Backlog.

As evidências essenciais também estão incorporadas ao PDF e dispensam acesso ao quadro privado do Trello. O pacote inclui os artefatos completos; nenhum link localhost é necessário para a leitura do relatório. O arquivo SHA256SUMS.txt identifica a versão dos arquivos para comparar a integridade após a extração.
