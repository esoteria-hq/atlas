// Links and images; a Canvas reaches no network, so an image is a `data:` or a kept `asset:<name>`.
import { type ReactNode, useSyncExternalStore } from "react";
import { fedPicture, subscribe } from "./live-store";
import { placed } from "./place";

const ASSET = "asset:";

export function Image(props: {
  src: string;
  alt: string;
  caption?: string;
  fit?: "contain" | "cover";
  width?: number | string;
  height?: number;
  ratio?: number | string;
}): ReactNode {
  const kept = props.src.startsWith(ASSET) ? props.src.slice(ASSET.length) : null;
  const picture = useSyncExternalStore(subscribe, () =>
    kept === null ? undefined : fedPicture(kept),
  );
  const src = kept === null ? props.src : picture;
  if (src === undefined)
    return (
      <figure className="ac-image" {...placed(props)}>
        <span role="img" aria-label={props.alt}>
          {props.alt}
        </span>
        {props.caption && <figcaption>{props.caption}</figcaption>}
      </figure>
    );
  return (
    <figure className="ac-image" {...placed(props)}>
      <img
        src={src}
        alt={props.alt}
        style={{
          objectFit: props.fit ?? "contain",
          width: props.width,
          height: props.height,
          aspectRatio: props.ratio,
        }}
      />
      {props.caption && <figcaption>{props.caption}</figcaption>}
    </figure>
  );
}

export interface Link {
  title: string;
  site?: string;
  date?: string;
  href: string;
}

export function LinkCards(props: { links: Link[]; numbered?: boolean }): ReactNode {
  return (
    <ol className="ac-links" {...placed(props)}>
      {props.links.map((link, index) => (
        <li key={index}>
          {props.numbered && <span className="ac-row-lead">{index + 1}. </span>}
          <a href={link.href} target="_blank" rel="noreferrer">
            {link.title}
          </a>
          {(link.site || link.date) && (
            <div className="ac-meta">{[link.site, link.date].filter(Boolean).join(" · ")}</div>
          )}
        </li>
      ))}
    </ol>
  );
}
