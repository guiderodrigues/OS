from __future__ import annotations
import math
import sys
import os
import io
import threading
import time
import base64
import random
import shutil
from pathlib import Path
from itertools import permutations
from tkinter import Image
from typing import Dict, List, Tuple
import numpy as np
from dataclasses import dataclass
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import webview
import re
import logging


# -------------------------------------------------------------------
# Bloco: Informação geral do módulo
# Este módulo fornece a interface (pywebview) e integra os solvers
# (força bruta, MaxRect, Branch-and-Bound). Ele também contém
# utilitários de desenho (matplotlib) e funções para persistir
# resultados em disco dentro da pasta `data/`.
# Comentários de alto nível foram adicionados em blocos em Português
# para facilitar leitura e manutenção.
# -------------------------------------------------------------------

if sys.platform == 'win32':
    os.environ['PYTHONWARNINGS'] = 'ignore'

matplotlib.use('Agg')

SCRIPT_DIR = Path(__file__).resolve().parent
# -------------------------------------------------------------------
# Bloco: Constantes e caminhos
# Define diretórios base (DATA_DIR, INPUT_DIR) e caminhos usados
# pelos diferentes solvers (maxrect, bb, bruto, navio). Também
# configura parâmetros físicos e de custo usados pelo domínio.
# -------------------------------------------------------------------
DATA_DIR   = (SCRIPT_DIR.parent / "data").resolve()
INPUT_DIR   = DATA_DIR / "input"
MAXRECT_DIR = DATA_DIR / "maxrect"
MAXRECT_DIR = DATA_DIR / "maxrect"
SKYLINE_DIR = DATA_DIR / "skyline"
SKYLINE_DIR.mkdir(parents=True, exist_ok=True)
PLACA_LARGURA      = 300
PLACA_LARGURA      = 300
PLACA_ALTURA       = 300
MARGEM             = 10
LASER_CUSTO_POR_CM = 0.01
PLACA_CUSTO        = 1000.0
THIN_GAP_CM   = 6
THIN_PENAL    = 0.25
RAND_RESTARTS = 4

# -------------------------------------------------------------------
# Bloco: Criação mínima de diretórios
# Apenas cria os diretórios necessários de nível superior no startup.
# Algoritmos concretos devem criar suas próprias subpastas quando
# forem gravar resultados, evitando escrita desnecessária em disco.
# -------------------------------------------------------------------
DATA_DIR.mkdir(parents=True, exist_ok=True)
INPUT_DIR.mkdir(parents=True, exist_ok=True)
    
for name in ("pywebview", "webview"):
    logger = logging.getLogger(name)
    logger.setLevel(logging.CRITICAL)
    logger.propagate = False
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())

logger = logging.getLogger("os")
logger.propagate = False
if not logger.handlers:
    logger.addHandler(logging.NullHandler())
logger.setLevel(logging.CRITICAL)
# -------------------------------------------------------------------
# Bloco: Helpers de heartbeat / log
# Substituímos gravação em arquivos por mensagens de heartbeat no
# console para evitar escritas indesejadas. As funções abaixo centralizam
# chamadas de log/heartbeat e captura de exceções para uso por solvers.
# -------------------------------------------------------------------
import traceback

# Replace global print with a no-op to silence accidental prints.
import builtins
_original_print = builtins.print

# Bloco: Função _silent_print
# Descrição: Função pública/auxiliar; comportamento: (ver implementação abaixo).
# 
def _silent_print(*args, **kwargs):
    return None
builtins.print = _silent_print

# Bloco: Função _ensure_algo_dir
# Descrição: Retorna o Path do diretório relativo a um algoritmo (ex.: data/<algo>); não cria o diretório.
# 
def _ensure_algo_dir(algo_name: str) -> Path:
    # Bloco: Função auxiliar — retornar caminho do algoritmo
    # Esta função devolve o Path onde um algoritmo específico deve
    # persistir resultados. NÃO cria o diretório aqui; os próprios
    # algoritmos devem criar a pasta somente quando for gravar.
    return DATA_DIR / algo_name

def _heartbeat(algo_name: str, msg: str = "") -> None:
    # Bloco: Emite um 'heartbeat' curto no console para monitoramento.
    # Uso: _heartbeat('bruto','progresso 10/100') — não escreve arquivos.
    try:
        try:
            _original_print(f"[heartbeat] {algo_name}: {msg}")
        except Exception:
            pass
    except Exception:
        pass

# Bloco: Função _append_log
# Descrição: Encaminha mensagens de log/diagnóstico para o heartbeat (console); evita gravações em arquivos.
# 
def _append_log(algo_name: str, msg: str) -> None:
    # Bloco: Registrar mensagem de log para o algoritmo
    # Atualmente apenas encaminha para `_heartbeat` (console) para
    # evitar gravações em disco desnecessárias.
    try:
        _heartbeat(algo_name, msg)
    except Exception:
        pass

# Bloco: Função _append_exception
# Descrição: Captura o traceback da exceção e envia via `_heartbeat` para diagnóstico.
# 
def _append_exception(algo_name: str, ctx_msg: str = "") -> None:
    # Bloco: Capturar exceção e encaminhar stacktrace para o heartbeat
    try:
        tb = traceback.format_exc()
        _heartbeat(algo_name, f"EXCEPTION {ctx_msg}: {tb}")
    except Exception:
        pass


# Encapsulated application state (thread-safe)
# Bloco: Classe AppState
# Descrição: Representa a estrutura/entidade `AppState` e seus métodos.
# 
class AppState:
    """Container thread-safe para flags globais e progresso.

    Mantém a flag de parada, e informações da permutação atual
    (índice, total e ordem), protegidas por um lock para uso
    concorrente entre threads de execução dos solvers.
    """

    # Bloco: Função __init__
    # Descrição: Inicializa o estado do `AppState`: cria o lock
    #             e zera as flags e contadores usados para controle
    #             de parada e progresso (permutações). Protege
    #             acesso concorrente via `self._lock`.
    # 
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = False
        self._perm_idx = 0
        self._perm_total = 0
        self._perm_ordem = ""

    # Bloco: Função stop_requested
    # Descrição: Retorna True se a flag interna `_stop` estiver
    #             setada. A verificação é feita de forma thread-safe
    #             segurando `self._lock`.
    # 
    def stop_requested(self) -> bool:
        with self._lock:
            return self._stop

    # Bloco: Função reset_stop
    # Descrição: Reseta a flag interna `_stop` para `False` usando
    #             `self._lock` para operação thread-safe. Deve ser
    #             chamada para permitir nova execução após uma parada.
    # 
    def reset_stop(self) -> None:
        with self._lock:
            self._stop = False

    # Bloco: Função set_stop
    # Descrição: Define a flag interna `_stop` (True/False) de forma
    #             thread-safe. Usada por código externo para sinalizar
    #             que as threads cooperativas devem interromper.
    # 
    def set_stop(self, val: bool = True) -> None:
        with self._lock:
            self._stop = bool(val)

    # Bloco: Função set_current_perm
    # Descrição: Atualiza o progresso da permutação atual
    #             (índice, total e ordem) no `AppState`. A ordenação
    #             é convertida para formato legível (P1, P2, ...).
    # 
    def set_current_perm(self, idx: int, total: int, ordem) -> None:
        with self._lock:
            self._perm_idx = idx
            self._perm_total = total
            # transforma (0,2,1,...) em 'P1, P3, P2, ...'
            try:
                self._perm_ordem = ", ".join(f"P{i+1}" for i in ordem)
            except Exception:
                self._perm_ordem = str(ordem)

    # Bloco: Função get_current_perm
    # Descrição: Função pública/auxiliar; comportamento: (ver implementação abaixo).
    # 
    def get_current_perm(self):
        with self._lock:
            return {
                "idx": self._perm_idx,
                "total": self._perm_total,
                "ordem": self._perm_ordem,
            }


APP_STATE = AppState()


# Bloco: Função parada_solicitada
# Descrição: Retorna True se a flag de parada foi solicitada no `APP_STATE` (thread-safe).
# 
def parada_solicitada() -> bool:
    """Retorna True se o usuário solicitou parada (thread-safe)."""
    # Bloco: Função pública de verificação de parada
    # Retorna o estado da flag de parada (usada pelas threads dos solvers
    # para interromper processamento). Utiliza `AppState` para acesso
    # thread-safe.
    return APP_STATE.stop_requested()


# Bloco: Função reiniciar_parada
# Descrição: Reseta a flag de parada no `APP_STATE` para permitir nova execução.
# 
def reiniciar_parada() -> None:
    """Reseta a flag de parada (compatibilidade)."""
    # Bloco: Reseta a flag de parada global
    # Chamado para permitir nova execução após um `parar()`.
    APP_STATE.reset_stop()


def definir_permutacao_atual(idx: int, total: int, ordem) -> None:
    """Define o progresso da permutação atual (compatibilidade)."""
    # Bloco: Atualiza o estado de permutação visível na UI
    # Recebe o índice atual, total de permutações e a ordem atual.
    APP_STATE.set_current_perm(idx, total, ordem)


# Bloco: Função obter_permutacao_atual
# Descrição: Função pública/auxiliar; comportamento: (ver implementação abaixo).
# 
def obter_permutacao_atual():
    """Retorna o estado atual da permutação (idx/total/ordem)."""
    # Bloco: Recupera o progresso atual do brute-force para exibição.
    return APP_STATE.get_current_perm()


# Compatibilidade: aliases com os nomes antigos
stop_requested = parada_solicitada
reset_stop = reiniciar_parada
_set_current_perm = definir_permutacao_atual
_get_current_perm = obter_permutacao_atual

# -------------------------------------------------------------------
# Bloco: HTML/JS embutido (frontend)
# A variável `pagina_html` contém a interface web utilizada pelo
# `pywebview`. A interface chama as funções expostas por `Api` via
# `window.pywebview.api` para carregar entradas, iniciar solvers e
# buscar resultados em base64 para exibição.
# -------------------------------------------------------------------

