import { describe, expect, it } from "vitest";
import { later } from "../src/core/versions";

describe("versions", () => {
  it("compare by their numbers", () => {
    expect(later("0.13.0", "0.12.0")).toBe(true);
    expect(later("0.9.0", "0.12.0")).toBe(false);
    expect(later("0.12.0", "0.12.0")).toBe(false);
    expect(later("0.12.1", "0.12")).toBe(true);
    expect(later("0.13.0.dev1", "0.13.0")).toBe(false);
    expect(later("0.0.0", "0.12.0")).toBe(false); // not installed: unknown
  });
});
