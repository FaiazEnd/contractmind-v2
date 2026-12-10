# ContractMind retrieval architecture

ContractMind searches two collections. The contract index contains sections from the caller’s own contract. The shared precedent corpus contains labeled clauses from public commercial contracts. The Copilot uses both collections, and the Redline Synthesizer uses precedent clauses alongside the original clause and the auditor’s findings.

```mermaid
flowchart LR
    Upload["PDF, DOCX, or TXT"] --> Parse["Extract text and redact PII"]
    Parse --> Sections["Section and sentence chunking"]
    Sections --> Store["Contract chunks in PostgreSQL or SQLite"]
    Store --> Contract["Contract BM25 and weighted RRF"]
    CUAD["CUAD v1 training clauses"] --> Precedents["Precedent BM25 and weighted RRF"]
    Contract --> Copilot["Copilot answer and section references"]
    Precedents --> Copilot
    Precedents --> Redlines["Redline drafting and regeneration"]
```

## Ingestion and storage

The upload route validates the file type and size. PyMuPDF extracts PDF text and available tables, and the DOCX parser extracts paragraphs and tables. Tables become Markdown. The parser redacts recognized identifiers such as US Social Security numbers and payment card numbers, then segments the text by headings and preserves section numbers, titles, and page references. The application stores the redacted text and sections. [Ingestion code](../backend/app/api/v1/contracts.py) · [Document parser](../backend/app/services/pdf_processor.py)

The indexer packs sentences from one section into chunks with up to 900 characters of body text. A sentence longer than the limit is split, preferably at whitespace. Each chunk gets a `[Section N: Title]` prefix and is stored in `contract_chunks` with its contract ID and chunk order. Deleting a contract also purges its chunks. [Chunking and indexing code](../backend/app/services/rag_engine.py)

The bundled WordLlama model can embed chunks in 256 dimensions on CPU. PostgreSQL stores those embeddings in a pgvector column and supports cosine-distance ranking inside the database when dense retrieval is enabled. SQLite stores vectors as JSON lists and uses NumPy for optional dense scoring. Both backends store chunk text for BM25 ranking. [Storage model](../backend/app/models/chunk.py) · [Embedding loader](../backend/app/services/embeddings.py)

## Ranking and CUAD precedents

BM25 scores keyword matches after lowercasing, removing stopwords, and applying light suffix stemming. Weighted Reciprocal Rank Fusion combines ranked lists by adding `weight / (60 + rank)` for each candidate, with rank starting at one. BM25 has weight `1.0`. Both dense weights default to `0.0`, which gave the highest measured scores with the bundled vectors. Optional embedding-based chunk boundaries also default to off. If a contract query has no keyword overlap with dense retrieval off, it returns the earliest chunks in document order. [Ranking code](../backend/app/services/lexical.py) · [Retrieval benchmark](RETRIEVAL_BENCHMARK.md)

The repository bundles **7,393 CUAD v1 precedent clauses** and their precomputed embeddings. The corpus builder extracts human-labeled clause spans from the 408-contract training split, removes metadata categories, deduplicates the spans, and keeps clauses between 40 and 1,500 characters. Each result retains its category, source contract, and CC BY 4.0 license. The 102 test contracts are held out of the corpus. [Data attribution](../backend/app/data/ATTRIBUTION.md) · [Corpus builder](../backend/scripts/build_cuad_corpus.py)

## How the application uses retrieved text

- **Copilot** searches the current contract and the CUAD corpus with the user’s question. It provides up to four contract chunks, two precedent excerpts, and summaries of existing redlines to the reasoning model. The response carries section tags drawn from the retrieved passages and the precedent records. [Copilot route](../backend/app/api/v1/copilot.py)
- **Redline synthesis** searches CUAD using each risk category and its rationale. The drafting prompt includes the original clause, the auditor’s quoted evidence, and up to two precedent excerpts for each proposed edit. Custom redline regeneration also retrieves a precedent excerpt. [Redline agent](../backend/app/agents/nodes/redline_agent.py) · [Regeneration route](../backend/app/api/v1/analysis.py)
- **Risk classification** reads batches of contract sections directly, verifies quoted evidence against the source text, and combines model findings with baseline rules. Its accuracy is measured separately. [Risk detection evaluation](RISK_DETECTION_EVAL.md)

## Measured retrieval performance

The test split contains 102 CUAD contracts and 799 category-based queries. The evaluator checks whether the first retrieved chunks contain the normalized start of a labeled clause. The production weights were selected on the development split. [Benchmark protocol and full results](RETRIEVAL_BENCHMARK.md)

| In-contract retrieval | Recall@1 | Recall@3 | Recall@5 | MRR@5 |
| --- | ---: | ---: | ---: | ---: |
| v2.0 baseline with fixed chunks and term-count cosine | 0.145 | 0.257 | 0.332 | 0.208 |
| Section-bounded sentence chunks with weighted RRF and dense weight `0.0` | 0.499 | 0.702 | 0.773 | 0.607 |

The separate precedent check measured category precision@5 of `0.672` at dense weight `0.0`, `0.650` at `0.5`, and `0.611` at `1.0` across 36 category-description queries. [Precedent retrieval results](RETRIEVAL_BENCHMARK.md)

## Limits

- Ranking depends on the extracted text, detected headings, and overlapping terms. Scanned PDFs without a text layer may need OCR before upload, and differently worded clauses can be hard to retrieve.
- Recall is measured per retrieved chunk on the CUAD benchmark, and chunk sizes differ between systems. Answer correctness, drafting quality, and legal applicability require separate evaluation.
- The precedent corpus reflects CUAD’s public commercial contracts and labeled categories. Results are examples of contract language, and the Copilot and redline prompts receive only short excerpts.