pagina_html = r"""
<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>Corte de Placas — MaxRect & Skyline</title>
<style>
  *{margin:0;padding:0;box-sizing:border-box}
  body{
    font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;
    background:linear-gradient(135deg,#f5f7fa,#c3cfe2);
    min-height:100vh;
    padding-top:70px
  }

  .navbar{
    position:fixed;top:0;left:0;right:0;
    background:#fff;
    box-shadow:0 2px 8px rgba(0,0,0,.1);
    z-index:1000;height:70px;
    display:flex;align-items:center;justify-content:center;
    gap:1rem;padding:0 2rem
  }

  .nav-btn{
    background:#fff;border:2px solid #3b82f6;color:#3b82f6;
    padding:.75rem 2rem;border-radius:8px;
    font-weight:600;cursor:pointer;transition:.2s
  }
  .nav-btn:hover{
    background:#eff6ff;transform:translateY(-2px);
    box-shadow:0 4px 12px rgba(59,130,246,.2)
  }
  .nav-btn-active{background:#3b82f6;color:#fff}

  .screen{display:none;max-width:1800px;margin:2rem auto;padding:2rem}
  .screen-active{display:block;animation:fade .3s ease forwards}

  @keyframes fade{
    from{opacity:0;transform:translateY(10px)}
    to{opacity:1;transform:translateY(0)}
  }

  .sections-container{
    display:flex;gap:1.5rem;align-items:flex-start;
  }

  .section{
    background:#fff;border-radius:12px;
    padding:1.5rem;box-shadow:0 4px 6px rgba(0,0,0,.07);
    flex:1;min-width:0;display:flex;flex-direction:column;
  }

  .section-head{
    display:flex;align-items:center;justify-content:space-between;
    margin-bottom:1rem;padding-bottom:.6rem;
    border-bottom:3px solid #3b82f6
  }

  .section-title{
    font-size:1.15rem;font-weight:800;color:#1e293b
  }

  .head-actions{
    display:flex;align-items:center;gap:.5rem
  }

  .icon-btn{
    border:1px solid #cbd5e1;background:#fff;
    border-radius:8px;padding:.35rem .6rem;
    cursor:pointer;font-weight:700
  }
  .icon-btn:hover{background:#f1f5f9}

  .counter{min-width:58px;text-align:center;font-weight:700;color:#334155}

  .btn{
    padding:.75rem 1.5rem;border:none;border-radius:8px;
    font-weight:700;cursor:pointer;transition:.2s;
    box-shadow:0 2px 4px rgba(0,0,0,.1);white-space:nowrap
  }

  .btn-primary{background:#3b82f6;color:#fff}
  .btn-primary:hover{background:#2563eb;transform:translateY(-2px)}

  .btn-secondary{background:#10b981;color:#fff}
  .btn-secondary:hover{background:#059669;transform:translateY(-2px)}

  .input-container{
    display:flex;flex-direction:column;gap:1rem;flex-grow:1
  }

  .image-preview{
    background:#f8fafc;border:2px solid #e2e8f0;
    border-radius:8px;padding:1rem;min-height:300px;
    display:flex;align-items:center;justify-content:center;
    overflow:auto;flex-grow:1;position:relative
  }

  .image-preview img{
    max-width:100%;max-height:100%;
    object-fit:contain;border-radius:8px
  }

  .image-preview-empty{color:#94a3b8;font-style:italic}

  .gallery{
    background:#f8fafc;border:2px solid #e2e8f0;
    border-radius:10px;padding:1rem;min-height:420px;
    display:flex;align-items:center;justify-content:center;
    overflow:auto
  }

  .gallery img{
    max-width:100%;max-height:100%;
    object-fit:contain;border-radius:8px
  }

  .info-card{
    margin-top:12px;background:#f8fafc;
    border:2px dashed #cbd5e1;border-radius:10px;
    padding:18px;text-align:center;color:#334155;font-weight:700
  }

  @media (max-width:1200px){
    .sections-container{flex-direction:column;height:auto}
    .section{min-height:auto}
  }

  #txtChooser{display:none}

  .spinner{
    display:inline-block;width:1.2rem;height:1.2rem;
    border:.18rem solid #93c5fd;border-top-color:#1d4ed8;
    border-radius:50%;animation:spin .8s linear infinite;
    margin-left:.5rem;vertical-align:middle
  }
  .spinner.sm{
    width:.9rem;height:.9rem;border-width:.16rem;margin-left:.35rem
  }

  @keyframes spin{to{transform:rotate(360deg)}}

  .timer{font-weight:700;color:#475569;font-variant-numeric:tabular-nums}

  .meta{display:flex;align-items:center;gap:.35rem}
  .meta .label{font-weight:700;color:#1f2937}

  /* MaxRect layout: 40% + 60% */
  #screen-heurmax .sections-container .section:nth-child(1){flex:0 0 40%}
  #screen-heurmax .sections-container .section:nth-child(2){flex:1 1 60%}

  /* Skyline layout: 40% + 60% também */
  #screen-sky .sections-container .section:nth-child(1){flex:0 0 40%}
  #screen-sky .sections-container .section:nth-child(2){flex:1 1 60%}
</style>
</head>
<body>
  <nav class="navbar">
    <button class="nav-btn nav-btn-active" onclick="switchScreen('heurmax', event)">Heurística (MaxRect)</button>
    <button class="nav-btn" onclick="switchScreen('sky', event)">Heurística (Skyline)</button>
  </nav>

  <input id="txtChooser" type="file" accept=".txt">

  <div id="screen-heurmax" class="screen screen-active">
    <div class="sections-container">

      <div class="section">
        <div class="section-head">
          <div class="section-title">Heurística (MaxRect) — Entrada e Execução</div>
          <div class="head-actions">
            <span class="meta">
              <span class="label">⏱</span>
              <span id="ticMRin" class="timer">00:00</span>
              <span id="spinMRin" class="spinner sm" style="visibility:hidden"></span>
            </span>
            <button class="icon-btn" onclick="prevEntrada()">◀</button>
            <span class="counter" id="counterMRin">0/0</span>
            <button class="icon-btn" onclick="nextEntrada()">▶</button>
          </div>
        </div>

        <div class="action-buttons" style="display:flex;flex-direction:column;gap:.75rem;margin-bottom:1rem">
          <div>
            <button class="btn btn-primary" onclick="selecionarTXT()">📁 Carregar Arquivo TXT</button>
          </div>
          <div>
            <button id="btnMR" class="btn btn-secondary" onclick="processarMaxRect()">▶️ Rodar MaxRect</button>
            <span id="mrStatus" style="margin-left:.5rem;color:#334155;font-weight:600"></span>
          </div>
        </div>

        <div class="input-container">
          <div class="image-preview">
            <span id="placeholderMRin" class="image-preview-empty">Nenhuma peça carregada</span>
            <img id="imgMRin" alt="Peça" style="display:none">
          </div>
        </div>
      </div>

      <div class="section">
        <div class="section-head">
          <div class="section-title">MaxRect — Progresso (auto)</div>
          <div class="head-actions">
            <span class="meta">
              <span class="label">⏱</span>
              <span id="ticMRprog" class="timer">00:00</span>
              <span id="spinMRprog" class="spinner sm" style="visibility:hidden"></span>
            </span>
            <span id="counterMRprog" class="counter">0/0</span>
          </div>
        </div>
        <div id="galMRprog" class="gallery"><em style="color:#94a3b8">Aguardando execução…</em></div>
        <div id="infoMRprog" class="info-card">—</div>
      </div>

    </div>
  </div>

  <div id="screen-sky" class="screen">
  <div class="sections-container">

    <!-- COLUNA 1 — Entrada e Execução -->
    <div class="section">
      <div class="section-head">
        <div class="section-title">Heurística (Skyline) — Entrada e Execução</div>
        <div class="head-actions">
          <span class="meta">
            <span class="label">⏱</span>
            <span id="ticSkyin" class="timer">00:00</span>
            <span id="spinSkyin" class="spinner sm" style="visibility:hidden"></span>
          </span>

          <!-- Estes botões não mudam entrada, pois é a mesma do MaxRect -->
          <button class="icon-btn" onclick="prevEntrada()">◀</button>
          <span id="counterSkyIn" class="counter">0/0</span>
          <button class="icon-btn" onclick="nextEntrada()">▶</button>
        </div>
      </div>

      <div class="action-buttons" style="display:flex;flex-direction:column;gap:.75rem;margin-bottom:1rem">

    <div>
        <button class="btn btn-primary" onclick="selecionarTXT()">📁 Carregar Arquivo TXT</button>
    </div>

    <div>
        <button class="btn btn-secondary" id="btnSky" onclick="processarSkyline()">▶️ Rodar Skyline</button>
    </div>

</div>


      <div class="input-container">
        <div class="image-preview">
          <span id="placeholderSkyin" class="image-preview-empty">Nenhuma peça carregada</span>
          <img id="imgSkyin" alt="Peça" style="display:none">
        </div>
      </div>
    </div>

    <!-- COLUNA 2 — Progresso Skyline -->
    <div class="section">
      <div class="section-head">
        <div class="section-title">Skyline — Progresso (auto)</div>
        <div class="head-actions">
          <span class="meta">
            <span class="label">⏱</span>
            <span id="ticSkyprog" class="timer">00:00</span>
            <span id="spinSkyprog" class="spinner sm" style="visibility:hidden"></span>
          </span>
          <span id="counterSkyProg" class="counter">0/0</span>
        </div>
      </div>

      <div id="galSkyProg" class="gallery"><em style="color:#94a3b8">Aguardando execução…</em></div>
      <div id="infoSkyProg" class="info-card">—</div>
    </div>

  </div>
</div>

<script>
  // ---------- Navegação entre telas ----------
  function switchScreen(name, ev){
    document.querySelectorAll('.screen').forEach(s=>s.classList.remove('screen-active'));
    document.querySelectorAll('.nav-btn').forEach(b=>b.classList.remove('nav-btn-active'));
    document.getElementById('screen-'+name).classList.add('screen-active');
    if(ev) ev.target.classList.add('nav-btn-active');
  }

  // ---------- Timers ----------
  let tMRin = 0, tMRprog = 0;
  let mrInTimerOn = false, mrProgTimerOn = false;


  function fmt(t){
    const h=Math.floor(t/3600),
          m=Math.floor((t%3600)/60),
          s=t%60;
    return (h>0?`${String(h).padStart(2,'0')}:`:'')
         + `${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`;
  }

  function tick(){
    if (mrInTimerOn){
      tMRin++;
      const el = document.getElementById('ticMRin');
      if (el) el.textContent = fmt(tMRin);
    }
    if (mrProgTimerOn){
      tMRprog++;
      const el = document.getElementById('ticMRprog');
      if (el) el.textContent = fmt(tMRprog);
    }
  }
  setInterval(tick, 1000);

  function resetTimer(which){
    if (which === 'mrin'){
      tMRin = 0;
      const el = document.getElementById('ticMRin');
      if (el) el.textContent = fmt(0);
    } else if (which === 'mrprog'){
      tMRprog = 0;
      const el = document.getElementById('ticMRprog');
      if (el) el.textContent = fmt(0);
    }
  }

  function setProcessingMR(on){
    const vis = on ? 'visible' : 'hidden';
    const spinIn = document.getElementById('spinMRin');
    const spinProg = document.getElementById('spinMRprog');
    const btn = document.getElementById('btnMR');
    if (spinIn) spinIn.style.visibility = vis;
    if (spinProg) spinProg.style.visibility = vis;
    if (btn) {
        btn.disabled = on;
        btn.innerHTML = on ? 'Processando...' : '▶️ Rodar MaxRect';
    }
  }
  


  // ---------- Entrada compartilhada (TXT -> imagens de peças) ----------
  const entrada = { images: [], idx: 0 };

  function selecionarTXT(){
    const inp = document.getElementById('txtChooser');
    inp.value = '';
    inp.click();
  }

  document.getElementById('txtChooser').addEventListener('change', async (ev)=>{
    const f = ev.target.files && ev.target.files[0];
    if (!f) return;

    try{
      const text = await f.text();
      const res  = await window.pywebview.api.carregar_entrada_texto(text);
      if (res?.erro){
        alert('Erro: '+res.erro);
        return;
      }

      entrada.images = Array.isArray(res?.imagens) ? res.imagens : [];
      entrada.idx = 0;

      mrInTimerOn = true;
      resetTimer('mrin');

      renderEntradaMR();
      renderEntradaSky();
    }catch(e){
      console.error('Erro ao ler arquivo TXT:', e);
      const msg = (e && e.message) ? e.message : String(e);
      alert('Erro ao ler o arquivo: ' + msg);
    }
  });

  function _renderPrev(imgId, phId, ctrId){
    const img = document.getElementById(imgId);
    const ph  = document.getElementById(phId);
    const ctr = document.getElementById(ctrId);

    if (!img || !ph || !ctr) return;

    if (!entrada.images.length){
      img.style.display = 'none';
      img.removeAttribute('src');
      ph.style.display = 'block';
      ctr.textContent = '0/0';
      return;
    }

    entrada.idx = Math.max(0, Math.min(entrada.idx, entrada.images.length - 1));

    img.src = entrada.images[entrada.idx];
    img.style.display = 'block';
    ph.style.display = 'none';
    ctr.textContent = `${entrada.idx+1}/${entrada.images.length}`;
  }

  function renderEntradaMR(){
    _renderPrev('imgMRin','placeholderMRin','counterMRin');
  }

  // Ajuste: se não existir counterSkyIn, criamos um fake só pra evitar erro
  document.addEventListener('DOMContentLoaded', ()=>{
    if (!document.getElementById('counterSkyIn')){
      const span = document.createElement('span');
      span.id = 'counterSkyIn';
      span.style.display = 'none';
      document.body.appendChild(span);
    }
  });

  function nextEntrada(){
  if (!entrada.images.length) return;
  
  entrada.idx = Math.min(entrada.idx + 1, entrada.images.length - 1);
  
  // Atualiza as DUAS telas:
  renderEntradaMR();
  renderEntradaSky();
}

  function prevEntrada(){
  if (!entrada.images.length) return;

  entrada.idx = Math.max(entrada.idx - 1, 0);

  // Atualiza as DUAS telas:
  renderEntradaMR();
  renderEntradaSky();
}

  // ---------- Utilitário simples para info ----------
  function renderInfo(txt){
    if (!txt || typeof txt !== 'string') return '—';
    return `<pre style="white-space:pre-wrap;text-align:left;margin:0">${txt}</pre>`;
  }

  // ---------- MaxRect ----------
  const mr = { images: [], idx: -1, info: '', running: false };
  let mrPolling = null, mrAuto = null;

  function startAutoMR(){
    if (mrAuto) return;
    mrAuto = setInterval(()=>{
      if (mr.images.length === 0) return;
      if (mr.idx < mr.images.length - 1){
        mr.idx++;
        renderMR();
      } else if (!mr.running){
        stopAutoMR();
      }
    }, 700);
  }

  function stopAutoMR(){
    if (mrAuto){
      clearInterval(mrAuto);
      mrAuto = null;
    }
  }

  async function processarMaxRect(){
    if (!entrada.images.length){
      alert('Carregue as peças primeiro.');
      return;
    }
    if (mr.running){
      alert('MaxRect já está rodando.');
      return;
    }
    
    setProcessingMR(true);
    resetTimer('mrprog');
    mrProgTimerOn = true;
    mr.running = true;
    mr.images = [];
    mr.idx = -1;
    document.getElementById('infoMRprog').textContent = '—';
    document.getElementById('galMRprog').innerHTML = '<em>Executando...</em>';
    document.getElementById('counterMRprog').textContent = '0/0';

    try{
      const res = await window.pywebview.api.processarMaxRect();
      if (res?.erro){
        alert('Erro ao iniciar MaxRect: '+res.erro);
        setProcessingMR(false);
        mrProgTimerOn = false;
        mr.running = false;
        return;
      }
      
      mrPolling = setInterval(pollMaxRect, 1000);

    }catch(e){
      console.error('Erro ao chamar processarMaxRect:', e);
      alert('Erro ao iniciar MaxRect.');
      setProcessingMR(false);
      mrProgTimerOn = false;
      mr.running = false;
    }
  }

  function renderMR(){
    const img = document.getElementById('galMRprog');
    const ctr = document.getElementById('counterMRprog');
    const info = document.getElementById('infoMRprog');

    if (!img || !ctr || !info) return;

    if (!mr.images.length){
        img.innerHTML = '<em>Aguardando execução...</em>';
        ctr.textContent = '0/0';
        info.innerHTML = '—';
        return;
    }

    mr.idx = Math.max(0, Math.min(mr.idx, mr.images.length - 1));

    img.innerHTML = `<img src="${mr.images[mr.idx]}" alt="Progresso MaxRect">`;
    ctr.textContent = `${mr.idx+1}/${mr.images.length}`;
    info.innerHTML = renderInfo(mr.info);
  }

  async function pollMaxRect(){
    try{
      const res = await window.pywebview.api.obter_resultados_maxrect();
      mr.running = res?.processando || false;
      
      const prevLen = mr.images.length;
      mr.images = Array.isArray(res?.apos?.imagens) ? res.apos.imagens : [];
      mr.info = res?.apos?.info_texto || '';

      if (mr.images.length > prevLen){
        startAutoMR();
      }

      if (mr.idx < 0 && mr.images.length > 0){
        mr.idx = 0;
      }
      renderMR();

      if (!mr.running){
        setProcessingMR(false);
        mrProgTimerOn = false;
        if (mrPolling){
          clearInterval(mrPolling);
          mrPolling = null;
        }
        if (mr.idx >= mr.images.length - 1){
          stopAutoMR();
        }
      }
    }catch(e){
      console.error(e);
      // Parar polling em caso de erro
      if (mrPolling){
          clearInterval(mrPolling);
          mrPolling = null;
      }
      setProcessingMR(false);
      mrProgTimerOn = false;
      mr.running = false;
      document.getElementById('mrStatus').textContent = 'Erro de comunicação';
    }
  }

// ------------------------------------------------------------
// SKYLINE
// ------------------------------------------------------------

const sky = { images: [], idx: -1, info: '', running: false };
let skyPolling = null, skyAuto = null;
let tSkyIn = 0, tSkyProg = 0;
let skyInTimerOn = false, skyProgTimerOn = false;

// Timer do Skyline integrado ao timer global
function tickSky() {
  if (skyInTimerOn) {
    tSkyIn++;
    const el = document.getElementById('ticSkyin');
    if (el) el.textContent = fmt(tSkyIn);
  }
  if (skyProgTimerOn) {
    tSkyProg++;
    const el = document.getElementById('ticSkyprog');
    if (el) el.textContent = fmt(tSkyProg);
  }
}
setInterval(tickSky, 1000);

function resetTimerSky(which) {
  if (which === 'skyin') {
    tSkyIn = 0;
    const el = document.getElementById('ticSkyin');
    if (el) el.textContent = fmt(0);
  } else if (which === 'skyprog') {
    tSkyProg = 0;
    const el = document.getElementById('ticSkyprog');
    if (el) el.textContent = fmt(0);
  }
}

function setProcessingSky(on){
  const vis = on ? 'visible' : 'hidden';
  const spinIn = document.getElementById('spinSkyin');
  const spinProg = document.getElementById('spinSkyprog');
  const btn = document.getElementById('btnSky');

  if (spinIn) spinIn.style.visibility = vis;
  if (spinProg) spinProg.style.visibility = vis;
  if (btn){
    btn.disabled = on;
    btn.innerHTML = on ? 'Processando...' : '▶️ Rodar Skyline';
  }
}

function renderEntradaSky(){
  _renderPrev('imgSkyin','placeholderSkyin','counterSkyIn');
}

// ---- AUTO PLAY DO SKYLINE (igual à lógica do MaxRect) ----
function startAutoSky(){
  if (skyAuto) return;
  skyAuto = setInterval(()=>{
    if (sky.images.length === 0) return;
    if (sky.idx < sky.images.length - 1){
      sky.idx++;
      renderSkyline();
    } else if (!sky.running){
      stopAutoSky();
    }
  }, 700);
}

function stopAutoSky(){
  if (skyAuto){
    clearInterval(skyAuto);
    skyAuto = null;
  }
}

async function processarSkyline(){
  if (!entrada.images.length){
    alert('Carregue o arquivo TXT primeiro.');
    return;
  }
  if (sky.running){
    alert('Skyline já está rodando.');
    return;
  }

  setProcessingSky(true);
  resetTimerSky('skyprog');
  skyProgTimerOn = true;
  sky.running = true;

  sky.images = [];
  sky.idx = -1;

  document.getElementById('infoSkyProg').textContent = '—';
  document.getElementById('galSkyProg').innerHTML = '<em>Executando...</em>';
  document.getElementById('counterSkyProg').textContent = '0/0';

  try{
    const res = await window.pywebview.api.skyline();
    if(res?.erro){
      alert('Erro ao iniciar Skyline: '+res.erro);
      setProcessingSky(false);
      sky.running = false;
      skyProgTimerOn = false;
      return;
    }
    skyPolling = setInterval(pollSkyline, 1000);

  }catch(e){
    console.error(e);
    alert('Erro ao iniciar Skyline.');
    setProcessingSky(false);
    skyProgTimerOn = false;
    sky.running = false;
  }
}

function renderSkyline(){
  const gal = document.getElementById('galSkyProg');
  const ctr = document.getElementById('counterSkyProg');
  const info = document.getElementById('infoSkyProg');

  if (!sky.images.length){
    gal.innerHTML = '<em>Aguardando execução…</em>';
    ctr.textContent = '0/0';
    info.innerHTML = '—';
    return;
  }

  sky.idx = Math.max(0, Math.min(sky.idx, sky.images.length - 1));

  gal.innerHTML = `<img src="${sky.images[sky.idx]}" alt="Skyline">`;
  ctr.textContent = `${sky.idx+1}/${sky.images.length}`;
  info.innerHTML = renderInfo(sky.info);
}

async function pollSkyline(){
  try{
    const res = await window.pywebview.api.get_skyline();
    sky.running = res?.processando || false;

    const prevLen = sky.images.length;
    sky.images = Array.isArray(res?.apos?.imagens) ? res.apos.imagens : [];
    sky.info = res?.apos?.info_texto || '';

    // Se chegaram novas imagens, inicia/continua o auto
    if (sky.images.length > prevLen){
      startAutoSky();
    }

    if (sky.idx < 0 && sky.images.length > 0){
      sky.idx = 0;
    }
    renderSkyline();

    if (!sky.running){
      setProcessingSky(false);
      skyProgTimerOn = false;

      if (skyPolling){
        clearInterval(skyPolling);
        skyPolling = null;
      }
      // Só para o auto quando já chegou no último frame
      if (sky.idx >= sky.images.length - 1){
        stopAutoSky();
      }
    }

  }catch(e){
    console.error('Erro no polling Skyline:', e);
    if (skyPolling){
      clearInterval(skyPolling);
      skyPolling = null;
    }
    setProcessingSky(false);
    sky.running = false;
    stopAutoSky();
  }
}

  // ---------- Inicialização ----------
  window.addEventListener('DOMContentLoaded', ()=>{
    switchScreen('heurmax');
    setProcessingMR(false);
  });
</script>
</body>
</html>
"""

