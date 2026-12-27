"use client";

import { Search, Trash2, Upload } from "lucide-react";
import { type FormEvent, useState } from "react";
import { IS_STATIC, postJson, remove, resource, upload } from "@/lib/api";
import { titleCase } from "@/lib/format";
import type { DocumentDetail, DocumentSummary, SearchResult, Status } from "@/lib/types";
import { useResource } from "@/lib/use-resource";
import { Markdown } from "./markdown";
import { ErrorNote, Loaded, PageHeader, Section } from "./ui";

export function KnowledgePage() {
  const documents = useResource<DocumentSummary[]>(resource("/api/v1/knowledge/documents", "documents.json"));
  const [category, setCategory] = useState("");
  const [text, setText] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  return (
    <>
      <PageHeader title="Knowledge Base">
        Educational documents on delays, operations and optimization. The Copilot quotes them with a citation.
        They are not official guidance.
      </PageHeader>
      {IS_STATIC ? (
        <p className="panel mb-6 p-4 text-sm">
          Semantic search needs the local backend, because the query must be embedded. The demo filters
          documents by title and category.
        </p>
      ) : (
        <SearchPanel categories={[...new Set(documents.data?.map((d) => d.category))]} onOpen={setOpen} />
      )}
      <Section title="Documents">
        <Loaded of={documents}>
          {(all) => {
            const needle = text.trim().toLowerCase();
            const shown = all.filter(
              (d) => (!category || d.category === category) && d.title.toLowerCase().includes(needle),
            );
            return (
              <>
                <div className="mb-3 flex flex-wrap gap-3">
                  <input aria-label="Filter by title" placeholder="Filter by title" className="field" value={text} onChange={(e) => setText(e.target.value)} />
                  <CategorySelect value={category} onChange={setCategory} options={[...new Set(all.map((d) => d.category))]} />
                </div>
                <ul className="panel divide-y divide-line">
                  {shown.map((d) => (
                    <li key={d.document_id} className="px-4 py-3">
                      <div className="flex flex-wrap items-baseline justify-between gap-2">
                        <button type="button" aria-expanded={open === d.document_id} className="text-left font-bold text-accent hover:underline" onClick={() => setOpen(open === d.document_id ? null : d.document_id)}>
                          {d.title}
                        </button>
                        <span className="text-xs text-soft">
                          {titleCase(d.category)} · {d.chunks} passages · {d.words} words
                          {d.flagged_chunks > 0 && ` · ${d.flagged_chunks} blocked as possible instructions`}
                        </span>
                      </div>
                      {open === d.document_id && (
                        <DocumentText
                          id={d.document_id}
                          onRemoved={() => {
                            setOpen(null);
                            documents.reload();
                          }}
                        />
                      )}
                    </li>
                  ))}
                  {shown.length === 0 && <li className="p-4 text-soft">No document matches.</li>}
                </ul>
              </>
            );
          }}
        </Loaded>
      </Section>
      {!IS_STATIC && <UploadPanel onAdded={documents.reload} />}
    </>
  );
}

function CategorySelect({ value, onChange, options }: { value: string; onChange: (v: string) => void; options: string[] }) {
  return (
    <select aria-label="Category" className="field" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">All categories</option>
      {options.map((c) => (
        <option key={c} value={c}>{titleCase(c)}</option>
      ))}
    </select>
  );
}

function DocumentText({ id, onRemoved }: { id: string; onRemoved: () => void }) {
  const detail = useResource<DocumentDetail>(resource(`/api/v1/knowledge/documents/${id}`, `documents/${id}.json`));
  const [error, setError] = useState<string>();
  return (
    <div className="mt-3 max-w-3xl">
      <Loaded of={detail}>
        {({ info, chunks }) => (
          <>
            <p className="mb-3 text-xs text-soft">
              {info.source} · {info.license} · version {info.version}
            </p>
            {chunks.map((c, i) => (
              <section key={c.chunk_id} className="mb-4">
                {c.section !== chunks[i - 1]?.section && <h3 className="mb-1">{c.section}</h3>}
                <Markdown text={c.text} />
              </section>
            ))}
            {info.origin === "user" && !IS_STATIC && (
              <button
                type="button"
                className="btn"
                onClick={() =>
                  remove(`/api/v1/knowledge/documents/${id}`).then(onRemoved, (e: Error) => setError(e.message))
                }
              >
                <Trash2 aria-hidden size={15} /> Remove this document
              </button>
            )}
            {error && <ErrorNote message={error} />}
          </>
        )}
      </Loaded>
    </div>
  );
}

