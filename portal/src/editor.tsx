import { Community } from "./community";
import { Suggestions } from "./authoring";
import { GithubPreview, Assistance } from "./connectors";
import { useState } from "react";
import { ArrowRight, FileUp, Play, Plus, Trash2 } from "lucide-react";
import {
  buildPackage,
  readTextFile,
  readFolder,
  replaceCommunityFile,
  type Detail,
  type Inspection,
  type Workspace,
} from "./model";
import {
  ModelNotice,
  ModelDisclosure,
  Options,
  Title,
  useAction,
  HiddenNotice,
  Noticed,
} from "./ui";

import {
  BundlePreview,
  DraftControls,
  type Saved,
  type Resumed,
  type FileRow,
} from "./drafts";
type Report = { checked: number; findings: Record<string, string[]> };
function ScanPreview({
  w,
  files,
  disabled,
}: {
  w: Workspace;
  files: FileRow[];
  disabled: boolean;
}) {
  const { run, busy, feedback } = useAction();
  const [result, set] = useState<{ source: FileRow[]; report: Report }>();
  const report = result?.source === files ? result.report : undefined;
  return (
    <div className="inset stack">
      <p>
        Scan the listed files on this server without saving a version or sending
        them to a model. Review the files before uploading.
      </p>
      <button
        type="button"
        disabled={busy || disabled}
        onClick={() =>
          run(async () => {
            set(undefined);
            const report = await w.request<Report>("/scan", {
              files: buildPackage(files, []).files,
            });
            if (report.checked !== files.length || !report.findings)
              throw Error("Incomplete scan. Try again.");
            set({ source: files, report });
          })
        }
      >
        {busy ? "Scanning…" : "Scan package"}
      </button>
      {feedback}
      {report && (
        <div role="status">
          <p>
            Checked {report.checked} files.{" "}
            {Object.keys(report.findings).length
              ? "Resolve these findings before submitting."
              : "No static findings. Submission still requires checks and approval."}
          </p>
          {Object.entries(report.findings).map(([path, codes]) => (
            <p key={path}>
              <code>{path}</code> · {codes.join(", ")}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}

type Draft = { s: Detail; v: Inspection };
export function Editor({
  w,
  base,
  community,
}: {
  w: Workspace;
  base?: Draft;
  community?: boolean;
}) {
  const [files, setFiles] = useState(
    base
      ? Object.entries(base.v.files)
          .sort(([a], [b]) =>
            a === "SKILL.md" ? -1 : b === "SKILL.md" ? 1 : 0,
          )
          .map(([path, content]) => ({ path, content }))
      : [{ path: "SKILL.md", content: "" }],
  );
  const [cases, setCases] = useState(
    base
      ? base.v.cases.map((c) => ({
          input: c.input,
          expected: c.contains.join("\n"),
        }))
      : [{ input: "", expected: "" }],
  );
  const { run, feedback, busy } = useAction();
  const drafts = useAction();
  const upload = useAction();
  const [github, setGithub] = useState(false);
  const [imported, setImported] = useState(false);
  const [current, setCurrent] = useState<Saved>();
  const [sourceId, setSourceId] = useState<string>();
  const [resumed, setResumed] = useState<Resumed>();
  const [generation, setGeneration] = useState(0);
  const [discarded, setDiscarded] = useState(false);
  const failed =
    !resumed &&
    base &&
    base.s.latest.id === base.v.id &&
    base.v.status === "pending" &&
    [base.v.scan, base.v.evaluation].includes("failed")
      ? base.v
      : undefined;
  const [detached, setDetached] = useState(false);
  const repairOf = detached ? undefined : (resumed?.repair_of ?? failed?.id);
  const locked = !!base || !!resumed?.source;
  const blocked = drafts.busy || upload.busy || (community && !imported);
  function scope(fields: Record<string, FormDataEntryValue>) {
    return {
      team_id: locked
        ? base
          ? base.s.team_id
          : resumed?.team_id
        : fields.team_id || null,
      department_id: locked
        ? base
          ? base.s.department_id
          : resumed?.department_id
        : fields.department_id || null,
    };
  }
  function save(form: HTMLFormElement) {
    const fields = Object.fromEntries(new FormData(form));
    drafts.run(async () => {
      const draft = await w.request<Saved>(
        current ? "/drafts/" + current.id : "/drafts",
        {
          ...fields,
          ...scope(fields),
          source: locked,
          source_id: sourceId,
          repair_of: repairOf,
          files,
          cases,
          revision: current?.revision,
        },
        current ? "PUT" : "POST",
      );
      setCurrent(draft);
      setDiscarded(false);
    });
  }
  function resume(id: string) {
    drafts.run(async () => {
      const draft = await w.request<Resumed>("/drafts/" + id);
      setCurrent({ id: draft.id, revision: draft.revision });
      setResumed(draft);
      setDetached(false);
      setSourceId(draft.source_id);
      setGeneration((n) => n + 1);
      setDiscarded(false);
      setImported(!!draft.files[0].content.trim());
      setFiles(draft.files);
      setCases(draft.cases);
    });
  }
  function discard() {
    if (!current) return;
    drafts.run(async () => {
      await w.request(
        "/drafts/" + current.id + "?revision=" + current.revision,
        undefined,
        "DELETE",
      );
      setCurrent(undefined);
      setDiscarded(true);
    });
  }
  function replaceInstructions(content: string | null, id?: string) {
    setSourceId(id);
    setImported(content !== null);
    setFiles((rows) =>
      rows.map((f, i) => (i === 0 ? { ...f, content: content ?? "" } : f)),
    );
  }
  const { user } = w;
  async function read(file: File, index: number) {
    const content = await readTextFile(file);
    setFiles((rows) =>
      rows.map((f, i) =>
        i === index ? { path: i ? file.name : "SKILL.md", content } : f,
      ),
    );
  }
  async function submit(data: FormData) {
    if (blocked) return;
    const fields = Object.fromEntries(data);
    if (base?.s.versions.some((v) => v.version === fields.version))
      throw Error("Choose a new version number.");
    try {
      await w.request("/skills", {
        ...fields,
        changelog: String(fields.changelog).trim() || null,
        ...scope(fields),
        ...buildPackage(files, cases),
        repair_of: repairOf,
        source_id: sourceId,
      });
    } catch (e) {
      if (
        repairOf &&
        e instanceof Error &&
        e.message.startsWith("Checks or version changed")
      )
        throw Error(
          "The failed version this draft repairs has changed. Choose Detach from failed version to submit your edits as an ordinary new version.",
        );
      throw e;
    }
    location.hash = "skill/" + fields.slug;
  }
  return (
    <>
      <Title
        title={
          base ? "New version" : community ? "Community import" : "Submit skill"
        }
        description={
          community
            ? "Choose a SKILL.md you have permission to share. Inspect the text before submitting it for review."
            : base
              ? `Starting from v${base.v.version}. Enter an unused version number for fresh checks and review.`
              : "Each submission creates an immutable version for review."
        }
      />
      {community && w.capabilities.github_import && (
        <Community w={w} apply={replaceInstructions} />
      )}
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          run(() => submit(data));
        }}
      >
        {community && w.capabilities.github_import && (
          <label>
            Import source
            <select
              value={github ? "github" : "local"}
              disabled={upload.busy}
              onChange={(e) => {
                replaceInstructions(null);
                setGithub(e.target.value === "github");
              }}
            >
              <option value="local">Local file</option>
              <option value="github">Public GitHub repository</option>
            </select>
          </label>
        )}
        {github && (
          <GithubPreview w={w} upload={upload} replace={replaceInstructions} />
        )}
        {community && !github && (
          <label className="panel">
            <span className="row">
              <FileUp />
              Choose SKILL.md
            </span>
            <input
              type="file"
              accept=".md"
              required={!imported}
              disabled={upload.busy}
              onChange={(e) => {
                const picker = e.currentTarget;
                upload.run(() =>
                  replaceCommunityFile(picker, replaceInstructions),
                );
              }}
            />
            {upload.feedback}
          </label>
        )}
        <DraftControls
          w={w}
          current={current}
          busy={busy || drafts.busy || upload.busy}
          baseSlug={base?.s.slug}
          save={save}
          resume={resume}
          discard={discard}
        />
        {discarded && (
          <p role="status">Saved draft discarded. Current edits remain.</p>
        )}
        {drafts.feedback}
        <section key={generation} className="panel stack">
          <h2>Skill details</h2>
          <label>
            Name
            <Noticed initial={resumed?.name ?? base?.v.name}>
              {(watch) => (
                <input
                  required
                  name="name"
                  maxLength={100}
                  defaultValue={resumed?.name ?? base?.v.name}
                  placeholder="Meeting summary"
                  onChange={watch}
                />
              )}
            </Noticed>
          </label>
          <div className="pair">
            <label>
              Slug
              <input
                required
                name="slug"
                maxLength={64}
                pattern="[a-z0-9]+(-[a-z0-9]+)*"
                readOnly={locked}
                defaultValue={resumed?.slug ?? base?.s.slug}
                placeholder="meeting-summary"
              />
            </label>
            <label>
              Version
              <input
                required
                name="version"
                pattern="[0-9]+\.[0-9]+\.[0-9]+"
                defaultValue={resumed?.version ?? (base ? "" : "1.0.0")}
                placeholder={base ? "Current " + base.s.latest.version : ""}
              />
            </label>
          </div>
          <label>
            Description
            <Noticed initial={resumed?.description ?? base?.v.description}>
              {(watch) => (
                <textarea
                  required
                  name="description"
                  maxLength={4096}
                  defaultValue={resumed?.description ?? base?.v.description}
                  rows={3}
                  onChange={watch}
                />
              )}
            </Noticed>
          </label>
          <label>
            Changelog (optional)
            <Noticed initial={resumed?.changelog}>
              {(watch) => (
                <textarea
                  name="changelog"
                  rows={2}
                  maxLength={4096}
                  defaultValue={
                    resumed
                      ? resumed.changelog
                      : base && base.s.latest.id !== base.v.id
                        ? "Restore v" + base.v.version
                        : ""
                  }
                  placeholder="What changed in this version?"
                  onChange={watch}
                />
              )}
            </Noticed>
            <span>Visible to everyone who can read this version.</span>
          </label>
          <div className="pair">
            <label>
              Team
              <select
                name="team_id"
                disabled={locked}
                defaultValue={resumed?.team_id ?? base?.s.team_id ?? ""}
              >
                <option value="">All teams</option>
                <Options
                  groups={w.teams.filter(
                    (t) => user.is_admin || user.team_ids.includes(t.id),
                  )}
                />
              </select>
            </label>
            <label>
              Department
              <select
                name="department_id"
                disabled={locked}
                defaultValue={
                  resumed?.department_id ?? base?.s.department_id ?? ""
                }
              >
                <option value="">All departments</option>
                <Options
                  groups={w.departments.filter(
                    (d) => user.is_admin || user.department_ids.includes(d.id),
                  )}
                />
              </select>
            </label>
          </div>
          <p>
            Both restrictions apply. Visibility is fixed after the first
            submission.
          </p>
        </section>
        <section className="panel stack">
          <div>
            <h2>Package files</h2>
            <p>Up to 64 UTF-8 files, 256 KiB each and 1 MiB total.</p>
          </div>
          <BundlePreview
            key={generation}
            w={w}
            disabled={busy || drafts.busy || upload.busy}
            apply={(rows) => {
              setFiles(rows);
              setImported(true);
            }}
          />
          {!community && (
            <label>
              Replace package from a folder
              <input
                type="file"
                {...{ webkitdirectory: "" }}
                multiple
                disabled={upload.busy}
                onChange={(e) => {
                  const selected = Array.from(e.currentTarget.files ?? []);
                  e.currentTarget.value = "";
                  if (selected.length)
                    upload.run(async () =>
                      setFiles(await readFolder(selected)),
                    );
                }}
              />
              <span>
                Choose a folder containing SKILL.md. Browsers may omit hidden
                files and links. Use the offline scanner to check an entire
                folder.
              </span>
            </label>
          )}
          {!community && <Assistance w={w} apply={replaceInstructions} />}
          {sourceId && (
            <div className="inset stack">
              <p>
                Community review applies only to the original, unchanged
                SKILL.md instructions. If you edit or replace them, detach the
                source before saving or submitting. Your edits will be
                preserved.
              </p>
              <button
                type="button"
                disabled={busy || drafts.busy || upload.busy}
                onClick={() => setSourceId(undefined)}
              >
                Detach community source
              </button>
            </div>
          )}
          {repairOf && (
            <div className="inset stack">
              <p>
                This submission repairs a failed version. If that version has
                passed a retry or been replaced, detach it to submit an ordinary
                new version. Your edits will be preserved.
              </p>
              <button
                type="button"
                disabled={busy || drafts.busy || upload.busy}
                onClick={() => setDetached(true)}
              >
                Detach from failed version
              </button>
            </div>
          )}
          {files.map((file, i) => {
            function change(changes: Partial<typeof file>) {
              setFiles(
                files.map((f, index) =>
                  index === i ? { ...f, ...changes } : f,
                ),
              );
            }
            return (
              <div className="inset stack" key={i}>
                <div className="between">
                  {i === 0 ? (
                    <code>SKILL.md</code>
                  ) : (
                    <label>
                      File path
                      <input
                        required
                        value={file.path}
                        placeholder="references/example.txt"
                        onChange={(e) => change({ path: e.target.value })}
                      />
                    </label>
                  )}
                  {i > 0 && (
                    <button
                      type="button"
                      disabled={upload.busy}
                      onClick={() =>
                        setFiles(files.filter((_, index) => index !== i))
                      }
                    >
                      <Trash2 />
                      Remove file
                    </button>
                  )}
                </div>
                {(!community || i > 0) && (
                  <input
                    aria-label={"Upload " + (file.path || "supporting file")}
                    type="file"
                    disabled={upload.busy}
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) upload.run(() => read(f, i));
                      e.target.value = "";
                    }}
                  />
                )}
                <textarea
                  required={i === 0}
                  className="mono"
                  aria-label={(file.path || "Supporting file") + " content"}
                  placeholder="Write instructions for the model…"
                  value={file.content}
                  rows={i ? 4 : 9}
                  onChange={(e) => change({ content: e.target.value })}
                />
                <HiddenNotice text={file.content} />
              </div>
            );
          })}
          {upload.feedback}
          <button
            type="button"
            disabled={files.length >= 64}
            onClick={() => setFiles([...files, { path: "", content: "" }])}
          >
            <Plus />
            Add file
          </button>
          <ScanPreview w={w} files={files} disabled={!!blocked} />
        </section>
        {w.capabilities.evaluation && (
          <Suggestions
            w={w}
            files={files}
            cases={cases}
            setFiles={setFiles}
            setCases={setCases}
            failed={failed}
            slug={base?.s.slug}
            disabled={!!blocked || busy}
          />
        )}
        <section className="panel stack">
          <div>
            <h2>Evaluation cases</h2>
            <p>All cases must pass before publication. Include up to eight.</p>
          </div>
          {cases.map((c, i) => {
            function update(changes: Partial<typeof c>) {
              setCases(
                cases.map((row, index) =>
                  index === i ? { ...row, ...changes } : row,
                ),
              );
            }
            return (
              <div className="inset stack" key={i}>
                <div className="between">
                  <small>Case {i + 1}</small>
                  {cases.length > 1 && (
                    <button
                      type="button"
                      onClick={() =>
                        setCases(cases.filter((_, index) => index !== i))
                      }
                    >
                      Remove case
                    </button>
                  )}
                </div>
                <label>
                  Input
                  <textarea
                    required
                    maxLength={4096}
                    value={c.input}
                    rows={3}
                    onChange={(e) => update({ input: e.target.value })}
                  />
                  <HiddenNotice text={c.input} />
                </label>
                <label>
                  Expected phrases
                  <textarea
                    required
                    value={c.expected}
                    placeholder="One per line"
                    rows={2}
                    onChange={(e) => update({ expected: e.target.value })}
                  />
                  <HiddenNotice text={c.expected} />
                  <span>Use up to 16 phrases of 100 characters each.</span>
                </label>
              </div>
            );
          })}
          <button
            type="button"
            disabled={cases.length >= 8}
            onClick={() => setCases([...cases, { input: "", expected: "" }])}
          >
            <Plus />
            Add case
          </button>
        </section>
        {!w.capabilities.evaluation && <ModelNotice admin={w.user.is_admin} />}
        {w.capabilities.deliveries.length > 0 && (
          <p>
            When both scopes are unrestricted, release also triggers{" "}
            {w.capabilities.deliveries.includes("github")
              ? "a GitHub pull request with all package files"
              : ""}
            {w.capabilities.deliveries.length === 2 ? " and " : ""}
            {w.capabilities.deliveries.includes("slack")
              ? "a Slack announcement with slug and version"
              : ""}
            .
          </p>
        )}
        <ModelDisclosure />
        {feedback}
        <button disabled={busy || blocked} className="primary">
          Submit for review
          <ArrowRight />
        </button>
      </form>
    </>
  );
}
export function Playground({ w }: { w: Workspace }) {
  const [output, set] = useState("");
  const { run, feedback, busy, clearError } = useAction();
  return (
    <>
      <Title
        title="Playground"
        description="Try instructions against the configured model without publishing a skill."
      />
      <form
        className="stack panel"
        onChange={() => {
          set("");
          clearError();
        }}
        onSubmit={(e) => {
          e.preventDefault();
          const data = Object.fromEntries(new FormData(e.currentTarget));
          set("");
          run(async () =>
            set(
              (await w.request<{ output: string }>("/playground", data)).output,
            ),
          );
        }}
      >
        {!w.capabilities.playground && <ModelNotice admin={w.user.is_admin} />}
        <label>
          Instructions
          <textarea
            name="instruction"
            rows={7}
            maxLength={4096}
            readOnly={busy}
            required
          />
        </label>
        <label>
          Input
          <textarea
            name="input"
            rows={4}
            maxLength={4096}
            readOnly={busy}
            required
          />
        </label>
        <ModelDisclosure />
        {feedback}
        <button
          disabled={!w.capabilities.playground || busy}
          className="primary"
        >
          <Play />
          {busy ? "Running…" : "Run prompt"}
        </button>
        {output && (
          <>
            <h3>Output</h3>
            <pre>{output}</pre>
          </>
        )}
      </form>
    </>
  );
}