# Bloco: Classe DisplayManager
# Descrição: Representa a estrutura/entidade `DisplayManager` e seus métodos.
# 
class DisplayManager:
    """Gerencia desenhos e conversão de figuras em data-URI.

    Fornece utilitários para gerar previews de peças, desenhar
    placas (usado pelo solver bruto e B&B), produzir etapas visuais
    do MaxRect e gerar textos informativos (`info.txt`).
    """

    # -------- helpers genéricos --------
    @staticmethod
    # Bloco: Função fig_to_data_uri
    # Descrição: Converte uma figura matplotlib em PNG em memória,
    #             codifica em base64 e retorna uma data-URI pronta para
    #             uso em HTML. Fecha a figura ao final para liberar
    #             recursos.
    # 
    def fig_to_data_uri(fig) -> str:
        buf = io.BytesIO()
        fig.savefig(buf, format='png', dpi=150, bbox_inches='tight')
        plt.close(fig)
        b64 = base64.b64encode(buf.getvalue()).decode('ascii')
        return f"data:image/png;base64,{b64}"

    # -------- preview de peça --------
    @staticmethod
    # Bloco: Função desenhar_peca_preview
    # Descrição: Gera um preview visual da peça (retângulo com
    #             dimensão `w`×`h` e rótulo com `pid`) como data-URI
    #             PNG. Usado pela interface para mostrar as entradas.
    # 
    def desenhar_peca_preview(w: int, h: int, pid: int) -> str:
        PAD = 20
        max_side = max(w, h)

        fig, ax = plt.subplots(figsize=(6, 6))
        ax.set_xlim(0, max_side + 2 * PAD)
        ax.set_ylim(0, max_side + 2 * PAD)
        ax.set_aspect('equal')
        ax.axis('off')

        col = PAD + (max_side - w) / 2
        lin = PAD + (max_side - h) / 2

        ax.add_patch(
            patches.Rectangle(
                (col, lin),
                w,
                h,
                linewidth=2,
                edgecolor='black',
                facecolor='#a7f3d0',
                alpha=0.9,
            )
        )
        ax.text(
            col + w / 2,
            lin + h / 2,
            f"P{pid}\n{w}×{h} cm",
            ha='center',
            va='center',
            fontsize=14,
            fontweight='bold',
            color='#111827',
        )
        ax.set_title(
            f"Peça {pid} — {w}×{h} cm",
            fontsize=14,
            fontweight='bold',
        )

        return DisplayManager.fig_to_data_uri(fig)

    # -------- desenho de placa (bruto / BB) --------
    @staticmethod
    # Bloco: Função desenhar_placa_png
    # Descrição: Desenha a placa completa (contorno, margem, grade)
    #             e todas as peças alocadas, adicionando rótulos e
    #             salvando a figura como PNG no caminho `destino`.
    # 
    def desenhar_placa_png(placa: "Placa", idx: int, destino: Path) -> None:
        fig, ax = plt.subplots(1, 1, figsize=(8, 6))
        ax.set_xlim(0, PLACA_LARGURA)
        ax.set_ylim(0, PLACA_ALTURA)
        ax.set_aspect('equal')
        ax.grid(True, alpha=0.25)

        ax.set_title(f'Placa {idx}', fontsize=14, fontweight='bold')
        ax.set_xlabel('Largura (cm)')
        ax.set_ylabel('Altura (cm)')

        ax.add_patch(
            patches.Rectangle(
                (0, 0),
                PLACA_LARGURA,
                PLACA_ALTURA,
                linewidth=2.5,
                edgecolor='black',
                facecolor='lightgray',
                alpha=0.25,
            )
        )
        ax.add_patch(
            patches.Rectangle(
                (MARGEM, MARGEM),
                PLACA_LARGURA - 2 * MARGEM,
                PLACA_ALTURA - 2 * MARGEM,
                linewidth=1.5,
                edgecolor='#6b7280',
                facecolor='none',
                linestyle='--',
            )
        )

        cmap = matplotlib.colormaps['Set3'].colors
        for p in placa.pecas:
            color = cmap[(p.id) % len(cmap)]
            ax.add_patch(
                patches.Rectangle(
                    (p.col, p.lin),
                    p.larg,
                    p.alt,
                    linewidth=2,
                    edgecolor='black',
                    facecolor=color,
                    alpha=0.8,
                )
            )
            ax.text(
                p.col + p.larg / 2,
                p.lin + p.alt / 2,
                f"P{p.id}\n{p.larg}×{p.alt}",
                ha='center',
                va='center',
                fontsize=10,
                fontweight='bold',
                color='#111827',
            )

        destino.parent.mkdir(parents=True, exist_ok=True)
        plt.tight_layout()
        fig.savefig(str(destino), dpi=150, bbox_inches='tight')
        plt.close(fig)

    # -------- helpers para MaxRect (desenho) --------
    @staticmethod
    # Bloco: Função mr_set_base
    # Descrição: Configura um eixo matplotlib com limites, grid,
    #             título e desenha o contorno/margem da placa usada
    #             pelo algoritmo MaxRect para visualização.
    # 
    def mr_set_base(ax, titulo: str) -> None:
        ax.set_xlim(0, PLACA_LARGURA)
        ax.set_ylim(0, PLACA_ALTURA)
        ax.set_aspect('equal')
        ax.grid(True, alpha=0.25)
        ax.set_title(titulo, fontsize=12, fontweight='bold')
        ax.add_patch(
            patches.Rectangle(
                (0, 0),
                PLACA_LARGURA,
                PLACA_ALTURA,
                linewidth=2,
                edgecolor='black',
                facecolor='lightgray',
                alpha=0.2,
            )
        )
        ax.add_patch(
            patches.Rectangle(
                (MARGEM, MARGEM),
                PLACA_LARGURA - 2 * MARGEM,
                PLACA_ALTURA - 2 * MARGEM,
                linewidth=1.5,
                edgecolor='#6b7280',
                facecolor='none',
                linestyle='--',
            )
        )

    @staticmethod
    # Bloco: Função mr_draw_cuts
    # Descrição: Desenha linhas auxiliares (cortes) no eixo para
    #             ilustrar como um retângulo colocado divide retângulos
    #             livres adjacentes; usado nas etapas de visualização.
    # 
    def mr_draw_cuts(ax, placed: "MaxRetanguloLivre", fr_list: List["MaxRetanguloLivre"]) -> None:
        for fr in fr_list:
            if not _intersect(fr, placed):
                continue
            # verticais
            x1 = placed.col
            x2 = placed.col + placed.larg
            y_low = max(fr.lin, placed.lin)
            y_high = min(fr.lin + fr.alt, placed.lin + placed.alt)
            ax.plot([x1, x1], [y_low, y_high], linewidth=2.0, color='#f97316')
            ax.plot([x2, x2], [y_low, y_high], linewidth=2.0, color='#f97316')
            # horizontais
            y1 = placed.lin
            y2 = placed.lin + placed.alt
            x_low = max(fr.col, placed.col)
            x_high = min(fr.col + fr.larg, placed.col + placed.larg)
            ax.plot([x_low, x_high], [y1, y1], linewidth=2.0, color='#f97316')
            ax.plot([x_low, x_high], [y2, y2], linewidth=2.0, color='#f97316')

    @staticmethod
    # Bloco: Função mr_draw_stage
    # Descrição: Gera e salva uma imagem representando um estágio do
    #             processo MaxRect (`pre`, `split`, `after`) para as
    #             placas fornecidas, destacando retângulos colocados
    #             e retângulos livres antes/depois da operação.
    # 
    def mr_draw_stage(
        plates: List["MaxPlaca"],
        plate_idx: int,
        stage: str,
        destino: Path,
        placed: "MaxRetanguloLivre" | None = None,
        old_free: List["MaxRetanguloLivre"] | None = None,
        new_free: List["MaxRetanguloLivre"] | None = None,
    ) -> None:
        """
        stage ∈ {"pre","split","after"}
        """
        cols = len(plates)
        fig, axes = plt.subplots(1, cols, figsize=(8 * cols, 6))
        if not isinstance(axes, (list, np.ndarray)):
            axes = [axes]

        cmap = matplotlib.colormaps['Set3'].colors

        for i, pl in enumerate(plates):
            ax = axes[i]
            DisplayManager.mr_set_base(ax, f"Placa {i+1} — {stage.upper()}")

            # peças já colocadas
            for p in pl.placed:
                ax.add_patch(
                    patches.Rectangle(
                        (p.col, p.lin),
                        p.larg,
                        p.alt,
                        linewidth=2,
                        edgecolor='black',
                        facecolor=cmap[(p.id) % len(cmap)],
                        alpha=0.85,
                    )
                )
                ax.text(
                    p.col + p.larg / 2,
                    p.lin + p.alt / 2,
                    f"P{p.id}",
                    ha='center',
                    va='center',
                    fontsize=10,
                    fontweight='bold',
                )

            # retângulos livres padrão
            for fr in pl.free:
                ax.add_patch(
                    patches.Rectangle(
                        (fr.col, fr.lin),
                        fr.larg,
                        fr.alt,
                        linewidth=1.2,
                        edgecolor='#0284c7',
                        facecolor='none',
                        linestyle=':',
                    )
                )

            if i == plate_idx:
                if stage == 'pre':
                    if old_free:
                        for fr in old_free:
                            ax.add_patch(
                                patches.Rectangle(
                                    (fr.col, fr.lin),
                                    fr.larg,
                                    fr.alt,
                                    linewidth=1.8,
                                    edgecolor='#0369a1',
                                    facecolor='none',
                                    linestyle='--',
                                )
                            )
                    if placed:
                        ax.add_patch(
                            patches.Rectangle(
                                (placed.col, placed.lin),
                                placed.larg,
                                placed.alt,
                                linewidth=3,
                                edgecolor='#ef4444',
                                facecolor='none',
                            )
                        )
                        DisplayManager.mr_draw_cuts(ax, placed, old_free or [])

                elif stage == 'split':
                    old_set = set(fr.como_tupla() for fr in (old_free or []))
                    new_set = set(fr.como_tupla() for fr in (new_free or []))
                    removed = old_set - new_set
                    added = new_set - old_set

                    for (col, lin, larg, alt) in removed:
                        ax.add_patch(
                            patches.Rectangle(
                                (col, lin),
                                larg,
                                alt,
                                linewidth=2.2,
                                edgecolor='#d946ef',
                                facecolor='none',
                                linestyle='-',
                            )
                        )
                    for (col, lin, larg, alt) in added:
                        ax.add_patch(
                            patches.Rectangle(
                                (col, lin),
                                larg,
                                alt,
                                linewidth=2.2,
                                edgecolor='#22c55e',
                                facecolor='none',
                                linestyle='-',
                            )
                        )
                    if placed:
                        ax.add_patch(
                            patches.Rectangle(
                                (placed.col, placed.lin),
                                placed.larg,
                                placed.alt,
                                linewidth=2.5,
                                edgecolor='#ef4444',
                                facecolor='none',
                            )
                        )
                elif stage == 'after':
                    # estado final já desenhado
                    pass

        destino.parent.mkdir(parents=True, exist_ok=True)
        plt.tight_layout()
        fig.savefig(str(destino), dpi=150, bbox_inches='tight')
        plt.close(fig)
   

    @staticmethod
    # Bloco: Função info_lines_from_plates
    # Descrição: Monta o conteúdo textual para `info.txt` a partir
    #             da lista de placas, incluindo resumo de custo total,
    #             tempo de execução e linhas detalhadas por placa.
    # 
    def info_lines_from_plates(placas: List["Placa"], custo_total: float, tempo: float) -> str:
        linhas = [
            f"Placas: {len(placas)}",
            f"Custo: R${custo_total:.2f}",
            f"Tempo: {tempo:.3f}s",
            "",
            "[Por placa]",
        ]
        for i, pl in enumerate(placas, start=1):
            linhas.append(
                f"Placa {i:02d}: Chapa R${PLACA_CUSTO:.2f} "
                f"| Laser R${pl.laser_corte:.2f} "
                f"| Total R${(PLACA_CUSTO + pl.laser_corte):.2f}"
            )
        return "\n".join(linhas) + "\n"

    @staticmethod
    # Bloco: Função info_lines_maxrect
    # Descrição: Gera as linhas de texto para o `info.txt` do
    #             MaxRect, incluindo custo agregado (placas + laser),
    #             tempo e linhas por placa com custo de laser.
    # 
    def info_lines_maxrect(plates: List["MaxPlaca"], elapsed: float) -> str:
        total = len(plates) * PLACA_CUSTO + sum(p.laser_cost for p in plates)
        linhas = [
            f"Placas: {len(plates)}",
            f"Custo: R${total:.2f}",
            f"Tempo: {elapsed:.3f}s",
            "",
            "[Por placa]",
        ]
        for i, pl in enumerate(plates, start=1):
            linhas.append(
                f"Placa {i:02d}: Chapa R${PLACA_CUSTO:.2f} "
                f"| Laser R${pl.laser_cost:.2f} "
                f"| Total R${PLACA_CUSTO + pl.laser_cost:.2f}"
            )
        return "\n".join(linhas) + "\n"

