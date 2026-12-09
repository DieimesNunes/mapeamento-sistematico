# Mapeamento Sistemático da Literatura — Chatbots no Ensino de Programação

Ferramentas Python de apoio à pesquisa sobre chatbots conversacionais, identificação de dificuldades de aprendizagem e feedback pedagógico no ensino de programação. Projeto de mestrado em Ciência da Computação da UTFPR.

O objetivo desta ferramenta é automatizar operações bibliográficas repetitivas, preservando a origem dos dados e produzindo registros de auditoria. A ferramenta não substitui as decisões científicas do pesquisador. As buscas atualmente processadas são exploratórias.

## Estrutura do projeto

```text
mapeamento-sistematico/
├── artigos/                       # PDFs locais (não versionados)
├── dados/
│   └── Chatbots.xlsx              # Exportação original do Google Planilhas
├── protocolo_extracao_v1.md        # Instrumento de extração pelo texto completo
├── prompts/
│   ├── triagem_v1.txt             # Prompt original
│   ├── triagem_v2.txt             # Regras de consistência CI/CE
│   ├── triagem_v3.txt             # Quatro critérios de inclusão
│   ├── triagem_v4.txt             # Critérios e escala Likert da execução no Codex
│   └── extracao_v1.txt            # Instruções de leitura e saída JSON por publicação
├── resultados/                    # Arquivos gerados (não versionados)
│   ├── openalex_completo/
│   │   └── registros_com_resumos.csv       # Base de entrada da V4
│   ├── triagem_codex_v4/
│   │   ├── lotes/                 # Diretórios 001 a 014
│   │   │   └── 008/               # Exemplo de lote
│   │   │       ├── entrada.jsonl
│   │   │       └── avaliacoes/    # Um <id_publicacao>.json por publicação avaliada
│   │   ├── manifesto.json
│   │   ├── prompt_utilizado.txt
│   │   ├── auditoria_triagem.jsonl
│   │   ├── observacoes_metadados.json
│   │   ├── relatorio_triagem.json
│   │   ├── triagem_v4.csv
│   │   └── avaliacao_humana.csv
│   ├── piloto_extracao_v1/        # individuais/PUBxxxxx.json e consolidado.csv do piloto
│   ├── extracao_completa_v1/
│   │   ├── individuais/           # JSONs dos quatro lotes em escala
│   │   └── lote_01/ … lote_04/    # manifesto.json, publicacoes.csv e relatorio.md por lote
│   ├── controle_extracao_v1/      # Validação técnica separada do piloto e da escala
│   │   ├── confirmacoes_bibliograficas.csv
│   │   ├── piloto/
│   │   └── escala/                # Inclui textos/PUBxxxxx/{texto.txt,metadados.json}
│   ├── consolidacao_extracao_v1/  # Uma pasta por execução, identificada em UTC
│   └── …                          # Saídas das etapas anteriores descritas abaixo
├── scripts/
│   ├── 01_consolidar.py
│   ├── 02_deduplicar.py
│   ├── 02b_recuperar_resumos.py    # Crossref
│   ├── 02c_recuperar_openalex.py  # OpenAlex
│   ├── 03_triagem.py              # Versão 1.4.0
│   ├── 04_extracao.py             # V1.1.0 — listagem, preparação e validação
│   ├── 05_consolidacao_extracao.py # V1.0.0 — consolidação técnica do piloto e da escala
│   ├── v4_avaliacoes.py           # Validação e gravação das respostas por publicação
│   └── v4_consolidar.py           # Conferência da auditoria e reconstrução do CSV V4
├── .gitignore
├── requirements.txt
└── README.md
```

As pastas de dados e resultados devem ser criadas localmente quando necessárias; o Git não armazena pastas vazias. O arquivo `.gitignore` impede a inclusão dos dados, PDFs, ambiente virtual e arquivos locais de credenciais. Não inserir chaves de API diretamente nos scripts. Preserve também uma cópia de segurança local dos resultados e manifestos, pois eles não são versionados pelo Git.

## 1. Instalação

Pré-requisitos: Git, Python 3.12 (versão usada no desenvolvimento) e acesso ao repositório. Execute os comandos a partir de uma pasta em que deseja armazenar o projeto. Se o projeto já estiver clonado, não é necessário cloná-lo novamente.

```bash
git clone https://github.com/DieimesNunes/mapeamento-sistematico.git
cd mapeamento-sistematico
```

