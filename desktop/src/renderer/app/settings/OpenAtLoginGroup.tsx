// Voice and keys' Startup group: Open Atlas at login, its one place in Settings.
import { Switch } from "../../components/ui/switch";
import { Group, Row, ROWS, useKeptSwitch } from "./settings-parts";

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