@dataclass
# Bloco: Classe Peca
# Descrição: Representa a estrutura/entidade `Peca` e seus métodos.
# 
class Peca:
    largura: int
    altura: int
    id: int
    x: int = 0
    y: int = 0
    # Compatibilidade: alias de nomes alternativos usados pelo Max* solvers
    @property
    # Bloco: Função col
    # Descrição: Getter compatível para a coordenada horizontal (`x`).
    #             Fornece interface esperada por outros componentes.
    # 
    def col(self) -> int:
        return self.x

    @col.setter
    # Bloco: Função col
    # Descrição: Setter compatível para a coordenada horizontal (`x`);
    #             atualiza `self.x` a partir do valor fornecido.
    # 
    def col(self, v: int) -> None:
        self.x = v

    @property
    # Bloco: Função lin
    # Descrição: Getter compatível para a coordenada vertical (`y`).
    # 
    def lin(self) -> int:
        return self.y

    @lin.setter
    # Bloco: Função lin
    # Descrição: Setter compatível para a coordenada vertical (`y`).
    # 
    def lin(self, v: int) -> None:
        self.y = v

    @property
    # Bloco: Função larg
    # Descrição: Propriedade compatível que retorna o atributo
    #             `largura` da peça (alias para uso por solvers).
    # 
    def larg(self) -> int:
        return self.largura

    @property
    # Bloco: Função alt
    # Descrição: Propriedade compatível que retorna o atributo
    #             `altura` da peça (alias para uso por solvers).
    # 
    def alt(self) -> int:
        return self.altura

