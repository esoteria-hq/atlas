// Settings › Auto-review › Texts: every text from the user's Mac asks first, unless the user allows
// it.
import {
  useRemoveAllowedRecipient,
  useSendTextsWithoutAsking,
  useTextSends,
} from "../../api/text-sends";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import { useOffline } from "../../store/reach";
import {
  Group,
  NotReady,
  notSaved,
  OffNote,
  Row,
  ROWS,
  SAVED,
  useOneChange,
  VALUE,
} from "./settings-parts";

export const WITHOUT_ASKING = "Text anyone without asking";
export const ALLOWED_PEOPLE = "People Atlas can text without asking";

export function TextSendsSection() {
  const read = useTextSends();
  const setWithoutAsking = useSendTextsWithoutAsking();
  const remove = useRemoveAllowedRecipient();
  const offline = useOffline();
  const { one, locked } = useOneChange();
  const flip = async (on: boolean) => {
    const saved = await one(setWithoutAsking(on));
    if (!saved.ok) toast(notSaved(saved.error));
  };
  const press = async (handle: string, name: string) => {
    const removed = await one(remove(handle));
    if (!removed.ok) toast(`Atlas couldn't remove ${name}. It still texts them without asking.`);
  };
  const people = read.data?.allowed_recipients ?? [];
  return (
    <Group title="Texts" anchor="texts">
      {!read.data ? (
        <NotReady failed={read.isError} onRetry={() => void read.refetch()} />
      ) : (
        <ul className={ROWS}>
          <Row
            icon="chat"
            anchor="text-anyone"
            title={WITHOUT_ASKING}
            sub="Every text goes without a card."
          >
            <Switch
              on={read.data.without_asking}
              label={WITHOUT_ASKING}
              disabled={locked}
              onFlip={() => void flip(!read.data.without_asking)}
            />
          </Row>
          <Row
            icon="people"
            anchor="text-people"
            title={ALLOWED_PEOPLE}
            sub="Added when you press Always allow on a text."
          >
            {people.length === 0 && <span className={VALUE}>No one yet</span>}
          </Row>
          {people.length > 0 && (
            <li>
              <ul aria-label={ALLOWED_PEOPLE} className={SAVED}>
                {people.map(({ handle, name }) => (
                  <Row key={handle} title={name} sub={name === handle ? undefined : handle}>
                    <Button
                      size="sm"
                      variant="quiet"
                      aria-label={`Remove ${name}`}
                      disabled={locked}
                      onClick={() => void press(handle, name)}
                    >
                      Remove
                    </Button>
                  </Row>
                ))}
              </ul>
            </li>
          )}
        </ul>
      )}
      {offline && read.data && <OffNote waits="Changing how texts go waits" />}
    </Group>
  );
}
