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
│   ├── triagem_v1.txt             # Planejado
│   └── extracao_v1.txt            # Planejado
├── resultados/                    # Arquivos gerados (não versionados)
├── scripts/
│   ├── 01_consolidar.py
│   ├── 02_deduplicar.py
│   ├── 02b_recuperar_resumos.py   # Piloto Crossref
│   ├── 03_triagem.py             # A implementar
│   └── 04_extracao.py            # A implementar
├── .gitignore
├── requirements.txt
└── README.md
```

As pastas de dados e resultados devem ser criadas localmente quando necessárias; o Git não armazena pastas vazias. O arquivo `.gitignore` impede a inclusão dos dados, PDFs, ambiente virtual e arquivos locais de credenciais. Não inserir chaves de API diretamente nos scripts.

## 1. Instalação

Pré-requisitos: Git, Python 3.12 (versão usada no desenvolvimento) e acesso ao repositório. Execute os comandos a partir de uma pasta em que deseja armazenar o projeto. Se o projeto já estiver clonado, não é necessário cloná-lo novamente.

```bash
git clone https://github.com/DieimesNunes/mapeamento-sistematico.git
cd mapeamento-sistematico
```

### Linux (Bash)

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

Se a política do PowerShell impedir a ativação, é possível utilizar diretamente `.\.venv\Scripts\python.exe` no lugar de `python` em cada comando. Não é necessário alterar a política de segurança global.

A consolidação utiliza OpenPyXL. A deduplicação e a recuperação Crossref utilizam a biblioteca padrão de Python. O arquivo `requirements.txt` registra as dependências do ambiente.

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

## 4. Recuperação de resumos — piloto Crossref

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

O teste local do código com respostas simuladas verificou a preservação dos 1.454 registros e campos originais. A execução real contra a API permanece pendente. Só depois de avaliar o piloto deve-se ampliar o número de consultas ou utilizar serviços complementares. Não publicar resumos ou dados de terceiros sem verificar as condições de compartilhamento.

Documentação: <https://www.crossref.org/documentation/retrieve-metadata/rest-api/> e <https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication>.

## 5. Registro da execução exploratória (01/12/2026)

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

Essas contagens correspondem à execução exploratória específica, não ao conjunto final de estudos primários. A deduplicação não procura títulos aproximadamente semelhantes nem comprova a equivalência entre versões diferentes. Os registros mantidos ainda precisam de seleção científica. A recuperação Crossref ainda não possui resultados reais registrados.

## 6. Próximas etapas

1. Validar a recuperação de resumos e buscar fontes complementares para os registros restantes.
2. Revisar possíveis duplicatas e consolidar a estratégia definitiva de busca.
3. Implementar e validar a triagem assistida por LLM, com modelo, versão, prompt e decisões humanas registrados.
4. Avaliar a elegibilidade pelo texto completo.
5. Implementar a extração dos dados dos estudos selecionados e sintetizar os resultados.

Nenhum artigo será excluído exclusivamente pela classificação da LLM ou pela ausência de resumo. A estratégia e os critérios finais devem ser discutidos com o orientador.