# Bloco: Classe Placa
# Descrição: Representa a estrutura/entidade `Placa` e seus métodos.
# 
class Placa:
    # Bloco: Método __init__
    # Descrição: Método da classe; comportamento: (ver implementação abaixo).
    # 
    def __init__(self):
        self.largura = PLACA_LARGURA
        self.altura  = PLACA_ALTURA
        self.ocupacao = [[False] * self.largura for _ in range(self.altura)]
        self.pecas: List[Peca] = []
        self.laser_corte: float = 0.0

    # ---- helpers de ocupação / remoção ----
    # Bloco: Função desocupar_espaco
    # Descrição: Remove marcações de ocupação na matriz `ocupacao`
    #             da placa para a região especificada por (col, lin,
    #             larg, alt), liberando o espaço para novas alocações.
    # 
    def desocupar_espaco(self, col: int, lin: int, larg: int, alt: int) -> None:
        for yy in range(lin, lin + alt):
            row = self.ocupacao[yy]
            for xx in range(col, col + larg):
                row[xx] = False

    # Bloco: Função remover_peca
    # Descrição: Remove uma peça da placa (desmarca espaço, remove
    #             da lista `pecas` e ajusta o custo de corte a laser).
    # 
    def remover_peca(self, p: Peca, custo_laser_incremental: float) -> None:
        """
        Remove a peça 'p' da placa e desfaz o custo de laser incremental.
        """
        self.desocupar_espaco(p.col, p.lin, p.larg, p.alt)

        # peça aplicada in-place, normalmente é a última
        if self.pecas and self.pecas[-1].id == p.id:
            self.pecas.pop()
        else:
            self.pecas = [peca for peca in self.pecas if peca.id != p.id]

        self.laser_corte -= float(custo_laser_incremental)

    # Bloco: Função verificar_espaco
    # Descrição: Verifica se a área (col,lin,larg,alt) está dentro das
    #             margens permitidas e se todas as células estão livres
    #             (nenhuma sobreposição com peça existente).
    # 
    def verificar_espaco(self, col: int, lin: int, larg: int, alt: int) -> bool:
        col_min = MARGEM
        lin_min = MARGEM
        col_max = self.largura - MARGEM
        lin_max = self.altura - MARGEM
        if col < col_min or lin < lin_min or col + larg > col_max or lin + alt > lin_max:
            return False
        for yy in range(lin, lin + alt):
            row = self.ocupacao[yy]
            for xx in range(col, col + larg):
                if row[xx]:
                    return False
        return True

    # Bloco: Função ocupar_espaco
    # Descrição: Marca as células correspondentes à região (col,lin,
    #             larg,alt) como ocupadas na matriz `ocupacao`.
    # 
    def ocupar_espaco(self, col: int, lin: int, larg: int, alt: int) -> None:
        for yy in range(lin, lin + alt):
            row = self.ocupacao[yy]
            for xx in range(col, col + larg):
                row[xx] = True

    # Bloco: Função _corte_compartilhado
    # Descrição: Calcula quantos centímetros de perímetro do corte da
    #             peça seriam compartilhados com peças vizinhas — usado
    #             para estimar economia no custo de laser.
    # 
    def _corte_compartilhado(self, col: int, lin: int, larg: int, alt: int) -> int:
        comp = 0
        if lin > 0:
            row = self.ocupacao[lin - 1]
            for xx in range(col, col + larg):
                if row[xx]:
                    comp += 1
        if lin + alt < self.altura:
            row = self.ocupacao[lin + alt]
            for xx in range(col, col + larg):
                if row[xx]:
                    comp += 1
        if col > 0:
            for yy in range(lin, lin + alt):
                if self.ocupacao[yy][col - 1]:
                    comp += 1
        if col + larg < self.largura:
            for yy in range(lin, lin + alt):
                if self.ocupacao[yy][col + larg]:
                    comp += 1
        return comp

    # Bloco: Função custo_posicao
    # Descrição: Calcula o custo incremental de laser ao posicionar a
    #             peça na posição indicada, considerando perímetro e
    #             compartilhamento de bordas.
    # 
    def custo_posicao(self, col: int, lin: int, larg: int, alt: int) -> float:
        perimetro = 2 * (larg + alt)
        compartilhado = self._corte_compartilhado(col, lin, larg, alt)
        return (perimetro - compartilhado) * LASER_CUSTO_POR_CM

    # Bloco: Função melhor_posicao
    # Descrição: Varre posições válidas dentro da placa para achar a
    #             posição com menor custo de laser para a peça `p`.
    #             Retorna tupla (custo, col, lin).
    # 
    def melhor_posicao(self, p: Peca) -> Tuple[float, int, int]:
        best = (float('inf'), -1, -1)
        for lin in range(MARGEM, self.altura - MARGEM - p.alt + 1):
            for col in range(MARGEM, self.largura - MARGEM - p.larg + 1):
                if self.verificar_espaco(col, lin, p.larg, p.alt):
                    c = self.custo_posicao(col, lin, p.larg, p.alt)
                    if c < best[0]:
                        best = (c, col, lin)
        return best

    # Bloco: Função colocar
    # Descrição: Posiciona a peça `p` na placa em (col,lin), marca o
    #             espaço como ocupado, adiciona a peça à lista `pecas`
    #             e atualiza o custo de corte a laser.
    # 
    def colocar(self, p: Peca, col: int, lin: int, custo_laser_incremental: float = 0.0) -> None:
        p.col, p.lin = col, lin
        self.ocupar_espaco(col, lin, p.larg, p.alt)
        self.pecas.append(p)
        self.laser_corte += float(custo_laser_incremental)

