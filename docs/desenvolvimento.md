# Desenvolvimento do GT Bank

O fluxo relaciona o cartão do Trello, a branch, os commits, o PR e a execução do CI. A main representa o código integrado. Cada implementação deve ter uma branch curta e um PR próprio.

## Rastreabilidade inicial

A importação preserva os arquivos do pacote Sprint 1 v16, inclusive as evidências históricas e o manifesto SHA256SUMS.txt. O commit inicial deve ser identificado como importação da entrega existente; ele não reconstrói commits nem datas de desenvolvimento passadas. O manifesto descreve aquela entrega, não as adições posteriores de infraestrutura.

## Ciclo de implementação

1. Selecione o requisito em docs/backlog.md e confira o cartão do Trello.
2. Atualize main a partir do remoto e crie codex/r04-recuperacao-pedidos, por exemplo.
3. Implemente o critério de aceite e mantenha DAS e contrato coerentes.
4. Execute python3 scripts/check.py. Os registros novos ficam em artifacts/ci, sem substituir evidencias/.
5. Faça commits com mensagens como feat(R04): recuperar pedidos pendentes ou fix(R03): corrigir conflito de chave.
6. Publique a branch e abra um PR para main, descrevendo problema, comportamento, requisito, validação e limitações.
7. Aguarde os checks do CI e revise o diff. Corrija falhas na mesma branch. O merge depende da aprovação do responsável pelo projeto.
8. Registre no Trello e no relatório o estado real da entrega. Um PR aberto com testes aprovados deve ser identificado como aguardando revisão e integração; somente depois do merge a alteração pertence à main.

## Validação automática

O GitHub Actions executa a validação nos PRs para main, nos pushes em main e manualmente. Há dois ambientes, Python 3.10 e 3.12. Cada job confere a sintaxe, lê o contrato OpenAPI, inicia três processos HTTP locais, verifica a demonstração e executa os 30 casos das Sprints 1 e 2, a demonstração de R04–R07, três testes do consolidador, a campanha de cinquenta execuções e a demonstração final. O procedimento não exige bibliotecas de terceiros.

Os registros de cada execução são publicados como artefatos do workflow por 14 dias. Evidências usadas em avaliação acadêmica devem ser preservadas em uma nova pasta da entrega, pois os artefatos do CI expiram. Uma falha de sintaxe, contrato ou experimento interrompe o job.

## Proteção de main

Após a primeira execução do workflow, configurar no GitHub uma regra para main que exija PR, resolução das conversas e os dois checks Validação (Python 3.10) e Validação (Python 3.12). Não exigir aprovação de outro usuário enquanto houver apenas um colaborador, para evitar bloquear o projeto. A disponibilidade e a aplicação dessa regra precisam ser verificadas na conta e no plano do repositório; o arquivo de workflow sozinho não bloqueia merges.

Na configuração atual deste repositório privado, o GitHub retornou HTTP 403 ao tentar aplicar a proteção: o recurso exige GitHub Pro ou um repositório público. O projeto permanece privado. Portanto, os checks do CI são executados e ficam visíveis no PR, mas sua aprovação ainda precisa ser conferida pelo responsável antes do merge; não há bloqueio automático aplicado à main.

Não haverá deploy de produção nesta etapa: a prova de conceito ainda é local. O CI entrega testes e registros verificáveis; publicação de uma aplicação será definida quando houver ambiente e escopo próprios.

## Fontes da configuração

- https://docs.github.com/en/actions/tutorials/build-and-test-code/python
- https://github.com/actions/checkout
- https://github.com/actions/setup-python
- https://github.com/actions/upload-artifact

As revisões das ações usadas no workflow foram consultadas nos repositórios oficiais e fixadas por SHA para que o comportamento não mude sem revisão do arquivo.
