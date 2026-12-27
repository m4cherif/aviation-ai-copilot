# RAG methodology

## Corpus

18 documents: 16 written for this project and 2 copied from the MIT-licensed optimization project. They are educational and not official guidance. Each has a title, category, source, licence and version.

## Ingestion

Text is split at headings, then into chunks of at most about 150 words. Formulas and tables count by characters, because they produce more tokens than words. Users can add TXT, Markdown and PDF files with a text layer; scanned PDFs are rejected. Embeddings are cached by content.

## Search

1. **Semantic:** `all-MiniLM-L6-v2` embeddings, exact cosine search in FAISS.
2. **Keyword:** BM25.
3. **Fusion:** reciprocal rank fusion of both lists.

With 92 passages, exact search is fast enough; an approximate index would only add error.

## Insufficient evidence

If no passage reaches a cosine similarity of 0.35, the tool reports no data. The threshold was set by hand: unrelated questions scored up to about 0.30, relevant ones 0.5 or more. It has not been calibrated on a larger set. Without the embedding model, at least two query terms must match.

## Citations

Offline answers quote passages word for word. The template prefers passages that contain the rarest terms of the question and covers all of its terms. Each citation stores the chunk id, section, source, licence and excerpt.

## Documents are data

Chunks that look like instructions to the assistant are marked and left out of the index. This pattern check can miss attacks, so the other limits do not depend on it: a passage cannot add tools, change arguments or skip validation.

## Quality

See the [evaluation](evaluation-methodology.md). On this small, self-written set, keyword search alone has a higher MRR than the hybrid. The hybrid is used because it also has to handle questions that do not share the documents' vocabulary, and it supplies the similarity needed for the threshold. The current queries do not prove that advantage.
