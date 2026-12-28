import { useState } from "react";
import type { Workspace } from "./model";
import { Refresh, Resource, Title } from "./ui";
import "./analytics.css";

type Day = { date: string; active_users: number; releases: number };
type Skill = { slug: string; name: string };
type Report = {
  days: number;
  as_of: string;
  released_skills: number;
  adopted_skills: number;
  installs: number;
  active_users: number;
  releases: number;
  pending_reviews: number;
  top_skills: (Skill & { installs: number })[];
  pending: (Skill & { version: string; created_at: string })[];
  daily: Day[];
};

function utc(value: string) {
  return new Date(value).toISOString().slice(0, 16).replace("T", " ");
}

function Snapshot({ report: r }: { report: Report }) {
  return (
    <section>
      <div className="between">
        <h2>Current catalog</h2>
        <p>As of {utc(r.as_of)} UTC</p>
      </div>
      <dl className="panel">
        <div>
          <dt>Adoption</dt>
          <dd>
            {r.released_skills
              ? Math.round((100 * r.adopted_skills) / r.released_skills) + "%"
              : "—"}
          </dd>
          <dd>
            {r.released_skills
              ? `${r.adopted_skills} of ${r.released_skills} released skill${r.released_skills === 1 ? "" : "s"}`
              : "No released skills yet."}
          </dd>
        </div>
        <div>
          <dt>Personal installs</dt>
          <dd>{r.installs}</dd>
          <dd>Saved subscriptions</dd>
        </div>
        <div>
          <dt>Pending reviews</dt>
          <dd>{r.pending_reviews}</dd>
          <dd>
            <a href="#review">Review queue →</a>
          </dd>
        </div>
      </dl>
    </section>
  );
}

function DailyChart({ daily }: { daily: Day[] }) {
  const peak = Math.max(
    ...daily.map((d) => Math.max(d.active_users, d.releases)),
  );
  const step = Math.ceil(peak / 2);
  const height = (count: number) => (count * 50) / step;
  return (
    <>
      {peak ? (
        <div className="plot">
          <div className="scale" aria-hidden="true">
            <span>{step * 2}</span>
            <span>{step}</span>
            <span>0</span>
          </div>
          <svg
            role="img"
            aria-label="Daily active users and releases"
            viewBox={`0 0 ${daily.length * 10} 100`}
            preserveAspectRatio="none"
          >
            {daily.map((day, i) => (
              <g key={day.date} transform={`translate(${i * 10}, 0)`}>
                <title>
                  {day.date} UTC · Active users {day.active_users} · Releases{" "}
                  {day.releases}
                </title>
                <rect width="10" height="100" fill="transparent" />
                <rect
                  className="users"
                  x="1"
                  y={100 - height(day.active_users)}
                  width="3.5"
                  height={height(day.active_users)}
                />
                <rect
                  className="releases"
                  x="5.5"
                  y={100 - height(day.releases)}
                  width="3.5"
                  height={height(day.releases)}
                />
              </g>
            ))}
          </svg>
          <div className="between">
            <span>{daily[0].date}</span>
            <span>{daily[daily.length - 1].date}</span>
          </div>
        </div>
      ) : (
        <p>No recorded activity in this period.</p>
      )}
      <details>
        <summary>Daily values</summary>
        <div className="daily-table">
          <table>
            <thead>
              <tr>
                <th>Date (UTC)</th>
                <th>Active users</th>
                <th>Releases</th>
              </tr>
            </thead>
            <tbody>
              {daily.map((d) => (
                <tr key={d.date}>
                  <th scope="row">{d.date}</th>
                  <td>{d.active_users}</td>
                  <td>{d.releases}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}

function Lists({ report: r }: { report: Report }) {
  return (
    <div className="pair">
      <section className="panel">
        <h2>Most installed</h2>
        <p>Top five released skills by current personal installs.</p>
        {r.top_skills.length ? (
          <ol>
            {r.top_skills.map((s) => (
              <li key={s.slug}>
                <a href={"#skill/" + s.slug}>
                  <span className="between">
                    <strong>{s.name}</strong>
                    <span>
                      {s.installs} {s.installs === 1 ? "install" : "installs"}
                    </span>
                  </span>
                  <progress
                    aria-hidden="true"
                    value={s.installs}
                    max={r.top_skills[0].installs}
                  />
                </a>
              </li>
            ))}
          </ol>
        ) : (
          <p>No personal installs yet.</p>
        )}
      </section>
      <section className="panel">
        <h2>Awaiting review</h2>
        <p>Five oldest pending submissions, earliest first.</p>
        {r.pending.length ? (
          <ul>
            {r.pending.map((s) => (
              <li key={s.slug}>
                <a className="between" href={"#skill/" + s.slug + "/review"}>
                  <strong>
                    {s.name} · v{s.version}
                  </strong>
                  <span>{utc(s.created_at)} UTC</span>
                </a>
              </li>
            ))}
          </ul>
        ) : (
          <p>No pending reviews.</p>
        )}
      </section>
    </div>
  );
}

export function Analytics({ w }: { w: Workspace }) {
  const [days, setDays] = useState(30);
  const [revision, refresh] = useState(0);
  return (
    <div className="analytics">
      <Title title="Analytics">
        <Refresh refresh={() => refresh((n) => n + 1)} />
      </Title>
      <Resource
        key={days + ":" + revision}
        load={() => w.request<Report>("/access/analytics?days=" + days)}
      >
        {(report) => (
          <div className="stack">
            <Snapshot report={report} />
            <section className="panel">
              <div className="between">
                <h2>Activity</h2>
                <div className="row" role="group" aria-label="Activity period">
                  {[7, 30, 90].map((n) => (
                    <button
                      key={n}
                      aria-pressed={report.days === n}
                      onClick={() => setDays(n)}
                    >
                      {n} days
                    </button>
                  ))}
                </div>
              </div>
              <dl>
                <div>
                  <dt className="users">Active users</dt>
                  <dd>{report.active_users}</dd>
                </div>
                <div>
                  <dt className="releases">Releases</dt>
                  <dd>{report.releases}</dd>
                </div>
              </dl>
              <DailyChart daily={report.daily} />
              <p>
                Last {report.days} days including today (UTC). Each account
                counts once per period for setup, login, install, uninstall or
                skill activity. Releases count each publication in the audit
                log.
              </p>
            </section>
            <Lists report={report} />
            <p>
              Adoption counts released skills with at least one personal
              install. Installs exclude department assignments and do not
              confirm device use.
            </p>
          </div>
        )}
      </Resource>
    </div>
  );
}