### Linux / WSL (Bash)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
mkdir -p dados artigos resultados
```

### Windows (PowerShell)

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
New-Item -ItemType Directory -Force dados, artigos, resultados
```

Se a política do PowerShell impedir a ativação, é possível utilizar diretamente `.\.venv\Scripts\python.exe` no lugar de `python` em cada comando. Não é necessário alterar a política de segurança global. O script de triagem utiliza `fcntl` para bloqueio de arquivos; execute-o em Linux ou WSL, e não no Python nativo do Windows.

A consolidação utiliza OpenPyXL. A deduplicação e a recuperação Crossref utilizam a biblioteca padrão de Python. O arquivo `requirements.txt` registra as dependências do ambiente, incluindo os SDKs de Gemini, Groq e OpenAI.

## 2. Consolidação bibliográfica

**Entrada:** `dados/Chatbots.xlsx`, contendo as abas `SOL_Exploratoria_183`, `SOL_T1_48`, `CAPES_S4_718`, `IEEE_S6_491` e `ACM_S6_33`. As outras abas não são consolidadas. Preserve a planilha original e seus cabeçalhos; as correspondências estão explicitadas no código.

```bash
python scripts/01_consolidar.py
```

Para utilizar outro arquivo ou diretório:

```bash
python scripts/01_consolidar.py --entrada dados/Chatbots.xlsx --saida resultados
```

O script lê o Excel sem modificá-lo, padroniza campos bibliográficos e registra a fonte, a busca, a aba e a linha de origem. Linhas vazias são ignoradas. Resumos ausentes ou mensagens explícitas de ausência são identificados, mas não causam exclusão científica.

| Saída | Finalidade |
|---|---|
| `resultados/registros_consolidados.csv` | Registros padronizados, sem deduplicação |
| `resultados/relatorio_consolidacao.json` | Versão, data, SHA-256 da entrada, mapeamento dos campos e contagens |

## 3. Deduplicação

**Entrada:** CSV da consolidação.

```bash
python scripts/02_deduplicar.py
```

Com caminhos explícitos:

```bash
python scripts/02_deduplicar.py --entrada resultados/registros_consolidados.csv --saida resultados
```

Regras da versão 1.0.0:

- Agrupamento automático: DOI sintaticamente válido e título normalizado idênticos.
- Normalização do título: Unicode NFKC, casefold e tokenização por caracteres de palavra.
- Prioridade do representante: resumo disponível, depois completude dos metadados; em caso de empate, ordem de entrada.
- Títulos iguais com DOI diferentes ou ausentes e DOI iguais com títulos conflitantes são encaminhados para revisão, não descartados automaticamente.
- A origem de cada registro é preservada. Os identificadores de publicação dependem da ordem de entrada e devem ser utilizados com a versão correspondente da base.

| Saída em `resultados/` | Finalidade |
|---|---|
| `registros_deduplicados.csv` | Registros após agrupamento automático |
| `duplicatas_confirmadas.csv` | Agrupamentos automáticos e representantes |
| `duplicatas_para_revisao.csv` | Casos ambíguos para decisão humana |
| `mapa_origens.csv` | Relação dos registros originais com os identificadores de publicação |
| `relatorio_deduplicacao.json` | Regras, SHA-256 da entrada e contagens |

## 4. Recuperação de resumos — Crossref

A API pública da Crossref disponibiliza metadados depositados pelos editores, inclusive resumos quando disponíveis. Nem todo DOI possui resumo na Crossref. Esta etapa não realiza buscas por título sem DOI nem gera resumos com IA.

A versão inicial mantém todos os campos originais e acrescenta campos de recuperação separados. Apenas preenche `resumo_recuperado` quando DOI e título normalizado coincidem. Registra divergências, ausências e falhas sem excluir publicações. A correspondência automatizada não substitui a validação do resumo.

Teste inicial: consultar os primeiros 20 registros da fonte CAPES com resumo indisponível e DOI normalizado, na ordem da base. É um teste técnico, não uma amostra representativa. Substitua `seu-email@exemplo.com` por um endereço válido; ele é enviado à Crossref como contato, mas não gravado nos relatórios pelo script.

```bash
python scripts/02b_recuperar_resumos.py --email "seu-email@exemplo.com" --fonte CAPES --limite 20
```

A pausa padrão é de um segundo entre consultas, sem paralelismo. Em determinados erros de acesso ou limitação da API, as consultas são interrompidas e os resultados parciais são salvos. Se for necessário repetir, use uma nova pasta de saída para não sobrescrever o piloto.

