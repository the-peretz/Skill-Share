import { useState } from "react";
import {
  CheckCircle2,
  Cable,
  KeyRound,
  Power,
  ShieldCheck,
} from "lucide-react";
import { Resource, Title, useAction } from "./ui";
import type { Workspace } from "./model";

interface Settings {
  enabled: boolean;
  managed: boolean;
  has_key: boolean;
  base_url: string;
  model: string;
}

export function Gateway({ w }: { w: Workspace }) {
  return (
    <Resource load={() => w.request<Settings>("/gateway")}>
      {(saved) => <Connection w={w} saved={saved} />}
    </Resource>
  );
}

function Connection({ w, saved }: { w: Workspace; saved: Settings }) {
  const [base, setBase] = useState(saved.base_url);
  const [model, setModel] = useState(saved.model);
  const [key, setKey] = useState("");
  const [action, setAction] = useState(saved.has_key ? "keep" : "replace");
  const [tested, setTested] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const { busy, feedback, run } = useAction();
  const changed =
    saved.has_key && base.trim().replace(/\/+$/, "") !== saved.base_url;
  const blocked = action === "keep" && changed;
  const draft = {
    base_url: base.trim(),
    model: model.trim(),
    key_action: !saved.has_key && !key ? "remove" : action,
    key: action === "replace" && key ? key : undefined,
  };
  return (
    <>
      <Title
        title="LLM gateway"
        description="Connect one OpenAI-compatible model for the workspace."
      >
        <span className={saved.enabled ? "badge passed" : "badge"}>
          {saved.enabled ? "Enabled" : "Disabled"}
        </span>
      </Title>
      <div className="gateway">
        <form
          className="stack panel"
          onChange={() => setTested(false)}
          onSubmit={(e) => {
            e.preventDefault();
            if (!tested || blocked || saved.managed) return;
            run(async () => {
              await w.request("/gateway", draft);
              setKey("");
              w.refresh();
            });
          }}
        >
          <h2 className="row">
            <Cable /> Connection
          </h2>
          {saved.managed && (
            <div className="notice">
              Managed by the operator. Update the model environment variables on
              the API to make changes.
            </div>
          )}
          <label>
            Base URL
            <input
              type="url"
              value={base}
              onChange={(e) => setBase(e.target.value)}
              required
              readOnly={saved.managed}
              disabled={busy}
              placeholder="https://gateway.example.org/v1"
              maxLength={1024}
              autoComplete="off"
              spellCheck={false}
            />
            <span>
              Include the version prefix. We append{" "}
              <code>/chat/completions</code>.
            </span>
          </label>
          <label>
            Model ID
            <input
              value={model}
              onChange={(e) => setModel(e.target.value)}
              required
              readOnly={saved.managed}
              disabled={busy}
              placeholder="qwen2.5:1.5b"
              maxLength={256}
              autoComplete="off"
              spellCheck={false}
            />
          </label>
          {saved.has_key && (
            <div className="between">
              <strong className="row">
                <KeyRound /> API key saved
              </strong>
              {!saved.managed && (
                <select
                  aria-label="Saved key"
                  value={action}
                  disabled={busy}
                  onChange={(e) => {
                    setAction(e.target.value);
                    setKey("");
                  }}
                >
                  <option value="keep" disabled={changed}>
                    Keep saved key
                  </option>
                  <option value="replace">Replace key</option>
                  <option value="remove">Remove key</option>
                </select>
              )}
            </div>
          )}
          {blocked && (
            <p role="alert" className="notice">
              Choose Replace key or Remove key for a different base URL.
            </p>
          )}
          {!saved.managed && action === "replace" && (
            <label>
              {saved.has_key ? "New API key" : "API key (optional)"}
              <input
                type="password"
                value={key}
                onChange={(e) => setKey(e.target.value)}
                autoComplete="new-password"
                required={saved.has_key}
                maxLength={4096}
                disabled={busy}
              />
              <span>
                Sent as a bearer token. You can replace or remove it after
                saving.
              </span>
            </label>
          )}
          {!saved.managed && (
            <>
              <p>
                Testing and saving each send a short sample prompt. No workspace
                content is used for the test.
              </p>
              {feedback}
              {tested && !feedback && (
                <div role="status" className="row gateway-success">
                  <CheckCircle2 /> Connection verified. Save to apply these
                  settings.
                </div>
              )}
              <div className="row">
                <button
                  type="button"
                  disabled={busy || blocked}
                  onClick={(e) => {
                    if (!e.currentTarget.form?.reportValidity()) return;
                    setTested(false);
                    run(async () => {
                      await w.request("/gateway/test", draft);
                      setTested(true);
                    });
                  }}
                >
                  Test connection
                </button>
                <button
                  className="primary"
                  disabled={busy || !tested || blocked}
                >
                  Save gateway
                </button>
                {busy && <span role="status">Working…</span>}
              </div>
            </>
          )}
        </form>
        <div className="stack">
          <section className="panel stack">
            <h3 className="row">
              <ShieldCheck /> Data shared
            </h3>
            <p>
              Evaluation, Playground and AI assistance send skill instructions,
              case inputs or prompts to this gateway. Choose a provider approved
              for your workspace.
            </p>
            <p>
              Use public HTTPS. For local services like Ollama, ask the operator
              to add the exact base URL to <code>MODEL_ALLOWED_BASE_URLS</code>.
            </p>
            {saved.enabled && (
              <a className="button" href="#playground">
                Open Playground
              </a>
            )}
          </section>
          {saved.enabled && !saved.managed && (
            <section className="panel stack">
              <h3 className="row">
                <Power /> Disable gateway
              </h3>
              <p>
                This deletes the saved connection and key. New releases will
                wait for evaluation.
              </p>
              {confirm ? (
                <div className="row">
                  <button
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        await w.request("/gateway/disable", {});
                        w.refresh();
                      })
                    }
                  >
                    Disable and delete
                  </button>
                  <button
                    className="quiet"
                    disabled={busy}
                    onClick={() => setConfirm(false)}
                  >
                    Cancel
                  </button>
                </div>
              ) : (
                <button disabled={busy} onClick={() => setConfirm(true)}>
                  Disable gateway
                </button>
              )}
            </section>
          )}
        </div>
      </div>
    </>
  );
}
