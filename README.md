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

## Implementação atual

- `coletor.py`: coleta isolada dos 7 recursos XML oficiais documentados em [FONTES.md](FONTES.md), valida HTTP/XML, guarda SHA-256, registra metadados estruturais e extrai amostras de registros cuja data esteja na janela móvel dos últimos 3 dias (hoje e os 2 dias anteriores, no horário de São Paulo). Essa extração é diagnóstica; ainda não gera alertas legislativos individuais.
- `.github/workflows/coleta.yml`: execução diária às 08:30 de São Paulo, execução manual e execução automática após alterações no coletor/workflow. A frequência horária ainda não está ativada.
- Os snapshots XML ficam em `data/raw/` (não versionados); relatórios ficam em `data/reports/`.
- O envio Telegram usa os secrets `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID`.

## Configuração necessária do Telegram

No repositório, acesse **Settings → Secrets and variables → Actions → New repository secret** e crie:

1. `TELEGRAM_BOT_TOKEN`: token do bot criado no BotFather.
2. `TELEGRAM_CHAT_ID`: ID do chat ou grupo que receberá as mensagens.

Nunca coloque esses valores no código, no README ou em mensagens públicas. O coletor não envia mensagens quando os secrets estão ausentes.

## Limitações conhecidas

- A execução #8 confirmou a coleta das sete fontes (7/7) e validou a inspeção estrutural e a extração de amostras recentes. Isso não equivale a um sistema de alertas legislativos já validado.
- A extração recente usa janela móvel de três dias para absorver diferenças de atualização e fuso horário. Ainda é necessário validar os resultados reais, cruzar autores e reuniões, implementar deduplicação persistente e testar links por proposição.
- Votações nas comissões não substituem votações de plenário. A integração estruturada da página de plenário ainda está pendente.
- O coletor ainda não classifica eventos legislativos por proposição, não mantém histórico persistente de eventos já notificados e não produz alertas individuais de votação.
- O portal informou mudanças nos nomes dos elementos XML a partir de 16/10/2026. Os dados são preservados sem presumir o esquema antigo.

## Fontes

Consulte [FONTES.md](FONTES.md) para a lista dos recursos confirmados e suas limitações.

- [Portal de Dados Abertos da ALESP](https://dadosabertos.al.sp.gov.br/)
- [Processo legislativo](https://dadosabertos.al.sp.gov.br/group/processo-legislativo)
- [Votações em plenário](https://www.al.sp.gov.br/alesp/votacoes-no-plenario/)

## Estado do projeto

Coletor e workflow publicados. As sete fontes, a inspeção estrutural e a extração diagnóstica de registros recentes foram executadas com sucesso. Permanecem pendentes: validação dos eventos recentes, cruzamento com autoria e reunião, deduplicação persistente, links individuais confiáveis e alertas legislativos detalhados.
