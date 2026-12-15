# Base de conhecimento do SDR IPOG

O catálogo ativo em `produtos/` contém 127 cursos de pós-graduação e extensão,
com um único `curso_id` por curso. A versão foi reconciliada com a branch
`atualizacao-cursos-pdfs-originais` e com o schema `kb` do projeto SDR.

Os materiais anteriores da `main` foram preservados em `arquivo/2026-08/`.
Essa pasta não participa da ingestão nem do catálogo do agente. Políticas,
objeções e playbook continuam nas suas pastas; a ingestão vetorial deste
projeto inclui apenas cursos e institucional.

## Conteúdo e revisão

- Os textos de cursos vêm dos PDFs de projeto; o campo `aprovado_por` continua
  indicando a revisão comercial pendente quando essa aprovação não foi registrada.
- Não inventar IDs a partir da semelhança entre nomes. Cursos sem identificação
  confirmada ou com extração incompleta ficam fora do catálogo ativo.
- Preservar versões distintas de modalidade, carga horária e ementa. Power BI
  possui PDFs de 20 e de 32 horas, presenciais e ao vivo.
- Nunca incluir preço, desconto ou condição de pagamento sem a aprovação competente.
- Mudanças de conteúdo devem passar por Pull Request.

## Validação

```sh
pip install -r requirements-kb.txt
python -m unittest discover -s tests -v
python ingest.py --check
```

O GitHub Actions executa essas verificações em Pull Requests e na `main`.
O workflow antigo que gravava em `kb_chunks` foi substituído: essa tabela não
corresponde ao schema de produção. O CI não modifica o banco automaticamente.

## Sincronização com o Supabase

O importador converte os arquivos para o schema `kb.cursos` / `kb.chunks`,
preservando todas as modalidades e as cargas horárias distintas da ficha.
O modelo é `gemini-embedding-2`, com 768 dimensões e vetores normalizados,
conforme `orchestrator/sdr/embeddings.py` do projeto SDR.

Configure `DATABASE_URL`, `GEMINI_API_KEY`, `EMBEDDING_PROVIDER=gemini` e
`EMBEDDING_MODEL=gemini-embedding-2` no ambiente, sem gravar credenciais no Git.

```sh
python ingest.py --apply --backup kb-backup-antes-da-atualizacao.json
```

Todos os vetores são gerados e validados antes da transação que substitui o
índice ativo. Há proteção contra IDs duplicados, dimensões inválidas, mudanças
concorrentes no banco e alterações inesperadas na lista de cursos. O comando
preserva um backup local antes da escrita e não exclui cursos desconhecidos.
Adicionar ou retirar cursos exige reconciliação explícita do catálogo.

`fontes/originais.json` registra candidatos de correspondência com os PDFs.
A pontuação de similaridade é apoio à revisão; não confirma equivalência ou ID.

## Pendências de cobertura

A atualização mantém o catálogo confirmado de 127 cursos. Ela não equivale à
conversão de todos os PDFs da pasta de originais. Os históricos da branch de
origem registram cursos deixados de fora por extração insegura ou identificação
incompleta: 1208, 1067, 659, 842, 1366, 1317, 1398, 1305, 36,
1469, 1465, 1512, 1477 e 1547. Eles precisam de revisão específica antes de
serem ativados. Os 12 materiais de graduação permanecem fora do escopo.


Gestão Estratégica de Logística (ID 1146) foi incluído no catálogo ativo a partir
do PDF GELEAD: 360 horas, 12 módulos e EaD com estudo assíncrono e workshops de práticas ao vivo.
