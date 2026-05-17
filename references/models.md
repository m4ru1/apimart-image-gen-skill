# APIMart Image Models — Selection Guide

Quick reference for choosing the right model. Always cross-check the price in
`pricing.json` (some entries are estimates, marked with `"verified": false`).

## Best general-purpose

| Model              | Price (1K)  | Why pick it                                     |
| ------------------ | ----------- | ----------------------------------------------- |
| `nano-banana-pro`  | $0.04       | **Default.** Best quality, native 4K, world knowledge. |
| `nano-banana`      | $0.0125     | Cheapest, fastest. Great for high volume.       |
| `nano-banana-2`    | ~$0.025     | Pro-level quality at Flash speed (newer).       |

## Best for text-in-image / typography

| Model            | Why pick it                                              |
| ---------------- | -------------------------------------------------------- |
| `qwen-image-2`   | Specialized for clear text rendering, posters, signs.    |
| `gpt-image-2`    | Industry-leading text rendering, near-perfect at 4K.     |
| `nano-banana-pro`| Strong text rendering as a side effect of overall quality.|

## Best for photorealism

| Model              | Why pick it                                  |
| ------------------ | -------------------------------------------- |
| `nano-banana-pro`  | Studio-quality, accurate lighting and detail.|
| `seedream-4-5`     | Bytedance — strong portraits, skin textures. |
| `seedream-5-lite`  | Cheaper alternative if budget matters.       |

## Best for fast iteration / cheap drafts

| Model            | Why pick it                                   |
| ---------------- | --------------------------------------------- |
| `z-image-turbo`  | Fastest and cheapest on the platform.         |
| `nano-banana`    | Sweet spot of speed, quality, and price.      |

## Distinct stylistic flavor

| Model            | Notes                                                         |
| ---------------- | ------------------------------------------------------------- |
| `grok-imagine`   | xAI's model — different aesthetic from Google/OpenAI options. |
| `wan-2-7-image`  | Alibaba — strong at certain Asian-themed compositions.        |
| `imagen-4`       | Google's earlier Imagen line — good for nature, landscapes.   |

---

## Aspect ratio (`--size`)

APIMart accepts **only ratio notation**, never pixel sizes. Sending `1024x1024`
returns `build_request_failed: invalid size`. The skill's `generate.py` will
auto-translate pixel sizes to ratios and warn you.

Common ratios:

| Use case                         | Ratio      |
| -------------------------------- | ---------- |
| Square (Instagram post, profile) | `1:1`      |
| YouTube thumbnail, wallpaper     | `16:9`     |
| Phone wallpaper, IG story/Reels  | `9:16`     |
| Standard photo                   | `4:3`      |
| Vertical photo                   | `3:4`      |
| Ultrawide / cinematic            | `21:9`     |
| Banner                           | `4:1`, `8:1` |
| Let server pick                  | `auto`     |

## Resolution (`--resolution`)

Only some models accept this parameter (see `supports_resolution` in
`pricing.json`). Values: `1K`, `2K`, `4K`. Default is `1K`.

For `nano-banana-pro` and `nano-banana-2`, 4K typically costs ~25% more than
1K/2K. Only use 4K if the user explicitly asks for high resolution — for
preview / iteration, stick to 1K.

## Other parameters

The skill's `generate.py` exposes `--prompt`, `--model`, `--size`,
`--resolution`, `--n` directly. To pass model-specific extras (e.g.,
`negative_prompt`, `seed`, `quality`), edit `generate.py`'s `submit_task`
call to forward them. Most models accept the OpenAI-compatible field set:
`prompt`, `n`, `size`, `model`.
