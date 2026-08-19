# synapse-cli

Motor de busca semântica offline e mapeador de repositórios de código em Python.

## Features

- 🧠 **Busca Semântica 100% Offline:** Indexação de código e busca por intenção/linguagem natural sem chamadas a APIs pagas ou envio de código para a nuvem.
- 📦 **Chunking Estrutural de Código:** Decomposição inteligente de arquivos (.py, .ts, .js, .go, .rs, .java, .sql) em blocos lógicos com detecção de classes, funções e números de linha.
- 🎨 **CLI Rica com Rich:** Exibição com destaque de sintaxe, numeração de linhas, scores de relevância e badges.
- 🗺️ **Mapeamento de Workspace (`synapse map`):** Visualização hierárquica em árvore dos arquivos de código fonte.
- ⚡ **SQLite Vetorial:** Armazenamento local rápido em banco único.

## Instalação

```bash
cd tools/synapse-cli
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Comandos

```bash
synapse index .                # Indexa o workspace ou diretório atual
synapse search "jwt auth token" # Busca trechos de código semanticamente relevantes
synapse map .                  # Gera árvore de arquivos do projeto
synapse status                 # Exibe total de chunks e arquivos indexados
synapse clear                  # Limpa o índice local
```

## Testes

```bash
pytest -v
```
