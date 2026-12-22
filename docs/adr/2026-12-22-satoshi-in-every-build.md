# Satoshi in the app and on our website

The brand's face is Satoshi, and the website and films use it. The app shipped Hanken Grotesk, because
Satoshi's licence doesn't allow sharing its files and this repository is public. A release could swap
Satoshi in from three repository secrets that nobody had set, so none ever did, and the app and the
website never looked like one product.

## Decision

- **Every build fetches Satoshi from its maker** (`desktop/brand-font.ts`): the three weights from
  Fontshare, each checked against a pinned SHA-256, kept in the computer's cache, and swapped in for
  Hanken Grotesk. The ITF Free Font License 2.0 allows embedding it in an app and serving it with
  one's own pages. Its files are never committed.
- **A desktop release and Atlas's own website require it** (`ATLAS_SATOSHI=required`): with Fontshare
  out of reach, or a file that isn't the pinned one, the build stops rather than ship another face.
- **What others download to serve themselves never carries it** (`ATLAS_SATOSHI=off`): the web bundle
  and the Docker image of a self-hosted Atlas. The licence lets us serve the font with our own pages,
  not hand its files to others to serve, so those pages keep Hanken Grotesk. The desktop app, which
  connects to a self-hosted Atlas too, has Satoshi.
- **Anyone else's build falls back** to Hanken Grotesk, says so, and carries its licence. An offline
  computer still builds. `ATLAS_SATOSHI=off` asks for that.
- A new version of the font is a new address and hash in `brand-font.ts`.