```bash
python scripts/02b_recuperar_resumos.py --help
```

| Saída em `resultados/piloto_crossref/` | Finalidade |
|---|---|
| `registros_com_resumos.csv` | Base integral com campos adicionais de recuperação |
| `auditoria_crossref.jsonl` | DOI consultado, resposta bibliográfica relevante, resumo bruto e status por consulta |
| `relatorio_recuperacao.json` | Identificação da entrada, configuração e contagens |

Estados importantes: `RESUMO_ORIGINAL_PRESERVADO`, `RECUPERADO_NAO_VALIDADO`, `SEM_RESUMO_CROSSREF`, `REVISAR_TITULO`, `DIVERGENCIA_DOI`, `SEM_DOI`, `NAO_CONSULTADO` e erros de rede/HTTP. Falhas de recuperação não são decisões de elegibilidade.

O teste local com respostas simuladas verificou a preservação dos 1.454 registros e campos originais. Posteriormente, foram realizadas consultas reais à Crossref, com resultados mantidos na pasta `resultados/crossref_completo/`. Não publicar resumos ou dados de terceiros sem verificar as condições de compartilhamento.

Documentação: <https://www.crossref.org/documentation/retrieve-metadata/rest-api/> e <https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication>.

## 5. Registro da execução exploratória (01/12/2026)

Contagens anteriores à recuperação complementar de resumos:

| Busca | Registros de entrada | Resumos disponíveis não validados |
|---|---:|---:|
| SOL exploratória | 183 | 0 |
| SOL T1 | 48 | 47 |
| CAPES S4 | 718 | 0 |
| IEEE S6 | 491 | 489 |
| ACM S6 | 33 | 32 |
| Total | 1.473 | 568 |

- Após agrupamento automático: 1.454 registros; 19 redundantes agrupados.
- Seis grupos (12 registros) permanecem para revisão de duplicidade.
- Resumos disponíveis: 567; indisponíveis: 887, dos quais 856 possuem DOI normalizado.
- O mapa de origens preserva os 1.473 identificadores de entrada. A conferência dos CSVs confirmou um representante por publicação e nenhuma perda de resumo disponível nos agrupamentos.

Essas contagens correspondem à execução exploratória específica, não ao conjunto final de estudos primários. A deduplicação não procura títulos aproximadamente semelhantes nem comprova a equivalência entre versões diferentes. Os registros mantidos ainda precisam de seleção científica.

## 6. Recuperação complementar — OpenAlex

O script `02c_recuperar_openalex.py` complementa a recuperação Crossref, acrescentando campos de origem, status e resumo recuperado pelo OpenAlex, sem substituir os campos originais. Os campos `resumo_para_triagem` e `fonte_resumo_triagem` identificam o resumo destinado à triagem e sua procedência.

```bash
python scripts/02c_recuperar_openalex.py --help
```

Base preparada para triagem: `resultados/openalex_completo/registros_com_resumos.csv`.

| Indicador em 01/12/2026 | Quantidade |
|---|---:|
| Registros após deduplicação | 1.454 |
| Registros aptos para envio à API | 1.267 |
| Registros sem resumo utilizável | 187 |

A aptidão técnica para envio não implica confirmação da qualidade do resumo nem elegibilidade científica. Registros sem resumo permanecem na pesquisa para revisão humana.

## 7. Triagem assistida por LLM com o prompt V3

O script `03_triagem.py` (versão 1.4.0) oferece suporte a Gemini, Groq e OpenAI. Os pilotos e a preparação descritos nesta seção utilizam `prompts/triagem_v3.txt`. A seção 8 documenta a execução da V4 no Codex.

A arquitetura separa três responsabilidades:

- LLM: interpreta título e resumo e avalia independentemente quatro critérios de inclusão.
- Python: verifica a estrutura da resposta e a presença literal das evidências; calcula a classificação preliminar.
- Pesquisador: avalia e decide sobre a elegibilidade dos estudos.

### Critérios de inclusão e decisão preliminar

| Critério | Descrição |
|---|---|
| CI1 | Ensino e aprendizagem de programação |
| CI2 | Chatbots ou agentes com interação conversacional com estudantes |
| CI3 | Identificação de dificuldades de aprendizagem e/ou feedback pedagógico |
| CI4 | Estudos primários |

