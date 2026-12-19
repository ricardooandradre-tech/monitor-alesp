# Monitor ALESP

Monitoramento da atividade legislativa da Assembleia Legislativa do Estado de São Paulo (ALESP), com alertas pelo Telegram restritos a matérias relacionadas à capital paulista.

## Escopo dos alertas

O Telegram deve receber somente:

- **Pareceres relevantes:** pareceres registrados sobre proposições relacionadas à capital, identificadas por referência explícita ou vínculo documental.
- **Deliberações em comissão:** decisões registradas oficialmente em comissão sobre proposições relacionadas à capital.
- **Votações em comissão:** resultados e, quando publicados, votos nominais em comissão sobre proposições relacionadas à capital.

Não são enviados alertas individuais de novas proposituras, tramitações comuns ou reuniões sem registro de deliberação/votação. As proposituras são consultadas internamente para classificar e relacionar eventos, não para gerar notificações.

## Limites de cobertura e precisão

- **Discussão em plenário/comissão:** a coleta XML atual não comprova, por si só, que houve debate oral efetivo. Inclusão em pauta ou realização de reunião não será rotulada como “projeto discutido”.
- **Plenário:** a página oficial de votações do plenário ainda não está integrada como fonte estruturada. Portanto, os alertas atuais não representam todas as votações da ALESP e não devem ser interpretados como cobertura de plenário.
- **Comissões:** votação em comissão e deliberação em comissão são identificadas separadamente de votação em plenário.
- **Capital:** o filtro é conservador. Exige menção explícita à capital/equipamento nela localizado ou vínculo com proposição assim classificada. Registros sem vínculo confiável podem ficar de fora; ausência de alerta não prova ausência de atividade.
- **Parecer:** parecer favorável ou contrário não significa que o projeto foi aprovado ou rejeitado. A mensagem identifica o evento como parecer.
- **Homenagens:** quando identificadas, são classificadas separadamente de matérias com impacto direto.

## Implementação

- `coletor.py`: coleta e inspeciona sete recursos XML oficiais; cria eventos candidatos e aplica o filtro de escopo antes do envio.
- `.github/workflows/coleta.yml`: execução diária às 08:30 (horário de São Paulo), execução manual e execução após alterações no coletor/workflow.
- `data/raw/`: snapshots XML, não versionados.
- `data/reports/`: relatórios de execução.
- `data/state/notified_events.json`: chaves de eventos já notificados para evitar duplicidade.
- Telegram configurado por meio dos secrets `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID`.

## Fontes oficiais atualmente coletadas

Consulte [FONTES.md](FONTES.md) para a relação dos sete recursos XML. A página de [votações em plenário](https://www.al.sp.gov.br/alesp/votacoes-no-plenario/) permanece como fonte a integrar.

## Segurança

Nunca inclua tokens ou credenciais no código, README, relatórios ou mensagens. Se um token do bot tiver sido exposto, revogue-o no BotFather e atualize o secret do GitHub.


## Câmara Municipal de São Paulo

A integração municipal está em fase de validação técnica, separada do monitor da ALESP.

- `camara/coletor_camara.py`: coleta exploratória do SPLegis, incluindo pautas plenárias e dados de projetos com resultados de reuniões de comissão.
- `.github/workflows/coleta-camara.yml`: execução independente diária às 09:00 (horário de São Paulo), além de execução manual.
- `data/camara/reports/latest.json`: relatório da última coleta municipal.
- `data/camara/raw/`: snapshots XML das fontes consultadas.

**Importante:** nesta etapa, a coleta não envia mensagens ao Telegram. Os campos, datas e identificadores dos resultados precisam ser validados antes de habilitar alertas, para evitar anunciar como votação concluída uma simples inclusão em pauta ou tramitação.
