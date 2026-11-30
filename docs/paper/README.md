# Paper (IEEE conference format)

- `main.tex`: paper source (IEEEtran, conference mode)
- `refs.bib`: references (entries [1]-[12] come from `docs/bibliography.md`)
- `figures/`: figures used in the paper
- `make_figures.py`: regenerates the data figures from the baseline run

Rebuild the figures (from the repo root):

```bash
python3 docs/paper/make_figures.py benchmarks/trials/20261125-211155
```

Build the PDF: upload this folder to Overleaf (IEEEtran is built in), or locally with
TeX Live: `cd docs/paper && latexmk -pdf main.tex`, then copy `main.pdf` to `docs/paper-draft.pdf`.
