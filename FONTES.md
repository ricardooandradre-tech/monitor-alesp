# Fontes e cobertura do Monitor ALESP

Fontes consultadas no Portal de Dados Abertos da ALESP. Os recursos XML abaixo são listados pelo portal como atualizados diariamente. A coleta valida HTTP, resposta não vazia e XML bem-formado; isso ainda não equivale a validar todos os campos de negócio.

| Conjunto | Recurso oficial |
|---|---|
| Proposituras | https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/proposituras.xml |
| Autores e apoiadores | https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/autores.xml |
| Deliberações nas comissões | https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/deliberacoes-comissoes.xml |
| Votações nas comissões | https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/votacoes-comissoes.xml |
| Tramitação | https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/tramitacao.xml |
| Reuniões de comissão | https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/reunioes-comissoes.xml |
| Pareceres | https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/proposituras-pareceres.xml |

## Limitações conhecidas

- O portal informou que, a partir de 16/10/2026, alguns recursos passaram a ser gerados por uma nova API e tiveram nomes de elementos alterados. Por isso, o coletor preserva o XML original e não assume um esquema antigo.
- O recurso oficial Proposituras foi confirmado no catálogo e incluído no coletor; sua coleta ainda precisa ser validada em uma execução do workflow.
- Votações nas comissões não são votações de plenário. O acompanhamento de plenário depende também da página oficial: https://www.al.sp.gov.br/alesp/votacoes-no-plenario/
- A página de votações do plenário ainda não foi integrada como fonte estruturada. Não haverá inferência de voto nominal.
- A coleta inicial guarda snapshots completos; a interpretação semântica e os alertas de alterações por proposição serão implementados após inspeção real dos esquemas.

## Referências

- https://ckan.al.sp.gov.br/group/processo-legislativo
- https://dadosabertos.al.sp.gov.br/group/processo-legislativo/dataset/proposituras
- https://ckan.al.sp.gov.br/group/processo-legislativo/dataset/tramitacao
- https://ckan.al.sp.gov.br/group/processo-legislativo/dataset/autores
- https://ckan.al.sp.gov.br/group/processo-legislativo/dataset/votacoes-nas-comissoes
- https://ckan.al.sp.gov.br/group/processo-legislativo/dataset/deliberacoes-nas-comissoes
- https://www.al.sp.gov.br/alesp/votacoes-no-plenario/
