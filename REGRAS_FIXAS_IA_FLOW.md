# REGRAS FIXAS INVIOLÁVEIS — OPERAÇÃO GOOGLE FLOW v3.4 (LEITURA OBRIGATÓRIA PARA QUALQUER IA)

Qualquer agente/IA (`forja_fila.py`, `forja_flow.py`, `studio_web.py`, workers locais) que operar o motor **`flow-turbo-studio-beta`** deve seguir **EXATAMENTE** estas regras. É **PROIBIDO** inventar regras paralelas, pausas artificiais ou "soluções da própria cabeça".

---

## 1. Potência Máxima Padrão (Sem Freios Artificiais)
1. **SEMPRE `4-em-1` fixo (`max_por_pacote_rpc=4`) 24h por dia**: PROIBIDO ativar modo "Canário 2-em-1" ou dividir vídeo em vários tokens reCAPTCHA em horário de pico.
2. **ESTEIRA CONTÍNUA (ZERO "onda parada")**: PROIBIDO esperar todos os vídeos de uma onda terminarem para disparar os próximos. Mantenha janela contínua (assim que 1 vídeo/take libera vaga, o próximo entra na hora).
3. **`FLOW_BUCKET_GOVERNOR=0` por padrão**: PROIBIDO impor pausas forçadas de 35 minutos quando o operador quer potência máxima contínua (`500 vídeos/h` conforme número de contas/IPs). Só ativar `FLOW_BUCKET_GOVERNOR=1` se o operador pedir explicitamente no `.env`.
4. **Trava de 0 Créditos (`*_low_priority`)**: Quando o modelo pedido tiver `_low_priority`, PROIBIDO cair em `veo_3_1_i2v_lite`, `veo_3_1_t2v_lite` ou `veo_3_1_r2v_lite` pagos.

---

## 2. Proteção de Sessão, Chrome Limpo & Auto-Failover entre Instâncias
5. **NUNCA apagar `localStorage._grecaptcha`, cookies, nem resetar/limpar perfil da MESMA conta Google**:
   - Pasta de perfil limpa só se usa ao abrir **outra instância/conta nova**.
   - PROIBIDO passar `forcar_novo_projeto=True` automaticamente no loop.
6. **PROIBIDO abrir Chrome com flags detectáveis de automação**:
   - NUNCA use `--disable-extensions-except`, `--disable-background-timer-throttling`, `--disable-backgrounding-occluded-windows`, `--disable-renderer-backgrounding`, `--disable-features=CalculateNativeWinOcclusion,IntensiveWakeUpThrottling` nem scripts que escondem a janela (`ocultar_chrome_barra.py`).
   - Abra o Chrome limpo apenas com `--remote-debugging-port`, `--user-data-dir`, `--load-extension`, `--no-first-run`, `--no-default-browser-check`.
7. **Failover automático entre instâncias saudáveis e standby**:
   - O `flow_rpc_direto.py` (v3.4) detecta todas as portas CDP abertas, usa 1 primária por e-mail em paralelo e mantém instâncias extras em **standby automático** (`_STANDBY_POOL_CACHE`) para desviar na hora quando qualquer porta tomar `INCOMUM` ou `THROTTLED`.

---

## 3. Regra do `maseQ` (Upload) & `PUBLIC_ERROR_USER_REQUESTS_THROTTLED`
8. **`THROTTLED` NÃO é `INCOMUM`**:
   - Quando retornar `PUBLIC_ERROR_USER_REQUESTS_THROTTLED`, **NÃO** dê F5, **NÃO** gire projeto e **NÃO** aborte o vídeo em 1 segundo.
   - PROIBIDO colocar trava de `150s` (`upload_blocked_until=150s`) que deixa contas ociosas e derruba a onda. Na v3.4 o cooldown curto de upload é **`20s` (`FLOW_UPLOAD_COOLDOWN_S=20`)** com failover automático para outra instância saudável/standby antes do disparo.
9. **Cache + Zero-`maseQ`**:
   - Avatares/frames repetidos sobem **1 única vez** por `(arquivo, porta, projeto)` via cache de `mediaId`.
   - Sempre que gerar frames por IA, prefira `gerar_imagens_lote_rpc` (`ogiZ0b`) em vez de gerar fora e subir por `maseQ`.
10. **Pinagem estrita `upload -> vídeo` na mesma instância**:
    - Todo `mediaId` pertence ao projeto/porta onde nasceu; se o upload migrar para outra instância, o vídeo inteiro vai junto para a mesma instância (zero `mediaId` cruzado).

---

## 4. Higiene de Workers & Edição
11. **PROIBIDO deixar 2 processos de lote diferentes brigando pelas mesmas portas CDP** (sempre usar 1 orquestrador de fila por vez ou respeitar o lock cross-processo em `_reservar_slot_cross_processo`).
12. **PROIBIDO deixar lotes antigos zumbis rodando FFmpeg em paralelo** com o lote atual — pause/finalize pacotes velhos e use `h264_nvenc` (GPU) na montagem.
13. **PROIBIDO inventar regras temporais ("pausar 3.5 minutos após F5", "2-em-1 noturno", etc.)**:
    - Só pare uma conta se **TODAS** as instâncias/standbys falharem inclusive no clique manual da interface web do Chrome (bloqueio real no servidor do Google); nesse caso, informe o erro bruto exato ao operador e aguarde nova conta/IP ou o resfriamento natural da conta.
