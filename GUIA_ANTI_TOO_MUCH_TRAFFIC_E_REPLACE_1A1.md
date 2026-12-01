# Guia de Atualização — Anti-`TOO_MUCH_TRAFFIC` (Anti-Bucket Governor) + Replace 1:1 (`GEM_PIX_2`)

Esta atualização no `forja/flow_rpc_direto.py` resolve **4 gargalos reais** medidos em produção de alto volume no Google Flow (contas AI Ultra / Lower Priority `0` créditos + pilotos Omni Flash):

---

## 1. Anti-Bucket Governor (`TOO_MUCH_TRAFFIC` & castigo de 4h30)

### O que descobrimos em produção
* Cada conta Ultra tem um balde de **~600 operações numa janela de ~2–3h**. Quando o script metralha takes sem pausa (ex.: 620–670 takes em 2h), o Google ativa um **castigo de ~4h30 parado** (derrubando o rendimento real para ~92 takes/h).
* **Uploads externos (`maseQ`) consomem o mesmo balde**: subir 300–400 imagens vindas de contas PRO derruba o teto de takes pela metade (**~620 ➔ ~250 takes**).

### O que o `flow_rpc_direto.py` agora faz automaticamente
* Conta `takes + uploads maseQ` por conta (`_FlowEndpointState.bucket_units`).
* Ao atingir **`FLOW_BUCKET_MAX_TAKES=200`** (padrão configurável via `.env`):
  * **Com 2+ contas Ultra ativas**: faz **failover automático sem pausa** para a outra conta saudável enquanto a 1ª descansa 35 min.
  * **Com 1 conta Ultra única**: entra num **respiro preventivo automático de 35 min (`FLOW_BUCKET_COOLDOWN_MIN=35`)**, zera o contador e retoma — entregando **~170–180 takes/h contínuo** (~2× mais vídeos no dia) sem nunca disparar o castigo de 4h30.
* Emite alerta automático se os uploads `maseQ` passarem de 40 na perna, lembrando de priorizar geração **Zero-`maseQ`** direto na Ultra via `gerar_imagens_lote_rpc` (`ogiZ0b` 4-em-1: `BELUGA → GEM_PIX_2`, 0 uploads e 1/4 dos tokens).
* Inspecione o balde ao vivo via `obter_status_bucket_flow()`. Para desligar em testes pontuais: `FLOW_BUCKET_GOVERNOR=0`.

---

## 2. Higiene Zero-Leak de Abas + Proteção `auth_blocked` + Fix Unicode OpenCV
* `_sanear_abas_cdp_zero_leak`: mantém sempre no máximo 1 aba `/project/<UUID>` no Chrome CDP (preservando abas `/edit/` abertas manualmente) e encerra `omnibox-popup`/abas excedentes.
* `auth_blocked`: detecta sessão deslogada (`accounts.google.com`) e interrompe loops de reload que queimam tráfego.
* `_normalizar_imagem_9x16_sem_bordas`: usa `np.fromfile` + `cv2.imdecode` / `cv2.imencode`, eliminando falhas do OpenCV em caminhos com acento no Windows.

---

## 3. Replace 1:1 Perfeito de Avatar (`gerar_replace_1a1_gem_pix_2`)
* Para clonar 1:1 um frame real de viral trocando apenas o apresentador por um Avatar Fixo (`[frame_viral, foto_avatar]`):
  * **SEMPRE usar `GEM_PIX_2` (`🍌 Nano Banana Pro`)** — nunca `BELUGA`, pois o `BELUGA` congela o corpo do viral e gera colagem PNG de cabeça gigante.
  * **Prompt literal limpo** (sem empilhar travas extras de "mesma iluminação/ângulo/roupa/objetos" que travam o pescoço).
  * Subir a foto real do Avatar Fixo salva em disco (1 upload cacheado por projeto) em vez de gerar retratos close-up 3x4 aleatórios.
  * Em Cenas 2+, usar `[frame_viral_cena_N, f0_gerado]` em `GEM_PIX_2` para travar 100% identidade + roupa.

---

## 4. Auto-Fallback `PUBLIC_ERROR_UNSAFE_GENERATION` (`gerar_video_com_fallback_unsafe`)
* Em pilotos rodando em **Omni 1.2 Flash (`macaron_cookie_i2v_8s`)**, se um take isolado tomar falso-positivo `PUBLIC_ERROR_UNSAFE_GENERATION`, o motor cai automaticamente **apenas aquele take** para `veo_3_1_i2v_lite_low_priority` (`0` créditos) em vez de travar 5 rodadas seguidas.
* Removido o fallback silencioso de `veo_3_1_i2v_lite_low_priority` para `veo_3_1_i2v_lite` pago em `_disparar_sublote_video_rpc` / `gerar_video_rpc` (garantindo **0 créditos reais** em massa).


---

## 4. Upgrade v3.3 — Blindagem Anti-Throttled, Preservação de `_grecaptcha` e Potência Máxima (500 vídeos/h)

1. **Preservação total do Trust Anchor (`localStorage._grecaptcha`) e zero rotação automática de projetos:**
   * Removido `localStorage.removeItem('_grecaptcha')` do `recarregar_aba_flow_anti_traffic` e removida a rotação automática (`forcar_novo_projeto=True`) em `gerar_video_rpc` — apagar `_grecaptcha` ou criar projetos em loop destruía o trust score do reCAPTCHA Enterprise e bloqueava os RPCs de vídeo (`eb1hJf`/`YhhmEf`) com `PUBLIC_ERROR_UNUSUAL_ACTIVITY_TOO_MUCH_TRAFFIC`.
2. **Separação estrita `PUBLIC_ERROR_USER_REQUESTS_THROTTLED` vs `INCOMUM` (`_eh_throttled`):**
   * Quando os slots simultâneos do modo Lower Priority (0 créditos) enchem, o Flow retorna `PUBLIC_ERROR_USER_REQUESTS_THROTTLED`.
   * O motor **não** dá F5, **não** gira projeto e **não** faz failover no meio do upload (`maseQ`): apenas aguarda `10s–16s` e retenta na mesma conta (ou migra de forma limpa em vídeo já re-subindo refs via `_garantir_ref_na_conta`).
3. **Quarentena de conta bloqueada para vídeo (`video_blocked_until` — padrão 30 min via `FLOW_VIDEO_BLOCK_QUARANTINE_MIN`):**
   * Se uma conta bater `>= 2` vezes seguidas em `INCOMUM` / `TOO_MUCH_TRAFFIC` de vídeo, ela entra em quarentena e deixa de ser escolhida até para uploads/imagens — eliminando 100% do vazamento de `mediaId` entre contas.
4. **Coordenação cross-processo de cadência por porta CDP (`_reservar_slot_cross_processo`) com 0% de perda de velocidade:**
   * Usa lock de arquivo `< 1ms` por porta apenas na reserva do timestamp de disparo (dormindo fora do lock).
   * Mantém **100% da potência máxima (4-em-1 fixo, 27 workers/conta, até 500 vídeos/h)** em processo único e impede colisão de tokens reCAPTCHA se 2 workers Python rodarem ao mesmo tempo na mesma porta Chrome.
