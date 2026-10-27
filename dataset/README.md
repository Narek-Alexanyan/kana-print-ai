# Dataset

Everything in `dataset/` except this file is git-ignored. Customer artwork never goes into git.

## Adding KANA artwork (the 20-image benchmark set)

1. Create `dataset/kana/` and copy the consented images into it.
   Use neutral file names: no customer names, phone numbers or order numbers.
2. Create `dataset/kana/manifest.yaml`:

```yaml
schema_version: 1
defaults:
  dpi: 300
items:
  - id: c1-logo-01            # lowercase letters, digits, - and _
    path: c1-logo-01.jpg      # relative to this manifest
    class: C1                 # C1 logo | C2 black-bg | C3 typography | C4 illustration | C5 photo/glow | X other
    print_width_mm: 250       # intended print width
    garments: [black, white]
    consent: local_only       # local_only | hosted_ok (hosted APIs only with your approval per run)
    hosted_providers: []      # e.g. [recraft] — only used when consent is hosted_ok
    notes: "Text 'Երևան 2800' must not change"
```

3. Run: `.venv/bin/kana-lab run --manifest dataset/kana/manifest.yaml --pipelines p0,p2`

Class targets from `docs/BENCHMARK_PLAN.md` §1: 4 images each of C1–C5.