Cada critério pode receber `ATENDE`, `NAO_ATENDE` ou `INSUFICIENTE`. A ausência de informação não equivale automaticamente ao não atendimento. O Python atribui `NAO_ELEGIVEL` se algum critério for `NAO_ATENDE`; `POTENCIALMENTE_ELEGIVEL` se todos forem `ATENDE`; e `INCONCLUSIVO` nos demais casos válidos. Respostas inválidas são registradas para revisão, sem excluir estudos. A disponibilidade do texto completo é avaliada em etapa posterior.

### Funcionalidades

- Structured Outputs na API OpenAI, com esquema JSON estrito.
- Até cinco consultas simultâneas com OpenAI; processamento sequencial nos demais provedores.
- Registro de tokens, tempo de processamento e custos estimados da OpenAI.
- Orçamento acumulado estimado por pasta de saída; não constitui trava absoluta de faturamento.
- Manifestos, hashes, auditoria e retomada sem repetir automaticamente registros concluídos.
- Preservação dos registros sem resumo e das respostas que precisam de revisão.
- Nenhuma exclusão automática de estudos.

### Pilotos técnicos

| Modelo | Provedor | Script | Prompt | Consultas | Respostas aceitas pelo validador | Tokens |
|---|---|---|---|---:|---:|---:|
| GPT-OSS 120B | Groq | 1.2.0 | V3 | 20 | 17 (85%) | 45.984 |
| GPT-6 Luna | OpenAI | 1.3.0 | V3 | 20 | 18 (90%) | 39.920 |

O piloto GPT-6 Luna (`resultados/piloto_openai_luna_v1/`) registrou custo estimado de US$ 0,008792. Os pilotos são exploratórios, sem referência humana independente concluída. A taxa de aceitação pelo validador não mede acurácia científica. A comparação formal dos modelos será realizada posteriormente; os dados operacionais não demonstram superioridade científica de um modelo.

### Preparação local da triagem completa

```bash
python scripts/03_triagem.py \
  --entrada resultados/openalex_completo/registros_com_resumos.csv \
  --provedor openai \
  --modelo gpt-6-luna \
  --triagem-completa \
  --prompt prompts/triagem_v3.txt \
  --saida resultados/triagem_completa_luna_v1 \
  --limite 1454 \
  --paralelo 5 \
  --pausa 0 \
  --orcamento-usd 1.00
```

Sem `--executar` e `--autorizar-envio`, nenhuma consulta à API é realizada. No encerramento da preparação local em 01/12/2026, a execução integral via API ainda estava pendente. Havia 1.267 registros pendentes e 187 sem resumo utilizável, sem consumo de tokens nessa preparação.

Para futura execução, revisar o plano metodológico, a permissão de envio dos títulos e resumos, o orçamento e as cotas. Utilizar a variável de ambiente `OPENAI_API_KEY`, sem registrar a chave no código, nos logs ou no Git. A inclusão explícita de `--executar` e `--autorizar-envio` habilita consultas externas pagas. O modo de triagem completa permanece assistido, sem exclusão automática.

```bash
python scripts/03_triagem.py --help
```

### Arquivos gerados

| Arquivo | Finalidade |
|---|---|
| `triagem_llm.csv` | Critérios, classificação preliminar e status de cada registro |
| `avaliacao_humana.csv` | Registro separado para avaliação humana |
| `manifesto.json` | Configuração, identificação da entrada e rastreabilidade |
| `prompt_utilizado.txt` | Cópia do prompt da execução |
| `relatorio_triagem.json` | Contagens, status, tokens e, quando aplicável, custo estimado |
| `auditoria_triagem.jsonl` | Histórico das tentativas de consulta, quando realizadas |

## 8. Triagem V4 concluída em 03/12/2026

A triagem preliminar cobriu os **1.454 registros** da base após a recuperação de resumos. A avaliação foi realizada em sessões interativas do Codex com **GPT-6.2 Astra e esforço de raciocínio alto**, sem chamadas à API programática paga. O manifesto registra a configuração informada pelo pesquisador no início e a conferência do modelo e do esforço nos metadados de sessão durante a retomada.

### Critérios e regra de decisão

Cada publicação foi avaliada exclusivamente pelo título, por `resumo_para_triagem` e pelas palavras-chave disponíveis. O [prompt V4](prompts/triagem_v4.txt) pede uma nota independente, uma justificativa em português e um trecho literal no idioma da fonte para cada critério.