function SearchPanel({ categories, onOpen }: { categories: string[]; onOpen: (id: string) => void }) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [state, setState] = useState<{ result?: SearchResult; error?: string; busy?: boolean }>({});
  async function submit(event: FormEvent) {
    event.preventDefault();
    setState({ busy: true });
    try {
      const body = { query, top_k: 6, category: category || null };
      setState({ result: await postJson<SearchResult>("/api/v1/knowledge/search", body) });
    } catch (error) {
      setState({ error: error instanceof Error ? error.message : "The search failed." });
    }
  }
  return (
    <Section title="Search">
      <form onSubmit={(e) => void submit(e)} className="mb-3 flex flex-wrap gap-3">
        <input aria-label="Search passages" placeholder="For example: optimality gap" className="field min-w-60 flex-1" minLength={2} maxLength={500} required value={query} onChange={(e) => setQuery(e.target.value)} />
        <CategorySelect value={category} onChange={setCategory} options={categories} />
        <button type="submit" className="btn btn-primary" disabled={state.busy}>
          <Search aria-hidden size={15} /> {state.busy ? "Searching…" : "Search"}
        </button>
      </form>
      {state.error && <ErrorNote message={state.error} />}
      {state.result && (
        <>
          <p role="status" className="mb-2 text-sm text-soft">
            {state.result.sufficient
              ? `${state.result.passages.length} passages, ${state.result.mode} search.`
              : "Nothing in the knowledge base matches closely enough to serve as evidence. Closest passages:"}
            {state.result.notes.map((n) => ` ${n}`)}
          </p>
          <ol className="space-y-2">
            {state.result.passages.map((p) => (
              <li key={p.chunk_id} className="border-l-4 border-[var(--s4)] bg-evidence px-4 py-2 text-sm">
                <p className="flex flex-wrap justify-between gap-2">
                  <button type="button" className="text-left font-bold hover:underline" onClick={() => onOpen(p.document_id)}>
                    {p.title} › {p.section}
                  </button>
                  <span className="font-mono text-xs">
                    similarity {p.similarity?.toFixed(2) ?? "n/a"} · keywords {p.keyword_score.toFixed(1)}
                  </span>
                </p>
                <p className="mt-1 line-clamp-4 whitespace-pre-line">{p.text}</p>
              </li>
            ))}
          </ol>
        </>
      )}
    </Section>
  );
}

function UploadPanel({ onAdded }: { onAdded: () => void }) {
  const status = useResource<Status>(resource("/api/v1/status", "status.json"));
  const [message, setMessage] = useState<{ text: string; error?: boolean }>();
  const [busy, setBusy] = useState(false);
  if (!status.data?.ingestion_enabled) return null;
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    setBusy(true);
    try {
      const added = await upload<DocumentDetail>("/api/v1/knowledge/documents", new FormData(form));
      const blocked = added.chunks.filter((c) => c.flagged).length;
      setMessage({ text: `Added "${added.info.title}" with ${added.chunks.length} passages.${blocked ? ` ${blocked} look like instructions to the assistant and are not searched.` : ""}` });
      form.reset();
      onAdded();
    } catch (error) {
      setMessage({ text: error instanceof Error ? error.message : "The upload failed.", error: true });
    } finally {
      setBusy(false);
    }
  }
  return (
    <Section title="Add a document">
      <form onSubmit={(e) => void submit(e)} className="panel flex flex-wrap items-end gap-3 p-4">
        <label className="text-xs text-soft">
          <span className="mb-1 block">TXT, Markdown or PDF with text, up to 5 MB</span>
          <input type="file" name="file" required accept=".txt,.md,.pdf" className="field py-1.5" />
        </label>
        <label className="text-xs text-soft">
          <span className="mb-1 block">Title (optional)</span>
          <input name="title" maxLength={200} className="field" />
        </label>
        <button type="submit" className="btn" disabled={busy}>
          <Upload aria-hidden size={15} /> {busy ? "Adding…" : "Add"}
        </button>
        <p className="w-full text-xs text-soft">
          The file stays on this machine and is available to every session of this backend. In live LLM mode,
          retrieved passages are sent to the configured provider.
        </p>
      </form>
      {message && (message.error ? <ErrorNote message={message.text} /> : <p role="status" className="mt-2">{message.text}</p>)}
    </Section>
  );
}
