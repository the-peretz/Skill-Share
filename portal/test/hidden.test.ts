import test from "node:test";
import assert from "node:assert/strict";
import { codePoint, hiddenSummary, splitHidden } from "../src/hidden.ts";

const marked = (text: string) =>
  splitHidden(text)
    .filter((part) => part.hidden)
    .flatMap((part) => Array.from(part.text, codePoint));

test("splits hidden characters out without changing the text", () => {
  const text = "a\u{E0041}\u{E0042}b\u200B c";
  assert.deepEqual(splitHidden(text), [
    { text: "a", hidden: false },
    { text: "\u{E0041}\u{E0042}", hidden: true },
    { text: "b", hidden: false },
    { text: "\u200B", hidden: true },
    { text: " c", hidden: false },
  ]);
  assert.equal(
    splitHidden(text)
      .map((part) => part.text)
      .join(""),
    text,
  );
  assert.deepEqual(splitHidden(""), []);
});

test("marks controls, invisible letters and encoded runs", () => {
  const points = [
    0x01, 0x1f, 0xad, 0x34f, 0x61c, 0x115f, 0x1160, 0x180e, 0x200b, 0x200f,
    0x202e, 0x2060, 0x206f, 0x3164, 0xfff9, 0xffa0, 0xe0000, 0xe0041, 0xe0100,
    0x7f, 0x80, 0x85, 0x9f, 0x17b4, 0x17b5, 0x180b, 0x180d, 0x180f, 0xfff0,
    0xfff8, 0x1bca0, 0x1bca3, 0x1d173, 0x1d17a,
  ];
  for (const point of points)
    assert.equal(marked("x" + String.fromCodePoint(point)).length, 1);
  assert.deepEqual(marked("a\uFEFFb"), ["U+FEFF"]);
  assert.deepEqual(marked("a\u200D\u200Cb"), ["U+200D", "U+200C"]);
  assert.deepEqual(marked("a\uFE0F\uFE0Fb"), ["U+FE0F", "U+FE0F"]);
  assert.equal(marked("a\uFE0F\u200D\uFE0Fb").length, 3);
  assert.deepEqual(marked("a\uFE00 Z\uFE0F"), ["U+FE00", "U+FE0F"]);
});

test("leaves ordinary text, emoji and joining scripts alone", () => {
  for (const text of [
    "Line\r\n\ttab",
    "\uFEFF# Title",
    "\u{1F468}\u200D\u{1F469}\u200D\u{1F467}",
    "\u2764\uFE0F\u200D\u{1F525}",
    "\u{1F3F4}\u{E0067}\u{E0062}\u{E0073}\u{E0063}\u{E0074}\u{E007F}",
    "\u0645\u06CC\u200C\u062E\u0648\u0627\u0647\u0645",
    "\u0915\u094D\u200D\u0937",
    "\u2139\uFE0F 1\uFE0F\u20E3",
  ])
    assert.deepEqual(marked(text), []);
});

test("accepts one variation selector after a Mongolian letter", () => {
  for (const selector of ["\u180B", "\u180C", "\u180D", "\u180F"]) {
    for (const letter of ["\u1820", "\u18AA"])
      assert.deepEqual(marked(letter + selector + " text"), []);
    for (const before of ["", "a", "\u181F", "\u18AB", "\u1820 "])
      assert.equal(marked(before + selector).length, 1);
    assert.equal(marked("\u1820" + selector + selector).length, 2);
  }
  assert.equal(marked("\u1820\u180B\u180C").length, 2);
  assert.deepEqual(marked("\u1820\u180E"), ["U+180E"]);
});

test("summarizes how many and which characters are hidden", () => {
  assert.deepEqual(hiddenSummary("a\u200B\u200B\u{E0041}"), {
    count: 3,
    codes: ["U+200B", "U+E0041"],
  });
  assert.deepEqual(hiddenSummary("plain"), { count: 0, codes: [] });
});
