# Change map: add optional clipping, loss reduction, finetune entry point
Base: `HEAD` · Files: 3 · Functions: +3 ~3 -1

## Summary
Preprocessing gains an optional clip step and renames `clean` to `drop_missing`. `Model.loss`
takes a `reduction` argument. A new `finetune()` entry point reruns `train()` for extra epochs.

## L0 — Where this sits in the pipeline
```mermaid
flowchart LR
    A[preprocess]:::modified -->|"np.ndarray (N,)"| B[dataloader]
    B -->|"batches (bs,)"| C[model]:::modified
    C -->|"float loss"| D[train]
    D -->|"total loss"| E[finetune]:::added
    classDef added fill:#d9f2d9,stroke:#2e7d32,stroke-width:2px,color:#111
    classDef modified fill:#fff1c2,stroke:#b8860b,stroke-width:2px,color:#111
```
Stage → modules: preprocess = `pipe/preprocess.py`, dataloader = `pipe/data.py`,
model = `pipe/model.py`, train = `pipe/train.py`, finetune = `pipe/finetune.py`

## L1 — Call graph
```mermaid
flowchart LR
    subgraph n_m_pipe_data["pipe.data"]
        n_pipe_data_Loader___init__["Loader.__init__()"]:::context
    end
    subgraph n_m_pipe_finetune["pipe.finetune"]
        n_pipe_finetune_finetune["finetune()"]:::added
    end
    subgraph n_m_pipe_model["pipe.model"]
        n_pipe_model_Model_forward["Model.forward()"]:::context
        n_pipe_model_Model_loss["Model.loss()"]:::modified
    end
    subgraph n_m_pipe_preprocess["pipe.preprocess"]
        n_pipe_preprocess_clean["clean()"]:::deleted
        n_pipe_preprocess_clip["clip()"]:::added
        n_pipe_preprocess_drop_missing["drop_missing()"]:::added
        n_pipe_preprocess_normalize["normalize()"]:::modified
        n_pipe_preprocess_preprocess["preprocess()"]:::modified
    end
    subgraph n_m_pipe_train["pipe.train"]
        n_pipe_train_train["train()"]:::context
    end
    n_pipe_data_Loader___init__ --> n_pipe_preprocess_preprocess
    n_pipe_finetune_finetune --> n_pipe_train_train
    n_pipe_model_Model_loss --> n_pipe_model_Model_forward
    n_pipe_preprocess_preprocess --> n_pipe_preprocess_clip
    n_pipe_preprocess_preprocess --> n_pipe_preprocess_drop_missing
    n_pipe_preprocess_preprocess --> n_pipe_preprocess_normalize
    n_pipe_train_train -.-> n_pipe_model_Model_loss
    classDef added fill:#d9f2d9,stroke:#2e7d32,stroke-width:2px,color:#111
    classDef modified fill:#fff1c2,stroke:#b8860b,stroke-width:2px,color:#111
    classDef deleted fill:#fadada,stroke:#c62828,stroke-dasharray:4 3,color:#111
    classDef context fill:#f2f2f2,stroke:#9e9e9e,color:#333
    classDef root fill:#dde8fb,stroke:#1f5fbf,stroke-width:2px,color:#111
```

Legend: green = added, yellow = modified, red dashed = deleted, grey = unchanged caller/callee. Solid arrow = call resolved from names/imports; dotted = inferred from a unique method name (verify).

### Blast radius

| Function | Status | Location | Called by | Calls |
|---|---|---|---|---|
| `pipe.finetune:finetune` | added | src/pipe/finetune.py:3 | 0: - | train |
| `pipe.preprocess:clip` | added | src/pipe/preprocess.py:9 | 1: preprocess | - |
| `pipe.preprocess:drop_missing` | added | src/pipe/preprocess.py:6 | 1: preprocess | - |
| `pipe.model:Model.loss` | modified | src/pipe/model.py:5 | 1: train | Model.forward |
| `pipe.preprocess:normalize` | modified | src/pipe/preprocess.py:3 | 1: preprocess | - |
| `pipe.preprocess:preprocess` | modified | src/pipe/preprocess.py:12 | 1: Loader.__init__ | clip, drop_missing, normalize |
| `pipe.preprocess:clean` | deleted | (removed) | 0: - | - |

## L2 — Control flow
**`Model.loss`**: new branch on `reduction`; unknown values now raise.
```mermaid
flowchart TD
    f1(["Model.loss(self, x, reduction='sum')"]):::root
    f2[["calls ▶ self.forward"]]
    f1 --> f2
    f3{"reduction == 'mean'?"}
    f2 --> f3
    f4(["return float(y.mean())"]):::ret
    f3 -- yes --> f4
    f5{"reduction == 'sum'?"}
    f3 -- no --> f5
    f6(["return float(y.sum())"]):::ret
    f5 -- yes --> f6
    f7(["raise ValueError(reduction)"]):::err
    f5 -- no --> f7
    classDef root fill:#dde8fb,stroke:#1f5fbf,stroke-width:2px,color:#111
    classDef ret fill:#d9f2d9,stroke:#2e7d32,color:#111
    classDef err fill:#fadada,stroke:#c62828,color:#111
```

Double-bordered boxes and ▶ mark calls into this repo (drill in with `flow` on them). Diamonds are branches; hexagons are loops; dotted arrows go to exception handlers.

**`finetune`**: new entry point; note the `except ValueError` path returns `None`.
```mermaid
flowchart TD
    f1(["finetune(rows, base_epochs=1, ft_epochs=2)"]):::root
    f2[["calls ▶ train"]]
    f1 --> f2
    f3["try"]
    f2 --> f3
    f4{{"for step in range(ft_epochs)"}}
    f3 --> f4
    f5{"step #gt; 5?"}
    f4 -- each --> f5
    f6[["calls ▶ train"]]
    f5 -- no --> f6
    f6 --> f4
    f7{"except ValueError"}
    f3 -. raises .-> f7
    f8["calls print"]
    f7 --> f8
    f9(["return None"]):::ret
    f8 --> f9
    f10(["return total"]):::ret
    f4 -- done --> f10
    f5 -- break --> f10
    classDef root fill:#dde8fb,stroke:#1f5fbf,stroke-width:2px,color:#111
    classDef ret fill:#d9f2d9,stroke:#2e7d32,color:#111
    classDef err fill:#fadada,stroke:#c62828,color:#111
```

Double-bordered boxes and ▶ mark calls into this repo (drill in with `flow` on them). Diamonds are branches; hexagons are loops; dotted arrows go to exception handlers.

## Decisions in this change
- D-1 → `preprocess.normalize`: add 1e-8 to std to avoid division by zero
- D-2 → `preprocess.preprocess`: clipping is opt-in (`clip_k=None`) so default results are unchanged

## Read the diff in this order
1. `pipe/preprocess.py::preprocess`: data enters here; clipping and rename
2. `pipe/model.py::Model.loss`: signature change (default keeps old behavior)
3. `pipe/finetune.py::finetune`: new entry point, built on `train`

## Risks / worth a second look
- `normalize` changed numerically (epsilon): a Tier 2 item. Was it approved?
- `finetune` swallows `ValueError` and returns `None`: callers must handle that.
