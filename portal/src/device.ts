export function deviceApproval(
  audience: string,
  code: string,
  fields: FormData,
) {
  const approval = { audience, user_code: code.trim() };
  return audience === "mcp"
    ? { ...approval, scopes: fields.getAll("scope") }
    : approval;
}
