// Characters a reader cannot see. This is a little wider than what the release scan blocks.
// The first alternative keeps the England, Scotland and Wales flags, which use tag characters.
const HIDDEN =
  /(\u{1F3F4}\u{E0067}\u{E0062}(?:\u{E0065}\u{E006E}\u{E0067}|\u{E0073}\u{E0063}\u{E0074}|\u{E0077}\u{E006C}\u{E0073})\u{E007F})|[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F\u00AD\u034F\u061C\u115F\u1160\u17B4\u17B5\u180E\u200B\u200E\u200F\u202A-\u202E\u2060-\u206F\u3164\uFFA0\uFFF0-\uFFFB\u{1BCA0}-\u{1BCA3}\u{1D173}-\u{1D17A}\u{E0000}-\u{E0FFF}]|[\u180B-\u180D\u180F]{2,}|(?<![\u1820-\u18AA])[\u180B-\u180D\u180F]|[\u200C\u200D\uFE00-\uFE0F]{3,}|[\u200C\u200D]{2}|[\uFE00-\uFE0F]{2}|(?<=[A-Za-z])[\uFE00-\uFE0F]|(?<=[\s\S])\uFEFF/gu;

export function codePoint(char: string) {
  return (
    "U+" + char.codePointAt(0)!.toString(16).toUpperCase().padStart(4, "0")
  );
}

export function splitHidden(text: string) {
  const parts: { text: string; hidden: boolean }[] = [];
  let end = 0;
  function add(value: string, hidden: boolean) {
    const last = parts.at(-1);
    if (last?.hidden === hidden) last.text += value;
    else if (value) parts.push({ text: value, hidden });
  }
  for (const match of text.matchAll(HIDDEN)) {
    if (match[1]) continue;
    add(text.slice(end, match.index), false);
    add(match[0], true);
    end = match.index + match[0].length;
  }
  add(text.slice(end), false);
  return parts;
}

export function hiddenSummary(text: string) {
  const codes = splitHidden(text)
    .filter((part) => part.hidden)
    .flatMap((part) => Array.from(part.text, codePoint));
  return { count: codes.length, codes: [...new Set(codes)] };
}
