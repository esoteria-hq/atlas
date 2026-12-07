// The renderer's root: the capsule window renders the capsule, every other window the main window.
import { lazy, Suspense } from "react";

const Capsule = lazy(() =>
  import("./capsule/Capsule").then((module) => ({ default: module.Capsule })),
);
const MainWindow = lazy(() =>
  import("./MainWindow").then((module) => ({ default: module.MainWindow })),
);

export function App() {
  return (
    <Suspense fallback={null}>
      {window.location.hash === "#capsule" ? <Capsule /> : <MainWindow />}
    </Suspense>
  );
}
