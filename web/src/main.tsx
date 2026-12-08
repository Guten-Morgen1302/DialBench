import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";
import { Overview } from "./pages/Overview";
import { Playground } from "./pages/Playground";
import { DifficultyLab } from "./pages/DifficultyLab";
import { VerificationLab } from "./pages/VerificationLab";
import { Analytics } from "./pages/Analytics";
import { Evidence } from "./pages/Evidence";

const PAGES: [string, string, () => JSX.Element][] = [
  ["overview", "Overview", Overview],
  ["playground", "Playground", Playground],
  ["lab", "Difficulty Lab", DifficultyLab],
  ["verification", "Verification Lab", VerificationLab],
  ["analytics", "Benchmark Analytics", Analytics],
  ["evidence", "Technical Evidence", Evidence],
];

function useRoute() {
  const get = () => location.hash.replace(/^#\/?/, "").split("?")[0] || "overview";
  const [r, setR] = useState(get);
  useEffect(() => {
    const f = () => { setR(get()); window.scrollTo(0, 0); };
    addEventListener("hashchange", f);
    return () => removeEventListener("hashchange", f);
  }, []);
  return r;
}

function App() {
  const route = useRoute();
  const Page = (PAGES.find((p) => p[0] === route) ?? PAGES[0])[2];
  return (
    <>
      <header className="nav">
        <a className="brand" href="#/overview"><span className="dot" />DialBench</a>
        <nav>
          {PAGES.map(([id, label]) => (
            <a key={id} href={`#/${id}`} className={route === id ? "active" : ""}>{label}</a>
          ))}
        </nav>
      </header>
      <main><Page /></main>
      <footer className="foot">DialBench — Visual Intelligence Evaluation Lab · every number on this site comes from the Python engine</footer>
    </>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
