# Protocolo de extração de dados — V1

Mapeamento Sistemático da Literatura: Chatbots Conversacionais no Ensino de Programação  
Versão proposta — 03/12/2026

## 1. Objetivo e escopo

Identificar, caracterizar e classificar abordagens que utilizam chatbots conversacionais para identificar dificuldades de aprendizagem e/ou fornecer feedback pedagógico no ensino de programação. A unidade bibliográfica é a publicação (`id_publicacao`); quando houver múltiplos chatbots ou avaliações em um artigo, registrar entidades distintas e vinculá-las à publicação. Não confundir número de publicações com número de ferramentas ou experimentos.

Este protocolo operacionaliza as questões de pesquisa já presentes no manuscrito. Não altera o prompt de triagem V4 nem transforma suas decisões preliminares em inclusões definitivas. O formulário e as categorias são propostas a calibrar no piloto.

## 2. Questões de pesquisa

- **QP1:** Quais são as características dos chatbots conversacionais utilizados no ensino de programação?
- **QP2:** Quais dificuldades de aprendizagem de programação são identificadas pelos chatbots e de que maneira?
- **QP3:** Quais estratégias de feedback pedagógico são utilizadas pelos chatbots?
- **QP4:** Como o contexto e o histórico das interações são utilizados para personalizar o feedback?
- **QP5:** Como os chatbots são avaliados no contexto educacional e quais resultados são relatados?

## 3. Seleção e revisão humana: antes da extração definitiva

A rodada V4 produziu 102 candidatos selecionados preliminarmente, 185 provavelmente excluídos, 980 excluídos preliminarmente e 187 registros sem resumo utilizável (1.454 registros). A seleção definitiva permanece pendente.

1. Conforme a orientação de 01/12, iniciar uma revisão humana com aproximadamente cinco artigos escolhidos aleatoriamente entre os 1.267 avaliados e um conjunto adicional de casos de dissonância entre critérios. Registrar as duas estratégias separadamente. Proposta operacional: usar uma semente fixa (20261203), ordenar os IDs e sortear sem reposição; registrar a população, o algoritmo, a semente e os IDs. Nos casos intencionais, priorizar notas 4–5 que impedem a seleção, notas 1–3 isoladas diante de outras notas 6–7 e metadados inconsistentes. Registrar a regra e o motivo antes da leitura humana; não usar o conjunto intencional para estimar acurácia global.
2. Para a classificação humana independente, disponibilizar somente título, resumo, palavras-chave e critérios V4, em arquivo separado das notas da IA. Não preencher avaliações humanas pelo Codex. Registrar avaliador, data, notas por critério, insuficiências, justificativas e decisão. Comparar apenas após concluir cada avaliação independente. Cinco casos servem para iniciar a inspeção, não para estimar desempenho com precisão.
3. Revisar os 185 casos duvidosos e os 187 sem resumo; tratar os oito problemas bibliográficos e seis pares de títulos coincidentes. Definir com o orientador o alcance da revisão dos 980 excluídos preliminarmente e o procedimento de tratamento dos falsos negativos. Nenhuma exclusão se torna definitiva apenas por decisão automática.
4. Buscar e identificar o texto completo dos candidatos. Registrar tentativa, fonte, data e resultado do acesso; guardar arquivos de forma compatível com as licenças. Conferir DOI, título, versão e autoria. Usar os critérios V4 como referência operacional nesta etapa; a obrigatoriedade de CI4 e a regra conjuntiva ainda exigem consolidação metodológica. Não inferir que o orientador aprovou definitivamente esses pontos.
5. Registrar elegibilidade após leitura integral com decisão e evidência, mantendo o resultado V4 original intacto. Publicações não recuperadas ficam em situação separada. A extração piloto pode ocorrer em candidatos com textos disponíveis, sem pressupor inclusão final.

## 4. Formulário de extração

Convenções: texto = descrição fiel ao estudo; categoria = código inicial, revisável no piloto; múltiplo = uma ou mais ocorrências, sem forçar classificação única. Toda informação científica reportada ou negada explicitamente precisa de trecho e página. Identificadores e metadados administrativos podem vir do cadastro, indicando a proveniência.

### Identificação bibliográfica e controle

