# APIMart Image Skill

A Claude Code / OpenClaw / OpenCode / Codex skill for generating images via
[APIMart](https://apimart.ai)'s unified API gateway, with built-in cost
estimation, async polling, image download, and persistent usage logging.

**Stdlib only.** Pure Python 3.8+, no `pip install` required.

## What it does

- One command from your AI agent to generate via Nano Banana, Nano Banana Pro,
  GPT-Image-2, Seedream, Imagen, Qwen Image, and other models on APIMart.
- Prints the **estimated cost in USD before** every API call.
- Confirms before any single call above $0.10 (configurable) or any batch larger
  than 4 images.
- Submits the async task, polls until completion, downloads the resulting image
  to disk (because APIMart's hosted URLs expire in ~24h).
- Appends a structured record to `~/.apimart-image/usage.jsonl` so you can ask
  "what did I spend this month?" later.
- Translates user-friendly inputs ("square", "1024x1024") into APIMart's
  required ratio notation.

## Install

### Claude Code

```bash
mkdir -p ~/.claude/skills
cp -r apimart-image ~/.claude/skills/
chmod +x ~/.claude/skills/apimart-image/scripts/*.py
```

Restart Claude Code to pick up the new skill.

### OpenClaw / OpenCode

OpenClaw and OpenCode also load skills from `~/.claude/skills/`, so the install
above is enough. Alternatively put it in OpenCode's native location:

```bash
mkdir -p ~/.config/opencode/skills
cp -r apimart-image ~/.config/opencode/skills/
chmod +x ~/.config/opencode/skills/apimart-image/scripts/*.py
```

### Codex CLI

```bash
mkdir -p ~/.codex/skills
cp -r apimart-image ~/.codex/skills/
chmod +x ~/.codex/skills/apimart-image/scripts/*.py
```

### Project-local install

For a single project:

```bash
mkdir -p .claude/skills
cp -r apimart-image .claude/skills/
```

(OpenCode equivalent: `.opencode/skills/`. Codex: `.agents/skills/`.)

## Configure

Set your API key:

```bash
export APIMART_API_KEY="sk-..."   # from https://apimart.ai/keys
```

Optional environment overrides:

| Variable               | Default                                  | Purpose                          |
| ---------------------- | ---------------------------------------- | -------------------------------- |
| `APIMART_BASE_URL`     | `https://api.apimart.ai`                 | API endpoint base                |
| `APIMART_USAGE_LOG`    | `~/.apimart-image/usage.jsonl`           | Where the cost log is appended   |

## Verify pricing before heavy use

`references/pricing.json` ships with prices that are partly verified
(`"verified": true`) and partly estimated (`"verified": false`). Before any
high-volume run, double-check the unverified entries at
<https://apimart.ai/model> or in your APIMart dashboard, and edit
`pricing.json` accordingly.

Verified at time of writing:

- `nano-banana` — $0.0125 per image
- `nano-banana-pro` — $0.04 (1K/2K), $0.05 (4K)

The rest are reasonable defaults but flagged as estimates.

## Use from your agent

After install, just talk normally. The skill triggers on prompts like:

- "Generate a watercolor painting of a fox in a snowy forest."
- "Use Seedream 4.5 to make a 16:9 sunrise banner."
- "How much would 100 Instagram thumbnails cost on Nano Banana?"
- "What did I spend on AI images this month?"

The agent loads `SKILL.md`, picks model + size, calls `generate.py`, and reports
the saved file path and cost.

## Use from the command line

```bash
# Single image, default model, 1:1
python ~/.claude/skills/apimart-image/scripts/generate.py \
  --prompt "A misty forest at dawn, watercolor"

# Pick a different model and 16:9 4K, suppress confirmation
python ~/.claude/skills/apimart-image/scripts/generate.py \
  --prompt "Sci-fi neon city" \
  --model nano-banana-pro --size 16:9 --resolution 4K --yes

# Cost estimate only, no API call
python ~/.claude/skills/apimart-image/scripts/generate.py \
  --prompt "_" --model nano-banana --n 100 --dry-run

# Account balance
python ~/.claude/skills/apimart-image/scripts/check_balance.py

# Spending this month
python ~/.claude/skills/apimart-image/scripts/show_history.py --period month
```

## File layout

```
apimart-image/
├── SKILL.md                          # Metadata + workflow instructions
├── README.md                         # This file
├── scripts/
│   ├── generate.py                   # Main: cost-estimate → submit → poll → download → log
│   ├── check_balance.py              # GET /v1/account/{user,token}-balance
│   └── show_history.py               # Aggregate ~/.apimart-image/usage.jsonl
└── references/
    ├── pricing.json                  # Editable model→price table
    └── models.md                     # Which model for which job
```

## How it handles the awkward bits

- **Pixel sizes get auto-translated.** `1024x1024` → `1:1` with a warning,
  because APIMart returns `build_request_failed: invalid size` for pixel sizes.
- **Async polling is hidden.** `/v1/images/generations` returns a `task_id`
  immediately; the script polls `/v1/tasks/{task_id}` every 2s up to 5 minutes.
- **URLs are downloaded on completion.** APIMart result URLs expire ~24h after
  generation, so the script always downloads to `--output-dir` (default
  `./generated`).
- **Moderation rejections get their own exit code** (`4`), distinct from API
  errors (`3`) and timeouts (`5`), so the agent can react appropriately.
- **Confirmation gate is non-interactive-safe.** In a non-TTY context (e.g.
  Claude Code's tool-call sandbox), the agent must pass `--yes` to skip the
  prompt; otherwise the script aborts safely.

## License

MIT. Modify freely.
