# Monitor ALESP

Monitoramento automatizado da atividade legislativa da Assembleia Legislativa do Estado de São Paulo (ALESP), com entrega de alertas pelo Telegram.

## Escopo inicial

- Novas proposituras e autoria.
- Tramitação e alterações de status.
- Deliberações e votações em comissões.
- Votações em plenário, incluindo votos nominais quando publicados oficialmente.
- Resumos periódicos com links para as fontes oficiais.

## Princípios de integridade

- Priorizar dados e documentos oficiais da ALESP.
- Distinguir votação em comissão, votação em plenário, sanção e publicação da lei.
- Não inferir votos individuais quando a fonte não os disponibilizar.
- Registrar a origem e a data de coleta dos dados.
- Sinalizar falhas de coleta; ausência de dados não significa ausência de atividade legislativa.

## Fontes oficiais para validação

- [Portal de Dados Abertos da ALESP](https://dadosabertos.al.sp.gov.br/)
- [Processo legislativo](https://dadosabertos.al.sp.gov.br/group/processo-legislativo)
- [Votações em plenário](https://www.al.sp.gov.br/alesp/votacoes-no-plenario/)

## Estado do projeto

Estrutura inicial em implantação. Os endpoints e formatos de cada conjunto de dados precisam ser validados antes de ativar a coleta automatizada.

## Próximas etapas

1. Validar os conjuntos de dados e seus esquemas.
2. Implementar coleta independente por fonte, com histórico e verificação de integridade.
3. Testar a geração de relatórios.
4. Configurar o envio pelo Telegram usando segredos do GitHub Actions.
5. Ativar a rotina agendada após testes.
