# Mapeamento Sistemático da Literatura — Chatbots no Ensino de Programação

Ferramentas Python de apoio à pesquisa sobre chatbots conversacionais, identificação de dificuldades de aprendizagem e feedback pedagógico no ensino de programação. Projeto de mestrado em Ciência da Computação da UTFPR.

O objetivo desta ferramenta é automatizar operações bibliográficas repetitivas, preservando a origem dos dados e produzindo registros de auditoria. A ferramenta não substitui as decisões científicas do pesquisador. As buscas atualmente processadas são exploratórias.

## Estrutura do projeto

```text
mapeamento-sistematico/
├── artigos/                       # PDFs locais (não versionados)
├── dados/
│   └── Chatbots.xlsx              # Exportação original do Google Planilhas
├── prompts/
│   ├── triagem_v1.txt             # Prompt original
│   ├── triagem_v2.txt             # Regras de consistência CI/CE
│   ├── triagem_v3.txt             # Quatro critérios de inclusão
│   └── extracao_v1.txt            # Planejado
├── resultados/                    # Arquivos gerados (não versionados)
├── scripts/
│   ├── 01_consolidar.py
│   ├── 02_deduplicar.py
│   ├── 02b_recuperar_resumos.py    # Crossref
│   ├── 02c_recuperar_openalex.py  # OpenAlex
│   ├── 03_triagem.py              # Versão 1.4.0
│   └── 04_extracao.py             # A implementar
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

## 7. Triagem assistida por LLM

O script `03_triagem.py` (versão 1.4.0) oferece suporte a Gemini, Groq e OpenAI. O prompt atual é `prompts/triagem_v3.txt`; as versões anteriores são preservadas como histórico experimental.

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

Sem `--executar` e `--autorizar-envio`, nenhuma consulta à API é realizada. A preparação local foi concluída em 01/12/2026, com 1.267 registros pendentes e 187 sem resumo utilizável, sem consumo de tokens. A execução integral ainda não foi realizada.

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

## 8. Próximas etapas

1. Revisar possíveis duplicatas e consolidar a estratégia definitiva de busca.
2. Realizar avaliação humana independente, com amostra apropriada e critérios acordados com o orientador.
3. Executar a triagem completa assistida e revisar as classificações, respostas inválidas e registros sem resumo.
4. Comparar os modelos e analisar os resultados experimentais, preservando o histórico dos pilotos.
5. Avaliar a elegibilidade pelo texto completo.
6. Implementar a extração dos dados dos estudos selecionados e sintetizar os resultados.

Nenhum artigo será excluído exclusivamente pela classificação da LLM ou pela ausência de resumo. A estratégia e os critérios finais devem ser discutidos com o orientador.