# Bloco: Classe BaseSolver
# Descrição: Representa a estrutura/entidade `BaseSolver` e seus métodos.
# 
class BaseSolver:
    """
    Classe base para solvers (Bruto, MaxRect, Branch and Bound):
    - parsing de TXT
    - heurística gulosa de colocação (Placa)
    - salvar solução de placas
    """
    # -----------------------------------------------------------------
    # Bloco: BaseSolver
    # Métodos utilitários compartilhados pelos solvers: parser de TXT,
    # heurística de preenchimento (usada como UB inicial) e rotina de
    # gravação de soluções em disco com imagens + info.txt.
    # -----------------------------------------------------------------

    @staticmethod
    def parse_txt_content(content: str) -> List[Tuple[int, int]]:
        linhas = [ln.strip() for ln in content.splitlines() if ln.strip()]
        if not linhas:
            raise ValueError("Arquivo vazio")

        try:
            n = int(linhas[0])
        except Exception:
            raise ValueError("Primeira linha deve ser um inteiro")

        if n <= 0:
            raise ValueError("Número de peças deve ser positivo")

        if len(linhas) < 1 + n:
            raise ValueError(f"Declaradas {n} peças, mas só há {len(linhas) - 1}")

        pares: List[Tuple[int, int]] = []
        for i in range(n):
            w_h = linhas[1 + i].split()
            if len(w_h) != 2:
                raise ValueError(f"Linha {i + 2} inválida: '{linhas[1 + i]}'")
            w, h = map(int, w_h)
            if w <= 0 or h <= 0:
                raise ValueError(f"Linha {i + 2}: dimensões devem ser positivas")
            pares.append((w, h))
        return pares

    @staticmethod
    # Bloco: Função calcular_solucao_gulosa
    # Descrição: Heurística gulosa que tenta alocar as peças em placas
    #             existentes escolhendo posições de menor custo; se
    #             necessário, abre novas placas. Retorna lista de
    #             placas e custo total estimado.
    # 
    def calcular_solucao_gulosa(pecas_ordenadas: List[Peca]) -> Tuple[List[Placa], float]:
        """
        Heurística de preenchimento: mesma lógica do _calcular_solucao original.
        """
        placas: List[Placa] = [Placa()]
        custo_total = PLACA_CUSTO

        for p in pecas_ordenadas:
            melhor_c = float('inf')
            best_idx = None
            bcol = blin = -1

            # tenta placas existentes
            for i, pl in enumerate(placas):
                c, col, lin = pl.melhor_posicao(p)
                if c < melhor_c:
                    melhor_c, best_idx, bcol, blin = c, i, col, lin

            # tenta nova placa
            pl_nova = Placa()
            c_n, col_n, lin_n = pl_nova.melhor_posicao(p)
            custo_nova = (PLACA_CUSTO + c_n) if c_n != float('inf') else float('inf')

            if custo_nova < melhor_c:
                pl = Placa()
                pl.colocar(p, col_n, lin_n, custo_laser_incremental=c_n)
                placas.append(pl)
                custo_total += PLACA_CUSTO + c_n
            else:
                if best_idx is None:
                    return [], float('inf')
                placas[best_idx].colocar(p, bcol, blin, custo_laser_incremental=melhor_c)
                custo_total += melhor_c

        return placas, custo_total

    @staticmethod
    # Bloco: Função salvar_solucao_placas
    # Descrição: Persiste imagens PNG de cada placa usando
    #             `DisplayManager.desenhar_placa_png` e escreve o arquivo
    #             `info.txt` contendo resumo de custo e tempo.
    # 
    def salvar_solucao_placas(out_dir: Path, placas: List[Placa], custo_total: float, tempo: float) -> None:
        out_dir.mkdir(parents=True, exist_ok=True)

        for i, pl in enumerate(placas, start=1):
            DisplayManager.desenhar_placa_png(pl, i, out_dir / f"placa_{i:02d}.png")

        info_txt = DisplayManager.info_lines_from_plates(placas, custo_total, tempo)
        (out_dir / "info.txt").write_text(info_txt, encoding='utf-8')
        BaseSolver.montar_imagem_unica(out_dir, placas)

    @staticmethod
    def montar_imagem_unica(out_dir: Path, placas: List['Placa']):
        from PIL import Image

        # Carregar SOMENTE imagens individuais
        imagens = []
        for f in sorted(out_dir.glob("placa_*.png")):
            try:
                img = Image.open(f).convert("RGB")
                imagens.append(img)
            except:
                pass

        if not imagens:
            return

        largura_total = sum(img.width for img in imagens)
        altura_maxima = max(img.height for img in imagens)

        canvas = Image.new("RGB", (largura_total, altura_maxima), (255, 255, 255))

        x_offset = 0
        for img in imagens:
            canvas.paste(img, (x_offset, 0))
            x_offset += img.width

        canvas.save(out_dir / "solucao_completa.png")

# ======================================================================
# MAXRECT (HEURÍSTICA)
# ======================================================================
# -------------------------------------------------------------------
# Bloco: Heurística MaxRect
# Implementa as estruturas auxiliares (MaxPeca, MaxRetanguloLivre,
# MaxPlaca) e o solver `SolucionadorMaxRect` que gera frames e
# um `info.txt` com resumo do custo/tempo.
# -------------------------------------------------------------------

@dataclass
# Bloco: Classe MaxPeca
# Descrição: Representa a estrutura/entidade `MaxPeca` e seus métodos.
# 
class MaxPeca:
    """Peça usada internamente pelo solver MaxRect (agora em português)."""
    larg: int
    alt: int
    id: int
    col: int = 0
    lin: int = 0
    idx_placa: int = 0
    # Compatibilidade: propriedades x,y,w,h e plate_index para uso por DisplayManager
    @property
    # Bloco: Função x
    # Descrição: Getter compatível que retorna a coordenada `col` (x)
    #             da peça usada pelo MaxRect.
    # 
    def x(self) -> int:
        return self.col

    @x.setter
    # Bloco: Função x
    # Descrição: Setter compatível para a coordenada `col` (x) da
    #             peça no contexto do MaxRect.
    # 
    def x(self, v: int) -> None:
        self.col = v

    @property
    # Bloco: Função y
    # Descrição: Getter compatível que retorna a coordenada `lin` (y)
    #             da peça usada pelo MaxRect.
    # 
    def y(self) -> int:
        return self.lin

    @y.setter
    # Bloco: Função y
    # Descrição: Setter compatível para a coordenada `lin` (y) da
    #             peça no contexto do MaxRect.
    # 
    def y(self, v: int) -> None:
        self.lin = v

    @property
    # Bloco: Função w
    # Descrição: Retorna a largura (`larg`) da peça como alias para
    #             compatibilidade com APIs internas do MaxRect.
    # 
    def w(self) -> int:
        return self.larg

    @property
    # Bloco: Função h
    # Descrição: Retorna a altura (`alt`) da peça como alias para
    #             compatibilidade com APIs internas do MaxRect.
    # 
    def h(self) -> int:
        return self.alt

    @property
    # Bloco: Função plate_index
    # Descrição: Getter que retorna o índice da placa (`idx_placa`) à
    #             qual a peça foi atribuída pelo MaxRect.
    # 
    def plate_index(self) -> int:
        return self.idx_placa

    @plate_index.setter
    # Bloco: Função plate_index
    # Descrição: Setter que atribui o índice da placa (`idx_placa`) à
    #             qual a peça pertence.
    # 
    def plate_index(self, v: int) -> None:
        self.idx_placa = v

@dataclass
# Bloco: Classe MaxRetanguloLivre
# Descrição: Representa a estrutura/entidade `MaxRetanguloLivre` e seus métodos.
# 
class MaxRetanguloLivre:
    """Retângulo livre (região disponível) utilizado pelo MaxRect.

    Campos: col, lin, larg, alt (coluna, linha, largura, altura).
    """
    col: int
    lin: int
    larg: int
    alt: int

    # Bloco: Função fits
    # Descrição: Retorna True se as dimensões (larg, alt) couberem no
    #             retângulo livre atual (sem rotação), usado para
    #             decidir alocações no MaxRect.
    # 
    def fits(self, larg: int, alt: int) -> bool:
        return (larg <= self.larg) and (alt <= self.alt)

    # Bloco: Função como_tupla
    # Descrição: Retorna uma representação em tupla
    #             `(col, lin, larg, alt)` do retângulo livre para
    #             facilitar comparações e hashing.
    # 
    def como_tupla(self) -> Tuple[int, int, int, int]:
        return (self.col, self.lin, self.larg, self.alt)
    # propriedades compatíveis (x,y,w,h)
    @property
    # Bloco: Função x
    # Descrição: Getter compatível que retorna a coordenada `col` (x)
    #             do retângulo livre / entidade usada pelo MaxRect.
    # 
    def x(self) -> int:
        return self.col

    @property
    # Bloco: Função y
    # Descrição: Getter compatível que retorna a coordenada `lin` (y)
    #             do retângulo livre / entidade usada pelo MaxRect.
    # 
    def y(self) -> int:
        return self.lin

    @property
    # Bloco: Função w
    # Descrição: Retorna a largura (`larg`) do retângulo livre.
    # 
    def w(self) -> int:
        return self.larg

    @property
    # Bloco: Função h
    # Descrição: Retorna a altura (`alt`) do retângulo livre.
    # 
    def h(self) -> int:
        return self.alt

# Bloco: Função _intersect
# Descrição: Retorna True se dois retângulos (`a` e `b`) se intersectam
#             no plano (testa separação em X e Y). Usado para detectar
#             sobreposição entre retângulos livres e colocados.
# 
def _intersect(a: MaxRetanguloLivre, b: MaxRetanguloLivre) -> bool:
    return not (
        a.col + a.larg <= b.col or
        b.col + b.larg <= a.col or
        a.lin + a.alt <= b.lin or
        b.lin + b.alt <= a.lin
    )

