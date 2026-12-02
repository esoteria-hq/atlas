// The renderer's root: the capsule window renders the capsule, every other window the main window.
import { lazy, Suspense } from "react";

// Each window loads only its own code: the capsule never pays for Tailwind or the main window's
// pages, and the main window never loads the capsule's styles, orb and sheet.
const Capsule = lazy(() =>
  import("./capsule/Capsule").then((module) => ({ default: module.Capsule })),
);
const MainWindow = lazy(() =>
  import("./MainWindow").then((module) => ({ default: module.MainWindow })),
);

export function App() {
  // The capsule window loads this same page at #capsule.
  return (
    <Suspense fallback={null}>
      {window.location.hash === "#capsule" ? <Capsule /> : <MainWindow />}
    </Suspense>
  );
}