| Campo | Definição / valores |
|---|---|
| id_publicacao | Identificador original, obrigatório. |
| doi, titulo, autores, ano, veiculo | Dados bibliográficos; não inventar ausências. |
| pdf_sha256 | Hash do PDF utilizado, calculado por código. |
| elegibilidade | Pendente, incluído, excluído ou texto não recuperado; vem do registro de seleção humana, não da extração. |
| id_chatbot, id_avaliacao | Identificadores locais à publicação; usar quando houver mais de uma ferramenta ou avaliação. |
| versao_protocolo, versao_prompt, modelo, data_utc | Proveniência da execução, preenchida pelo executor. |

### QP1 — Caracterização tecnológica

| Campo | Definição / valores propostos |
|---|---|
| nome_chatbot | Nome da ferramenta, se informado. |
| arquitetura | Regras, recuperação de informação, generativa, híbrida, outra ou não reportada. Não confundir interface com arquitetura. |
| tecnologias | Frameworks, serviços, técnicas ou componentes mencionados. Múltiplo. |
| modelo_linguagem | Nome/versão do modelo, quando explicitados. |
| linguagem_programacao | Linguagens ensinadas, não a linguagem de implementação do chatbot. Múltiplo. |
| interface_interacao | Textual, voz, multimodal, outra. |
| ambiente_utilizacao | IDE, AVA, aplicação web, mensageria, outro. |
| artefatos_codigo | Disponibilidade e URL do código/dados, somente se reportadas no artigo. |

### QP2 — Dificuldades de aprendizagem

| Campo | Definição / valores propostos |
|---|---|
| identifica_dificuldades | Sim, não explícito ou não reportado, conforme evidência. |
| tipo_dificuldade | Sintática, conceitual, estratégica, outra; manter descrição original. Múltiplo. |
| conceito_programacao | Conceito abordado (variáveis, condicionais, repetição, funções etc.). Múltiplo. |
| erro_observado | Erro relatado, sem presumir sua causa cognitiva. |
| misconception | Concepção equivocada explicitamente descrita; não deduzir de um erro isolado. |
| mecanismo_identificacao | Como a dificuldade foi identificada (análise de código, diálogo, testes etc.). |
| dados_diagnostico | Código, respostas, histórico, execução, outros dados efetivamente usados. Múltiplo. |

### QP3 — Feedback pedagógico

| Campo | Definição / valores propostos |
|---|---|
| fornece_feedback | Sim, não explícito ou não reportado. |
| tipo_feedback | Indicação de erro, explicação, dica, orientação para próximos passos, solução completa, outro. Múltiplo. |
| estrategia_pedagogica | Estratégia relatada, como scaffolding ou questionamento socrático; não atribuir abordagem sem evidência. |
| momento_feedback | Antes, durante ou após a resolução; sob demanda ou outro, conforme relato. |
| mecanismo_geracao | Regras, recuperação, LLM, híbrido, outro. |
| entrega_solucao | Se entrega a solução completa: sim, não explícito ou não reportado. |

### QP4 — Personalização

| Campo | Definição / valores propostos |
|---|---|
| personalizacao | Sim, não explícito ou não reportado. |
| contexto_atual | Uso de informações do turno/tarefa atual para adaptar a resposta. |
| historico_sessao | Uso de mensagens anteriores na mesma sessão. |
| historico_longitudinal | Uso de interações entre sessões ou ao longo do tempo. |
| perfil_estudante | Uso de perfil, progresso, domínio prévio ou outras características. |
| mecanismo_adaptacao | Como os dados de contexto/histórico alteram o feedback. |

Não equiparar resposta contextualizada à personalização longitudinal. Os quatro campos de uso são registrados separadamente, com evidências. Se o artigo não explicitar o mecanismo, usar NÃO REPORTADO.

### QP5 — Avaliação educacional

| Campo | Definição / valores propostos |
|---|---|
| nivel_educacional | Educação básica, técnica, graduação, pós-graduação, outro. |
| contexto_educacional | Disciplina, curso, instituição e atividade, quando reportados. |
| participantes | Perfil, quantidade total e por grupo, quando disponíveis; separar unidade de análise de número de pessoas. |
| metodo_investigacao | Experimento, quase-experimento, estudo de caso, survey/questionário, estudo observacional, método misto, outro. |
| grupo_comparacao | Grupo de controle ou comparação explicitamente reportado. |
| duracao_intervencao | Duração/tempo da avaliação e unidade, se informados. |
| instrumentos | Testes, questionários, entrevistas, logs etc. Múltiplo. |
| metricas | Nome e definição das métricas, unidades e grupos. |
| resultados | Resultado relatado, valor, direção, unidade e comparação quando disponíveis. Preservar números, condições e incertezas; não transformar satisfação em aprendizagem. |
| dimensao_resultado | Aprendizagem, percepção/usabilidade, desempenho técnico ou outra; múltiplo por avaliação. |
| limitacoes | Limitações relatadas pelos autores; separar observações do pesquisador. |