| Critério | O que se avalia |
|---|---|
| CI1 | Ensino e/ou aprendizagem de programação. |
| CI2 | Uso de chatbot ou agente com interação conversacional com estudantes e/ou professores em contexto educacional. É preciso identificar a interação para além da menção a uma LLM ou a feedback automatizado. |
| CI3 | Identificação de dificuldades de aprendizagem e/ou fornecimento de feedback pedagógico. Basta que uma das duas funções esteja presente. |
| CI4 | Investigação primária empírica que produz evidências originais, por exemplo, por entrevistas, observações, questionários ou experimentos. Para um estudo de ferramenta, é preciso identificar evidência de investigação empírica. |

A escala Likert tem sete pontos. **1** corresponde a “discordo totalmente”, **2** a “discordo”, **3** a “discordo parcialmente”, **4** a “neutro”, **5** a “concordo parcialmente”, **6** a “concordo” e **7** a “concordo totalmente”. Usa-se 4 quando o material é insuficiente para firmar uma posição. A justificativa descreve a lacuna e o código do critério fica registrado em `criterios_insuficientes`.

| Decisão preliminar ou status | Regra da V4 | Publicações |
|---|---|---:|
| `SELECIONADO` | Os quatro critérios receberam nota 6 ou 7. | 102 |
| `PROVAVELMENTE_EXCLUIDO` | Casos intermediários encaminhados à revisão. A menor nota é 4 ou 5. | 185 |
| `EXCLUIDO` | Pelo menos um critério recebeu nota de 1 a 3, sustentada por evidência de não atendimento. | 980 |
| `SEM_RESUMO_UTILIZAVEL` | Campo de resumo vazio ou com marcador de ausência previsto no manifesto. Notas e decisão ficam em branco. | 187 |

As três decisões somam **1.267 publicações avaliadas**. O consolidado inclui também os 187 registros sem resumo utilizável. O relatório final apresenta a distribuição das notas de cada critério.

### Lotes, auditoria e retomada

Os registros com resumo utilizável seguiram a ordem da base em **14 lotes**. O primeiro continha 20 publicações, os lotes 002 a 013 continham 100 cada e o último continha 47. A leitura foi subdividida em grupos de até dez publicações. O histórico do manifesto registra uma etapa com agentes do Codex trabalhando em paralelo, que acrescentou 328 avaliações às 919 já existentes. A retomada final preservou as 1.247 avaliações válidas e processou os 20 IDs pendentes do lote 008.

- [v4_avaliacoes.py](scripts/v4_avaliacoes.py) recebe o número do lote e um JSONL de respostas já produzidas no Codex. Confere os hashes do lote e do prompt, valida as quatro notas, a decisão, as justificativas e a presença literal das citações. Grava um JSON por publicação. Um bloqueio exclusivo coordena as gravações concorrentes. Na retomada, o script confere o hash dos arquivos já validados e recupera tentativas em aberto a partir da mesma resposta.
- `auditoria_triagem.jsonl` associa cada resposta original a um ID de publicação, lote, identificador de tentativa e data em UTC. O evento `VALIDADO` registra o SHA-256 do arquivo individual. O histórico também preserva uma tentativa rejeitada como `ERRO_VALIDACAO`.
- [v4_consolidar.py](scripts/v4_consolidar.py) reconcilia a base, as entradas dos lotes, as respostas aceitas na auditoria e os arquivos individuais. Confere a unicidade dos IDs, o desfecho das tentativas, a cobertura dos lotes e os hashes do histórico. Reconstrói o CSV na ordem das publicações avaliadas e acrescenta ao final os registros sem resumo utilizável.

O fechamento confirmou **5.068 evidências literais** (quatro por publicação avaliada), zero identificadores duplicados e zero divergências entre notas e decisões. Na conferência das últimas 20 publicações, as 80 citações também foram confrontadas com os campos indicados na base original e com as justificativas exportadas.

### Limitações e avaliação humana

A conferência técnica confirma que a citação existe no campo indicado e que a decisão segue as notas. A adequação da citação ao critério, a interpretação da nota e a elegibilidade científica exigem julgamento humano. O filtro de resumos aceita campos preenchidos que podem conter texto editorial ou fragmentos. As ocorrências identificadas estão em `observacoes_metadados.json`, inclusive um caso de divergência temática entre título e resumo. O relatório registra também seis pares com título normalizado idêntico para revisão.

