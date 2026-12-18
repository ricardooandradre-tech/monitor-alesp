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

- `coletor.py`: coleta isolada dos recursos XML oficiais documentados em [FONTES.md](FONTES.md), valida HTTP e XML, guarda SHA-256 e relatório por execução.
- `.github/workflows/coleta.yml`: execução diária prevista para 08:30 de São Paulo e execução manual pelo GitHub Actions.
- Os snapshots XML ficam em `data/raw/` (não versionados); relatórios ficam em `data/reports/`.
- O envio Telegram usa os secrets `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID`.

## Configuração necessária do Telegram

No repositório, acesse **Settings → Secrets and variables → Actions → New repository secret** e crie:

1. `TELEGRAM_BOT_TOKEN`: token do bot criado no BotFather.
2. `TELEGRAM_CHAT_ID`: ID do chat ou grupo que receberá as mensagens.

Nunca coloque esses valores no código, no README ou em mensagens públicas. O coletor não envia mensagens quando os secrets estão ausentes.

## Limitações conhecidas

- A coleta técnica inicial ainda precisa ser executada no GitHub Actions para confirmar acesso e compatibilidade dos recursos em tempo real.
- O catálogo confirma o conjunto Proposituras, mas o endpoint direto ainda precisa ser validado e incluído.
- Votações nas comissões não substituem votações de plenário. A integração estruturada da página de plenário ainda está pendente.
- O coletor atual preserva os arquivos originais; ainda não classifica automaticamente cada alteração por proposição nem produz alertas individuais de votação.
- O portal informou mudanças nos nomes dos elementos XML a partir de 16/10/2026. Os dados são preservados sem presumir o esquema antigo.

## Fontes

Consulte [FONTES.md](FONTES.md) para a lista dos recursos confirmados e suas limitações.

- [Portal de Dados Abertos da ALESP](https://dadosabertos.al.sp.gov.br/)
- [Processo legislativo](https://dadosabertos.al.sp.gov.br/group/processo-legislativo)
- [Votações em plenário](https://www.al.sp.gov.br/alesp/votacoes-no-plenario/)

## Estado do projeto

Coletor e workflow publicados. **Automação e Telegram ainda não foram testados em execução real.** A ativação operacional depende da primeira execução e da configuração dos secrets do Telegram.
