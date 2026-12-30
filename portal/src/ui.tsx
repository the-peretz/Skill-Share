import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { CircleAlert, LoaderCircle, Plus, RefreshCw } from "lucide-react";
import type { Group } from "./model";
import { hiddenSummary, splitHidden, codePoint } from "./hidden";

// The original characters stay in the page so copied text is unchanged. The code
// points are drawn by CSS, and each marker is isolated to contain direction marks.
export function Visible({ text = "" }: { text?: string | null }) {
  return splitHidden(text ?? "").map((part, i) =>
    part.hidden ? (
      <span
        key={i}
        className="hidden-char"
        title="Non-printing characters"
        data-code={Array.from(part.text, codePoint).join(" ")}
      >
        {part.text}
      </span>
    ) : (
      part.text
    ),
  );
}
export function HiddenNotice({ text }: { text: string }) {
  const { count, codes } = hiddenSummary(text);
  return count ? (
    <span role="status" className="hidden-notice">
      Non-printing characters: {count} ({codes.slice(0, 12).join(", ")}
      {codes.length > 12 ? ", …" : ""})
    </span>
  ) : null;
}
// Adds the notice to a field whose value the form, not React, holds.
export function Noticed({
  initial = "",
  children,
}: {
  initial?: string | null;
  children: (watch: (e: { target: { value: string } }) => void) => ReactNode;
}) {
  const [text, set] = useState(initial ?? "");
  return (
    <>
      {children((e) => set(e.target.value))}
      <HiddenNotice text={text} />
    </>
  );
}

export function ErrorMessage({ message }: { message: string }) {
  return message ? (
    <div role="alert" className="notice">
      <CircleAlert size={18} />
      {message}
    </div>
  ) : null;
}
export function useAction() {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  function clearError() {
    setError("");
  }
  async function run(fn: () => Promise<unknown>) {
    if (busy) return;
    clearError();
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Request failed");
    } finally {
      setBusy(false);
    }
  }
  return {
    run,
    busy,
    error,
    clearError,
    feedback: <ErrorMessage message={error} />,
  };
}
// The current session token, which changes when someone signs in again.
export const SessionToken = createContext("");
export function Resource<T>({
  load,
  children,
}: {
  load: () => Promise<T>;
  children: (value: T) => ReactNode;
}) {
  const [value, set] = useState<T>(),
    [error, fail] = useState(""),
    [attempt, retry] = useState(0),
    token = useContext(SessionToken);
  // A load that failed gets another try with the new session. Nothing was
  // rendered from it, so there are no edits to lose.
  useEffect(() => {
    if (!error) return;
    fail("");
    retry(attempt + 1);
  }, [token]);
  // Parents key the resource by route and request parameters.
  useEffect(() => {
    let active = true;
    load()
      .then((v) => {
        if (active) set(v);
      })
      .catch((e) => {
        if (active) fail(e.message);
      });
    return () => {
      active = false;
    };
  }, [attempt]);
  if (error)
    return (
      <div>
        <ErrorMessage message={error} />
        <button
          onClick={() => {
            fail("");
            retry(attempt + 1);
          }}
        >
          Try again
        </button>
      </div>
    );
  return value === undefined ? (
    <p role="status" className="row">
      <LoaderCircle className="spin" /> Loading…
    </p>
  ) : (
    children(value)
  );
}
export function Title({
  title,
  description,
  children,
}: {
  title: ReactNode;
  description?: string;
  children?: ReactNode;
}) {
  return (
    <header className="heading">
      <div>
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      <div className="row">{children}</div>
    </header>
  );
}
export function Badge({ value }: { value: string }) {
  return <span className={"badge " + value}>{value}</span>;
}
export function Refresh({ refresh }: { refresh: () => void }) {
  return (
    <button onClick={refresh} title="Refresh" aria-label="Refresh">
      <RefreshCw />
    </button>
  );
}
export function SubmitLink() {
  return (
    <a className="button primary" href="#submit">
      <Plus />
      Submit skill
    </a>
  );
}
export function Options({ groups }: { groups: Group[] }) {
  return groups.map((g) => (
    <option key={g.id} value={g.id}>
      {g.name}
    </option>
  ));
}
export function ModelNotice({ admin }: { admin: boolean }) {
  return (
    <div className="notice">
      <CircleAlert />
      <div>
        <strong>Evaluation unavailable</strong>
        <p>
          {admin ? (
            <a className="gateway-link" href="#gateway">
              Configure the LLM gateway
            </a>
          ) : (
            "Ask an administrator to configure the LLM gateway"
          )}
          . Retry pending checks after setup.
        </p>
      </div>
    </div>
  );
}
export function ModelDisclosure() {
  return (
    <p>
      The configured model receives the instructions and input. Leave out
      secrets and sensitive data.
    </p>
  );
}
