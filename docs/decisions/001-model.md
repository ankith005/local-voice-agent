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

## Results
_Paste the table from `bench/results/<date>.md` here._

## Decision
_Model chosen, and why._
