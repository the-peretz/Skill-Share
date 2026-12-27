import { useState } from "react";

export function RepositoryReport() {
  const [report, setReport] = useState("");
  async function read(file: File) {
    try {
      if (file.size > 2097152) throw Error();
      const data = JSON.parse(await file.text());
      if (
        typeof data.complete !== "boolean" ||
        !Array.isArray(data.skipped) ||
        !data.skills ||
        typeof data.skills !== "object"
      )
        throw Error();
      setReport(JSON.stringify(data, null, 2));
    } catch {
      setReport("Choose a repository report under 2 MiB.");
    }
  }
  return (
    <details>
      <summary>Inspect a repository report</summary>
      <p>
        Run{" "}
        <code>
          python3 backend/analyzer.py --repository ./skills &gt; report.json
        </code>{" "}
        locally. Open the JSON here to review findings and skipped folders. The
        file stays in your browser. Submission still requires a separate release
        scan.
      </p>
      <input
        aria-label="Repository report"
        type="file"
        accept=".json"
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) void read(file);
        }}
      />
      {report && <pre>{report}</pre>}
    </details>
  );
}