O arquivo `avaliacao_humana.csv` reúne os metadados das **1.267 publicações avaliadas**, com os campos de avaliação humana em branco. A revisão humana independente continua pendente. A seção 9 apresenta a avaliação preliminar posterior pelo texto completo. Os 187 registros sem resumo permanecem no consolidado para apreciação do pesquisador. A obrigatoriedade de CI4, a exigência de concordância nos quatro critérios e o tratamento das notas intermediárias continuam sujeitos à confirmação com o orientador.

### Como reproduzir a consolidação

Use Python 3 em Linux ou WSL e execute os comandos na raiz do projeto. Os dois scripts usam a biblioteca padrão, incluindo `fcntl` para o bloqueio. Como os resultados são locais, restaure a base `resultados/openalex_completo/registros_com_resumos.csv` e a pasta arquivada `resultados/triagem_codex_v4/` nos caminhos da árvore acima. Preserve o prompt versionado, sua cópia utilizada, o manifesto com o histórico, a auditoria, as entradas e avaliações dos 14 lotes, as observações de metadados, o CSV consolidado e o relatório final. O script usa o CSV e o relatório arquivados para conferir os hashes do fechamento.

Para validar os arquivos existentes, execute o modo padrão. A saída esperada informa 1.267 avaliados, a lista de pendentes vazia e 187 sem resumo.

```bash
python3 scripts/v4_consolidar.py
```

Para reconstruir o CSV a partir das respostas preservadas e conferir o resultado byte a byte, escolha um nome de saída que ainda não exista. O comando `cmp` termina com código zero quando os arquivos são idênticos.

```bash
python3 scripts/v4_consolidar.py --exportar resultados/triagem_v4_reproduzida.csv
cmp resultados/triagem_codex_v4/triagem_v4.csv resultados/triagem_v4_reproduzida.csv
```

O SHA-256 do CSV desta execução é `85e7baf1accf62964b98ecadc5e3b1d06abfa6996f7577a8bc48a7dabc9387e7`. A opção `--finalizar` serve para gravar o CSV, o relatório e o manifesto quando todas as avaliações de uma execução em andamento já foram validadas. Para reproduzir a execução concluída, bastam a validação e a exportação acima.

Os scripts operam em arquivos locais e dispensam credenciais. O caminho absoluto `/tmp/triagem_reproduzida.csv` aparece apenas em um exemplo de uso de `--exportar`. Nos caminhos operacionais, os arquivos transitórios são criados na pasta de destino durante a gravação. A reprodução usa os artefatos preservados e dispensa arquivos temporários de sessões anteriores.

## 9. Extração V1 pelo texto completo

### Resultados preliminares em 09/12/2026

Dos **102 candidatos** selecionados na triagem V4, **87** tiveram o texto completo analisado. Os 15 restantes aguardam obtenção do texto. A tabela reúne o piloto e os quatro lotes em escala, contando cada publicação uma única vez. [Relatório da consolidação de 09/12/2026](resultados/consolidacao_extracao_v1/20261209T095129455285Z/relatorio_consolidacao.json)

| Indicador | Quantidade |
|---|---:|
| Candidatos da triagem V4 | 102 |
| Publicações analisadas pelo texto completo | 87 |
| Preliminarmente elegíveis | 68 (5 do piloto e 63 da escala) |
| Com elegibilidade incerta | 14 |
| Preliminarmente não elegíveis | 5 |
| Textos completos não obtidos | 15 |
| Páginas dos textos analisados | 1.076 |
| Registros de extração | 3.041 |
| Ocorrências de evidências nos critérios e nos achados | 5.509 |
| Pendências técnicas registradas na validação | 0 |

As três decisões de elegibilidade somam 87. Os 19 casos incertos ou preliminarmente não elegíveis têm avaliação de critérios e aguardam revisão antes da extração dos campos. Um trecho citado em mais de um critério ou achado conta uma vez por ocorrência. [Decisões e evidências por critério](resultados/consolidacao_extracao_v1/20261209T095129455285Z/elegibilidade_preliminar.csv)

**A avaliação científica humana está pendente.** A validação automatizada confere a estrutura, a consistência das notas com a decisão e a presença do trecho na página indicada. Cabe ao pesquisador julgar se o trecho, lido em contexto, sustenta o achado, resolver ambiguidades e decidir a inclusão definitiva. Os cinco artigos do piloto integram os totais com a marca `REVISAR_REUSO_PILOTO` e requerem revisão antes do reaproveitamento definitivo.

