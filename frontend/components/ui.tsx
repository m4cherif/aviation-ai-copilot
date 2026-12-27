import { CircleAlert, LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";
import type { Resource } from "@/lib/use-resource";

export function PageHeader({ title, children }: { title: string; children: ReactNode }) {
  return (
    <header className="mb-6 max-w-3xl">
      <h1 className="text-2xl">{title}</h1>
      <p className="mt-1 text-soft">{children}</p>
    </header>
  );
}

export function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="mb-8">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <p role="status" className="flex items-center gap-2 py-6 text-soft">
      <LoaderCircle aria-hidden size={18} className="animate-spin" /> {label}…
    </p>
  );
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="panel flex flex-wrap items-center gap-3 border-bad p-4">
      <CircleAlert aria-hidden size={18} className="text-bad" />
      <p className="min-w-0 flex-1">{message}</p>
      {onRetry && (
        <button type="button" className="btn" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

/** Renders a loaded resource, or its loading or error state. */
export function Loaded<T>({ of, children }: { of: Resource<T>; children: (data: T) => ReactNode }) {
  if (of.error) return <ErrorNote message={of.error} onRetry={of.reload} />;
  if (of.data === undefined) return <Loading />;
  return children(of.data);
}

export function Figure({ label, value, note }: { label: string; value: string; note?: string | null }) {
  return (
    <div className="min-w-32 border-l-2 border-line pl-3">
      <dt className="text-xs text-soft">{label}</dt>
      <dd className="text-xl font-bold">{value}</dd>
      {note && <dd className="text-xs text-soft">{note}</dd>}
    </div>
  );
}

const SOLVER = {
  OPTIMAL: ["text-good", "proven optimal for this model"],
  FEASIBLE: ["text-warn", "valid, not proven optimal"],
} as const;

export function SolverStatus({ status, explain = false }: { status: string; explain?: boolean }) {
  const [color, text] = SOLVER[status as keyof typeof SOLVER] ?? ["text-bad", "no usable schedule"];
  return (
    <span className="whitespace-nowrap">
      <span className={`font-mono text-sm ${color}`} title={text}>
        {status}
      </span>
      {explain && <span className="text-soft"> ({text})</span>}
    </span>
  );
}
