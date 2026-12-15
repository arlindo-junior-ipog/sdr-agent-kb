# Reconciliação da base — 15/12/2026

## Catálogo ativo

126 cursos de extensão e pós-graduação, com 126 IDs distintos, reconciliados
com a branch `atualizacao-cursos-pdfs-originais` e o projeto SDR que alimenta
o Supabase. Os 149 arquivos anteriores da `main` foram preservados em
`arquivo/2026-08/produtos/`, fora do catálogo ativo e da ingestão.

A troca do catálogo ativo elimina as colisões antigas de 38, 711, 842 e 1317
sem atribuir IDs por similaridade. Neuropsicologia usa 326 e Inovação Contábil
com IA usa 1421. Parentalidade (1227 no extrato) permanece no histórico: não
há material correspondente na pasta de originais avaliada.

Os cursos omitidos da branch por extração insegura ou identificação pendente
continuam fora do catálogo ativo. Isso inclui versões novas do curso de IA
associado a 1317 e Gestão de Obras; não são reintroduzidos usando o ID de
outro curso. A lista de pendências está no README.

## Conteúdo e metadados

- Liderança que Comunica: 40 horas, Híbrido e Método 4D, conforme o PDF.
- Power BI: 20 e 32 horas, em materiais presenciais e ao vivo; cada versão
  deve ser confirmada para a turma de interesse.
- O importador preserva múltiplas modalidades independentemente da ordem
  e mantém Híbrido como modalidade própria.
- A conversão mantém o filtro de conteúdo comercial do projeto SDR e registra
  os itens removidos no log. Nenhuma aprovação comercial foi inventada.
- O institucional já usado pelo projeto SDR foi preservado. Políticas,
  objeções e playbook da main foram mantidos em suas pastas.

## Busca e publicação

Modelo identificado no projeto SDR: Gemini `gemini-embedding-2`, 768 dimensões,
com os mesmos formatos de entrada usados pelo orquestrador. A amostra do índice
anterior não corresponde ao vetor gerado com essa configuração, portanto os
vetores devem ser regenerados integralmente.

A ingestão antiga que gravava em `kb_chunks` foi substituída por uma
sincronização compatível com `kb.cursos` e `kb.chunks`, com preparação completa,
validação dos vetores, backup e troca transacional. O workflow do GitHub valida
o catálogo; a escrita no banco exige o comando explícito `--apply`.

## Verificação

Seis testes cobrem modalidades em ambas as ordens, Híbrido, cargas distintas,
IDs duplicados, contexto dos trechos e vetores inválidos. A validação completa
converte 126 cursos sem rejeição. O snapshot contém 1.128 trechos, incluindo
o institucional, e deve ser conferido no banco após a aplicação.
