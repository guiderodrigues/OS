# 📘 Projeto — Otimização de Sistemas

### **Solução Computacional para o Problema de Corte de Placas (2D Cutting Stock)**

### Alunos
* Guilherme Oliveira de Rodrigues
* João Vitor Mendes

Este projeto implementa **algoritmos heurísticos de otimização** para o **Problema de Corte Bidimensional (2D Cutting Stock Problem)** com restrições reais de produção:

* Peças retangulares **não rotacionáveis**
* Placas de **300×300 cm**
* Margem obrigatória de **10 cm** em toda a placa
* Custo de placa: **R$1000,00**
* Custo de corte a laser: **R$0,01 por cm de corte**

O objetivo é **minimizar o custo total de produção**, considerando:

1. Número de placas necessárias
2. Custo total de corte
3. Aproveitamento da área útil

O trabalho faz parte da disciplina de **Otimização de Sistemas**, analisando heurísticas eficientes aplicadas a problemas NP-difíceis.

---

# 🧠 Algoritmos Implementados

## ✔ **Heurística MaxRect (Maximal Rectangles)**

Heurística clássica para empacotamento bidimensional com subdivisão dinâmica dos espaços livres.

Recursos implementados:

* Múltiplas estratégias de score
* Divisão de retângulos livres
* Atualização incremental da ocupação
* Geração de **imagens passo a passo**
* Animação automática na UI
* Relatório com custo final

---

## ✔ **Heurística Skyline (Bottom-Left Skyline)**

Algoritmo eficiente baseado no contorno superior (“skyline”) da placa.
Para cada peça, busca a menor coordenada Y possível sem sobreposição.

Características:

* Estrutura incremental da borda superior
* Alocação gulosa “bottom-most”
* Empacotamento compacto e simples
* Plot completo das placas
* Geração da **solução consolidada** (todas as placas lado a lado)

---

# 🖼️ Interface Gráfica (pywebview)

A interface foi desenvolvida para facilitar visualização e análise comparativa das heurísticas.

Funcionalidades:

* Carregamento dinâmico de arquivos TXT
* Pré-visualização das peças
* Execução independente de MaxRect e Skyline
* Carrossel automático dos passos da heurística
* Exibição do custo parcial e total
* Geração da **imagem final consolidada da solução**
* Timer de execução e status em tempo real

---

# 📁 Estrutura do Projeto

```
OS/
 ├── src/
 │    ├── interface/
 │    │       ├── app_comentado.py       → backend + API + integração UI
 │    │       ├── skyline_solver.py      → heurística Skyline
 │    │       └── maxrect_solver.py      → heurística MaxRect
 │    └── data/
 │           ├── input/                  → arquivos TXT carregados
 │           ├── maxrect/                → imagens + info do MaxRect
 │           └── skyline/                → imagens + info do Skyline
 ├── README.md
 └── venv/
```

---

# 📄 Formato do Arquivo de Entrada

```
5
250 200
50 50
200 200
250 70
50 250
```

* **Linha 1:** número total de peças
* **Linhas seguintes:** altura e largura de cada peça (sem rotação)

---

# ▶️ Como Executar

## 1. Criar ambiente virtual

```bash
python -m venv venv
```

## 2. Ativar ambiente

### Windows

```bash
venv\Scripts\activate
```

### Linux/macOS

```bash
source venv/bin/activate
```

## 3. Instalar dependências

```bash
pip install numpy matplotlib pywebview pillow
```

## 4. Iniciar a interface

```bash
python src/interface/app_comentado.py
```

---

# 🧪 Como Usar

1. Clique em **Carregar Arquivo TXT**
2. Visualize as peças
3. Escolha a aba:

   * **Heurística (MaxRect)**
   * **Heurística (Skyline)**
4. Clique em **Rodar**
5. Acompanhe:

   * passo a passo
   * custo total
   * carrossel de placas
   * imagem final **solucao_completa.png**

---

# 📊 Saídas Geradas

Cada heurística cria sua pasta:

```
data/maxrect/
data/skyline/
```

Dentro de cada:

* `placa_001.png`
* `placa_002.png`
* …
* `solucao_completa.png`  ← todas as placas na mesma imagem
* `info.txt`  ← custo total e métricas

---

# 🎯 Objetivo Acadêmico

Este trabalho demonstra:

* Aplicação de heurísticas clássicas a problemas NP-difíceis
* Comparação entre estratégias de alocação bidimensional
* Construção de visualizadores gráficos para soluções de otimização
* Análise de custo e eficiência computacional
* Desenvolvimento de ferramentas de apoio a tomada de decisão industrial

---

# 📜 Licença

Projeto acadêmico para fins de estudo em Otimização de Sistemas.
Pode ser reutilizado mediante referência ao autor.

---
