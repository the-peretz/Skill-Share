import { useState } from "react";
import type { Workspace } from "./model";
import { Resource, useAction, Visible } from "./ui";

export type FileRow = { path: string; content: string };
export type Saved = { id: string; revision: number };
type Summary = Saved & {
  repair_of?: string;
  source_id?: string;
  unavailable?: boolean;
  name: string;
  slug: string;
  source: boolean;
  updated_at: string;
};
export type Resumed = Omit<Summary, "updated_at"> & {
  files: FileRow[];
  cases: { input: string; expected: string }[];
  version: string;
  description: string;
  changelog: string;
  team_id: string | null;
  department_id: string | null;
};

export function DraftControls({
  w,
  current,
  busy,
  baseSlug,
  save,
  resume,
  discard,
}: {
  w: Workspace;
  current?: Saved;
  busy: boolean;
  baseSlug?: string;
  save: (form: HTMLFormElement) => void;
  resume: (id: string) => void;
  discard: () => void;
}) {
  const removal = useAction();
  const [epoch, refresh] = useState(0);
  const [confirm, setConfirm] = useState(false);
  return (
    <section className="panel stack">
      <h2>Private drafts</h2>
      <p>
        Save incomplete work on this server. Drafts stay private and remain
        saved after submission until you discard them. Resume replaces the
        current editor contents.
      </p>
      <div className="row">
        <button
          type="button"
          disabled={busy}
          onClick={(e) => {
            setConfirm(false);
            save(e.currentTarget.form!);
          }}
        >
          Save draft
        </button>
        {current && (
          <>
            <span role="status">Saved revision {current.revision}</span>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                if (confirm) discard();
                setConfirm(!confirm);
              }}
            >
              {confirm ? "Confirm discard" : "Discard draft"}
            </button>
            {confirm && (
              <button type="button" onClick={() => setConfirm(false)}>
                Cancel
              </button>
            )}
          </>
        )}
      </div>
      {removal.feedback}
      <Resource
        key={epoch + "-" + current?.id + "-" + current?.revision}
        load={() => w.request<Summary[]>("/drafts")}
      >
        {(items) =>
          items
            .filter(
              (item) => !baseSlug || (item.source && item.slug === baseSlug),
            )
            .map((item) =>
              item.unavailable ? (
                <button
                  key={item.id}
                  type="button"
                  disabled={busy || removal.busy}
                  onClick={() => {
                    if (
                      window.confirm(
                        "Permanently discard this inaccessible draft?",
                      )
                    )
                      removal.run(async () => {
                        await w.request(
                          "/drafts/" + item.id + "?revision=" + item.revision,
                          undefined,
                          "DELETE",
                        );
                        refresh((v) => v + 1);
                      });
                  }}
                >
                  Discard inaccessible draft {item.id.slice(0, 8)}
                </button>
              ) : (
                <div key={item.id} className="between">
                  <span>
                    <Visible text={item.name || item.slug || "Untitled"} /> ·
                    revision {item.revision} ·{" "}
                    {new Date(item.updated_at).toLocaleString()}
                  </span>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      setConfirm(false);
                      resume(item.id);
                    }}
                  >
                    Resume
                  </button>
                </div>
              ),
            )
        }
      </Resource>
    </section>
  );
}

export function BundlePreview({
  w,
  apply,
  disabled,
}: {
  w: Workspace;
  apply: (files: FileRow[]) => void;
  disabled: boolean;
}) {
  const [preview, setPreview] = useState<FileRow[]>();
  const action = useAction();
  return (
    <div className="inset stack">
      <label>
        Preview .skill or ZIP
        <input
          type="file"
          accept=".skill,.zip"
          disabled={disabled || action.busy}
          onChange={(e) => {
            const file = e.currentTarget.files?.[0];
            e.currentTarget.value = "";
            if (!file) return;
            setPreview(undefined);
            action.run(async () => {
              if (
                !/\.(skill|zip)$/i.test(file.name) ||
                file.size > 2 * 1024 * 1024
              )
                throw Error("Choose a .skill or ZIP file up to 2 MiB.");
              const bytes = new Uint8Array(await file.arrayBuffer());
              let binary = "";
              for (let i = 0; i < bytes.length; i += 32768)
                binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
              const { files } = await w.request<{
                files: Record<string, string>;
              }>("/bundles/preview", { data: btoa(binary) });
              setPreview(
                Object.entries(files)
                  .sort(([a], [b]) =>
                    a === "SKILL.md"
                      ? -1
                      : b === "SKILL.md"
                        ? 1
                        : a.localeCompare(b),
                  )
                  .map(([path, content]) => ({ path, content })),
              );
            });
          }}
        />
      </label>
      <p>
        Upload to this server for validation. Review the contents before
        replacing your files. Submission still requires checks and approval.
      </p>
      {action.feedback}
      {preview && (
        <>
          {preview.map((file) => (
            <details key={file.path}>
              <summary>{file.path}</summary>
              <pre>
                <Visible text={file.content} />
              </pre>
            </details>
          ))}
          <div className="row">
            <button
              type="button"
              disabled={disabled}
              onClick={() => {
                apply(preview);
                setPreview(undefined);
              }}
            >
              Replace package
            </button>
            <button type="button" onClick={() => setPreview(undefined)}>
              Cancel preview
            </button>
          </div>
        </>
      )}
    </div>
  );
}
