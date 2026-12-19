// The right rail on a People profile's Overview: plain-language connections and absorbed details.
import { Fragment } from "react";
import type { PageConnection, PageLink, RolodexPage } from "../../api/rolodex-pages";
import { useRepZone } from "../../api/settings";
import { Button } from "../../components/ui/button";
import { firstNameOf, linkName } from "../rolodex";
import { Deals, Owes, PageKey, PageKeys, TopFacts, tiedOf } from "./PageFacts";
import { PageSection } from "./record-parts";

export interface IntroRequest {
  through: PageLink;
  target: PageLink;
  contextOnly?: boolean;
}

export function PageRail({
  page,
  short,
  now,
  showOwes,
  onOpen,
  onIntro,
}: {
  page: RolodexPage;
  short: string;
  now: number;
  showOwes: boolean;
  onOpen: (path: string) => void;
  onIntro: (req: IntroRequest) => void;
}) {
  const zone = useRepZone();
  const inTouch = !!page.entry.last_touch;
  const selfLink: PageLink = { path: page.entry.path, name: page.entry.name };
  const paths = page.connections.filter((c) => c.kind === "mutual" || c.kind === "path");
  const intros = page.connections.filter((c) => c.kind === "intro");
  const shownPaths = new Set(page.connections.flatMap((c) => c.via.map((v) => v.path)));
  const extraTied = tiedOf(page).filter((link) => !shownPaths.has(link.path));

  return (
    <aside
      aria-label="Connections and details"
      className="flex min-w-0 flex-col gap-5 rounded-paper-2 bg-paper-2 p-sheet shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      {paths.length > 0 && (
        <PageSection label={inTouch ? "How you're connected" : `Warm paths to ${short}`}>
          <div className="flex flex-col gap-2">
            {paths.map((conn) => (
              <PathCard
                key={`${conn.kind}:${conn.via.map((v) => v.path).join(">")}`}
                conn={conn}
                inTouch={inTouch}
                target={selfLink}
                onOpen={onOpen}
                onIntro={onIntro}
              />
            ))}
          </div>
        </PageSection>
      )}

      {intros.length > 0 && (
        <PageSection label={inTouch ? `Who ${short} can connect you to` : `Who ${short} knows`}>
          <div className="flex flex-col gap-2">
            {intros.map((conn) => {
              const target = conn.via[0];
              if (!target) return null;
              return (
                <div
                  key={target.path}
                  className="flex flex-col gap-1 rounded-inset bg-paper px-3 py-2.5 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
                >
                  <span data-content="" className="text-meta font-medium text-ink">
                    <PageKey link={target} onOpen={onOpen} />
                  </span>
                  {conn.reason && (
                    <p data-content="" className="m-0 text-faint leading-[1.45] text-ink-2">
                      {conn.reason}
                    </p>
                  )}
                  {inTouch && (
                    <div className="pt-1">
                      <Button
                        variant="ghost"
                        size="sm"
                        className="-ml-2"
                        onClick={() => onIntro({ through: selfLink, target })}
                      >
                        Ask {short} for an intro
                      </Button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </PageSection>
      )}

      {extraTied.length > 0 && (
        <PageSection label="Tied to">
          <p className="m-0 text-meta text-ink-2">
            <PageKeys links={extraTied} onOpen={onOpen} />
          </p>
        </PageSection>
      )}

      {showOwes && <Owes owes={page.owes} now={now} zone={zone} />}
      <Deals deals={page.deals} now={now} zone={zone} onOpen={onOpen} />
      <TopFacts page={page} now={now} zone={zone} onOpen={onOpen} />
    </aside>
  );
}

function PathCard({
  conn,
  inTouch,
  target,
  onOpen,
  onIntro,
}: {
  conn: PageConnection;
  inTouch: boolean;
  target: PageLink;
  onOpen: (path: string) => void;
  onIntro: (req: IntroRequest) => void;
}) {
  const first = conn.via[0];
  if (!first) return null;
  const firstShort = firstNameOf(linkName(first));
  const isMutual = conn.kind === "mutual";

  return (
    <div className="flex flex-col gap-1 rounded-inset bg-paper px-3 py-2.5 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
      <div data-content="" className="text-meta font-medium text-ink">
        {isMutual ? (
          <>
            {inTouch ? "You both know " : "Through "}
            <PageKey link={first} onOpen={onOpen} />
          </>
        ) : (
          <>
            {inTouch ? "Connected via " : "Through "}
            {conn.via.map((hop, i) => (
              <Fragment key={hop.path}>
                {i > 0 && <span className="px-1 font-normal text-ink-3">→</span>}
                <PageKey link={hop} onOpen={onOpen} />
              </Fragment>
            ))}
          </>
        )}
      </div>
      {conn.reason && (
        <p data-content="" className="m-0 text-faint leading-[1.45] text-ink-2">
          {conn.reason}
        </p>
      )}
      {!inTouch && (
        <div className="pt-1">
          <Button
            variant="ghost"
            size="sm"
            className="-ml-2"
            onClick={() => onIntro({ through: first, target, contextOnly: !isMutual })}
          >
            {isMutual ? `Ask ${firstShort} for an intro` : `Ask ${firstShort} for context`}
          </Button>
        </div>
      )}
    </div>
  );
}
