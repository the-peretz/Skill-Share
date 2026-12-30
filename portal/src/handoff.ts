// Carries an identity provider callback from a sign-in tab to the waiting page.
// The message holds no session: only the waiting page has the matching proof.
export function sendCode(name: string, params: URLSearchParams) {
  const channel = new BroadcastChannel(name);
  channel.postMessage({
    state: params.get("state"),
    code: params.has("error") ? null : params.get("code"),
  });
  channel.close();
}

export async function receiveCode(
  name: string,
  state: string,
  signal: AbortSignal,
) {
  const channel = new BroadcastChannel(name);
  let abort = () => {};
  try {
    return await new Promise<string>((resolve, reject) => {
      abort = () => reject(Error("Single sign-on was cancelled or expired."));
      if (signal.aborted) return abort();
      signal.addEventListener("abort", abort);
      channel.onmessage = ({ data }) => {
        if (data?.state === state && typeof data.code === "string" && data.code)
          resolve(data.code);
        else
          reject(Error("Single sign-on did not complete. Please try again."));
      };
    });
  } finally {
    signal.removeEventListener("abort", abort);
    channel.close();
  }
}
