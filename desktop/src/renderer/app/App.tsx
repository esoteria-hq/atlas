// The renderer's root: the capsule and permission-coach windows render their own compact views;
// every other window renders the main window.
import { lazy, Suspense } from "react";

const Capsule = lazy(() =>
  import("./capsule/Capsule").then((module) => ({ default: module.Capsule })),
);
const PermissionCoach = lazy(() =>
  import("./permission-coach/PermissionCoach").then((module) => ({
    default: module.PermissionCoach,
  })),
);
const MainWindow = lazy(() =>
  import("./MainWindow").then((module) => ({ default: module.MainWindow })),
);

export function App() {
  const hash = window.location.hash;
  return (
    <Suspense fallback={null}>
      {hash === "#capsule" ? (
        <Capsule />
      ) : hash === "#permission-coach" ? (
        <PermissionCoach />
      ) : (
        <MainWindow />
      )}
    </Suspense>
  );
}
