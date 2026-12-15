# Paper (IEEE conference format)

- `main.tex`: paper source (IEEEtran, conference mode)
- `refs.bib`: references (entries from `docs/bibliography.md`, plus papers from our proposal, the tools we use, and our repository)
- `appendix_static_table.tex`: appendix table (all 48 Experiment A configurations), generated from the benchmark summaries
- `figures/`: figures used in the paper
- `make_figures_final.py`: makes the Sprint 4 figures from the benchmark runs
- `make_figures.py`: makes the Sprint 3 baseline figures (used in the draft)

Rebuild the figures (from the repo root):

```bash
python3 docs/paper/make_figures_final.py \
    benchmarks/trials/20261208-184615-adaptive \
    benchmarks/trials/20261125-211155 \
    benchmarks/trials/20261208-190754-static-adaptive
```

Build the PDF: upload this folder to Overleaf (IEEEtran is built in), or locally with
TeX Live: `cd docs/paper && latexmk -pdf main.tex`, then copy `main.pdf` to `docs/paper-final.pdf`.
