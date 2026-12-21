# 001 – Which local model

Status: **open** (waiting for benchmark results from the laptop)

## Constraint
RTX 4050 Laptop with 6 GB VRAM. The model plus its working memory must fit fully on
the GPU ("On GPU" 100% in the benchmark), or replies slow down several times.
Lighter is better: it keeps VRAM and RAM free for the rest of the laptop.

## Candidates (December 2026), lightest first
| Model | Approx. size (4-bit) | Why it's on the list |
|---|---|---|
| `qwen3.5:2b` | ~2 GB | Lightest model from the strongest small family. |
| `llama3.2:3b` | ~2 GB | Widely used small tool-caller; reviewers call it fine for single-tool commands, weak at multi-step plans. |
| `qwen3.5:4b` | ~3.4 GB | Best-reviewed small model for tool use (TAU2-Bench ~80, vendor-reported). |

Worth trying later: `bonsai-2:4b` (ternary weights, ~1.6 GB, tools support) once
it has independent reviews; tool-specialised tiny models such as `functiongemma`.
Avoid going below 4-bit (Q4_K_M): reviewers report tool calls break before chat does.

## Design choice that makes a lighter model viable
Known commands ("start work", "open spotify") go through a fast path that matches
them directly, without the LLM. The model only handles what the fast path can't,
so it needs to be good at choosing tools, not at everything.

## Results (2026-12-21, RTX 4050 Laptop 6 GB)
| Model | Accuracy | Median reply | Load | Memory | On GPU |
|---|---|---|---|---|---|
| qwen3.5:2b | 18/22 (82%) | 0.47s | 48.1s (cold start) | 2.2 GB | 100% |
| llama3.2:3b | 16/22 (73%) | 0.25s | 14.2s | 2.4 GB | 100% |
| qwen3.5:4b | 22/22 (100%) | 0.76s | 5.3s | 2.9 GB | 100% |

Full report: `bench/results/2026-12-21_1302.md`.

## Decision
**qwen3.5:4b.** The only model that passed, with no mistakes. llama3.2:3b called tools
during small talk ("hi", "thanks"), which would mean unwanted actions on the computer.
qwen3.5:2b refused to use web search and also acted on "thanks". The 4b model is only
0.7 GB heavier, uses under half the GPU, and replies in under a second.
Fallback: qwen3.5:2b if the GPU is needed for something else.