## 5. Evidências e convenções de preenchimento

Cada achado possui: `id_publicacao`, `qp`, `campo`, `id_chatbot` (quando aplicável), `id_avaliacao` (quando aplicável), `status`, `valor`, `evidencias`, `observacao`.

- `REPORTADO`: informação sustentada no artigo.
- `NAO_EXPLICITO`: o artigo afirma explicitamente que a característica não ocorre (valor `não`). A ausência de menção não é evidência negativa.
- `NAO_REPORTADO`: informação não localizada após leitura; valor nulo, evidências vazias e nota sobre a lacuna, sem inventar citações.
- `NAO_APLICAVEL`: campo sem pertinência ao caso, com justificativa; valor nulo.
- `INCERTO`: informação ambígua, inconsistente ou ilegível; não resolver por suposição; registrar a dificuldade e, quando possível, a evidência disponível.

Cada evidência contém `pagina_pdf` (contada a partir de 1), `pagina_impressa` (quando disponível), `trecho` literal no idioma de origem e `local` (seção, tabela ou figura, quando pertinente). Não confundir as duas numerações de página. Resultados que dependam de tabelas ou figuras exigem inspeção do original. Não usar resumos de outros estudos citados como resultados do artigo avaliado.

## 6. Piloto de extração e validação

Proposta: selecionar inicialmente 3 a 5 textos completos de candidatos com características variadas (arquiteturas, estratégias de feedback e métodos de avaliação), registrando critérios de escolha. Esse conjunto é distinto da amostra aleatória de revisão humana da triagem, mesmo que alguns IDs coincidam. Usar o prompt `extracao_v1.txt` com um artigo por vez, em uma sessão do Codex. Não utilizar notas de triagem como evidência científica.

O pesquisador deve ler os textos do piloto e conferir os achados, a literalidade e o significado das evidências, a numeração das páginas e os campos ausentes. Registrar correções e justificativas em arquivo separado. Refinar o formulário se necessário; versionar mudanças e aplicar a mesma versão a todo o conjunto definitivo. Não declarar piloto concluído antes da execução.

## 7. Saída e automação

Preservar um JSON de extração por publicação, com um registro por achado e sua lista de evidências. O script `04_extracao.py` deverá, depois do piloto, preparar entradas, validar estrutura, campos, IDs e localização das evidências, consolidar os dados, produzir relatórios de pendências e permitir retomada. A leitura semântica é feita pelo modelo ou pelo pesquisador, não por regras Python. Não automatizar aprovação científica. Não sobrescrever resultados V4, PDFs ou registros humanos.

Estrutura proposta (ainda não implementada):

```text
artigos/                         # PDFs identificados por PUBxxxxx
prompts/extracao_v1.txt
protocolo_extracao_v1.md
scripts/04_extracao.py
resultados/extracao_piloto_v1/   # JSONs, manifesto, auditoria e revisão humana
resultados/extracao_completa_v1/ # somente após validação do instrumento
```

## 8. Síntese

Após seleção definitiva e revisão das extrações, calcular frequências por publicação e, quando pertinente, por chatbot/avaliação, informando o denominador e as ausências. Categorias múltiplas podem somar mais de 100%. Apresentar resultados por QP1–QP5, cruzamentos justificados e limitações. Não inferir causalidade ou eficácia geral a partir de percepções ou avaliações heterogêneas.

## 9. Base documental e decisões pendentes

- Manuscrito `main_mais_atualizado.tex`: questões de pesquisa e seis dimensões de extração.
- Prompt V4 efetivamente utilizado: critérios e regra preliminar, preservados nesta etapa.
- Relatório final e manifesto V4, de 03/12/2026: quantitativos e condições de execução.
- Transcrição da orientação de 01/12/2026: notas por critério (21:41–24:01; 34:06–34:42), discussão do CI2 e CI4 (36:20–44:42), extração com Codex (30:46–31:54; 57:08), revisão humana e amostragem (57:53–01:02:54). A transcrição automática apresenta falhas; os procedimentos operacionais acima são propostas, não citações literais nem aprovações atribuídas ao orientador.
- Confirmar CI4, regra conjuntiva e alcance da revisão humana antes da seleção definitiva. Validar categorias e campos no piloto. Não afirmar acurácia científica ou conclusão da extração antes de realizar a validação.