### Instrumentos e campos

O protocolo define a publicação como unidade bibliográfica e vincula **38 campos a cinco questões de pesquisa**. O prompt orienta a leitura de um artigo por vez, incluindo tabelas e figuras, e especifica como registrar evidências, ausências e incertezas. A elegibilidade é reavaliada com os critérios CI1–CI4 e a escala de 1 a 7 da seção 8, agora com evidência do texto completo. [Protocolo V1](protocolo_extracao_v1.md) · [Prompt de extração V1](prompts/extracao_v1.txt) · [Critérios V4](prompts/triagem_v4.txt)

| Questão | Campos do protocolo |
|---|---|
| QP1 — Características dos chatbots (8) | `nome_chatbot`, `arquitetura`, `tecnologias`, `modelo_linguagem`, `linguagem_programacao`, `interface_interacao`, `ambiente_utilizacao`, `artefatos_codigo` |
| QP2 — Identificação de dificuldades de aprendizagem (7) | `identifica_dificuldades`, `tipo_dificuldade`, `conceito_programacao`, `erro_observado`, `misconception`, `mecanismo_identificacao`, `dados_diagnostico` |
| QP3 — Feedback pedagógico (6) | `fornece_feedback`, `tipo_feedback`, `estrategia_pedagogica`, `momento_feedback`, `mecanismo_geracao`, `entrega_solucao` |
| QP4 — Personalização pelo contexto e histórico (6) | `personalizacao`, `contexto_atual`, `historico_sessao`, `historico_longitudinal`, `perfil_estudante`, `mecanismo_adaptacao` |
| QP5 — Avaliação e resultados educacionais (11) | `nivel_educacional`, `contexto_educacional`, `participantes`, `metodo_investigacao`, `grupo_comparacao`, `duracao_intervencao`, `instrumentos`, `metricas`, `resultados`, `dimensao_resultado`, `limitacoes` |

Um erro observado pode ser registrado sem atribuir ao estudante uma concepção equivocada. O uso do contexto atual, do histórico da sessão e do histórico entre sessões exige evidências próprias. Na QP5, a extração distingue aprendizagem, percepção de usabilidade e desempenho técnico.

### Registros, manifestos e retomada

Cada `individuais/PUBxxxxx.json` identifica a publicação e reúne bibliografia, proveniência, elegibilidade pelo texto completo (notas, justificativas e evidências de CI1–CI4), situação da extração, achados e pendências. O campo `elegibilidade_humana` permanece `PENDENTE`. Os casos preliminarmente elegíveis cobrem os 38 campos e podem ter vários achados para um mesmo campo quando variam as ferramentas, avaliações ou condições.

Cada achado tem identificador, QP, campo, valor, estado, observação e, quando pertinentes, vínculos a `id_chatbot` e `id_avaliacao`. Os estados previstos são `REPORTADO`, `NAO_EXPLICITO` (ausência afirmada pelo artigo), `NAO_REPORTADO`, `NAO_APLICAVEL` e `INCERTO`. As evidências registram o trecho literal no idioma original, a página do PDF contada a partir de 1, a página impressa quando disponível e a localização no texto, tabela ou figura.

Os manifestos fixam a composição de cada lote, as páginas, os hashes SHA-256 dos PDFs, dos textos preparados e dos instrumentos, além do modelo e do esforço de raciocínio. O procedimento sequencial documentado nos lotes 02 a 04 utilizou o agente principal do Codex com **GPT-6.2 Astra e raciocínio alto**. O agente consultou o texto preparado e, quando necessário, o PDF original. Salvou o JSON de cada publicação antes de passar à seguinte. O arquivo `publicacoes.csv` sintetiza as decisões por ID e `relatorio.md` registra resultados e questões para revisão. [Relatório do Lote 02](resultados/extracao_completa_v1/lote_02/relatorio.md) · [Manifesto do Lote 04](resultados/extracao_completa_v1/lote_04/manifesto.json)

Para retomar um lote, compare os IDs do manifesto com os JSONs individuais e confira os hashes das entradas e dos resultados já salvos. Processe apenas os IDs pendentes. Ao terminar, confira novamente os hashes dos resultados anteriores e valide o conjunto. A última retomada processou sete IDs e confirmou a preservação de 80 JSONs, incluindo os cinco do piloto. [Registro de preservação](resultados/extracao_completa_v1/lote_04/preservacao_retomada.json)

### Reprodução da preparação e da validação técnica

