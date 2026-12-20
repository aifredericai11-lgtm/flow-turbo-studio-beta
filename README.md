# Flow Studio Kit

Standalone, pluggable Google Flow video automation engine, Brainstorming Studio, visual/audio QA, and CLI/REST/Python SDK.

Clone from GitHub, run one install command, and plug it into any pipeline via **CLI**, **HTTP REST API**, or **Python SDK**.

---

## Quick Start (1-Command Install)

### Windows
```bat
git clone <your-repo-url> flow-studio-kit
cd flow-studio-kit
install.bat
```

### macOS / Linux
```bash
git clone <your-repo-url> flow-studio-kit
cd flow-studio-kit
chmod +x install.sh && ./install.sh
```

---

## Chrome Setup (`extensao_flow_rpc` v0.5.4-clean)

1. Launch a dedicated Chrome instance with the bundled RPC extension:
   ```bash
   python cli.py chrome --port 9225
   ```
2. Sign in to `https://flow.google.com/` and open any `/project/<UUID>` tab.
3. Verify account & model capabilities (`catalogo()` auto-discovers Ultra 0-credit `veo_3_1_i2v_lite_low_priority` vs image-only accounts):
   ```bash
   python cli.py status
   ```

> **Note:** `extensao_flow_rpc` uses `flow-core.js` `v0.5.4-clean` with native `window.grecaptcha.enterprise.execute` directly (no `Object.defineProperty` hijacking), `CHUNK_MAX = 23`, `120000ms` RPC timeouts, and coalesced `jwpduf` status polling.

---

## Usage Modes

### 1. CLI
```bash
python cli.py doctor
python cli.py sanitize --prompt "your scene prompt"
python cli.py run --recipe my_recipe.json --pilots 3 --dry-run
python cli.py server --host 127.0.0.1 --port 8788
```

### 2. Python SDK
```python
from flow_engine import FlowStudioConfig, FlowClient, BatchRunner, VideoAssembler, VisualJudge

cfg = FlowStudioConfig.from_env()
client = FlowClient(cfg)
runner = BatchRunner(cfg, client=client)

# Pilot-first workflow (defaults to veo_3_1_i2v_lite_low_priority, 0 credits)
job = runner.run_pilots(recipe, count=3, dry_run=True)
print(job.status, job.completed_count)
```

### 3. HTTP REST API
Start the server (`python cli.py server`) and call:
- `GET /health`
- `GET /api/v1/engine/status`
- `GET /api/v1/jobs`
- `POST /api/v1/jobs/pilots`
- `POST /api/v1/jobs/batch`
- `POST /api/v1/safety/sanitize`
- `POST /api/v1/media/upload`
- `POST /api/v1/media/image`
- `POST /api/v1/media/video`

---

## Optional Plugin Adapters (`adapters/`)

All external integrations are disabled by default and run on a **non-blocking background dispatcher** with bounded retries and circuit breakers:
- `HttpWebhookAdapter` (`FLOW_WEBHOOK_URL`, `FLOW_WEBHOOK_TOKEN`)
- `RcloneOffloadAdapter` (`FLOW_RCLONE_REMOTE`)
- `Hub001Adapter` (`FLOW_HUB_ENABLED=1`, `FLOW_HUB_URL`)