# Bloco: Classe MaxPlaca
# Descrição: Representa a estrutura/entidade `MaxPlaca` e seus métodos.
# 
class MaxPlaca:
    """Representa uma placa para o algoritmo MaxRect, mantendo retângulos livres e peças colocadas."""
    # Bloco: Função __init__
    # Descrição: Função pública/auxiliar; comportamento: (ver implementação abaixo).
    # 
    def __init__(self, idx: int):
        self.idx = idx
        self.W = PLACA_LARGURA
        self.H = PLACA_ALTURA

        usable = MaxRetanguloLivre(MARGEM, MARGEM, self.W - 2 * MARGEM, self.H - 2 * MARGEM)
        self.free: List[MaxRetanguloLivre] = [usable]
        self.placed: List[MaxPeca] = []
        self.grid = [[False] * self.W for _ in range(self.H)]
        self.laser_cost: float = 0.0

    # Bloco: Função __repr__
    # Descrição: Retorna uma representação textual resumida do
    #             objeto `MaxPlaca` (índice, dimensões e contagens).
    # 
    def __repr__(self) -> str:
        return f"<MaxPlaca idx={self.idx} W={self.W} H={self.H} free={len(self.free)} placed={len(self.placed)}>"

    # Bloco: Função _mark_grid
    # Descrição: Marca ou desmarca células da grade interna (`grid`)
    #             no intervalo especificado, definindo se estão ocupadas.
    # 
    def _mark_grid(self, col: int, lin: int, larg: int, alt: int, val: bool = True) -> None:
        for yy in range(lin, lin + alt):
            row = self.grid[yy]
            for xx in range(col, col + larg):
                row[xx] = val

    # Bloco: Função _shared_border
    # Descrição: Calcula quantos centímetros de borda do retângulo a
    #             ser colocado ficam adjacentes a células já marcadas
    #             na grade (uso para estimar compartilhamento de corte).
    # 
    def _shared_border(self, col: int, lin: int, larg: int, alt: int) -> int:
        comp = 0
        if lin > 0:
            row = self.grid[lin - 1]
            for xx in range(col, col + larg):
                if row[xx]:
                    comp += 1
        if lin + alt < self.H:
            row = self.grid[lin + alt]
            for xx in range(col, col + larg):
                if row[xx]:
                    comp += 1
        if col > 0:
            for yy in range(lin, lin + alt):
                if self.grid[yy][col - 1]:
                    comp += 1
        if col + larg < self.W:
            for yy in range(lin, lin + alt):
                if self.grid[yy][col + larg]:
                    comp += 1
        return comp

    # Bloco: Função _wall_contact
    # Descrição: Calcula o comprimento de contato do retângulo com as
    #             paredes/margens da placa (borda contra parede), usado
    #             como parte da heurística de custo.
    # 
    def _wall_contact(self, col: int, lin: int, larg: int, alt: int) -> int:
        c = 0
        if lin == MARGEM:
            c += larg
        if lin + alt == self.H - MARGEM:
            c += larg
        if col == MARGEM:
            c += alt
        if col + larg == self.W - MARGEM:
            c += alt
        return c

    # Bloco: Função _split_free_rectangles
    # Descrição: Divide os retângulos livres que intersectam um
    #             retângulo colocado, gerando as sobras (à esquerda,
    #             direita, cima, baixo) e removendo retângulos
    #             contidos, atualizando a lista `free`.
    # 
    def _split_free_rectangles(self, placed: MaxRetanguloLivre) -> None:
        out: List[MaxRetanguloLivre] = []
        for fr in self.free:
            if not _intersect(fr, placed):
                out.append(fr)
                continue

            # sobrou à esquerda
            if placed.col > fr.col:
                out.append(MaxRetanguloLivre(fr.col, fr.lin, placed.col - fr.col, fr.alt))
            # sobrou à direita
            if placed.col + placed.larg < fr.col + fr.larg:
                out.append(
                    MaxRetanguloLivre(
                        placed.col + placed.larg,
                        fr.lin,
                        fr.col + fr.larg - (placed.col + placed.larg),
                        fr.alt,
                    )
                )
            # sobrou em cima
            if placed.lin > fr.lin:
                out.append(MaxRetanguloLivre(fr.col, fr.lin, fr.larg, placed.lin - fr.lin))
            # sobrou embaixo
            if placed.lin + placed.alt < fr.lin + fr.alt:
                out.append(
                    MaxRetanguloLivre(
                        fr.col,
                        placed.lin + placed.alt,
                        fr.larg,
                        fr.lin + fr.alt - (placed.lin + placed.alt),
                    )
                )

        # prune contidos
        pruned: List[MaxRetanguloLivre] = []
        for i, r in enumerate(out):
            contained = False
            for j, s in enumerate(out):
                if i == j:
                    continue
                if (r.col >= s.col and r.lin >= s.lin and
                    r.col + r.larg <= s.col + s.larg and
                    r.lin + r.alt <= s.lin + s.alt):
                    contained = True
                    break
            if not contained:
                if r.larg > 0 and r.alt > 0:
                    pruned.append(r)
        self.free = pruned

    # Bloco: Função _thin_penalty
    # Descrição: Calcula penalidade para espaços residuais muito
    #             estreitos (thin gaps) que são indesejáveis; usada na
    #             comparação de posições para evitar espaços ruins.
    # 
    def _thin_penalty(self, leftover_h: int, leftover_v: int) -> float:
        pen = 0.0
        if leftover_h < THIN_GAP_CM:
            pen += (THIN_GAP_CM - leftover_h) * THIN_PENAL
        if leftover_v < THIN_GAP_CM:
            pen += (THIN_GAP_CM - leftover_v) * THIN_PENAL
        return pen

    # Bloco: Função max_melhor_posicao
    # Descrição: Função pública/auxiliar; comportamento: (ver implementação abaixo).
    # 
    def max_melhor_posicao(self, piece: MaxPeca):
        best_score = None
        best = (float('inf'), -1, -1, -1, None)
        for k, fr in enumerate(self.free):
            if not fr.fits(piece.larg, piece.alt):
                continue

            col, lin = fr.col, fr.lin
            leftover_h = fr.larg - piece.larg
            leftover_v = fr.alt - piece.alt

            short_fit = min(leftover_h, leftover_v)
            long_fit  = max(leftover_h, leftover_v)

            shared = self._shared_border(col, lin, piece.larg, piece.alt)
            walls  = self._wall_contact(col, lin, piece.larg, piece.alt)
            contact = shared + walls

            perim = 2 * (piece.larg + piece.alt)
            laser = (perim - shared) * LASER_CUSTO_POR_CM
            thin  = self._thin_penalty(leftover_h, leftover_v)

            score = (short_fit, long_fit, thin, -contact, laser)

            if best_score is None or score < best_score:
                best_score = score
                best = (laser, col, lin, k, score)

        return best

    # Bloco: Função max_colocar_e_deltas
    # Descrição: Executa a colocação de uma `MaxPeca` numa `MaxPlaca`,
    #             atualiza a grade, divide retângulos livres, atualiza
    #             o custo de laser e retorna o retângulo colocado e os
    #             vetores `old_free`/`new_free` para desenho.
    # 
    def max_colocar_e_deltas(
        self,
        piece: MaxPeca,
        col: int,
        lin: int,
        _free_idx: int,
        laser_inc: float,
    ):
        old_free = [MaxRetanguloLivre(r.col, r.lin, r.larg, r.alt) for r in self.free]

        piece.col, piece.lin = col, lin
        piece.idx_placa = self.idx
        self.placed.append(piece)
        self._mark_grid(col, lin, piece.larg, piece.alt, True)

        placed_rect = MaxRetanguloLivre(col, lin, piece.larg, piece.alt)
        self._split_free_rectangles(placed_rect)

        self.laser_cost += float(laser_inc)
        new_free = [MaxRetanguloLivre(r.col, r.lin, r.larg, r.alt) for r in self.free]
        return placed_rect, old_free, new_free

# Bloco: Função max_desenhar_etapa
# Descrição: Função wrapper que invoca `DisplayManager.mr_draw_stage`
#             para desenhar um estágio do MaxRect (pré/split/after).
# 
def max_desenhar_etapa(
    plates: List[MaxPlaca],
    plate_idx: int,
    stage: str,
    destino: Path,
    placed: MaxRetanguloLivre = None,
    old_free: List[MaxRetanguloLivre] = None,
    new_free: List[MaxRetanguloLivre] = None,
):
    return DisplayManager.mr_draw_stage(
        plates=plates,
        plate_idx=plate_idx,
        stage=stage,
        destino=destino,
        placed=placed,
        old_free=old_free,
        new_free=new_free,
    )

# Bloco: Função max_info_linhas
# Descrição: Função wrapper que delega a geração das linhas de
#             `info.txt` para `DisplayManager.info_lines_maxrect`.
# 
def max_info_linhas(plates: List[MaxPlaca], elapsed: float) -> str:
    return DisplayManager.info_lines_maxrect(plates, elapsed)

# Bloco: Classe SolucionadorMaxRect
# Descrição: Representa a estrutura/entidade `SolucionadorMaxRect` e seus métodos.
# 
class SolucionadorMaxRect(BaseSolver):
    """
    Solver da heurística MaxRect (com desenho de passos).
    """

    # Bloco: Função __init__
    # Descrição: Função pública/auxiliar; comportamento: (ver implementação abaixo).
    # 
    def __init__(self, frames_dir: Path = MAXRECT_DIR):
        self.frames_dir = frames_dir

    def _build_orders(self, pairs: List[Tuple[int, int]]) -> List[List[Tuple[int, int, int]]]:
        base = [(w, h, i + 1) for i, (w, h) in enumerate(pairs)]
        orders: List[List[Tuple[int, int, int]]] = []

        # alguns critérios determinísticos
        orders.append(sorted(base, key=lambda t: t[0] * t[1], reverse=True))     # área
        orders.append(sorted(base, key=lambda t: max(t[0], t[1]), reverse=True)) # maior lado
        orders.append(sorted(base, key=lambda t: t[1], reverse=True))            # altura
        orders.append(sorted(base, key=lambda t: t[0], reverse=True))            # largura
        orders.append(sorted(base, key=lambda t: 2 * (t[0] + t[1]), reverse=True))  # perímetro

        # alguns random restarts
        for _ in range(RAND_RESTARTS):
            tmp = base[:]
            random.shuffle(tmp)
            orders.append(tmp)

        return orders

    # Bloco: Função _run
    # Descrição: Função interna que executa uma ordem de peças
    #             aplicada ao algoritmo MaxRect; pode gerar imagens
    #             de passo (`draw_steps`) e retorna placas e custo.
    # 
    def _run(self, order: List[Tuple[int, int, int]], draw_steps: bool) -> Tuple[List[MaxPlaca], float]:
        plates: List[MaxPlaca] = [MaxPlaca(0)]
        t0 = time.time()
        step = 0

        for (w, h, pid) in order:
            piece = MaxPeca(w, h, pid)

            best_tuple = (None, float('inf'), -1, -1, -1, -1)
            id_placa = -1

            # tenta placas existentes
            for pid_plate, pl in enumerate(plates):
                laser, col, lin, k, score = pl.max_melhor_posicao(piece)
                if score is None:
                    continue
                if best_tuple[0] is None or score < best_tuple[0]:
                    best_tuple = (score, laser, col, lin, k, pid_plate)
                    id_placa = pid_plate

            # tenta abrir nova placa
            new_pl = MaxPlaca(len(plates))
            laser2, col2, lin2, k2, score2 = new_pl.max_melhor_posicao(piece)

            delta_exist = best_tuple[1] if best_tuple[0] is not None else float('inf')
            delta_new   = (laser2 + PLACA_CUSTO) if score2 is not None else float('inf')

            use_new = (
                (delta_new < delta_exist) or
                (
                    math.isfinite(delta_exist) and math.isfinite(delta_new) and
                    abs(delta_new - delta_exist) < 1e-9 and
                    (score2 is not None and (best_tuple[0] is None or score2 < best_tuple[0]))
                )
            )

            if use_new:
                plates.append(new_pl)
                id_placa = len(plates) - 1

                if draw_steps:
                    placed_rect = MaxRetanguloLivre(col2, lin2, w, h)
                    max_desenhar_etapa(
                        plates,
                        id_placa,
                        "pre",
                        self.frames_dir / f"step_{step:03d}_pre.png",
                        placed=placed_rect,
                        old_free=[MaxRetanguloLivre(MARGEM, MARGEM, new_pl.W - 2 * MARGEM, new_pl.H - 2 * MARGEM)],
                    )

                placed, old_free, new_free = new_pl.max_colocar_e_deltas(
                    piece,
                    col2,
                    lin2,
                    k2,
                    laser_inc=laser2,
                )

                if draw_steps:
                    max_desenhar_etapa(
                        plates,
                        id_placa,
                        "split",
                        self.frames_dir / f"step_{step:03d}_split.png",
                        placed=placed,
                        old_free=old_free,
                        new_free=new_free,
                    )
                    max_desenhar_etapa(
                        plates,
                        id_placa,
                        "after",
                        self.frames_dir / f"step_{step:03d}_after.png",
                    )
            else:
                if best_tuple[2] < 0:
                    # não coube em nenhuma placa (raro)
                    continue

                pid_pl = best_tuple[5]
                id_placa = pid_pl
                pl = plates[id_placa]
                placed_rect = MaxRetanguloLivre(best_tuple[2], best_tuple[3], w, h)

                if draw_steps:
                    max_desenhar_etapa(
                        plates,
                        id_placa,
                        "pre",
                        self.frames_dir / f"step_{step:03d}_pre.png",
                        placed=placed_rect,
                        old_free=[MaxRetanguloLivre(r.col, r.lin, r.larg, r.alt) for r in pl.free],
                    )

                placed, old_free, new_free = pl.max_colocar_e_deltas(
                    piece,
                    best_tuple[2],
                    best_tuple[3],
                    best_tuple[4],
                    laser_inc=best_tuple[1],
                )

                if draw_steps:
                    max_desenhar_etapa(
                        plates,
                        id_placa,
                        "split",
                        self.frames_dir / f"step_{step:03d}_split.png",
                        placed=placed,
                        old_free=old_free,
                        new_free=new_free,
                    )
                    max_desenhar_etapa(
                        plates,
                        id_placa,
                        "after",
                        self.frames_dir / f"step_{step:03d}_after.png",
                    )
            step += 1

        total_cost = len(plates) * PLACA_CUSTO + sum(p.laser_cost for p in plates)
        elapsed = time.time() - t0

        if draw_steps:
            (self.frames_dir / "info.txt").write_text(
                max_info_linhas(plates, elapsed),
                encoding='utf-8',
            )

        return plates, total_cost

    # Bloco: Função executar
    # Descrição: Executa a rotina principal do solver (comportamento específico por classe; ver implementação).
    # 
    def executar(self, caminho_txt: Path | str) -> None:
        """
        Executa a heurística MaxRect:
        - limpa frames anteriores
        - gera várias ordens de peças
        - escolhe a melhor sem desenho
        - roda essa ordem com desenho detalhado
        """
        for f in self.frames_dir.glob("*.png"):
            try:
                f.unlink()
            except Exception:
                pass

        if isinstance(caminho_txt, str):
            caminho_txt = Path(caminho_txt)

        pares = self.parse_txt_content(caminho_txt.read_text(encoding='utf-8'))
        orders = self._build_orders(pares)

        best_cost = float('inf')
        best_order: List[Tuple[int, int, int]] | None = None

        # escolhe melhor sem desenhar
        for order in orders:
            plates, cost = self._run(order, draw_steps=False)
            if cost < best_cost:
                best_cost = cost
                best_order = order

        # roda melhor ordem com desenho
        if best_order is not None:
            self._run(best_order, draw_steps=True)

        _append_log('maxrect', f"[MAXRECT] Melhor custo (heurístico): {best_cost:.2f}")
        _heartbeat('maxrect', f"melhor_custo={best_cost:.2f}")

    # ---- helpers de custo / clone ----
    @staticmethod
    # Bloco: Função clone_placas
    # Descrição: Cria uma cópia profunda (deep clone) da lista de
    #             placas, incluindo matriz de ocupação, peças e custos,
    #             para uso em snapshots e retorno seguro.
    # 
    def clone_placas(placas: List[Placa]) -> List[Placa]:
        novas: List[Placa] = []
        for pl in placas:
            nova = Placa()
            nova.largura = pl.largura
            nova.altura = pl.altura
            nova.laser_corte = pl.laser_corte
            nova.ocupacao = [linha[:] for linha in pl.ocupacao]
            nova.pecas = []
            for p in pl.pecas:
                p2 = Peca(p.largura, p.altura, p.id, x=p.col, y=p.lin)
                nova.pecas.append(p2)
            novas.append(nova)
        return novas

    @staticmethod
    # Bloco: Função custo_total
    # Descrição: Calcula o custo total de uma solução como
    #             `n_placas * PLACA_CUSTO + soma(laser_corte)`.
    # 
    def custo_total(placas: List[Placa]) -> float:
        if not placas:
            return 0.0
        custo_laser = sum(pl.laser_corte for pl in placas)
        return len(placas) * PLACA_CUSTO + custo_laser

    @staticmethod
    # Bloco: Função lower_bound_future
    # Descrição: Estima um lower bound otimista para o custo das
    #             peças restantes dado o espaço livre atual e placas
    #             já alocadas; usado para poda no B&B.
    # 
    def lower_bound_future(
        placas: List[Placa],
        pecas_restantes: List[Tuple[int, int, int]],
    ) -> float:
        """
        Mesmo lower bound do código original:
        - placas mínimas por área
        - laser otimista (compartilhamento de borda)
        """
        if not pecas_restantes:
            return 0.0

        cap = (PLACA_LARGURA - 2 * MARGEM) * (PLACA_ALTURA - 2 * MARGEM)
        if cap <= 0:
            return 0.0

        # espaço livre nas placas existentes
        espacos_livres: List[int] = []
        for pl in placas:
            area_usada = sum(p.larg * p.alt for p in pl.pecas)
            area_livre = max(0, cap - area_usada)
            if area_livre > 0:
                espacos_livres.append(area_livre)

        area_livre_total = sum(espacos_livres)

        pecas_ord = sorted(pecas_restantes, key=lambda t: t[0] * t[1], reverse=True)

        pecas_em_placas_existentes = 0
        area_alocada = 0
        for (w, h, _) in pecas_ord:
            if area_alocada + w * h <= area_livre_total:
                area_alocada += w * h
                pecas_em_placas_existentes += 1
            else:
                break

        pecas_para_novas_placas = pecas_ord[pecas_em_placas_existentes:]

        # laser nas placas existentes (50% compartilhamento)
        custo_laser_existentes = 0.0
        for i in range(pecas_em_placas_existentes):
            w, h, _ = pecas_ord[i]
            perimetro = 2 * (w + h)
            custo_laser_existentes += perimetro * LASER_CUSTO_POR_CM * 0.5

        if not pecas_para_novas_placas:
            return custo_laser_existentes

        area_restante = sum(w * h for (w, h, _) in pecas_para_novas_placas)
        placas_novas_min = max(1, math.ceil(area_restante / cap))

        pecas_por_placa = max(1, len(pecas_para_novas_placas) / placas_novas_min)
        custo_laser_novas = 0.0

        for i, (w, h, _) in enumerate(pecas_para_novas_placas):
            perimetro = 2 * (w + h)
            if i % pecas_por_placa < 1:
                custo_laser_novas += perimetro * LASER_CUSTO_POR_CM
            else:
                custo_laser_novas += perimetro * LASER_CUSTO_POR_CM * 0.5

        custo_total = placas_novas_min * PLACA_CUSTO + custo_laser_existentes + custo_laser_novas
        return custo_total


