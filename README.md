# Chatbots no ensino de programação

Este repositório reúne os materiais de apoio ao mapeamento sistemático da literatura desenvolvido no mestrado em Ciência da Computação da UTFPR. A pesquisa investiga como os chatbots identificam dificuldades de aprendizagem e orientam estudantes durante a resolução de exercícios de programação.

## Materiais da pesquisa

- [Scripts em Python](scripts/) para organizar as referências, identificar duplicatas, recuperar resumos e apoiar a triagem e a extração dos dados.
- [Instruções para os modelos de linguagem](prompts/) utilizadas na análise das publicações.
- [Protocolo de extração](protocolo_extracao_v1.md) com os dados a coletar para cada questão de pesquisa.

## Como começar

O projeto foi desenvolvido com Python 3.12. Na pasta do projeto, crie um ambiente virtual e instale as dependências. No Linux, execute estes comandos.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Os arquivos de entrada e os PDFs dos artigos ficam fora do repositório. Para consultar os comandos de cada etapa e os formatos dos arquivos, veja a [documentação técnica da versão de dezembro de 2026](https://github.com/DieimesNunes/mapeamento-sistematico/blob/b7191d8a0fc8c4cd4954a7c36425fe4b723e9046/README.md).
