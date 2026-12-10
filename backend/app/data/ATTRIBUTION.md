# Data attribution

`cuad_precedents.json` and `cuad_precedents_emb.npy` are derived from the
**Contract Understanding Atticus Dataset (CUAD) v1** by The Atticus Project,
licensed under the Creative Commons Attribution 4.0 International licence
(CC BY 4.0, https://creativecommons.org/licenses/by/4.0/).

- Source: https://www.atticusprojectai.org/cuad and https://github.com/TheAtticusProject/cuad
- Paper: Hendrycks, Burns, Chen and Ball, *CUAD: An Expert-Annotated NLP Dataset for
  Legal Contract Review*, NeurIPS 2021 Datasets and Benchmarks (arXiv:2103.06268).
- Changes made: clause spans labelled by CUAD's annotators were extracted from the
  408 train-split contracts, whitespace-normalised, de-duplicated, filtered to
  40–1,500 characters, and stored with their category and source contract name.
  Metadata categories (document name, parties, dates) were excluded. Embeddings
  were computed with WordLlama. The 102 test-split contracts are not included and
  are used only for evaluation. Script: `backend/scripts/build_cuad_corpus.py`.
- The underlying contracts are public filings on SEC EDGAR.