Execute os comandos na raiz do projeto, com o ambiente Python ativo e o executável `pdftotext` do Poppler no `PATH`. A preparação usa a base local `resultados/triagem_codex_v4/triagem_v4.csv`, os três instrumentos e os PDFs em `artigos/`, identificados como `PUBxxxxx.pdf`. Para reproduzir o fechamento, restaure também os JSONs individuais do piloto e da escala e o arquivo de confirmações bibliográficas vinculado aos hashes dos PDFs.

```bash
python scripts/04_extracao.py listar
python scripts/04_extracao.py preparar
```

- **`listar`** cruza os IDs selecionados na V4 com os PDFs locais e grava `lista_aquisicao.csv` com a situação de obtenção.
- **`preparar`** extrai o texto por página e grava `texto.txt` e `metadados.json` em `escala/textos/PUBxxxxx/`. O metadado inclui hashes e páginas sem texto. A opção `--limite 20` limita a preparação a 20 PDFs novos por execução. O script pula os IDs com JSON individual, preserva o piloto e reutiliza preparações cujos hashes conferem. Mudanças nas entradas são sinalizadas para revisão.

Para conferir os resultados individuais arquivados, execute as duas validações locais. Os comandos regeneram os arquivos técnicos em `resultados/controle_extracao_v1/piloto/` e `escala/`.

```bash
python scripts/04_extracao.py validar --piloto
python scripts/04_extracao.py validar
```

**`validar`** confere identidade bibliográfica, hashes, IDs, notas, cobertura dos campos, estados e literalidade das evidências na página indicada. A V1.1.0 aceita confirmações bibliográficas manuais vinculadas ao PDF para divergências de identificação e registra seu uso em `auditoria_bibliografica.json`. Cada validação gera `controle.csv` por publicação, `consolidado_tecnico.csv` por achado, `QP1.csv` a `QP5.csv` e `relatorio_tecnico.json` com contagens e pendências. [Script de extração V1.1.0](scripts/04_extracao.py)

### Consolidação do piloto e dos quatro lotes

Para reproduzir a consolidação a partir dos JSONs preservados, basta executar o comando abaixo. O script V1.0.0 já chama as duas validações antes de reunir os resultados. Reconcilia os controles e achados com os JSONs por identificador, verifica os hashes e a proveniência e incorpora o piloto uma única vez. Cada execução grava uma nova pasta em `resultados/consolidacao_extracao_v1/<instante_UTC>/`. [Script de consolidação V1.0.0](scripts/05_consolidacao_extracao.py)

```bash
python scripts/05_consolidacao_extracao.py
```

| Arquivo da consolidação | Unidade e conteúdo |
|---|---|
| `controle_consolidado.csv` | Uma linha por candidato, com situação, origem, condição de reuso e decisão humana pendente. |
| `elegibilidade_preliminar.csv` | Uma linha por critério e publicação analisada, com nota, justificativa, evidências e decisão preliminar. |
| `consolidado_preliminar.csv` | Uma linha por achado de extração, vinculada à publicação, com estado, valor e evidências. |
| `QP1.csv` a `QP5.csv` | Os mesmos achados, separados por questão de pesquisa. |
| `relatorio_consolidacao.json` | Data UTC, totais, distribuição por QP e estado e hashes SHA-256 da base, dos instrumentos e das entradas. |

Esses comandos reproduzem as operações técnicas sobre arquivos locais, sem chamadas à LLM. Uma nova leitura científica pelo modelo pode produzir interpretações diferentes. Para conferir a execução documentada, use os JSONs preservados e os hashes do relatório correspondente.

## 10. Próximas etapas

1. Revisar possíveis duplicatas e consolidar a estratégia definitiva de busca.
2. Realizar avaliação humana independente, com amostra apropriada e critérios acordados com o orientador.
3. Revisar as classificações preliminares da V4, as ocorrências de metadados e os registros sem resumo.
4. Comparar os modelos e analisar os resultados experimentais, preservando o histórico dos pilotos.
5. Acompanhar a obtenção dos 15 textos completos pendentes e avaliar sua elegibilidade quando disponíveis.
6. Revisar as decisões pelo texto completo, as evidências e os cinco artigos do piloto antes da seleção definitiva e da síntese por questão de pesquisa.

Nenhum artigo será excluído exclusivamente pela classificação da LLM ou pela ausência de resumo. A estratégia e os critérios finais devem ser discutidos com o orientador.
