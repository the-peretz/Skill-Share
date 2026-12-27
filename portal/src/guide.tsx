import { role, type Workspace } from "./model";
export function Guide({ w }: { w: Workspace }) {
  return (
    <article className="stack">
      <h1>Getting started</h1>
      {w.user.is_admin && (
        <section className="panel">
          <h2>Set up your workspace</h2>
          <p>
            Test the endpoint, model and credentials in{" "}
            <a href="#gateway">LLM gateway</a> with synthetic data before
            enabling evaluations. Confirm who can receive submitted content.
          </p>
          <p>
            Preview group mappings in{" "}
            <a href="#access">Identity &amp; Access</a>. Configure OIDC for
            login and SCIM for provisioning. Keep a local administrator for
            recovery.
          </p>
        </section>
      )}
      <section className="panel">
        <h2>Publish a skill</h2>
        <p>
          Open <a href="#submit">Submit skill</a>, add instructions and a test
          case, then save a private draft. Review suggestions before applying
          them. Submit a new version for checks.
        </p>
        {role(w.user) !== "Member" && (
          <p>
            Open the <a href="#review">Review queue</a> to check the package,
            scan and evaluation. Assign another reviewer for your own changes.
          </p>
        )}
      </section>
      <section className="panel">
        <h2>Install and sync</h2>
        <p>
          Choose a release in <a href="#discover">Discover</a> and add it to{" "}
          <a href="#installs">My installs</a>. Run{" "}
          <code>skill-share login --origin {window.location.origin}</code> and
          approve only your own <a href="#device">device</a>. Run{" "}
          <code>skill-share sync</code>.
        </p>
      </section>
      <section className="panel">
        <h2>Troubleshooting</h2>
        <p>
          Missing a release? Check <a href="#groups">your groups</a>. Both team
          and department membership may be required. After access changes sign
          in again. If model requests fail, ask an administrator to test the
          gateway.
        </p>
      </section>
    </article>
  );
}
