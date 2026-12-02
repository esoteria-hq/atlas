// Voice and keys' Startup group: Open Atlas at login, whether Atlas starts when the user signs in
// to this computer (`window.atlas.openAtLogin`, main/open-at-login.ts), its one place in Settings.
// It hides at the website, in development and in a test profile, where nothing is set.
import { Switch } from "../../components/ui/switch";
import { Group, Row, ROWS, useKeptSwitch } from "./settings-parts";

/** Whether Atlas starts when the user signs in to this computer, as the system has it now. */
export function OpenAtLoginGroup() {
  const login = useKeptSwitch("open-at-login", window.atlas.openAtLogin);
  if (!login) return null;
  return (
    <Group title="Startup">
      <ul className={ROWS}>
        <Row
          anchor="open-at-login"
          title="Open Atlas at login"
          sub="Starts quietly when you sign in, so your keys work before you open it."
        >
          <Switch
            on={login.on}
            label="Open Atlas at login"
            disabled={login.saving}
            onFlip={login.flip}
          />
        </Row>
      </ul>
    </Group>
  );
}
