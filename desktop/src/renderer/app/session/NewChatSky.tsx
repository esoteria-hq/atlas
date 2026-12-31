// A chat with nothing in it yet leaves Atlas the open page. Once there are words to read they stand
// beside its title, as on any other page.
import { useOpenSky } from "../../store/open-sky";

export function NewChatSky({
  shown,
  stand = "middle",
}: {
  shown: boolean;
  /** `page` where a name stands at the page's head, as on any other page. */
  stand?: "middle" | "page";
}) {
  useOpenSky(shown, stand);
  return null;
}
