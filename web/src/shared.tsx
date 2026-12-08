import { useEffect, useState } from "react";
import { api, Capabilities, Results } from "./api";

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    setData(null); setError(null);
    fn().then((d) => live && setData(d)).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  return { data, error };
}

let capsP: Promise<Capabilities> | null = null;
let resP: Promise<Results> | null = null;
export const useCaps = () => useAsync(() => (capsP ??= api.capabilities()));
export const useResults = () => useAsync(() => (resP ??= api.results()));

export function Err({ msg }: { msg: string | null }) {
  return msg ? <div className="err" role="alert">{msg}</div> : null;
}

export function Verdict({ v }: { v: string }) {
  const word = v === "correct" ? "Correct" : v === "wrong" ? "Incorrect" : v === "unparseable" ? "Unparseable" : v;
  return <span className={`verdict ${v}`}>{word}</span>;
}

export const pct = (x: number | null | undefined, d = 0) => (x == null ? "n/a" : `${(x * 100).toFixed(d)}%`);
export const KNOB_NAMES: Record<string, string> = {
  category_count: "Number of bars", value_gap: "Value gap", color_similarity: "Color similarity",
  clutter: "Visual clutter", axis_mode: "Axis truncation", deception: "Deceptive axes",
};
export const randSeed = () => Math.floor(Math.random() * 1_000_000);
