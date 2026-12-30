import { useState } from "react";
import { buildPackage, type Inspection, type Workspace } from "./model";
import type { FileRow } from "./drafts";
import { useAction, Visible } from "./ui";

type Example = { input: string; expected: string };
type Resource = { path: string; purpose: string };
type Suggestion = {
  cases?: Inspection["cases"];
  plan?: Resource[];
  content?: string;
  path?: string;
};
type Snapshot = {
  files: FileRow[];
  cases: Example[];
  result: Suggestion;
};

export function Suggestions({
  w,
  files,
  cases,
  setFiles,
  setCases,
  failed,
  slug,
  disabled,
}: {
  w: Workspace;
  files: FileRow[];
  cases: Example[];
  setFiles: (files: FileRow[]) => void;
  setCases: (cases: Example[]) => void;
  failed?: Inspection;
  slug?: string;
  disabled: boolean;
}) {
  const { busy, feedback, run } = useAction();
  const [snapshot, set] = useState<Snapshot>();
  const [selected, choose] = useState("SKILL.md");
  const target = files.some((f) => f.path === selected) ? selected : "SKILL.md";
  const result =
    snapshot?.files === files && snapshot.cases === cases
      ? snapshot.result
      : undefined;
  const blank = cases.length === 1 && !cases[0].input && !cases[0].expected;
  const ready = !disabled && !busy && files[0].content.trim().length > 0;
  function propose(
    action: "cases" | "plan" | "resource" | "repair",
    item?: Resource,
  ) {
    run(async () => {
      set(undefined);
      const result = await w.request<Suggestion>("/authoring", {
        action,
        item,
        files: buildPackage(files, []).files,
        ...(action === "repair" && {
          slug,
          version_id: failed?.id,
          path: target,
        }),
      });
      set({ files, cases, result });
    });
  }
  const existing = files.find((f) => f.path === result?.path);
  return (
    <section className="panel stack">
      <h2>Authoring suggestions</h2>
      <p>
        The configured model receives SKILL.md and file names when you request
        cases or supporting files. Review each suggestion before use. Submission
        runs the full scan and evaluation again.
      </p>
      <div className="row">
        <button
          type="button"
          disabled={!ready || cases.length >= 8}
          onClick={() => propose("cases")}
        >
          Suggest cases
        </button>
        <button
          type="button"
          disabled={!ready || files.length >= 64}
          onClick={() => propose("plan")}
        >
          Plan supporting files
        </button>
      </div>
      {failed && (
        <div className="inset stack">
          <h3>Repair v{failed.version}</h3>
          <p>
            <Visible text={failed.reason} />
          </p>
          {failed.cases.map(
            (c, i) =>
              failed.case_results[i] === false && (
                <pre key={i}>
                  <Visible
                    text={c.input + "\nExpected " + c.contains.join(", ")}
                  />
                </pre>
              ),
          )}
          <p>
            Remove secrets first. A repair request sends the selected file, file
            names, failure reason and failed cases to the model. Compare the
            proposed replacement before submitting a new version.
          </p>
          <label>
            File to repair
            <select
              value={target}
              disabled={busy}
              onChange={(e) => {
                choose(e.target.value);
                set(undefined);
              }}
            >
              {files.map((f, i) => (
                <option key={i} value={f.path}>
                  {f.path}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            disabled={!ready}
            onClick={() => propose("repair")}
          >
            Propose repair
          </button>
        </div>
      )}
      {busy && <p role="status">Requesting suggestions…</p>}
      {feedback}
      {result && (
        <div className="stack inset">
          {result.cases?.map((c, i) => (
            <div className="stack" key={i}>
              <pre>
                <Visible
                  text={c.input + "\nExpected " + c.contains.join(", ")}
                />
              </pre>
              <button
                type="button"
                disabled={disabled || cases.length >= 8}
                onClick={() => {
                  const next = [
                    ...(blank ? [] : cases),
                    { input: c.input, expected: c.contains.join("\n") },
                  ];
                  setCases(next);
                  const remaining = result.cases?.filter(
                    (other) => other !== c,
                  );
                  set(
                    remaining?.length && next.length < 8
                      ? { files, cases: next, result: { cases: remaining } }
                      : undefined,
                  );
                }}
              >
                Use case {i + 1}
              </button>
            </div>
          ))}
          {result.plan?.map((item) => (
            <div key={item.path}>
              <p>
                <Visible text={item.purpose} />
              </p>
              <button
                type="button"
                disabled={!ready}
                onClick={() => propose("resource", item)}
              >
                Generate {item.path}
              </button>
            </div>
          ))}
          {result.path && result.content && (
            <>
              {existing && (
                <>
                  <h3>Current {existing.path}</h3>
                  <pre>
                    <Visible text={existing.content} />
                  </pre>
                </>
              )}
              <h3>Proposed {result.path}</h3>
              <pre>
                <Visible text={result.content} />
              </pre>
              <button
                type="button"
                disabled={disabled}
                onClick={() => {
                  if (!result.path || !result.content) return;
                  const next = { path: result.path, content: result.content };
                  setFiles(
                    existing
                      ? files.map((f) => (f === existing ? next : f))
                      : [...files, next],
                  );
                  set(undefined);
                }}
              >
                {existing ? "Accept repair" : "Add " + result.path}
              </button>
            </>
          )}
          <button type="button" onClick={() => set(undefined)}>
            Dismiss suggestions
          </button>
        </div>
      )}
    </section>
  );
}