# Bloco: Função max_executar
# Descrição: Função wrapper que executa o solver MaxRect (heurística) usando `SolucionadorMaxRect`.
# 
def max_executar(caminho_txt: Path | str) -> None:
    SolucionadorMaxRect().executar(caminho_txt)

# ============================================================
# Bloco: API exposta ao frontend (pywebview)
# A classe `Api` executa solvers em threads separadas, lê resultados
# em disco (imagens em base64 + `info.txt`) e fornece métodos que o
# JavaScript embutido na `pagina_html` invoca via `window.pywebview.api`.
# Não remover esses métodos — o frontend depende deles.
# ============================================================
# Bloco: Classe Api
# Descrição: Representa a estrutura/entidade `Api` e seus métodos.
# 
# ============================================================
# Bloco: API exposta ao frontend (pywebview)
# A classe Api foi limpa para conter apenas MaxRect e Skyline.
# ============================================================
class Api:
    def __init__(self):
        self.window = None
        self._mr_running = False
        self._mr_lock = threading.Lock()

        self._sky_running = False
        self._sky_lock = threading.Lock()

    def carregar_entrada_texto(self, conteudo: str):
        try:
            pares = BaseSolver.parse_txt_content(conteudo)
        except Exception as e:
            return {"imagens": [], "erro": str(e)}

        previews = []
        for i, (w, h) in enumerate(pares):
            pid = i + 1
            previews.append(DisplayManager.desenhar_peca_preview(w, h, pid))

        _save_latest_txt(conteudo)
        return {"imagens": previews}

    # ============================
    # MAXRECT (compatível com UI)
    # ============================
    def processarMaxRect(self):
        """Chamado pelo HTML — inicia o MaxRect corretamente."""
        if self._mr_running:
            return {"erro": "MaxRect já está rodando."}

        if not _last_txt_path.exists():
            return {"erro": "Nenhum arquivo TXT carregado."}

        def _run():
            with self._mr_lock:
                self._mr_running = True
            try:
                solver = SolucionadorMaxRect(frames_dir=MAXRECT_DIR)

                # limpar diretório
                shutil.rmtree(MAXRECT_DIR, ignore_errors=True)
                MAXRECT_DIR.mkdir(parents=True, exist_ok=True)

                # executar maxrect corretamente
                solver.executar(_last_txt_path)
            except Exception as e:
                _append_exception("maxrect", str(e))
            finally:
                self._mr_running = False

        threading.Thread(target=_run, daemon=True).start()
        return {"ok": True}

    def obter_resultados_maxrect(self):
        """UI polling — retorna imagens e info.txt igual à versão original."""
        files = sorted(MAXRECT_DIR.glob("*.png"))

        imgs = []
        for f in files:
            try:
                b64 = base64.b64encode(f.read_bytes()).decode("ascii")
                imgs.append(f"data:image/png;base64,{b64}")
            except:
                pass

        info = ""
        info_file = MAXRECT_DIR / "info.txt"
        if info_file.exists():
            info = info_file.read_text(encoding="utf-8")

        return {
            "processando": self._mr_running,
            "apos": {
                "imagens": imgs,
                "info_texto": info
            }
        }

    # ============================
    # SKYLINE
    # ============================
    def skyline(self):
        if self._sky_running:
            return {"erro": "Skyline já está rodando."}

        if not _last_txt_path.exists():
            return {"erro": "Nenhum TXT carregado."}

        def _run():
            with self._sky_lock:
                self._sky_running = True
            try:
                from skyline_solver import solve_skyline
                solve_skyline(_last_txt_path)
            except Exception as e:
                _append_exception("skyline", str(e))
            finally:
                self._sky_running = False

        threading.Thread(target=_run, daemon=True).start()
        return {"estado": "iniciado"}

    def get_skyline(self):
        SKY_DIR = SKYLINE_DIR
        files = list(SKY_DIR.glob("*.png"))

        files_sorted = []
        final_img = SKY_DIR / "solucao_completa.png"
        if final_img.exists():
            files_sorted.append(final_img)

        files_sorted.extend(sorted(f for f in files if f != final_img))
        files = files_sorted

        imgs = []
        for f in files:
            try:
                b64 = base64.b64encode(f.read_bytes()).decode("ascii")
                imgs.append(f"data:image/png;base64,{b64}")
            except:
                pass

        info = ""
        info_file = SKY_DIR / "info.txt"
        if info_file.exists():
            info = info_file.read_text(encoding="utf-8")

        return {
            "processando": self._sky_running,
            "apos": {"imagens": imgs, "info_texto": info}
        }

_last_txt_path: Path = INPUT_DIR / "entrada.txt"
_last_txt_lock = threading.Lock()


# Bloco: Função _save_latest_txt
# Descrição: Grava, com lock, o conteúdo TXT mais recente em `data/input/entrada.txt` para que os solvers o leiam.
# 
def _save_latest_txt(content: str) -> Path:
    """
    Salva o conteúdo do TXT mais recente que o usuário carregou.
    Os solvers usam esse caminho (_last_txt_path).
    """
    # -----------------------------------------------------------------
    # Bloco: Persistência do último arquivo TXT
    # Função utilitária que grava `entrada.txt` em `data/input` para que
    # os solvers possam ler sem dependência direta da interface.
    # -----------------------------------------------------------------
    # Bloco: Gravação atômica do arquivo de entrada usado pelos solvers
    # Mantém um lock para evitar condições de corrida entre UI e
    # threads de execução que possam ler o arquivo ao mesmo tempo.
    with _last_txt_lock:
        _last_txt_path.write_text(content, encoding="utf-8")
        return _last_txt_path

if __name__ == "__main__":
    api = Api()
    win = webview.create_window(
        "Corte de Placas - Interface",
        html=pagina_html,
        width=1920,
        height=1080,
        js_api=api,
    )
    api.window = win
    webview.start(gui="edgechromium", debug=False)